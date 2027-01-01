"""The learner model: what you know, how solidly, what you confuse, and when to review it.

Stored in data/learner.json. Per course, per concept:
  mastery     0..1, moved by evidence (checks you answer), not by being told things
  status      shaky / learning / solid (derived from mastery; picking right options alone never makes it solid)
  proofs      the kinds of answers that stand (levels.py): what separates "picked it" from "mastered"
  next_review spaced repetition: right answers push the next review further out
  misconceptions  specific wrong beliefs observed, so they can be targeted later
"""

from __future__ import annotations

import threading
import time
from datetime import datetime
from pathlib import Path

from ..concepts import ConceptBook, note_new
from ..coursemap import reviewed
from ..levels import GAIN, PROOFS, UNAIDED, after, level, shown_by
from ..store import read_json, slugify, write_json
from . import Tool, ToolContext, ToolResult, obj

DAY = 86400.0

OUTCOMES = ("correct", "partial", "wrong", "taught")


def status_of(m: float, unaided: bool = True) -> str:
    return "solid" if m >= 0.75 and unaided else "learning" if m >= 0.4 else "shaky"


def _unaided(c: dict) -> bool:
    """Was it ever answered right other than by picking an option? (Answers from before proofs were kept count.)"""
    return bool(c.get("unaided")) or any(e["outcome"] == "correct" and "k" not in e for e in c.get("evidence", []))


def answer_no(session) -> int | None:
    """Which of the learner's messages is being judged now (its place in the chat): the same answer has the same number."""
    from ..older import _own

    return next((i for i in range(len(session.messages) - 1, -1, -1) if _own(session.messages[i])), None)


def json_copy(x):
    import json as _j

    return _j.loads(_j.dumps(x))


