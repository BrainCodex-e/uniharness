"""Reviews across units: what a session opens with, and what a unit check mixes in from before.

Spacing and mixing are what keep a unit once it's finished, so the app picks the questions from the review dates instead of
leaving it to the tutor to remember. It's still advice: what the learner asks for comes first.
"""

from __future__ import annotations

from . import coursemap as CM

MOST = 4  # review questions at the start of a session
TURNS = 5  # after this many messages the session is under way, reviewed or not


def _turns(session) -> int:
    from .older import _own

    return sum(_own(m) for m in session.messages)


def due(course: dict, slug: str, learner) -> list[dict]:
    """What's due in this subject: earlier units first, a different unit each time, and the unit under way last."""
    cmap, key = course.get("course_map") or {}, learner.book.key
    where = {}  # concept -> its unit; an earlier unit wins over the current one
    for u in sorted(cmap.get("units", []), key=lambda u: u["id"] == cmap.get("current")):
        for c in CM.unit_concepts(u, key):
            where.setdefault(c, u["id"])
    seen, ranked = {}, []
    for i, d in enumerate(x for x in learner.due(slug) if x.get("evidence")):  # weakest first
        at = where.get(d["key"])
        seen[at] = seen.get(at, 0) + 1
        ranked.append(((1 if at is None else 2 if at == cmap.get("current") else 0, seen[at], i), d))
    return [d for _, d in sorted(ranked, key=lambda x: x[0])]


def opening(session, learner) -> list[str]:
    """The concepts still to review at the start of this session, most useful first; [] once it's under way."""
    s = session
    if not s.course or s.parent or s.phase == "probe" or (s.assessment and not s.assessment.get("unit")) or _turns(s) > TURNS:
        return []  # just measured: that was the check
    course = learner.course(s.course)
    done = sum(any(e.get("s") == s.id and e["outcome"] != "taught" for e in c.get("evidence", [])) for c in course["concepts"].values())
    return [d["name"] for d in due(course, s.course, learner)][: max(0, MOST - done)]


def under_way(session) -> bool:
    """Say it with the first message, then only while they're doing the reviews: a suggestion they passed over isn't repeated."""
    return _turns(session) <= 1 or any(q.get("role") == "review" for q in session.questions.values())


def opening_text(names: list[str]) -> str:
    if not names:
        return ""
    if len(names) == 1:
        return (f"“{names[0]}” is due for review. If their message leaves room for it, open with one quick question on it (role review), in a blank box, "
                "and record it with record_learning.")
    listed = ", ".join(f"“{n}”" for n in names)
    return (f"Due for review: {listed}. If their message leaves room for it, open with 2-{len(names)} of them before anything new, in this order, one short question "
            "per turn (role review), at least one in a blank box (proof recall or explain). Record each with record_learning. If they've just answered one, "
            "record that first. If they'd rather go straight on, do.")


def from_before(course: dict, learner) -> tuple[str, str] | None:
    """(concept, unit title): the question from an earlier unit that a unit check mixes in, the one due soonest."""
    cmap = course.get("course_map") or {}
    best = None
    now = CM.unit_concepts(CM.unit(cmap, cmap.get("current")) or {}, learner.book.key)
    for u in cmap.get("units", []):
        if not u.get("learned_at") or u["id"] == cmap.get("current"):
            continue
        for k in sorted(CM.unit_concepts(u, learner.book.key) - now):
            if (c := course["concepts"].get(k)) and (best is None or c.get("next_review", 0) < best[0]):
                best = (c.get("next_review", 0), c["name"], u["title"])
    return best[1:] if best else None


def check_text(course: dict, learner) -> str:
    """How to run the unit check, naming the question from before."""
    old = from_before(course, learner)
    return "mixed questions over all of it" + (f", and one on “{old[0]}” from the earlier unit “{old[1]}” (record_learning)" if old else "") + ", then unit_check_done"
