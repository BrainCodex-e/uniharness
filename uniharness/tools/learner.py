"""The learner model: what you know, how solidly, what you confuse, and when to review it.

Stored in data/learner.json. Per course, per concept:
  mastery     0..1, moved by evidence (checks you answer), not by being told things
  status      shaky / learning / solid (derived from mastery)
  next_review spaced repetition: right answers push the next review further out
  misconceptions  specific wrong beliefs observed, so they can be targeted later
"""

from __future__ import annotations

import threading
import time
from datetime import datetime
from pathlib import Path

from ..store import read_json, slugify, write_json
from . import Tool, ToolContext, ToolResult, obj

DAY = 86400.0

OUTCOMES = ("correct", "partial", "wrong", "taught")


def status_of(m: float) -> str:
    return "solid" if m >= 0.75 else "learning" if m >= 0.4 else "shaky"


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
    ) -> dict:
        if outcome not in OUTCOMES:
            raise ValueError(f"outcome must be one of {OUTCOMES}")
        with self.lock:
            c = self._record(slug, concept, outcome, evidence, confidence, misconception, now, session)
            self.version = getattr(self, "version", 0) + 1
            return c

    def _record(self, slug, concept, outcome, evidence, confidence, misconception, now, session=None):
        now = now or time.time()
        key = slugify(concept)
        c = self.course(slug)["concepts"].setdefault(
            key,
            # A first-ever correct answer means they arrived with some knowledge: start above zero.
            {"name": concept, "mastery": 0.15 if outcome in ("correct", "partial") else 0.0,
             "interval_days": 0.0, "reps": 0, "evidence": [], "misconceptions": []},
        )
        m, iv = c["mastery"], c["interval_days"]
        if outcome == "taught":
            m = max(m, 0.3)
            iv = 1.0
        elif outcome == "correct":
            m = m + 0.3 * (1 - m)
            iv = 1.0 if iv < 1 else min(iv * 2.3, 120)
            c["reps"] += 1
        elif outcome == "partial":
            m = m + 0.1 * (1 - m)
            iv = max(1.0, iv * 1.2)
        else:  # wrong
            m = m * 0.6
            iv = 0.5
            # Confidently wrong is the most important thing to catch: it's an illusion of competence.
            if confidence and confidence >= 4 and not misconception:
                misconception = f"confidently wrong: {evidence[:120]}"
        c["mastery"] = round(m, 3)
        c["interval_days"] = round(iv, 2)
        c["status"] = status_of(m)
        c["next_review"] = now + iv * DAY
        c["last_seen"] = now
        entry = {"t": datetime.fromtimestamp(now).strftime("%Y-%m-%d %H:%M"), "outcome": outcome, "note": evidence[:240]}
        if confidence:
            entry["confidence"] = confidence
        if session:
            entry["s"] = session
        c["evidence"] = (c["evidence"] + [entry])[-12:]
        if misconception and misconception not in c["misconceptions"]:
            c["misconceptions"] = (c["misconceptions"] + [misconception])[-6:]
        self.save()
        return c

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
                    d["misconceptions"] = list(dict.fromkeys(d.get("misconceptions", []) + c.get("misconceptions", [])))[-6:]
                if len(mine) == len(c.get("evidence", [])):
                    del src[key]  # it only came from this session
                moved += 1
            ss = [x for x in self.course(old)["sessions"] if x.get("session") == session_id]
            self.course(old)["sessions"] = [x for x in self.course(old)["sessions"] if x.get("session") != session_id]
            self.course(new)["sessions"] = (self.course(new)["sessions"] + ss)[-20:]
            self.save()
        return moved

    def resolve_misconception(self, slug: str, concept: str, text: str) -> bool:
        c = self.course(slug)["concepts"].get(slugify(concept))
        if not c:
            return False
        before = len(c["misconceptions"])
        c["misconceptions"] = [m for m in c["misconceptions"] if text.lower() not in m.lower()]
        self.save()
        return len(c["misconceptions"]) < before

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
    try:
        c = ctx.learner.record(
            course,
            args["concept"],
            args["outcome"],
            args.get("evidence", ""),
            args.get("confidence"),
            args.get("misconception"),
            session=ctx.session.id,
        )
    except ValueError as e:
        return ToolResult(str(e), is_error=True)
    days = c["interval_days"]
    return ToolResult(
        f"{c['name']}: {c['status']} (mastery {c['mastery']}), next review in {days:g} day(s).",
        summary=f"{c['name']} → " + ("introduced" if args["outcome"] == "taught" else c["status"]),
        state_changed=True,
    )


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


TOOLS = [
    Tool(
        "record_learning",
        "Update the learner model after evidence about one concept. Call after every check/answer: "
        "outcome=correct|partial|wrong from the learner's actual answer, or 'taught' when you just introduced it. "
        "Name concepts at a reusable grain ('Nyquist encirclement counting', not 'question 3'). "
        "Include the learner's self-reported confidence (1–5) if they gave one, and a specific misconception if you saw one.",
        obj(
            {
                "concept": {"type": "string"},
                "outcome": {"type": "string", "enum": list(OUTCOMES)},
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
