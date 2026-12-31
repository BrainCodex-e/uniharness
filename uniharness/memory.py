"""All of UniHarness's memory as ONE graph, retrieved graph-RAG style.

Node types
  fact           a proposition from the brain (what's true about the subject)
  concept        an idea you're learning, with your mastery per course (learner model)
  misconception  a specific wrong belief that was caught, attached to its concept
  session        a past lesson: title, date, summary, what it taught and practised
  source         a course file or web page that facts came from
  unit           a unit of a course map you've started; once it's learned, with a summary of what it taught
  course         a course hub
  exam           an upcoming exam / quiz / deadline

Edges (weights steer retrieval)
  fact ─because→ fact             reasoning chains                         1.0
  fact ─about→ concept                                                      0.8
  misconception ─about→ concept                                             1.0
  concept ─needed_for→ concept    learned from your plan maps               0.9
  session ─taught→ fact                                                     0.5
  session ─practised→ concept     from answers recorded in that session     0.6
  fact ─from→ source                                                        0.4
  exam ─tests→ concept            concepts named in the exam's topics      0.6
  unit ─contains→ concept                                                   0.5
  unit ─before→ unit              the order they build on each other        0.4
  course ─covers→ concept / exam ─for→ course / session ─in→ course         0.15 (hubs stay quiet)
  concept ─maybe_same→ concept    a pair waiting on the "Same idea?" list   0.6  (a lesson in Hebrew and one in
                                  English leave two copies of one idea; until the learner decides, the walk can cross
                                  between them, but answers stay on each copy and the pair never opens another subject)

The files stay the source of truth (brain/graph.json, learner.json, sessions/, courses/); this module
joins them into one graph, cached until any of them changes.

Retrieval = seeds + spreading activation, inside the subject being studied:
  0. every memory knows its subjects (a concept: those of its facts, lessons, mistakes and plans). A search in a subject
     uses that subject's memories, and another subject's only when the two are known to be connected: a memory they
     share, a plan in one building on a concept of the other, an explained page connection, or a link the learner
     confirmed. Similar wording alone never opens another subject: that's what leaked EEG facts into optics.
  1. lexical search and, when installed, multilingual embeddings find seed nodes of any type; matches in the unit being
     studied count more. When a subject has nothing of its own on it and a connected one only a weak match, there is no note
  2. activation spreads three steps along typed, weighted edges (normalised by degree so hubs don't flood); stepping
     into a connected subject passes less
  3. the best nodes per type become a structured context: facts with their reasoning, your state on the
     concepts involved (mastery, misconceptions, due reviews), past sessions on it, and the sources
"""

from __future__ import annotations

import hashlib
import math
import os
import threading
import zipfile
from collections import defaultdict
from datetime import datetime

from .coursemap import unit_concepts, unit_status
from .search import BM25, similarity, tokenize
from .store import read_json

W = {
    "because": 1.0,
    "about": 0.8,
    "mistake": 1.0,
    "needed_for": 0.9,
    "taught": 0.5,
    "practised": 0.6,
    "from": 0.4,
    "covers": 0.15,
    "for": 0.15,
    "tests": 0.6,
    "in": 0.15,
    "maybe_same": 0.6,
    "contains": 0.5,
    "before": 0.4,
}
TYPES = ("fact", "concept", "misconception", "session", "source", "course", "exam", "unit")
GENERAL = "general"  # chats with no subject are kept here (Agent.GENERAL): they search all of memory
OTHER_SEED = 0.4  # a match in a connected subject counts less than one in the subject itself
OTHER_STEP = 0.5  # and so does the step along a link into that subject
UNIT_SEED = 1.5  # a match in the unit being studied counts more. It reorders the matches; it never decides what matches
CLOSE, SHARED = 0.83, 2  # a match is weak below this meaning score with fewer shared words (unrelated text scores up to ~0.82)


