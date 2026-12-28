"""The brain: one knowledge graph across all your courses.

Nodes are *propositions*: single, self-contained statements that are true regardless of who
is learning them ("A causal LTI system is BIBO-stable iff all poles lie in the open left half-plane").
Edges are *reasoning chains*: premises that jointly lead to a conclusion, with a one-line "why".

The graph stores knowledge, not your grades. How well *you* hold each idea lives in the learner
model (learner.json), linked through concept names, so the UI can colour the graph by mastery.

Scopes
  global brain   every proposition from every course; the same idea learned in two courses is ONE
                 node tagged with both, which is how cross-course connections appear
  course         nodes tagged with a course (its "local" knowledge)
  session        nodes created or reinforced in one session ("learned this session")

How knowledge gets in
  1. live:      the tutor calls brain_add when a step lands
  2. sessions:  long sessions and /done run an extractor over what was taught (catches what was missed)
  3. imports:   course materials (lecture PDFs, notes) run through the same extractor
Retrieval is graph-RAG: lexical search finds seed propositions, then reasoning chains pull in
their premises and consequences so the tutor sees *why*, not just *what*.
"""

from __future__ import annotations

import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from .search import BM25, similarity, trigrams
from .store import read_json, slugify, write_json

KINDS = ("definition", "fact", "result", "method", "intuition", "example", "pitfall")
DUP_THRESHOLD = 0.82