class LearnerModel:
    _instances: dict = {}
    _cls_lock = threading.Lock()

    @classmethod
    def shared(cls, path) -> "LearnerModel":
        """One in-memory model per file, so two open sessions can't overwrite each other's progress."""
        key = Path(path).resolve()
        with cls._cls_lock:
            if key not in cls._instances:
                cls._instances[key] = cls(path)
            return cls._instances[key]

    def __init__(self, path):
        self.path = path
        self.lock = threading.RLock()
        self.data = read_json(path, {"courses": {}})
        self.data.setdefault("courses", {})
        self.book = ConceptBook.of(Path(path).parent)  # one id per concept, whatever it was called

    def save(self) -> None:
        with self.lock:
            self.version = getattr(self, "version", 0) + 1
            write_json(self.path, self.data)

    def mastery_map(self, slug: str | None = None) -> dict[str, str]:
        """concept-slug -> status, across courses (or one course)."""
        out = {}
        for s, c in self.data["courses"].items():
            if slug and s != slug:
                continue
            for k, v in c.get("concepts", {}).items():
                out[k] = v.get("status", "shaky")
        for other, k in list(self.book.aliases.items()):
            if k in out:
                out[other] = out[k]
        return out

    def course(self, slug: str) -> dict:
        c = self.data["courses"].setdefault(slug, {})
        c.setdefault("concepts", {})
        c.setdefault("exams", [])
        c.setdefault("sessions", [])
        return c

    def record(
        self,
        slug: str,
        concept: str,
        outcome: str,
        evidence: str = "",
        confidence: int | None = None,
        misconception: str | None = None,
        now: float | None = None,
        session: str | None = None,
        proof: str | None = None,
        answer: int | None = None,
    ) -> dict:
        """Add one piece of evidence. answer (answer_no): two tools noting the same result for one answer count as one."""
        if outcome not in OUTCOMES:
            raise ValueError(f"outcome must be one of {OUTCOMES}")
        if proof is not None and proof not in PROOFS:
            raise ValueError(f"proof must be one of {PROOFS}")
        with self.lock:
            c = self._record(slug, concept, outcome, evidence, confidence, misconception, now, session, proof, answer)
            self.version = getattr(self, "version", 0) + 1
            return c

    def _record(self, slug, concept, outcome, evidence, confidence, misconception, now, session=None, proof=None, answer=None):
        now = now or time.time()
        key = self.book.adopt(concept, {k for x in self.data["courses"].values() for k in x.get("concepts", {})})
        c = self.course(slug)["concepts"].setdefault(
            key,
            # A first-ever correct answer means they arrived with some knowledge: start above zero.
            {"name": concept, "mastery": 0.15 if outcome in ("correct", "partial") else 0.0,
             "interval_days": 0.0, "reps": 0, "evidence": [], "misconceptions": []},
        )
        again = None
        if session and answer is not None:
            again = next((e for e in c["evidence"] if e.get("s") == session and e.get("a") == answer and e["outcome"] == outcome), None)
        if again:
            c["proofs"] = after(c.get("proofs"), outcome, proof)
        else:
            self._move(c, outcome, now, proof)
        # Confidently wrong is the most important thing to catch: it's an illusion of competence.
        if outcome == "wrong" and confidence and confidence >= 4 and not misconception:
            misconception = f"confidently wrong: {evidence[:120]}"
        entry = again or {"t": datetime.fromtimestamp(now).strftime("%Y-%m-%d %H:%M"), "outcome": outcome, "note": evidence[:240]}
        if again and not entry.get("note"):
            entry["note"] = evidence[:240]
        if confidence:
            entry["confidence"] = confidence
        if session:
            entry["s"] = session
        if answer is not None:
            entry["a"] = answer
        if proof:
            entry.setdefault("k", proof)
        if not again:
            c["evidence"] = (c["evidence"] + [entry])[-12:]
        if misconception and misconception not in c["misconceptions"]:
            c["misconceptions"] = (c["misconceptions"] + [misconception])[-6:]
        reviewed(self.course(slug).get("course_map"), key, outcome, proof, self.book.key)  # a slip takes an earlier unit's "mastered" back
        self.save()
        return c

    @staticmethod
    def _move(c: dict, outcome: str, now: float, proof: str | None = None) -> None:
        """Move one concept's mastery and next review by one piece of evidence."""
        m, iv = c["mastery"], c["interval_days"]
        if outcome == "taught":
            m = max(m, 0.3)
            iv = 1.0
        elif outcome == "correct":
            m = m + GAIN[proof] * (1 - m)
            if proof is None or proof in UNAIDED:
                c["unaided"] = True
            iv = 1.0 if iv < 1 else min(iv * 2.3, 120)
            c["reps"] += 1
        elif outcome == "partial":
            m = m + 0.1 * (1 - m)
            iv = max(1.0, iv * 1.2)
        else:  # wrong
            m = m * 0.6
            iv = 0.5
        c["mastery"] = round(m, 3)
        c["interval_days"] = round(iv, 2)
        c["proofs"] = after(c.get("proofs"), outcome, proof)
        c["status"] = status_of(m, _unaided(c))
        c["next_review"] = now + iv * DAY
        c["last_seen"] = now

    def replay(self, c: dict, evidence: list[dict]) -> dict:
        """The record after more evidence, in the order it happened."""
        for e in evidence:
            self._move(c, e["outcome"], datetime.strptime(e["t"], "%Y-%m-%d %H:%M").timestamp(), e.get("k"))
        c["evidence"] = (c["evidence"] + evidence)[-12:]
        return c

    def combine(self, a: dict, b: dict) -> dict:
        """One record out of two for the same idea: worked out again from all the answers, as if it had always been one."""
        ev = sorted(a["evidence"] + b["evidence"], key=lambda e: e["t"])
        mis = list(dict.fromkeys(a["misconceptions"] + b["misconceptions"]))[-6:]
        if ev and max(len(a["evidence"]), len(b["evidence"])) < 12:
            c = {"name": a["name"], "mastery": 0.15 if ev[0]["outcome"] in ("correct", "partial") else 0.0, "interval_days": 0.0, "reps": 0, "evidence": []}
            return {**self.replay(c, ev), "misconceptions": mis}
        # older answers are no longer kept, so they can't be counted again: weigh the two scores, and review at the earlier date
        na, nb = len(a["evidence"]) or 1, len(b["evidence"]) or 1
        m = round((a["mastery"] * na + b["mastery"] * nb) / (na + nb), 3)
        due = min((x for x in (a, b) if x.get("next_review")), key=lambda x: x["next_review"], default=a)
        free = _unaided(a) or _unaided(b)
        return {**a, "mastery": m, "status": status_of(m, free), "unaided": free,
                "proofs": list(dict.fromkeys(a.get("proofs", []) + b.get("proofs", []))), "reps": a["reps"] + b["reps"], "interval_days": due["interval_days"], "next_review": due.get("next_review", 0),
                "last_seen": max(a.get("last_seen", 0), b.get("last_seen", 0)), "evidence": ev[-12:], "misconceptions": mis}

    def move_session(self, session_id: str, old: str, new: str) -> int:
        """Re-file what one session taught from course `old` (e.g. General) into course `new`."""
        moved = 0
        with self.lock:
            src = self.course(old)["concepts"]
            dst = self.course(new)["concepts"]
            for key in list(src):
                c = src[key]
                mine = [e for e in c.get("evidence", []) if e.get("s") == session_id]
                if not mine:
                    continue
                if key not in dst:
                    dst[key] = json_copy(c)
                    dst[key]["evidence"] = mine
                else:
                    d = dst[key]
                    d["evidence"] = (d.get("evidence", []) + mine)[-12:]
                    for e in mine:
                        d["proofs"] = after(d.get("proofs"), e["outcome"], e.get("k"))
                    d["misconceptions"] = list(dict.fromkeys(d.get("misconceptions", []) + c.get("misconceptions", [])))[-6:]
                if len(mine) == len(c.get("evidence", [])):
                    del src[key]  # it only came from this session
                moved += 1
            ss = [x for x in self.course(old)["sessions"] if x.get("session") == session_id]
            self.course(old)["sessions"] = [x for x in self.course(old)["sessions"] if x.get("session") != session_id]
            self.course(new)["sessions"] = (self.course(new)["sessions"] + ss)[-20:]
            self.save()
        return moved

    def answered_since(self, slug: str, concept: str, session: str, since: float) -> bool:
        """Is an answer on this concept from this chat already saved, from `since` on?"""
        c = self.course(slug)["concepts"].get(self.book.key(concept)) or {}
        start = datetime.fromtimestamp(since).strftime("%Y-%m-%d %H:%M")
        return any(e.get("s") == session and e["outcome"] != "taught" and e["t"] >= start for e in c.get("evidence", []))

    def resolve_misconception(self, slug: str, concept: str, text: str) -> bool:
        c = self.course(slug)["concepts"].get(self.book.key(concept))
        if not c:
            return False
        before = len(c["misconceptions"])
        c["misconceptions"] = [m for m in c["misconceptions"] if text.lower() not in m.lower()]
        self.save()
        return len(c["misconceptions"]) < before

    def review_soon(self, slug: str, concept: str, days: float = 1.0) -> bool:
        """Bring a concept back for review within `days`, unless it's due sooner already."""
        with self.lock:
            c = self.course(slug)["concepts"].get(self.book.key(concept))
            if not c:
                return False
            c["next_review"] = min(c.get("next_review") or 9e12, time.time() + days * DAY)
            self.save()
            return True

    def due(self, slug: str | None = None, now: float | None = None) -> list[dict]:
        now = now or time.time()
        out = []
        for s, c in self.data["courses"].items():
            if slug and s != slug:
                continue
            for k, v in c.get("concepts", {}).items():
                if v.get("next_review", now + 1) <= now:
                    out.append({"course": s, "key": k, **v})
        out.sort(key=lambda v: (v["mastery"], v.get("next_review", 0)))
        return out

    def snapshot(self, slug: str, max_items: int = 40) -> str:
        """Compact view for the system prompt."""
        c = self.course(slug)
        concepts = sorted(c["concepts"].values(), key=lambda v: v["mastery"])
        lines = []
        if c["exams"]:
            for e in c["exams"]:
                lines.append(f"Exam: {e['date']} — {e.get('topics', '')}")
        due = self.due(slug)
        if due:
            lines.append("Due for review now: " + ", ".join(d["name"] for d in due[:10]))
        if concepts:
            lines.append("Concepts (mastery 0–1, weakest first):")
            for v in concepts[:max_items]:
                mis = f" ⚠ misconceptions: {'; '.join(v['misconceptions'])}" if v.get("misconceptions") else ""
                lines.append(f"- {v['name']}: {v['status']} ({v['mastery']}){mis}")
        else:
            lines.append("No concepts recorded yet for this course.")
        if c["sessions"]:
            last = c["sessions"][-1]
            lines.append(f"Last session ({last['date']}): {last['summary']}")
            if last.get("next_steps"):
                lines.append(f"Planned next: {last['next_steps']}")
        return "\n".join(lines)

    def brief(self, slug: str, names: int = 40) -> str:
        """What every message needs to know about a course: dates, what's due, where the last lesson stopped, and the exact
        concept names in use. Misconceptions come with the memory that is relevant to the message; learner_overview has it all."""
        c = self.course(slug)
        lines = [f"Exam: {e['date']} — {e.get('topics', '')}" for e in c["exams"]]
        due = self.due(slug)
        if due:
            lines.append("Due for review: " + ", ".join(d["name"] for d in due[:5]) + (f" (+{len(due) - 5})" if len(due) > 5 else ""))
        by = {}
        for v in sorted(c["concepts"].values(), key=lambda v: -v.get("last_seen", 0))[:names]:
            by.setdefault(v["status"], []).append(v["name"])
        lines += [f"{k.capitalize()}: {'; '.join(by[k])}" for k in ("shaky", "learning", "solid") if k in by]
        if not c["concepts"]:
            lines.append("No concepts recorded yet for this course.")
        if c["sessions"]:
            last = c["sessions"][-1]
            lines.append(f"Last session ({last['date']}): {last['summary']}" + (f" Planned next: {last['next_steps']}" if last.get("next_steps") else ""))
        return "\n".join(lines)

    def overview(self) -> dict:
        """For the UI sidebar."""
        out = {}
        for s, c in self.data["courses"].items():
            vals = list(c.get("concepts", {}).values())
            out[s] = {
                "solid": sum(v.get("status") == "solid" for v in vals),
                "learning": sum(v.get("status") == "learning" for v in vals),
                "shaky": sum(v.get("status") == "shaky" for v in vals),
                "due": len(self.due(s)),
                "exams": c.get("exams", []),
            }
        return out


