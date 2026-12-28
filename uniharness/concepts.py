"""One list of concepts: every idea has one permanent id and any number of names, in any language.

A concept's id is the slug of the first name it was met under, and it never changes. Later names for the same idea
("Fresnel coefficients" / "מקדמי פרנל") are aliases of that id, so answers, facts and mistakes all land in one place.

Two names become one concept only when somebody says so: the tutor (same_concept), or the learner (the brain's
"Same idea?" page). A similarity score only ever *suggests* a pair: different ideas from one subject score nearly as high
as two names for the same idea. The exception is a name that differs in nothing but spaces and punctuation.

Stored in data/concepts.json:
    aliases  other name's slug -> id
    names    id -> the names it goes by
    asks     pairs waiting for the learner to decide
    apart    pairs decided to be different ideas (never suggested again)
    merges   what was joined, with the records as they were, so it can be undone
"""

from __future__ import annotations

import copy
import threading
import time
import uuid
from pathlib import Path

from .search import similarity
from .store import read_json, slugify, write_json

NEAR = 0.87  # embedding similarity from which a pair is worth asking about (never enough to join it)
NEAR_LETTERS = 0.45  # the same, for letter similarity


def _pair(a: str, b: str) -> list[str]:
    return sorted((a, b))


class ConceptBook:
    _instances: dict[Path, "ConceptBook"] = {}
    _cls_lock = threading.Lock()

    @classmethod
    def of(cls, data_dir) -> "ConceptBook":
        path = Path(data_dir).resolve() / "concepts.json"
        with cls._cls_lock:
            if path not in cls._instances:
                cls._instances[path] = cls(path)
            return cls._instances[path]

    def __init__(self, path: Path):
        self.path = path
        self.lock = threading.RLock()
        self.version = 0
        d = read_json(path, {})
        self.aliases: dict[str, str] = d.get("aliases", {})
        self.names: dict[str, list[str]] = d.get("names", {})
        self.asks: list[dict] = d.get("asks", [])
        self.apart: list[list[str]] = d.get("apart", [])
        self.merges: list[dict] = d.get("merges", [])

    def save(self) -> None:
        with self.lock:
            self.version += 1
            write_json(self.path, {"aliases": self.aliases, "names": self.names, "asks": self.asks, "apart": self.apart, "merges": self.merges})

    # ------------------------------------------------------------- looking up
    def key(self, name: str) -> str:
        """The concept's id, whichever of its names this is."""
        s = slugify(name)
        return self.aliases.get(s, s)

    def adopt(self, name: str, known) -> str:
        """key(), and if the name is new but only spaced or punctuated differently from a known id, remember it as that one."""
        k = self.key(name)
        if k in known:
            return k
        bare = k.replace("-", "")
        twin = next((x for x in known if x.replace("-", "") == bare), None)
        if not twin or _pair(k, twin) in self.apart:
            return k
        with self.lock:
            self.aliases[k] = twin
            self.names[twin] = list(dict.fromkeys([*self.names.get(twin, []), name]))
            self.save()
        return twin

    def other_names(self, key: str, shown: str = "") -> list[str]:
        return [n for n in self.names.get(key, []) if n != shown]

    # ------------------------------------------------------------- joining
    def join(self, a: str, b: str, learner, by: str = "learner") -> dict | None:
        """Make two names one concept. Keeps the id of the one with answers on it (else a's). None: already the same."""
        with self.lock, learner.lock:
            into, gone = self.key(a), self.key(b)
            if into == gone:
                return None
            courses = learner.data["courses"]

            def answers(k):
                return sum(len(c.get("concepts", {}).get(k, {}).get("evidence", [])) for c in courses.values())

            if answers(gone) and not answers(into):
                into, gone, a, b = gone, into, b, a
            before = {slug: {k: copy.deepcopy(c["concepts"][k]) for k in (into, gone) if k in c.get("concepts", {})} for slug, c in courses.items()}
            before = {slug: v for slug, v in before.items() if v}

            def shown(k, said):
                return next((v[k]["name"] for v in before.values() if k in v), None) or (self.names.get(k) or [said])[0]

            entry = {"id": uuid.uuid4().hex[:8], "t": time.time(), "by": by, "into": into, "gone": gone, "name": shown(into, a), "other": shown(gone, b),
                     "before": before, "aliases": [k for k, v in self.aliases.items() if v == gone], "names": {k: self.names.get(k) for k in (into, gone)}}
            for slug, had in before.items():
                if gone in had:
                    cs = courses[slug]["concepts"]
                    cs[into] = learner.combine(cs[into], cs[gone]) if into in cs else {**cs[gone], "name": entry["name"]}
                    del cs[gone]
            for k in [*entry["aliases"], gone]:
                self.aliases[k] = into
            self.names[into] = list(dict.fromkeys([*(self.names.get(into) or [entry["name"]]), entry["name"], *(self.names.pop(gone, None) or []), entry["other"], a, b]))
            self.apart = [p for p in self.apart if p != _pair(into, gone)]
            self.merges.append(entry)
            self._tidy_asks()
            self.save()
            learner.save()
            return entry

    def undo(self, merge_id: str, learner) -> bool:
        """Take a join apart again: both records as they were, plus whatever was answered since (on the kept concept)."""
        with self.lock, learner.lock:
            i = next((i for i, m in enumerate(self.merges) if m["id"] == merge_id), None)
            if i is None:
                return False
            m = self.merges[i]
            if any({m["into"], m["gone"]} & {x["into"], x["gone"]} for x in self.merges[i + 1:]):
                raise ValueError("Undo the newer change to this concept first.")
            for slug, c in learner.data["courses"].items():
                now, had = c.get("concepts", {}).pop(m["into"], None), m["before"].get(slug, {})
                old = [e for v in had.values() for e in v.get("evidence", [])]
                since = []
                for e in (now or {}).get("evidence", []):
                    if e in old:
                        old.remove(e)  # one for one: two answers can look exactly alike
                    else:
                        since.append(e)
                c.setdefault("concepts", {}).update(copy.deepcopy(had))
                if since and now:
                    base = c["concepts"].get(m["into"])
                    c["concepts"][m["into"]] = learner.replay(base or {**now, "evidence": [], "mastery": 0.0, "interval_days": 0.0, "reps": 0, "misconceptions": [], "proofs": [], "unaided": False}, since)
            self.aliases = {k: v for k, v in self.aliases.items() if k != m["gone"]}
            for k in m["aliases"]:
                self.aliases[k] = m["gone"]
            for k, v in m["names"].items():
                if v:
                    self.names[k] = v
                else:
                    self.names.pop(k, None)
            del self.merges[i]
            self.apart.append(_pair(m["into"], m["gone"]))
            self.save()
            learner.save()
            return True

    # ------------------------------------------------------------- asking
    def _tidy_asks(self) -> None:
        self.asks = [x for x in self.asks if self.key(x["a"]) != self.key(x["b"]) and _pair(self.key(x["a"]), self.key(x["b"])) not in self.apart]

    def decided(self, a: str, b: str) -> bool:
        ka, kb = self.key(a), self.key(b)
        return ka == kb or _pair(ka, kb) in self.apart

    def ask(self, a: str, b: str, why: str = "") -> bool:
        """Leave a pair for the learner to decide."""
        with self.lock:
            p = _pair(self.key(a), self.key(b))
            if self.decided(a, b) or any(_pair(self.key(x["a"]), self.key(x["b"])) == p for x in self.asks):
                return False
            self.asks.append({"id": uuid.uuid4().hex[:8], "a": a, "b": b, "why": why[:300], "t": time.time()})
            self.save()
            return True

    def keep_apart(self, a: str, b: str) -> None:
        with self.lock:
            if not self.decided(a, b):
                self.apart.append(_pair(self.key(a), self.key(b)))
            self._tidy_asks()
            self.save()