class Brain:
    _instances: dict[Path, "Brain"] = {}
    _cls_lock = threading.Lock()

    @classmethod
    def shared(cls, path: Path) -> "Brain":
        """One in-memory brain per file, so concurrent sessions never overwrite each other."""
        path = Path(path).resolve()
        with cls._cls_lock:
            if path not in cls._instances:
                cls._instances[path] = cls(path)
            return cls._instances[path]

    def __init__(self, path: Path):
        self.path = Path(path)
        self.lock = threading.RLock()
        d = read_json(self.path, {})
        self.nodes: dict[str, dict] = d.get("nodes", {})
        self.chains: dict[str, dict] = d.get("chains", {})
        self.imports: dict[str, float] = d.get("imports", {})
        # concept -> concept "needed for" links, learned from plan maps: {key: {from, to, courses, count}}
        self.concept_links: dict[str, dict] = d.get("concept_links", {})
        # subject <-> subject links the learner confirmed: {"a~b": {"courses": [a, b], "why", "t"}}. With concept_links
        # that cross subjects, shared memories and explained page connections, these are the only ways memory search
        # looks into another subject (memory.py).
        self.course_links: dict[str, dict] = d.get("course_links", {})
        self.version = 0  # bumps on every change; lets the memory graph know when to rebuild
        self.seq: int = d.get("seq", 0)
        self._tri = {k: trigrams(v["statement"]) for k, v in self.nodes.items()}
        self._index: tuple[list[str], BM25] | None = None

    # ------------------------------------------------------------- persistence
    def save(self) -> None:
        with self.lock:
            self.version += 1
            write_json(
                self.path,
                {"version": 1, "seq": self.seq, "nodes": self.nodes, "chains": self.chains, "imports": self.imports,
                 "concept_links": self.concept_links, "course_links": self.course_links},
            )

    def _id(self, prefix: str) -> str:
        self.seq += 1
        return f"{prefix}{self.seq}"

    # ---------------------------------------------------------------- writing
    @staticmethod
    def _src(source: dict | None) -> dict:
        s = dict(source or {"type": "manual"})
        s.setdefault("t", datetime.now().strftime("%Y-%m-%d %H:%M"))
        return s

    def find_duplicate(self, statement: str) -> str | None:
        tri = trigrams(statement)
        best, best_id = 0.0, None
        for nid, t in self._tri.items():
            if not t:
                continue
            j = len(tri & t) / len(tri | t)
            if j > best:
                best, best_id = j, nid
        return best_id if best >= DUP_THRESHOLD else None

    def add_node(
        self,
        statement: str,
        kind: str = "fact",
        concepts: list[str] | None = None,
        course: str | None = None,
        source: dict | None = None,
    ) -> tuple[str, bool]:
        statement = " ".join(str(statement).split())
        if not statement:
            raise ValueError("empty statement")
        kind = kind if kind in KINDS else "fact"
        with self.lock:
            dup = self.find_duplicate(statement)
            if dup:
                self._touch(dup, concepts, course, source)
                return dup, False
            nid = self._id("n")
            self.nodes[nid] = {
                "id": nid,
                "statement": statement,
                "kind": kind,
                "concepts": sorted({c.strip() for c in (concepts or []) if c.strip()}),
                "courses": [course] if course else [],
                "sources": [self._src(source)],
                "created": time.time(),
            }
            self._tri[nid] = trigrams(statement)
            self._index = None
            return nid, True

    def _touch(self, nid: str, concepts=None, course=None, source=None) -> None:
        n = self.nodes[nid]
        if concepts:
            n["concepts"] = sorted(set(n["concepts"]) | {c.strip() for c in concepts if c.strip()})
        if course and course not in n["courses"]:
            n["courses"].append(course)
        if source:
            src = self._src(source)
            if not any(s.get("type") == src.get("type") and s.get("ref") == src.get("ref") for s in n["sources"]):
                n["sources"] = (n["sources"] + [src])[-20:]
        self._index = None

    def add_chain(
        self, premises: list[str], conclusion: str, why: str = "", course: str | None = None, source: dict | None = None
    ) -> str | None:
        with self.lock:
            prem = sorted({p for p in premises if p in self.nodes and p != conclusion})
            if not prem or conclusion not in self.nodes:
                return None
            for cid, c in self.chains.items():
                if c["conclusion"] == conclusion and sorted(c["premises"]) == prem:
                    if why and len(why) > len(c.get("why", "")):
                        c["why"] = why
                    if course and course not in c["courses"]:
                        c["courses"].append(course)
                    return cid
            cid = self._id("c")
            self.chains[cid] = {
                "id": cid,
                "premises": prem,
                "conclusion": conclusion,
                "why": " ".join(str(why).split()),
                "courses": [course] if course else [],
                "sources": [self._src(source)],
            }
            return cid

    def merge(self, payload: dict, course: str | None, source: dict | None) -> dict:
        """Merge {propositions:[{key, statement, kind, concepts, same_as}], chains:[{premises, conclusion, why}]}.

        Keys are local labels ('p1'); premises/conclusions may use keys or existing node ids ('n42').
        """
        created, reused, chains = [], [], []
        with self.lock:
            keymap: dict[str, str] = {}
            for p in payload.get("propositions") or []:
                key = str(p.get("key") or "")
                same = p.get("same_as")
                if same and same in self.nodes:
                    self._touch(same, p.get("concepts"), course, source)
                    nid, new = same, False
                else:
                    try:
                        nid, new = self.add_node(p.get("statement", ""), p.get("kind", "fact"), p.get("concepts"), course, source)
                    except ValueError:
                        continue
                if key:
                    keymap[key] = nid
                (created if new else reused).append(nid)

            def ref(x: Any) -> str | None:
                x = str(x)
                return keymap.get(x) or (x if x in self.nodes else None)

            for c in payload.get("chains") or []:
                concl = ref(c.get("conclusion"))
                prem = [r for r in (ref(x) for x in c.get("premises") or []) if r]
                if concl and prem:
                    cid = self.add_chain(prem, concl, c.get("why", ""), course, source)
                    if cid:
                        chains.append(cid)
            self.save()
        return {"created": created, "reused": reused, "chains": chains}

    def link_courses(self, a: str, b: str, why: str = "", remove: bool = False) -> None:
        """Record (or take back) that two subjects are connected, after the learner agreed."""
        a, b = slugify(a.strip()), slugify(b.strip())
        if not a or not b or a == b:
            raise ValueError("A subject link joins two different subjects.")
        key = "~".join(sorted((a, b)))
        with self.lock:
            if remove:
                self.course_links.pop(key, None)
            else:
                self.course_links[key] = {"courses": sorted((a, b)), "why": why.strip()[:300], "t": time.time()}
            self.save()

    def link_concepts(self, a: str, b: str, course: str | None = None) -> None:
        """Record that concept a is needed before concept b (from a plan map)."""
        a, b = a.strip(), b.strip()
        if not a or not b or slugify(a) == slugify(b):
            return
        with self.lock:
            key = f"{slugify(a)}>{slugify(b)}"
            link = self.concept_links.setdefault(key, {"from": a, "to": b, "courses": [], "count": 0})
            link["count"] += 1
            if course and course not in link["courses"]:
                link["courses"].append(course)

    def concept_names(self, near: list[str], limit: int = 60) -> list[str]:
        """Concept names in use: those of the given nodes first, then the prerequisites from plan maps."""
        with self.lock:
            tags = [c for i in near if i in self.nodes for c in self.nodes[i]["concepts"]]
            links = [x for v in self.concept_links.values() for x in (v["from"], v["to"])]
            return list(dict.fromkeys(tags + links))[:limit]

    def delete_node(self, nid: str) -> bool:
        with self.lock:
            if nid not in self.nodes:
                return False
            del self.nodes[nid]
            self._tri.pop(nid, None)
            self.chains = {
                k: v for k, v in self.chains.items() if v["conclusion"] != nid and nid not in v["premises"]
            }
            self._index = None
            self.save()
            return True

    # ---------------------------------------------------------------- reading
    def _bm25(self) -> tuple[list[str], BM25]:
        if self._index is None:
            ids = list(self.nodes)
            docs = [self.nodes[i]["statement"] + " " + " ".join(self.nodes[i]["concepts"]) for i in ids]
            self._index = (ids, BM25(docs))
        return self._index

    def search(self, query: str, course: str | None = None, k: int = 8, only_course: bool = False) -> list[tuple[str, float]]:
        with self.lock:
            if not self.nodes or not query.strip():
                return []
            ids, bm = self._bm25()
            scored = []
            for nid, s in zip(ids, bm.scores(query)):
                n = self.nodes[nid]
                in_course = course in n["courses"] if course else True
                if only_course and not in_course:
                    continue
                if s <= 0:
                    # fuzzy fallback catches morphology the tokenizer misses
                    s = max(0.0, similarity(query, n["statement"]) - 0.25) * 4
                if s > 0:
                    scored.append((nid, s * (1.25 if course and in_course else 1.0)))
            scored.sort(key=lambda x: -x[1])
            return scored[:k]

    def expand(self, seeds: list[str], limit: int = 24) -> tuple[list[str], list[str]]:
        """One hop along reasoning chains: why each seed holds, and what it leads to."""
        nodes, chains = list(dict.fromkeys(seeds)), []
        seedset = set(seeds)
        for cid, c in self.chains.items():
            if c["conclusion"] in seedset or seedset & set(c["premises"]):
                chains.append(cid)
                for x in [*c["premises"], c["conclusion"]]:
                    if x not in nodes and len(nodes) < limit:
                        nodes.append(x)
        chains = [c for c in chains if self.chains[c]["conclusion"] in nodes and all(p in nodes for p in self.chains[c]["premises"])]
        return nodes, chains

    def describe(self, node_ids: list[str], chain_ids: list[str], mastery: dict[str, str] | None = None) -> str:
        mastery = mastery or {}
        lines = []
        for nid in node_ids:
            n = self.nodes.get(nid)
            if not n:
                continue
            tags = []
            if n["courses"]:
                tags.append("/".join(n["courses"]))
            ms = {mastery.get(slugify(c)): c for c in n["concepts"] if mastery.get(slugify(c))}
            if ms:
                tags.append("learner: " + ", ".join(f"{c} {m}" for m, c in ms.items()))
            web = next((x for x in n["sources"] if x.get("type") == "web" and x.get("ref")), None)
            if web:
                tags.append(f"source: {web['ref']}")
            lines.append(f"[{nid}] ({n['kind']}) {n['statement']}" + (f"  · {' · '.join(tags)}" if tags else ""))
        for cid in chain_ids:
            c = self.chains[cid]
            lines.append(f"[{cid}] {' + '.join(c['premises'])} ⇒ {c['conclusion']}" + (f": {c['why']}" if c.get("why") else ""))
        return "\n".join(lines)

    def context_for(self, query: str, course: str | None, mastery: dict[str, str] | None = None, k: int = 8) -> str:
        with self.lock:
            hits = [nid for nid, _ in self.search(query, course, k)]
            if not hits:
                return ""
            nodes, chains = self.expand(hits, limit=k * 3)
            return self.describe(nodes, chains, mastery)

    def node_detail(self, nid: str) -> dict | None:
        with self.lock:
            n = self.nodes.get(nid)
            if not n:
                return None
            because = [self.chains[c] for c in self.chains if self.chains[c]["conclusion"] == nid]
            leads = [self.chains[c] for c in self.chains if nid in self.chains[c]["premises"]]
            st = lambda i: self.nodes.get(i, {}).get("statement", "?")  # noqa: E731
            return {
                **n,
                "because": [{"why": c.get("why", ""), "premises": [{"id": p, "statement": st(p)} for p in c["premises"]]} for c in because],
                "leads_to": [{"why": c.get("why", ""), "id": c["conclusion"], "statement": st(c["conclusion"])} for c in leads],
            }

    def set_courses(self, ids: list[str], action: str, course: str | None = None, from_course: str | None = None) -> int:
        """Your own corrections. action: move (only `course`), add, remove (drop `from_course` or `course`), delete."""
        changed = 0
        with self.lock:
            for nid in ids:
                n = self.nodes.get(nid)
                if not n:
                    continue
                cs = list(n["courses"])
                if action == "move" and course:
                    cs = [course]
                elif action == "add" and course and course not in cs:
                    cs.append(course)
                elif action == "remove":
                    cs = [c for c in cs if c != (from_course or course)]
                elif action == "delete":
                    del self.nodes[nid]
                    self._tri.pop(nid, None)
                    self.chains = {k: v for k, v in self.chains.items() if v["conclusion"] != nid and nid not in v["premises"]}
                    changed += 1
                    continue
                if cs != n["courses"]:
                    n["courses"] = cs
                    changed += 1
            if changed:
                self._index = None
                self.save()
        return changed

    def course_nodes(self, course: str | None) -> list[dict]:
        """Every fact tagged with a course (None: facts tagged with no course), with where it came from."""
        with self.lock:
            out = [{"id": n["id"], "statement": n["statement"], "courses": n["courses"], "kind": n["kind"],
                    "sessions": sorted({s.get("ref") for s in n["sources"] if s.get("type") == "session" and s.get("ref")}),
                    "files": sorted({s.get("ref") for s in n["sources"] if s.get("type") == "file" and s.get("ref")}),
                    "created": n.get("created", 0)}
                   for n in self.nodes.values() if (course in n["courses"] if course else not n["courses"])]
        return sorted(out, key=lambda x: -x["created"])

    def retag_session(self, session_id: str, old: str | None, new: str) -> int:
        """Nodes learned in one session move from course `old` to `new` (keeping other courses' tags)."""
        n_moved = 0
        with self.lock:
            for n in self.nodes.values():
                if any(src.get("type") == "session" and src.get("ref") == session_id for src in n["sources"]):
                    cs = [c for c in n["courses"] if c != old]
                    if new not in cs:
                        cs.append(new)
                    n["courses"] = cs
                    n_moved += 1
            if n_moved:
                self.save()
        return n_moved

    def session_nodes(self, session_id: str) -> list[dict]:
        with self.lock:
            out = [
                n for n in self.nodes.values() if any(s.get("type") == "session" and s.get("ref") == session_id for s in n["sources"])
            ]
            return sorted(out, key=lambda n: n.get("created", 0))

    def export(self, course: str | None = None, session: str | None = None, query: str | None = None) -> dict:
        with self.lock:
            ids = set(self.nodes)
            if course:
                ids = {i for i in ids if course in self.nodes[i]["courses"]}
            if session:
                ids = {n["id"] for n in self.session_nodes(session)}
            if query:
                hits = [h for h, _ in self.search(query, course, k=40)]
                ids, _ = self.expand(hits, limit=120)
                ids = set(ids)
            nodes = [self.nodes[i] for i in ids]
            chains = [c for c in self.chains.values() if c["conclusion"] in ids and all(p in ids for p in c["premises"])]
            return {"nodes": nodes, "chains": chains}

    def stats(self) -> dict:
        with self.lock:
            per = {}
            for n in self.nodes.values():
                for c in n["courses"] or ["(none)"]:
                    per[c] = per.get(c, 0) + 1
            shared = sum(1 for n in self.nodes.values() if len(n["courses"]) > 1)
            return {"nodes": len(self.nodes), "chains": len(self.chains), "per_course": per, "cross_course": shared}