# --- tools -------------------------------------------------------------------

def _course(args, ctx) -> str | None:
    c = args.get("course")
    if not c:
        return ctx.session.course
    return ctx.materials.resolve(c) or slugify(c)


def t_record(args, ctx: ToolContext) -> ToolResult:
    course = _course(args, ctx)
    if not course:
        return ToolResult("No active course; pass `course`.", is_error=True)
    note = note_new(ctx, [args["concept"]])
    try:
        c = ctx.learner.record(
            course,
            args["concept"],
            args["outcome"],
            args.get("evidence", ""),
            args.get("confidence"),
            args.get("misconception"),
            session=ctx.session.id,
            proof=None if args["outcome"] == "taught" else shown_by(ctx.session, args.get("proof")),
            answer=answer_no(ctx.session),
        )
    except ValueError as e:
        return ToolResult(str(e), is_error=True)
    days = c["interval_days"]
    return ToolResult(
        f"{c['name']}: {c['status']} (mastery {c['mastery']}, level: {level(c['proofs'], ctx.materials.kind(course))}), next review in {days:g} day(s)." + note,
        summary=f"{c['name']} → " + ("introduced" if args["outcome"] == "taught" else c["status"]),
        state_changed=True,
    )


def t_same(args, ctx: ToolContext) -> ToolResult:
    from ..concepts import known

    a, b, book = args["concept"], args["existing"], ctx.learner.book
    have = known(ctx.learner, ctx.brain) if ctx.brain is not None else {}
    if have and not (book.key(a) in have and book.key(b) in have):
        return ToolResult("Both names must already be on the concept list; use their exact names.", is_error=True)
    if book.decided(a, b):
        return ToolResult("Already settled: " + ("they are one concept." if book.key(a) == book.key(b) else "the learner says these are different ideas."))
    if not args.get("sure", True):
        book.ask(a, b, args.get("why", ""))
        return ToolResult("Left for the learner to decide in their brain, under “Same idea?”. Don't bring it up.", summary="left for you to decide")
    m = book.join(b, a, ctx.learner, by="tutor")
    return ToolResult(f"One concept now, called “{m['name']}”. Use that name.", summary=f"{m['other']} = {m['name']}", state_changed=True)


