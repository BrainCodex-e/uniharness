"""Homework agent, past-exam analysis and timed mock exams.

Homework lives in the learner model, per course: learner.course(slug)["homework"][hw_id], so it survives sessions and
shows in the sidebar. A Moodle assignment (a deadline) can be linked to it.
Mock exams run inside a session (session.exam): a countdown, no hints and no feedback until you submit, then one
grading report.
"""

from __future__ import annotations

import math
import time
from datetime import datetime, timedelta

from ..store import slugify
from . import Tool, ToolContext, ToolResult, obj

DAY = 86400
CHUNK_MIN = 45  # one sitting: short enough to start, long enough to finish a problem


def parse_due(v) -> float | None:
    if v in (None, ""):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace("T", " ")
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d", "%d/%m/%Y %H:%M", "%d/%m/%Y", "%d.%m.%Y"):
        try:
            d = datetime.strptime(s, fmt)
            if fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d.%m.%Y"):
                d = d.replace(hour=23, minute=59)
            return d.timestamp()
        except ValueError:
            pass
    raise ValueError(f"Can't read the due date '{v}': use YYYY-MM-DD HH:MM")


def work_plan(problems: list[dict], due: float | None, now: float | None = None) -> list[dict]:
    """Spread the problems over the days before the deadline in ~45-minute sittings; the last day is for checking."""
    now = now or time.time()
    todo = [p for p in problems if p.get("status") not in ("done", "verified")]
    if not todo:
        return []
    total = sum(int(p.get("est_min") or 20) for p in todo)
    days = max(1, math.ceil((due - now) / DAY)) if due else max(1, math.ceil(total / CHUNK_MIN))
    work_days = max(1, days - 1) if days > 1 else 1  # keep the last day for /verify and submitting
    work_days = min(work_days, max(1, math.ceil(total / 25)))  # don't stretch two short problems over a week
    avg = total / work_days
    plan, cum = [], 0
    for p in todo:
        m = int(p.get("est_min") or 20)
        day = min(work_days - 1, int((cum + m / 2) // avg))  # balanced: each problem lands where its midpoint falls
        cum += m
        if not plan or plan[-1]["day"] != day:
            date = datetime.fromtimestamp(now) + timedelta(days=day)
            plan.append({"day": day, "date": date.strftime("%a %d %b"), "problems": [], "minutes": 0})
        plan[-1]["problems"].append(p["n"])
        plan[-1]["minutes"] += m
    if due and days > 1:
        plan.append({"day": days - 1, "date": datetime.fromtimestamp(due - DAY / 2).strftime("%a %d %b"), "problems": [], "minutes": 20,
                     "check": True})
    return plan


def _fmt_due(due: float | None) -> str:
    if not due:
        return "no deadline"
    left = due - time.time()
    when = datetime.fromtimestamp(due).strftime("%a %d %b %H:%M")
    if left < 0:
        return f"was due {when}"
    return f"due {when} (in {int(left // DAY)} d {int(left % DAY // 3600)} h)"


ICON = {"todo": "☐", "doing": "◐", "done": "☑", "verified": "✅"}


def hw_card(hw: dict) -> str:
    done = sum(p["status"] in ("done", "verified") for p in hw["problems"])
    lines = [f"**📥 {hw['title']}** · {_fmt_due(hw.get('due'))} · {done}/{len(hw['problems'])} done", ""]
    for p in hw["problems"]:
        lines.append(f"- {ICON.get(p['status'], '☐')} **{p['n']}.** {p['title']} · ~{p.get('est_min', 20)} min"
                     + (f" · _{', '.join(p.get('concepts') or [])}_" if p.get("concepts") else ""))
    if hw.get("plan"):
        lines += ["", "**Plan**"]
        for d in hw["plan"]:
            if d.get("check"):
                lines.append(f"- {d['date']}: ✅ check everything with /verify, then submit")
            else:
                lines.append(f"- {d['date']}: problem{'s' if len(d['problems']) > 1 else ''} {', '.join(map(str, d['problems']))} (~{d['minutes']} min)")
    return "\n".join(lines)


def _course(ctx) -> str:
    if not ctx.session.course:
        raise ValueError("No active course.")
    return ctx.session.course


def t_homework_setup(args, ctx: ToolContext) -> ToolResult:
    try:
        slug = _course(ctx)
        due = parse_due(args.get("due"))
    except ValueError as e:
        return ToolResult(str(e), is_error=True)
    c = ctx.learner.course(slug)
    dl = None
    if args.get("deadline_id"):
        dl = next((d for d in c.get("deadlines", []) if d["id"] == args["deadline_id"]), None)
        if dl and not due:
            due = dl.get("due")
    probs = []
    for i, p in enumerate(args.get("problems") or []):
        probs.append({"n": str(p.get("n") or i + 1), "title": str(p.get("title") or f"Problem {i + 1}")[:120], "text": str(p.get("text", ""))[:3000],
                      "est_min": int(p.get("est_min") or 20), "concepts": [str(x) for x in p.get("concepts") or []][:5], "status": "todo"})
    if not probs:
        return ToolResult("Give the problems (n, title, text, est_min, concepts).", is_error=True)
    hid = "hw-" + slugify(args.get("title", "homework"))[:40]
    hw = {"id": hid, "title": args.get("title", "Homework"), "due": due, "problems": probs, "created": time.time(),
          "deadline": dl["id"] if dl else None, "source": args.get("source", "")}
    hw["plan"] = work_plan(probs, due)
    c.setdefault("homework", {})[hid] = hw
    if dl:
        dl["homework"] = hid
    else:  # a homework you brought yourself still shows up in the deadline list
        c.setdefault("deadlines", [])
        c["deadlines"] = [d for d in c["deadlines"] if d["id"] != hid] + ([{"id": hid, "kind": "homework", "title": hw["title"], "due": due,
                                                                              "text": "", "files": [], "url": "", "status": "open", "homework": hid}] if due else [])
    ctx.learner.save()
    return ToolResult(f"Homework {hid} saved with {len(probs)} problems and a {len(hw['plan'])}-day plan (shown to the learner). "
                      "Ask which problem to start (suggest the first in today's plan). Help them LEARN to solve it: hints, the solve "
                      "panel, checking their reasoning. Never write a solution they could hand in.",
                      summary=f"{len(probs)} problems", card=hw_card(hw), state_changed=True)


def t_homework_update(args, ctx: ToolContext) -> ToolResult:
    try:
        slug = _course(ctx)
    except ValueError as e:
        return ToolResult(str(e), is_error=True)
    c = ctx.learner.course(slug)
    hw = c.get("homework", {}).get(args["homework_id"])
    if not hw:
        return ToolResult(f"No homework '{args['homework_id']}'. Existing: {', '.join(c.get('homework', {})) or 'none'}.", is_error=True)
    p = next((p for p in hw["problems"] if p["n"] == str(args["problem"])), None)
    if not p:
        return ToolResult("No such problem number.", is_error=True)
    if args.get("status") not in ICON:
        return ToolResult(f"status must be one of {list(ICON)}", is_error=True)
    p["status"] = args["status"]
    if args.get("note"):
        p["note"] = args["note"][:300]
    hw["plan"] = work_plan(hw["problems"], hw.get("due"))
    all_done = all(x["status"] in ("done", "verified") for x in hw["problems"])
    if all_done:
        for d in c.get("deadlines", []):
            if d.get("homework") == hw["id"] or d["id"] == hw.get("deadline"):
                d["status"] = "done"
    ctx.learner.save()
    return ToolResult(f"Problem {p['n']} → {p['status']}." + (" All problems done: suggest a /verify pass before submitting." if all_done else ""),
                      summary=f"#{p['n']} {p['status']}", card=hw_card(hw) if args.get("show") else "", state_changed=True)


def t_homework_list(args, ctx: ToolContext) -> ToolResult:
    from ..moodle import upcoming_deadlines

    out = []
    for slug, c in ctx.learner.data.get("courses", {}).items():
        for hw in c.get("homework", {}).values():
            done = sum(p["status"] in ("done", "verified") for p in hw["problems"])
            if done < len(hw["problems"]):
                out.append(f"- [{slug}] {hw['id']}: {hw['title']} · {_fmt_due(hw.get('due'))} · {done}/{len(hw['problems'])} done")
    dl = [d for d in upcoming_deadlines(ctx.learner, 30) if not d.get("homework")]
    if dl:
        out.append("Deadlines not set up as homework yet:")
        out += [f"- [{d['course']}] {d['id']}: {d['title']} · {_fmt_due(d['due'])}" + (f" · files: {', '.join(d['files'])}" if d.get("files") else "")
                + (f"\n  {d['text'][:400]}" if d.get("text") else "") for d in dl]
    return ToolResult("\n".join(out) or "No open homework or deadlines.", summary=f"{len(out)} items")


# --------------------------------------------------------------------------- past exams & mock exams
def t_exam_analysis(args, ctx: ToolContext) -> ToolResult:
    try:
        slug = _course(ctx)
    except ValueError as e:
        return ToolResult(str(e), is_error=True)
    topics = sorted(args.get("topics") or [], key=lambda t: -float(t.get("share", 0) or 0))
    if not topics:
        return ToolResult("Give the topics with their share of points/questions.", is_error=True)
    a = {"exams": args.get("exams") or [], "topics": topics, "types": args.get("question_types") or [], "notes": args.get("notes", ""),
         "date": datetime.now().strftime("%Y-%m-%d")}
    ctx.learner.course(slug)["exam_analysis"] = a
    ctx.learner.save()
    mm = ctx.learner.mastery_map(slug)
    lines = [f"**📊 What your exams test** (from {len(a['exams'])} past exam{'s' if len(a['exams']) != 1 else ''})", "",
             "| Topic | Share | You | Typical question |", "|---|---|---|---|"]
    for t in topics:
        share = float(t.get("share", 0) or 0)
        bar = "█" * max(1, round(share * 20)) if share else ""
        known = [mm.get(slugify(c)) for c in t.get("concepts") or []]
        you = "✅" if known and all(k == "solid" for k in known) else "⚠️" if any(k in ("shaky", None) for k in known) or not known else "🟡"
        lines.append(f"| {t['topic']} | {bar} {share:.0%} | {you} | {t.get('typical', '')} |")
    if a["types"]:
        lines += ["", "**Question types:** " + "; ".join(a["types"])]
    if a["notes"]:
        lines += ["", a["notes"]]
    focus = [t["topic"] for t in topics if float(t.get("share", 0) or 0) >= 0.1][:5]
    return ToolResult("Saved the exam analysis (shown as a table). Highest-value topics: " + ", ".join(focus)
                      + ". Offer a timed mock exam (mock_exam_start) built from this distribution, or practice on the weakest big topic.",
                      summary=f"{len(topics)} topics", card="\n".join(lines))


def t_mock_start(args, ctx: ToolContext) -> ToolResult:
    s = ctx.session
    if s.exam and not s.exam.get("finished"):
        return ToolResult("A mock exam is already running.", is_error=True)
    minutes = max(5, min(240, int(args.get("minutes") or 60)))
    now = time.time()
    s.exam = {"title": args.get("title") or "Mock exam", "minutes": minutes, "started": now, "ends": now + minutes * 60,
              "planned": int(args.get("questions") or 0), "rules": args.get("rules", ""), "finished": False, "qstart": len(s.questions)}
    return ToolResult(f"Mock exam started: {minutes} min, countdown visible. NOW put ALL the exam's questions on screen in this one turn "
                      "(ask_solve for calculations, ask_question / ask_code for the rest), each with points in the prompt, e.g. "
                      "'(25 pts)'. Exam rules apply until it's submitted: no hints, no feedback, no teaching. Answers are collected "
                      "silently; when time's up or they press Submit you'll get everything at once to grade.",
                      summary=f"{minutes} min", state_changed=True)


def exam_questions(s) -> list[dict]:
    if not s.exam:
        return []
    ids = list(s.questions)[s.exam.get("qstart", 0):]
    return [s.questions[i] for i in ids]


def exam_report_message(s) -> str:
    from .interaction_tools import answer_message

    qs = exam_questions(s)
    parts = [f"[Exam submitted] {s.exam['title']}: {int((min(time.time(), s.exam['ends']) - s.exam['started']) // 60)} of "
             f"{s.exam['minutes']} min used. {sum(q.get('answer') is not None for q in qs)}/{len(qs)} questions answered."]
    for q in qs:
        if q.get("answer") is None:
            parts.append(f"\n## {q['id']}: NOT ANSWERED\n{q.get('prompt', '')[:300]}")
            continue
        blocks, _ = answer_message(dict(q), q["answer"]) if q["kind"] not in ("code",) else ([{"text": f"code submitted: {q['answer'].get('run')}"}], None)
        parts.append(f"\n## {q['id']} ({q['kind']}): {q.get('prompt', '')[:200]}\n" + "\n".join(b.get("text", "") for b in blocks))
    parts.append("\n[tutor-only] Grade the exam now like the lecturer would: points per question with a one-line reason, total score, "
                 "time use. Then: the 2-3 topics that cost the most points (record_learning for each concept tested), what to "
                 "practise next, and offer a short targeted practice set. Be warm and concrete; no lecture.")
    return "\n".join(parts)


TOOLS = [
    Tool(
        "homework_setup",
        "Turn an assignment into a homework plan: split it into its problems (n, title, the problem text, est_min realistic for "
        "THIS learner, concepts), and set the deadline (YYYY-MM-DD HH:MM) or link a Moodle deadline (deadline_id from "
        "homework_list). The problems are spread over the days left in ~45-minute sittings, keeping the last day for /verify. "
        "The checklist and plan are shown to the learner.",
        obj(
            {
                "title": {"type": "string"},
                "due": {"type": "string"},
                "deadline_id": {"type": "string"},
                "source": {"type": "string", "description": "where the assignment came from (file path)"},
                "problems": {"type": "array", "items": {"type": "object", "properties": {
                    "n": {"type": "string"}, "title": {"type": "string"}, "text": {"type": "string"},
                    "est_min": {"type": "integer"}, "concepts": {"type": "array", "items": {"type": "string"}}}, "required": ["title"]}},
            },
            ["title", "problems"],
        ),
        t_homework_setup,
        label="Homework plan",
    ),
    Tool(
        "homework_update",
        "Mark progress on a homework problem: todo, doing, done (they solved it), verified (checked with /verify). show=true "
        "re-displays the checklist.",
        obj({"homework_id": {"type": "string"}, "problem": {"type": "string"}, "status": {"type": "string", "enum": list(ICON)},
             "note": {"type": "string"}, "show": {"type": "boolean"}}, ["homework_id", "problem", "status"]),
        t_homework_update,
        label="Homework progress",
    ),
    Tool(
        "homework_list",
        "List open homework and upcoming deadlines (from Moodle and ones the learner added), with assignment text and files.",
        obj({}),
        t_homework_list,
        label="Checking homework",
    ),
    Tool(
        "exam_analysis_save",
        "After reading the course's past exams (read_material), save what they test: topics with their share of the points "
        "(0-1, summing to ~1), concepts, a typical question per topic, question types (e.g. 'derive + compute', 'sketch a Bode "
        "plot'), and notes on the lecturer's style. Shown to the learner as a table next to their own mastery.",
        obj(
            {
                "exams": {"type": "array", "items": {"type": "string"}},
                "topics": {"type": "array", "items": {"type": "object", "properties": {
                    "topic": {"type": "string"}, "share": {"type": "number"}, "concepts": {"type": "array", "items": {"type": "string"}},
                    "typical": {"type": "string"}}, "required": ["topic", "share"]}},
                "question_types": {"type": "array", "items": {"type": "string"}},
                "notes": {"type": "string"},
            },
            ["topics"],
        ),
        t_exam_analysis,
        label="Exam analysis",
    ),
    Tool(
        "mock_exam_start",
        "Start a TIMED mock exam in this session (a countdown appears; hints, side questions and feedback are off until it's "
        "submitted). Then, in the same turn, put every question on screen with its points.",
        obj({"title": {"type": "string"}, "minutes": {"type": "integer"}, "questions": {"type": "integer"}, "rules": {"type": "string"}},
            ["minutes"]),
        t_mock_start,
        label="Mock exam",
    ),
]