# ============================================================================ extraction

EXTRACT_SCHEMA = {
    "type": "object",
    "properties": {
        "propositions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "key": {"type": "string", "description": "local label like p1"},
                    "statement": {"type": "string"},
                    "kind": {"type": "string", "enum": list(KINDS)},
                    "concepts": {"type": "array", "items": {"type": "string"}},
                    "same_as": {"type": "string", "description": "id of an existing node that states the same thing, if any"},
                },
                "required": ["key", "statement", "kind", "concepts"],
            },
        },
        "chains": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "premises": {"type": "array", "items": {"type": "string"}},
                    "conclusion": {"type": "string"},
                    "why": {"type": "string"},
                },
                "required": ["premises", "conclusion"],
            },
        },
    },
    "required": ["propositions", "chains"],
}

EXTRACT_SYSTEM = """You turn teaching text into a knowledge graph of propositions and reasoning chains.

A proposition is ONE atomic claim that is true on its own:
- self-contained: define symbols and context inside it ("For a causal LTI system, ..."), never "this", "it", "the above"
- objective knowledge about the subject, never about the learner, the lesson, or the conversation
- correct according to the text; skip anything the text marks as wrong unless phrased as a correct statement (kind: pitfall, e.g. "Encirclements are counted around -1, not around the origin")
- worth remembering: definitions, key facts, results, methods/procedures, intuitions, illuminating examples. Skip chit-chat, praise, logistics, questions
- concepts: 1–3 short reusable topic names (e.g. "Nyquist stability criterion", "photosynthesis", "supply elasticity")

A chain says premises JOINTLY lead to a conclusion in one reasoning step, with a one-line why.
Only add a chain when the text actually reasons from premises to conclusion.

Existing nodes in the brain are listed with ids. If a proposition says the same thing as an existing node,
set same_as to that id instead of restating it. Chains may reference existing ids or your keys.
Prefer fewer, sharper propositions over many vague ones. If there is nothing worth keeping, return empty lists."""