def t_resolve(args, ctx: ToolContext) -> ToolResult:
    course = _course(args, ctx)
    ok = bool(course) and ctx.learner.resolve_misconception(course, args["concept"], args["misconception"])
    return ToolResult("Misconception cleared." if ok else "No matching misconception found.", summary="cleared" if ok else "")


def t_overview(args, ctx: ToolContext) -> ToolResult:
    course = _course(args, ctx)
    if course:
        return ToolResult(ctx.learner.snapshot(course, max_items=200), summary=course)
    parts = [f"## {s}\n{ctx.learner.snapshot(s)}" for s in ctx.learner.data["courses"]]
    return ToolResult("\n\n".join(parts) or "Nothing recorded yet.", summary="all courses")


def t_due(args, ctx: ToolContext) -> ToolResult:
    course = _course(args, ctx)
    d = ctx.learner.due(course)
    if not d:
        return ToolResult("Nothing due for review.", summary="nothing due")
    lines = [
        f"- [{x['course']}] {x['name']} ({x['status']}, mastery {x['mastery']})"
        + (f" misconceptions: {'; '.join(x['misconceptions'])}" if x.get("misconceptions") else "")
        for x in d[: int(args.get("limit", 10))]
    ]
    return ToolResult("\n".join(lines), summary=f"{len(d)} due")