# ----------------------------------------------------------------------------- the whole list

def known(learner, brain) -> dict[str, str]:
    """Every concept met so far: id -> the name to use for it. Names with answers on them win over tags on facts."""
    book, out = learner.book, {}
    for c in list(learner.data["courses"].values()):
        for k, v in list(c.get("concepts", {}).items()):
            out.setdefault(k, v.get("name", k))
    names = [x for n in list(brain.nodes.values()) for x in n["concepts"]] + [x for l in list(brain.concept_links.values()) for x in (l["from"], l["to"])]
    for name in names:
        out.setdefault(book.key(name), name)
    return out


_seen_vectors: dict[str, object] = {}  # names are short and come up on every write: embed each once per run


def _vectors(embedder, names: list[str]):
    try:
        if not names or not embedder or not embedder.ready():
            return None
        new = [n for n in dict.fromkeys(names) if n not in _seen_vectors]
        if new:
            _seen_vectors.update(zip(new, embedder.passages(new)))
        return [_seen_vectors[n] for n in names]
    except Exception as e:
        print(f"Concept list: {e}")
        return None


def similar(book: ConceptBook, embedder, name: str, have: dict[str, str], k: int = 3) -> list[str]:
    """Known concepts a new name might really be: suggestions to look at, not matches."""
    others = [(key, n) for key, n in have.items() if key != book.key(name) and not book.decided(name, n)]
    vs = _vectors(embedder, [name, *[n for _, n in others]])
    scored = []
    for i, (_, n) in enumerate(others):
        letters = similarity(name, n)
        meaning = float(vs[0] @ vs[i + 1]) if vs is not None else 0.0
        if letters >= NEAR_LETTERS or meaning >= NEAR:
            scored.append((max(letters, meaning), n))
    return [n for _, n in sorted(scored, reverse=True)[:k]]