def chunk_text(text: str, size: int = 10000) -> list[str]:
    paras, out, cur = text.split("\n\n"), [], ""
    for p in paras:
        if len(cur) + len(p) > size and cur:
            out.append(cur)
            cur = ""
        cur += p + "\n\n"
        while len(cur) > size * 1.5:
            out.append(cur[:size])
            cur = cur[size:]
    if cur.strip():
        out.append(cur)
    return out


AUDIT_SCHEMA = {
    "type": "object",
    "properties": {"same": {"type": "array", "items": {"type": "object", "properties": {"key": {"type": "string"}, "node": {"type": "string"}}, "required": ["key", "node"]}}},
    "required": ["same"],
}

AUDIT_SYSTEM = """You check a knowledge graph for duplicates. For each NEW proposition you get a few CANDIDATE existing nodes.
Say a new proposition is the same as a candidate only if both state the same claim: same meaning, possibly worded or
notated differently. A more specific, more general, partial, or merely related claim is NOT the same. When unsure, it's not."""


def audit_identities(llm, brain: Brain, payload: dict, low: float = 0.42) -> int:
    """Second opinion on near-duplicates the automatic merge (≥0.82 similarity) wouldn't catch. Returns merges made."""
    from .search import similarity

    pending = []
    for p in payload.get("propositions") or []:
        if p.get("same_as") in brain.nodes:
            continue
        cands = sorted(((similarity(p.get("statement", ""), n["statement"]), nid) for nid, n in brain.nodes.items()), reverse=True)[:3]
        cands = [(s, nid) for s, nid in cands if low <= s < DUP_THRESHOLD]
        hits = [h for h, _ in brain.search(p.get("statement", ""), k=3)]
        ids = list(dict.fromkeys([nid for _, nid in cands] + hits))[:4]
        if ids:
            pending.append((p, ids))
    if not pending:
        return 0
    lines = []
    for p, ids in pending:
        lines.append(f"NEW {p['key']}: {p['statement']}")
        lines += [f"  candidate {i}: {brain.nodes[i]['statement']}" for i in ids]
    try:
        verdict = llm.structured(AUDIT_SYSTEM, "\n".join(lines), AUDIT_SCHEMA) or {}
    except Exception:
        return 0
    allowed = {p["key"]: set(ids) for p, ids in pending}
    merged = 0
    for s in verdict.get("same") or []:
        k, nid = s.get("key"), s.get("node")
        if k in allowed and nid in allowed[k]:
            for p in payload["propositions"]:
                if p.get("key") == k:
                    p["same_as"] = nid
                    merged += 1
    return merged