def t_set_exam(args, ctx: ToolContext) -> ToolResult:
    course = _course(args, ctx)
    if not course:
        return ToolResult("No active course.", is_error=True)
    try:
        datetime.strptime(args["date"], "%Y-%m-%d")
    except ValueError:
        return ToolResult("date must be YYYY-MM-DD", is_error=True)
    c = ctx.learner.course(course)
    c["exams"] = [e for e in c["exams"] if e["date"] != args["date"]] + [
        {"date": args["date"], "topics": args.get("topics", ""), "kind": args.get("kind", "exam")}
    ]
    c["exams"].sort(key=lambda e: e["date"])
    ctx.learner.save()
    return ToolResult(f"Saved {args.get('kind', 'exam')} on {args['date']}.", summary=args["date"], state_changed=True)


PROOF = {"type": "string", "enum": list(PROOFS),
         "description": "what they demonstrated in conversation or on a card: choice = selected or guessed; recall = recalled independently; explain = own words, every "
                        "key point; hard = multi-step, new context, combined with another idea, no hints; say = built the sentence from their own language, "
                        "no word bank; apply = a new case. Use assisted for hints or a visible solution."}

TOOLS = [
    Tool(
        "record_learning",
        "Update the learner model after evidence about one concept. Include spontaneous explanations, corrections and applications in ordinary chat. "
        "outcome=correct|partial|wrong from the learner's actual answer, or 'taught' when you just introduced it. "
        "Name concepts at a reusable grain ('Nyquist encirclement counting', not 'question 3'). "
        "Include the learner's self-reported confidence (1–5) if they gave one, and a specific misconception if you saw one.",
        obj(
            {
                "concept": {"type": "string"},
                "outcome": {"type": "string", "enum": list(OUTCOMES)},
                "proof": PROOF,
                "evidence": {"type": "string", "description": "What they said/did, briefly"},
                "confidence": {"type": "integer", "minimum": 1, "maximum": 5},
                "misconception": {"type": "string", "description": "The learner reads this in their list of mistakes. One or two plain sentences TO them "
                                  "('You added the intensities, but…'), in the language of the lesson: what they did, and what is true instead"},
                "course": {"type": "string"},
            },
            ["concept", "outcome"],
        ),
        t_record,
        label="Updating what you know",
    ),
    Tool(
        "same_concept",
        "Say that two concept names mean the SAME idea (a translation, abbreviation, other spelling or synonym), so its answers and "
        "facts are kept together. Not for ideas that are merely related, or where one is part of the other. sure=false leaves it "
        "to the learner.",
        obj({"concept": {"type": "string", "description": "the new name"}, "existing": {"type": "string", "description": "the name already on the list"},
             "sure": {"type": "boolean"}, "why": {"type": "string", "description": "if not sure: one plain sentence to the learner"}}, ["concept", "existing", "sure"]),
        t_same,
        label="Tidying the concept list",
    ),
    Tool(
        "clear_misconception",
        "Remove a misconception once the learner has shown (not just been told) the correct understanding.",
        obj({"concept": {"type": "string"}, "misconception": {"type": "string"}, "course": {"type": "string"}}, ["concept", "misconception"]),
        t_resolve,
        label="Clearing misconception",
    ),
    Tool(
        "learner_overview",
        "Full learner model for a course (or all courses): every concept's status, misconceptions, exams, last sessions.",
        obj({"course": {"type": "string"}}),
        t_overview,
        label="Checking your progress",
    ),
    Tool(
        "due_reviews",
        "Concepts due for spaced-repetition review, weakest first.",
        obj({"course": {"type": "string"}, "limit": {"type": "integer"}}),
        t_due,
        label="Checking reviews",
    ),
    Tool(
        "set_exam",
        "Record an exam/quiz/deadline date for a course so planning can work backwards from it.",
        obj(
            {
                "date": {"type": "string", "description": "YYYY-MM-DD"},
                "topics": {"type": "string"},
                "kind": {"type": "string", "description": "exam, midterm, quiz, homework..."},
                "course": {"type": "string"},
            },
            ["date"],
        ),
        t_set_exam,
        label="Saving exam date",
    ),
]