def note_new(ctx, names) -> str:
    """For the tutor, when it's about to use concept names nobody used before: what they might already be called."""
    if ctx.brain is None:
        return ""
    from .docindex import DocIndex

    book, have, lines = ctx.learner.book, known(ctx.learner, ctx.brain), []
    for name in dict.fromkeys(str(n).strip() for n in names if str(n or "").strip()):
        if book.key(name) in have or len(lines) >= 4:
            continue
        near = similar(book, DocIndex.of(ctx.cfg.data_dir).embedder, name, have)
        if near:
            lines.append(f"- “{name}”: " + ", ".join(f"“{n}”" for n in near))
    if not lines:
        return ""
    return ("\nNew concept names, with similar ones already on the list. If one is the SAME idea under another name, call same_concept; "
            "if they only belong together, do nothing:\n" + "\n".join(lines))


# ----------------------------------------------------------------------------- the clean-up

DOUBLES_SCHEMA = {"type": "object", "properties": {"pairs": {"type": "array", "items": {"type": "object", "properties": {
    "a": {"type": "integer"}, "b": {"type": "integer"}, "why": {"type": "string", "description": "one short plain sentence to the learner"}},
    "required": ["a", "b", "why"]}}}, "required": ["pairs"]}

DOUBLES = """You tidy a learner's numbered list of study concepts. Find ideas that are on the list twice: two names for the SAME idea.
- The same: a translation (names can be in different languages), an abbreviation and its full form, another spelling or notation, or a synonym a textbook uses interchangeably.
- Also give pairs where only the learner can know, because it depends on what they meant, and say so in the reason.
- NOT the same: a part of the other, a more general or more specific topic, a cause, an application, a neighbouring idea. Leave those out.
Joining two different ideas would credit the learner with something they never showed. With three names for one idea, give each other name once, paired with the clearest one. The learner reads the reasons and never sees the numbers: call ideas by name."""

MOST = 400  # names in one look; the ones with answers on them come first


def find_doubles(llm, learner, brain) -> dict:
    """Look through the whole list for ideas that are on it twice, and leave them for the learner to decide. Changes nothing else.
    The model reads all the names at once: picking pairs by score first would miss translations and abbreviations."""
    book, names = learner.book, list(known(learner, brain).values())[:MOST]
    if len(names) < 2:
        return {"names": len(names), "found": 0}
    r = llm.structured(DOUBLES, "\n".join(f"{i + 1}. {n}" for i, n in enumerate(names)), DOUBLES_SCHEMA) or {}
    found = 0
    for v in r.get("pairs") or []:
        a, b = v.get("a"), v.get("b")
        if isinstance(a, int) and isinstance(b, int) and a != b and 1 <= min(a, b) and max(a, b) <= len(names):
            found += book.ask(names[a - 1], names[b - 1], str(v.get("why") or ""))
    return {"names": len(names), "found": found}