def extract_into_brain(llm, brain: Brain, text: str, course: str | None, source: dict, subject_hint: str = "") -> dict:
    total = {"created": [], "reused": [], "chains": []}
    for chunk in chunk_text(text):
        related = brain.search(chunk[:6000], course, k=30)
        existing = brain.describe([r for r, _ in related], []) or "(none yet)"
        names = brain.concept_names([r for r, _ in related])
        prompt = (
            (f"Subject/course: {subject_hint}\n\n" if subject_hint else "")
            + (f"CONCEPT NAMES ALREADY IN USE (reuse the exact name when you mean the same idea): {'; '.join(names)}\n\n" if names else "")
            + f"EXISTING NODES:\n{existing}\n\nTEXT:\n<<<\n{chunk}\n>>>\n\nExtract the knowledge graph."
        )
        payload = llm.structured(EXTRACT_SYSTEM, prompt, EXTRACT_SCHEMA) or {}
        audit_identities(llm, brain, payload)
        r = brain.merge(payload, course, source)
        for k in total:
            total[k] += r[k]
    return total


def uncovered_session_text(session) -> tuple[str, int]:
    """Tutor prose not yet extracted. Only the tutor's explanations count: the learner's guesses aren't knowledge."""
    parts = []
    for m in session.messages[session.brain_upto :]:
        if m["role"] == "assistant":
            for b in m["content"]:
                if b.get("type") == "text" and b["text"].strip():
                    parts.append(b["text"])
    return "\n\n".join(parts), len(session.messages)