class MemoryGraph:
    _lock = threading.Lock()

    def __init__(self, cfg, brain, learner, materials):
        self.cfg, self.brain, self.learner, self.materials = cfg, brain, learner, materials
        self._sig = None
        self.nodes: dict[str, dict] = {}
        self.edges: list[tuple[str, str, str]] = []
        self.adj: dict[str, list[tuple[str, str, float]]] = {}
        self._bm25 = None
        self._ids: list[str] = []
        from .docindex import DocIndex

        self.embedder = DocIndex.of(cfg.data_dir).embedder
        self._vectors: dict[str, object] = {}
        self._vector_path = DocIndex.of(cfg.data_dir).dir / "memory_vectors.npz"
        self._vectors_loaded = False
        self._vector_lock = threading.Lock()
        self._embedding = False
        self._vector_generation = 0
        self.fired: dict | None = None  # the last recall, for the UI to replay as neurons firing
        self.fire_seq = 0
        self.home: dict[str, set[str]] = {}  # node -> the subjects it belongs to
        self.bridges: dict[str, set[str]] = {}  # subject -> the subjects it is known to be connected to
        self._scopes: dict[str, tuple[set, set]] = {}
        self.studying: dict[str, set[str]] = {}  # subject -> the memories of its current unit
        self._page_links_path = cfg.data_dir / "brain" / "links.json"

    # ------------------------------------------------------------------ build
    def _signature(self):
        def mtime(p):
            try:
                return p.stat().st_mtime
            except OSError:
                return 0

        return (self.brain.version, len(self.brain.nodes), len(self.brain.chains), len(self.brain.concept_links),
                len(self.brain.course_links), getattr(self.learner, "version", 0), self.learner.book.version,
                mtime(self.cfg.sessions_dir / "_index.json"), mtime(self._page_links_path))

    def ensure(self) -> "MemoryGraph":
        with self._lock:
            sig = self._signature()
            if sig != self._sig:
                self._build()
                self._sig = sig
        return self

    def _add(self, nid: str, type_: str, label: str, text: str = "", **meta) -> str:
        if nid not in self.nodes:
            self.nodes[nid] = {"id": nid, "type": type_, "label": label, "text": text or label, **meta}
        return nid

    def _edge(self, a: str, b: str, kind: str) -> None:
        if a in self.nodes and b in self.nodes and a != b:
            self.edges.append((a, b, kind))

    def _build(self) -> None:
        with self._vector_lock:
            self._vector_generation += 1
        self.nodes, self.edges = {}, []
        learner, book = self.learner.data.get("courses", {}), self.learner.book
        course_names = {c["slug"]: c["name"] for c in self.materials.courses()}

        # courses
        for slug in set(course_names) | set(learner):
            self._add(f"course:{slug}", "course", course_names.get(slug, slug))

        # concepts (merged across courses by slug) + misconceptions + exams + practised-in-session
        practised = defaultdict(set)
        for slug, c in learner.items():
            for key, v in c.get("concepts", {}).items():
                cid = f"concept:{key}"
                node = self.nodes.get(cid) or self.nodes.setdefault(
                    cid, {"id": cid, "type": "concept", "label": v.get("name", key), "text": " · ".join([v.get("name", key), *book.other_names(key, v.get("name", key))]),
                          "names": book.other_names(key, v.get("name", key)), "per_course": {}}
                )
                node["per_course"][slug] = {
                    "status": v.get("status"), "mastery": v.get("mastery"), "next_review": v.get("next_review"),
                    "last": (v.get("evidence") or [{}])[-1].get("t"),
                    "proofs": list(v.get("proofs") or []),
                }
                self._edge(f"course:{slug}", cid, "covers")
                for i, m in enumerate(v.get("misconceptions", [])):
                    mid = self._add(f"mis:{slug}:{key}:{i}", "misconception", m[:80], m, course=slug, concept=v.get("name", key), concept_id=cid)
                    self._edge(mid, cid, "mistake")
                for ev in v.get("evidence", []):
                    if ev.get("s"):
                        practised[ev["s"]].add(cid)
            for e in c.get("exams", []):
                xid = self._add(f"exam:{slug}:{e['date']}", "exam", f"{e.get('kind', 'exam')} {e['date']}", f"{e.get('kind', 'exam')} {e['date']} {e.get('topics', '')}", course=slug, date=e["date"], topics=e.get("topics", ""))
                self._edge(xid, f"course:{slug}", "for")

        # sessions (episodes): summaries from wrap-ups, titles from session files
        summaries = {}
        for slug, c in learner.items():
            for s in c.get("sessions", []):
                summaries[s.get("session")] = (slug, s)
        try:
            from .session import Session

            listed = Session.list(self.cfg.sessions_dir, limit=400)
        except Exception:
            listed = []
        for s in listed:
            slug, summ = summaries.get(s["id"], (s.get("course"), {}))
            text = " ".join(filter(None, [s.get("title"), summ.get("summary"), summ.get("next_steps")]))
            when = datetime.fromtimestamp(s["last_active"]).strftime("%Y-%m-%d") if s.get("last_active") else summ.get("date", "")
            sid = self._add(f"session:{s['id']}", "session", s.get("title") or "Lesson", text, date=when, course=slug,
                            summary=summ.get("summary", ""), next_steps=summ.get("next_steps", ""))
            if slug:
                self._edge(sid, f"course:{slug}", "in")
            for cid in practised.get(s["id"], ()):
                self._edge(sid, cid, "practised")

        # facts, sources, and their links
        for n in self.brain.nodes.values():
            fid = self._add(f"fact:{n['id']}", "fact", n["statement"][:90], n["statement"], kind=n["kind"], courses=n["courses"], brain_id=n["id"])
            for con in n.get("concepts", []):
                cid = f"concept:{book.key(con)}"
                if cid not in self.nodes:  # a topic the brain knows but the learner model hasn't tested yet
                    self._add(cid, "concept", con, con, per_course={})
                self._edge(fid, cid, "about")
            for c in n.get("courses", []):
                if f"course:{c}" not in self.nodes:
                    self._add(f"course:{c}", "course", c)
            for src in n.get("sources", []):
                t, ref = src.get("type"), src.get("ref")
                if t == "session" and ref:
                    self._edge(f"session:{ref}", fid, "taught")
                elif t in ("file", "web") and ref:
                    label = src.get("title") or (ref.rsplit("/", 1)[-1] if t == "file" else ref)
                    sid = self._add(f"source:{t}:{ref}", "source", label[:80], f"{label} {ref}", kind=t, ref=ref)
                    self._edge(fid, sid, "from")
        for c in self.brain.chains.values():
            for p in c["premises"]:
                self._edge(f"fact:{p}", f"fact:{c['conclusion']}", "because")
        planned = defaultdict(set)  # concept -> subjects whose plans use it
        for link in self.brain.concept_links.values():
            a, b = f"concept:{book.key(link['from'])}", f"concept:{book.key(link['to'])}"
            for x, name in ((a, link["from"]), (b, link["to"])):
                if x not in self.nodes:
                    self._add(x, "concept", name, name, per_course={})
                planned[x] |= set(link.get("courses") or [])
            self._edge(a, b, "needed_for")
        for x in book.asks:
            self._edge(f"concept:{book.key(x['a'])}", f"concept:{book.key(x['b'])}", "maybe_same")

        # units already started (one that's only planned isn't a memory yet)
        for slug, c in learner.items():
            cmap = c.get("course_map") or {}
            met = [u for u in cmap.get("units", []) if u.get("started_at") or u.get("learned_at")]
            for u in met:
                uid = self._add(f"unit:{slug}:{u['id']}", "unit", u["title"], " ".join(filter(None, [u["title"] + ".", u.get("goal"), u.get("summary")])), course=slug,
                                status=unit_status(cmap, u), summary=u.get("summary", "") if u.get("learned_at") else "")
                self._edge(uid, f"course:{slug}", "in")
                for k in sorted(unit_concepts(u, book.key)):
                    self._edge(uid, f"concept:{k}", "contains")
            for u in met:
                for p in u.get("prereqs", []):
                    self._edge(f"unit:{slug}:{p}", f"unit:{slug}:{u['id']}", "before")

        # exams test the concepts their topics name (fuzzy: "sums of random variables" ~ "sum of random variables")
        concepts = [(nid, n["label"]) for nid, n in self.nodes.items() if n["type"] == "concept"]
        for xid, x in [(i, n) for i, n in self.nodes.items() if n["type"] == "exam"]:
            for topic in [t.strip() for t in x.get("topics", "").replace(";", ",").split(",") if t.strip()]:
                for cid, name in concepts:
                    if name.lower() in topic.lower() or similarity(name, topic) >= 0.55:
                        self._edge(xid, cid, "tests")

        self.adj = defaultdict(list)
        for a, b, k in self.edges:
            self.adj[a].append((b, k, W[k]))
            self.adj[b].append((a, k, W[k]))
        self._place(planned)
        self.studying = {}
        for slug, c in learner.items():
            at = f"unit:{slug}:{(c.get('course_map') or {}).get('current')}"
            if at in self.nodes:
                ideas = {b for b, k, _ in self.adj[at] if k == "contains"}
                self.studying[slug] = {at} | ideas | {b for i in ideas for b, k, _ in self.adj[i] if k in ("about", "mistake")}
        self._ids = list(self.nodes)
        self._bm25 = BM25([self.nodes[i]["text"] for i in self._ids]) if self._ids else None
        with self._vector_lock:
            texts = {n["text"] for n in self.nodes.values() if n["type"] != "course"}
            self._vectors = {t: v for t, v in self._vectors.items() if t in texts}

    def _place(self, planned: dict[str, set]) -> None:
        """Which subjects each memory belongs to, and which subjects are known to be connected."""
        home: dict[str, set[str]] = {}
        for nid, n in self.nodes.items():
            t = n["type"]
            if t == "course":
                home[nid] = {nid.split(":", 1)[1]}
            elif t == "fact":
                home[nid] = set(n.get("courses") or [])
            elif t in ("misconception", "exam", "session", "unit"):
                home[nid] = {n["course"]} if n.get("course") else set()
            elif t == "concept":
                home[nid] = set(n.get("per_course") or {}) | planned.get(nid, set())
            else:
                home[nid] = set()
        # a concept also belongs where its facts, lessons and mistakes are; a source where its facts are
        fixed = {nid: set(h) for nid, h in home.items()}
        for a, b, k in self.edges:
            if k in ("about", "practised", "mistake", "from") and self.nodes[b]["type"] in ("concept", "source"):
                home[b] |= fixed[a]
        bridges: dict[str, set[str]] = defaultdict(set)

        def join(cs):
            for c in cs:
                bridges[c] |= set(cs) - {c}

        for h in home.values():  # a memory two subjects share
            if len(h) > 1:
                join(h)
        for link in self.brain.course_links.values():  # a link the learner confirmed
            join(link.get("courses") or [])
        for link in read_json(self._page_links_path, {}).values():  # pages the tutor read and explained as related
            if link.get("status") == "explained":
                join({p.get("course") for p in link.get("pages", []) if p.get("course")})
        self.home, self.bridges, self._scopes = home, dict(bridges), {}

    def scope(self, course: str | None) -> tuple[set[str], set[str]] | None:
        """(this subject's memories, memories of subjects known to be connected to it). None: no subject, search everything."""
        if not course or course == GENERAL:
            return None
        if course not in self._scopes:
            near = self.bridges.get(course, set())
            own = {n for n, h in self.home.items() if course in h}
            other = {n for n, h in self.home.items() if h & near} - own
            self._scopes[course] = (own, other)
        return self._scopes[course]

    def _vector_key(self, text: str) -> str:
        return hashlib.sha1(f"{self.embedder.ID}\n{text}".encode()).hexdigest()

    def _load_vectors(self) -> None:
        """Once per run: take the saved vectors, so a restart only embeds what is new. Call with the lock held."""
        if self._vectors_loaded:
            return
        self._vectors_loaded = True
        import numpy as np

        try:
            with np.load(self._vector_path) as z:
                saved = dict(zip(z["keys"].tolist(), z["vectors"].astype("float32")))
        except (OSError, ValueError, KeyError, EOFError, zipfile.BadZipFile):
            return  # none yet, or unreadable: made again
        for n in self.nodes.values():
            if n["type"] != "course" and (v := saved.get(self._vector_key(n["text"]))) is not None:
                self._vectors.setdefault(n["text"], v)

    def _save_vectors(self) -> None:
        """Only vectors of memories that still exist are kept, and no text. Call with the lock held."""
        import numpy as np

        self._vector_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._vector_path.with_name(".memory_vectors.tmp.npz")
        np.savez(tmp, keys=np.array([self._vector_key(t) for t in self._vectors]),
                 vectors=np.array(list(self._vectors.values()), dtype="float16"))
        os.replace(tmp, self._vector_path)

    def _embed(self, texts: list[str], generation: int) -> None:
        try:
            vectors = self.embedder.passages([" ".join(t.split()) for t in texts])
            with self._vector_lock:
                if generation == self._vector_generation:
                    self._vectors.update(zip(texts, vectors))
                    self._save_vectors()
        except Exception as e:
            print(f"Memory semantic index: {e}")
        finally:
            with self._vector_lock:
                self._embedding = False

    def _semantic(self, query: str, ids: list[str]) -> list[str]:
        if not self.embedder.ready() or not ids:
            return []
        with self._vector_lock:
            self._load_vectors()
            missing = list(dict.fromkeys(self.nodes[n]["text"] for n in ids if self.nodes[n]["text"] not in self._vectors))
            start = bool(missing) and not self._embedding
            if start:
                self._embedding = True
            generation = self._vector_generation
        if start:
            if len(missing) > 24:
                threading.Thread(target=self._embed, args=(missing, generation), daemon=True).start()
            else:
                self._embed(missing, generation)
        with self._vector_lock:
            available = [(n, self._vectors[self.nodes[n]["text"]]) for n in ids if self.nodes[n]["text"] in self._vectors]
        if not available:
            return []
        try:
            q = self.embedder.queries([query])[0]
            return [n for n, _ in sorted(available, key=lambda item: -float(item[1] @ q))[:50]]
        except Exception as e:
            print(f"Memory semantic search: {e}")
            return []

    # -------------------------------------------------------------- retrieval
    def seeds(self, query: str, course: str | None = None, k: int = 12, types=None) -> dict[str, float]:
        """The best matches for the query. In a subject, only among its memories and those of subjects connected to it."""
        if not self._bm25 or not query.strip():
            return {}
        sc = self.scope(course)
        allowed = None if sc is None else sc[0] | sc[1]
        weight = (lambda nid: 1.0) if sc is None else (lambda nid: 1.0 if nid in sc[0] else OTHER_SEED)
        scores = {}
        for nid, s in zip(self._ids, self._bm25.scores(query)):
            n = self.nodes[nid]
            if types and n["type"] not in types:
                continue
            if n["type"] in ("course",):
                continue  # hubs are reached by walking, not by matching
            if allowed is not None and nid not in allowed:
                continue
            if s <= 0:
                s = max(0.0, similarity(query, n["text"][:300]) - 0.3) * 3
            if s > 0:
                scores[nid] = s * weight(nid)
        ids = [nid for nid in self._ids if self.nodes[nid]["type"] != "course" and
               (not types or self.nodes[nid]["type"] in types) and (allowed is None or nid in allowed)]
        meaning = self._semantic(query, ids)
        if meaning:
            combined: dict[str, float] = defaultdict(float)
            for ranking in (sorted(scores, key=scores.get, reverse=True)[:50], meaning):
                for rank, nid in enumerate(ranking):
                    combined[nid] += 1 / (61 + rank)
            scores = {nid: v * weight(nid) for nid, v in combined.items()}
        top = sorted(scores.items(), key=lambda x: -x[1])[:k]
        here = self.studying.get(course or "", ())
        top = [(nid, s * UNIT_SEED if nid in here else s) for nid, s in top]
        mx = max((s for _, s in top), default=1)
        return {nid: s / mx for nid, s in top}

    def _only_weak(self, query: str, course: str | None) -> bool:
        """Nothing in the subject itself matches, and what a connected subject has isn't clearly about this either."""
        sc = self.scope(course)
        if sc is None or not sc[1]:
            return False
        seeds = self.seeds(query, course)
        if not seeds or any(n in sc[0] for n in seeds):
            return False
        words = set(tokenize(query))
        if any(len(words & set(tokenize(self.nodes[n]["text"]))) >= SHARED for n in seeds):
            return False
        with self._vector_lock:
            known = [v for n in seeds if (v := self._vectors.get(self.nodes[n]["text"])) is not None]
        if not known or not self.embedder.ready():
            return True
        q = self.embedder.queries([query])[0]
        return max(float(v @ q) for v in known) < CLOSE

    def spread(self, seeds: dict[str, float], steps: int = 3, decay: float = 0.85, course: str | None = None) -> dict[str, float]:
        """Activation along the links. In a subject it stays among the memories that subject may use (see scope)."""
        sc = self.scope(course)
        act = dict(seeds)
        frontier = dict(seeds)
        for _ in range(steps):
            nxt: dict[str, float] = defaultdict(float)
            for nid, a in frontier.items():
                nbrs = self.adj.get(nid, [])
                if sc is not None:
                    nbrs = [x for x in nbrs if x[0] in sc[0] or x[0] in sc[1]]
                if not nbrs:
                    continue
                norm = math.sqrt(len(nbrs))
                for m, _k, w in nbrs:
                    if sc is not None and nid in sc[0] and m not in sc[0]:
                        w *= OTHER_STEP  # the step that crosses into a connected subject
                    nxt[m] += a * w * decay / norm
            for m, a in nxt.items():
                act[m] = act.get(m, 0) + a
            frontier = nxt
        return act

    def retrieve(self, query: str, course: str | None = None, quotas: dict | None = None, least: float = 0.02) -> dict[str, list[str]]:
        self.ensure()
        q = quotas or {"fact": 10, "concept": 6, "misconception": 4, "session": 3, "source": 4, "exam": 2, "unit": 4}
        seeds = self.seeds(query, course)
        act = self.spread(seeds, course=course)
        self._record_fire(seeds, act, query)
        cut = least * max(act.values(), default=1)  # relative: keep what's meaningfully connected
        by_type: dict[str, list[tuple[str, float]]] = defaultdict(list)
        for nid, a in act.items():
            n = self.nodes.get(nid)
            if n and n["type"] in q and a > cut:
                by_type[n["type"]].append((nid, a))
        return {t: [nid for nid, _ in sorted(v, key=lambda x: -x[1])[: q[t]]] for t, v in by_type.items()}

    def _record_fire(self, seeds: dict, act: dict, query: str, top: int = 40) -> None:
        """Remember which memories lit up (seeds first, then by activation) and the links between them."""
        if not act:
            return
        mx = max(act.values())
        ranked = [n for n, _ in sorted(act.items(), key=lambda x: -x[1]) if self.nodes.get(n, {}).get("type") != "course"][:top]
        keep = set(ranked)
        self.fire_seq += 1
        self.fired = {
            "seq": self.fire_seq,
            "query": query[:120],
            "nodes": [{"id": n, "a": round(act[n] / mx, 3), "seed": n in seeds} for n in ranked],
            "edges": [[a, b] for a, b, _ in self.edges if a in keep and b in keep],
        }

    # -------------------------------------------------------------- context
    BRIEF = {"fact": 5, "concept": 4, "misconception": 3, "session": 2, "source": 2, "exam": 1, "unit": 3}
    BRIEF_CUT = 0.12  # and only what's clearly connected to the message: brain_search finds the rest

    def around(self, names: list[str]) -> list[str]:
        """The concepts a step is about, then what they build on: always relevant, whatever the words of the message match."""
        self.ensure()
        ids = [i for i in dict.fromkeys(f"concept:{self.learner.book.key(n)}" for n in names if n) if i in self.nodes]
        return list(dict.fromkeys(ids + [a for a, b, k in self.edges if k == "needed_for" and b in ids]))

    def context_for(self, query: str, course: str | None = None, step: list[str] | None = None) -> str:
        """step=None: everything related (brain_search). A list: the short version for each message, built around the concepts of
        the current step."""
        brief = step is not None
        self.ensure()
        if brief and self._only_weak(query, course) and not self.around(step):
            return ""
        r = self.retrieve(query, course, self.BRIEF, self.BRIEF_CUT) if brief else self.retrieve(query, course)
        if brief and (near := self.around(step)):
            r["concept"] = list(dict.fromkeys(near[:4] + r.get("concept", [])))[:5]
            mine = [m for c in near for m, k, _ in self.adj.get(c, []) if k == "mistake"]
            r["misconception"] = list(dict.fromkeys(mine + r.get("misconception", [])))[:3]
        if not r:
            return ""
        out = []
        facts = r.get("fact", [])
        if facts:
            ids = [self.nodes[f]["brain_id"] for f in facts]
            nodes, chains = self.brain.expand(ids, limit=len(ids) + (3 if brief else 8))
            out.append("## Facts already in their memory\n" + self.brain.describe(nodes, chains, self.learner.mastery_map()))
        cons = r.get("concept", [])
        if cons:
            lines = []
            now = datetime.now().timestamp()
            for cid in cons:
                n = self.nodes[cid]
                pc = n.get("per_course") or {}
                if pc:
                    state = "; ".join(
                        f"{c}: {v.get('status')} ({v.get('mastery')})"
                        + (f" · shown: {', '.join(v['proofs'])}" if v.get("proofs") else "")
                        + (" · due for review" if (v.get("next_review") or now + 1) <= now else "")
                        for c, v in pc.items()
                    )
                else:
                    state = "not tested yet"
                needs = [self.nodes[m]["label"] for m, k, _ in self.adj.get(cid, []) if k == "needed_for" and (m, cid, "needed_for") in self._edge_set()]
                lines.append(f"- {n['label']}: {state}" + (f" · builds on: {', '.join(needs[:4])}" if needs else ""))
            out.append("## Their state on these concepts\n" + "\n".join(lines))
        mis = r.get("misconception", [])
        if mis:
            out.append("## Misconceptions caught before (check they're gone)\n" + "\n".join(
                f"- [{self.nodes[m]['concept']}] {self.nodes[m]['text']}" for m in mis))
        done = [u for u in r.get("unit", []) if self.nodes[u].get("summary")][: 1 if brief else 3]
        if done:
            out.append("## Units they've finished\n" + "\n".join(f"- {self.nodes[u]['label']} ({self.nodes[u]['status']}): {self.nodes[u]['summary']}" for u in done))
        ses = r.get("session", [])
        if ses:
            out.append("## Past lessons on this\n" + "\n".join(
                f"- {self.nodes[s]['date']} · {self.nodes[s]['label']}" + (f": {self.nodes[s]['summary']}" if self.nodes[s].get("summary") else "")
                for s in ses))
        src = r.get("source", [])
        if src:
            out.append("## Sources it came from (cite these)\n" + "\n".join(
                f"- {self.nodes[s]['label']} ({self.nodes[s]['ref']})" for s in src))
        ex = r.get("exam", [])
        if ex:
            out.append("## Related deadlines\n" + "\n".join(f"- {self.nodes[x]['label']}: {self.nodes[x].get('topics', '')}" for x in ex))
        return "\n\n".join(out)

    def _edge_set(self):
        if getattr(self, "_es_sig", None) != self._sig:
            self._es = set(self.edges)
            self._es_sig = self._sig
        return self._es

    # -------------------------------------------------------------- export (UI)
    def export(self, course: str | None = None, session: str | None = None, query: str | None = None, types=None) -> dict:
        self.ensure()
        types = set(types or TYPES)
        if query:
            act = self.spread(self.seeds(query, course, k=20), course=course)
            keep = {n for n, a in sorted(act.items(), key=lambda x: -x[1])[:150] if a > 0.01}
        elif session:
            sid = f"session:{session}"
            keep = {sid} | {m for m, k, _ in self.adj.get(sid, []) if k in ("taught", "practised")}
            keep |= {m for x in list(keep) for m, k, _ in self.adj.get(x, []) if k in ("about", "mistake", "from")}
        elif course:
            keep = {nid for nid, n in self.nodes.items() if course in (n.get("courses") or []) or n.get("course") == course
                    or course in (n.get("per_course") or {}) or nid == f"course:{course}"}
            keep |= {m for x in list(keep) if self.nodes[x]["type"] == "fact" for m, k, _ in self.adj.get(x, []) if k in ("about", "from")}
        else:
            keep = set(self.nodes)
        keep = {n for n in keep if self.nodes[n]["type"] in types}
        return {
            "nodes": [self.nodes[n] for n in keep],
            "edges": [{"from": a, "to": b, "kind": k} for a, b, k in self.edges if a in keep and b in keep],
            "counts": {t: sum(1 for n in self.nodes.values() if n["type"] == t) for t in TYPES},
        }

    def detail(self, nid: str) -> dict | None:
        self.ensure()
        n = self.nodes.get(nid)
        if not n:
            return None
        links = defaultdict(list)
        for a, b, k in self.edges:
            if a == nid:
                links[f"{k}→"].append(self.nodes[b])
            elif b == nid:
                links[f"←{k}"].append(self.nodes[a])
        rank = ["shaky", "learning", "solid"]

        def held(x):  # how well they hold a linked concept, None if it was never tested
            got = [v["status"] for v in (x.get("per_course") or {}).values() if v.get("status") in rank]
            return max(got, key=rank.index) if got else None

        return {**n, "links": {k: [{"id": x["id"], "type": x["type"], "label": x["label"], "status": held(x)} for x in v[:30]] for k, v in links.items()}}


_graphs: dict[str, MemoryGraph] = {}


def memory_for(cfg, brain, learner, materials) -> MemoryGraph:
    key = str(os.path.realpath(cfg.data_dir))
    g = _graphs.get(key)
    if g is None or g.brain is not brain or g.learner is not learner:
        g = _graphs[key] = MemoryGraph(cfg, brain, learner, materials)
    return g