_extracting: set[str] = set()
_ex_lock = threading.Lock()


def extract_session(llm, brain: Brain, session, min_chars: int = 1200, subject_hint: str = "", course: str | None = "__session__") -> dict | None:
    with _ex_lock:
        if session.id in _extracting:
            return None
        _extracting.add(session.id)
    try:
        text, upto = uncovered_session_text(session)
        if len(text) < min_chars:
            return None
        r = extract_into_brain(llm, brain, text, session.course if course == "__session__" else course,
                               {"type": "session", "ref": session.id}, subject_hint)
        session.brain_upto = upto
        return r
    finally:
        with _ex_lock:
            _extracting.discard(session.id)


# ============================================================================ import jobs

class Jobs:
    """Tiny registry for background imports, polled by the UI."""

    def __init__(self):
        self.jobs: dict[str, dict] = {}
        self.lock = threading.Lock()

    def start(self, label: str, total: int) -> str:
        jid = f"j{int(time.time() * 1000)}"
        with self.lock:
            self.jobs[jid] = {"id": jid, "label": label, "total": total, "done": 0, "status": "running", "message": "", "created": 0, "chains": 0}
        return jid

    def update(self, jid: str, **kw) -> None:
        with self.lock:
            self.jobs[jid].update(kw)

    def list(self) -> list[dict]:
        with self.lock:
            return sorted(self.jobs.values(), key=lambda j: j["id"], reverse=True)[:10]


def import_files(llm, brain: Brain, materials, course: str, files: list[str], jobs: Jobs | None = None, jid: str | None = None) -> dict:
    from .tools.materials import extract_pages

    meta = materials.meta(course)
    created = chains = 0
    for i, rel in enumerate(files):
        p = materials.root / course / rel
        if jobs and jid:
            jobs.update(jid, message=f"Reading {rel}", done=i)
        try:
            pages = extract_pages(p)
            text = "\n\n".join(pg for pg in pages if pg.strip() and not pg.startswith("[could not"))
            if text.strip():
                r = extract_into_brain(llm, brain, text, course, {"type": "file", "ref": f"{course}/{rel}"}, meta.get("name", course))
                created += len(r["created"])
                chains += len(r["chains"])
            with brain.lock:
                brain.imports[f"{course}/{rel}"] = p.stat().st_mtime
                brain.save()
        except Exception as e:  # one bad file shouldn't stop the rest
            if jobs and jid:
                jobs.update(jid, message=f"{rel}: {e}")
        if jobs and jid:
            jobs.update(jid, done=i + 1, created=created, chains=chains)
    if jobs and jid:
        jobs.update(jid, status="done", message=f"{created} new propositions, {chains} chains")
    return {"created": created, "chains": chains}


def unimported_files(brain: Brain, materials, course: str) -> list[str]:
    out = []
    for rel in materials.files(course):
        p = materials.root / course / rel
        if Path(rel).suffix.lower() not in (".pdf", ".md", ".txt", ".tex"):
            continue
        if brain.imports.get(f"{course}/{rel}") != p.stat().st_mtime:
            out.append(rel)
    return out
