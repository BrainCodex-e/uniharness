"""Tools that shape the current session: plan, course, skill, parking lot, practice answers, wrap-up."""

from __future__ import annotations

import time
from datetime import datetime

from . import Tool, ToolContext, ToolResult, obj
from .groups import GROUPS
from ..profile import OBSERVATIONS, observe

def t_set_course(args, ctx: ToolContext) -> ToolResult:
    slug = ctx.materials.resolve(args["course"])
    if not slug:
        names = ", ".join(c["slug"] for c in ctx.materials.courses()) or "none yet"
        return ToolResult(f"No course matches '{args['course']}'. Existing: {names}. Use create_course.", is_error=True)
    old = ctx.session.course
    if old == slug:
        return ToolResult(f"Already in {slug}.", summary=slug)
    if ctx.cfg.course_locked() and old:
        name = (ctx.materials.meta(slug) or {}).get("name", slug)
        return ToolResult(
            f"Not switched: the learner locked the course (it stays {old}). If this really belongs in {name}, say so in one "
            f"short line and let them decide: they can pick it from the course menu, or move this session there.",
            summary="course is locked", )
    if old and old not in ("general", slug) and ctx.brain is not None and hasattr(ctx.llm, "structured"):
        import threading

        from ..brain import extract_session, uncovered_session_text

        if len(uncovered_session_text(ctx.session)[0]) >= 200:  # what was taught so far stays filed under the old course
            sess, llm, brain = ctx.session, ctx.llm, ctx.brain
            threading.Thread(target=lambda: extract_session(llm, brain, sess, min_chars=200, course=old), daemon=True).start()
    ctx.session.course = slug
    if old == "general" and slug != "general":  # progress made under General moves with the session
        ctx.learner.move_session(ctx.session.id, old, slug)
        if ctx.brain is not None:
            ctx.brain.retag_session(ctx.session.id, old, slug)
    return ToolResult(f"Active course: {slug}. Its conventions and learner model are now in your context.", summary=slug, state_changed=True)


def t_park(args, ctx: ToolContext) -> ToolResult:
    ctx.session.parked.append({"text": args["text"], "t": datetime.now().strftime("%H:%M"), "done": False})
    return ToolResult("Parked. Mention it at the next natural break.", summary="parked", state_changed=True)


def t_unpark(args, ctx: ToolContext) -> ToolResult:
    i = int(args.get("index", 1)) - 1
    if not 0 <= i < len(ctx.session.parked):
        return ToolResult("No such parked item.", is_error=True)
    item = ctx.session.parked.pop(i)
    return ToolResult(f"Picked up: {item['text']}", summary="unparked", state_changed=True)


def t_commit(args, ctx: ToolContext) -> ToolResult:
    pid = args.get("problem_id") or f"p{len(ctx.session.problems) + 1}"
    ctx.session.problems[pid] = {
        "summary": args.get("summary", ""),
        "answer": args["answer"],
        "verification": args.get("verification", ""),
        "committed_at": time.time(),
        "revealed": False,
    }
    return ToolResult(f"Answer for {pid} committed (hidden from the learner). Now pose the problem.", summary=pid, state_changed=True)


def t_reveal(args, ctx: ToolContext) -> ToolResult:
    p = ctx.session.problems.get(args["problem_id"])
    if not p:
        return ToolResult("Unknown problem id.", is_error=True)
    p["revealed"] = True
    return ToolResult(
        f"Committed answer: {p['answer']}\nVerification: {p['verification']}",
        summary=args["problem_id"],
        state_changed=True,
    )


def t_load_skill(args, ctx: ToolContext) -> ToolResult:
    from ..skills import find_by_command

    s = ctx.skills.get(args["name"]) or find_by_command(ctx.skills, args["name"])
    if not s:
        return ToolResult(f"No skill '{args['name']}'. Available: {', '.join(ctx.skills)}", is_error=True)
    if s.helper:
        ctx.session.add_helper(s.name)
        return ToolResult(f"{s.name} now helps in this session; the lesson goes on as it was. Its instructions:\n\n{s.body}", summary=s.name, state_changed=True)
    ctx.session.lead_with(s.name)
    ctx.session.check_first(ctx.skills)
    return ToolResult(
        f"Switched to {s.name}. Its instructions are now in your system prompt; follow them from your next message.\n\n{s.body}",
        summary=s.name,
        state_changed=True,
    )


def t_end(args, ctx: ToolContext) -> ToolResult:
    ctx.session.ended = True
    observe(ctx.learner, ctx.session, args.get("preferences"), len(ctx.session.messages))
    learned = ""
    if ctx.llm is not None and ctx.brain is not None:
        from ..brain import extract_session

        try:
            r = extract_session(ctx.llm, ctx.brain, ctx.session, min_chars=300)
            if r:
                learned = f" Brain: +{len(r['created'])} propositions, {len(r['chains'])} chains from this session."
        except Exception as e:  # extraction is a bonus; never block the wrap-up
            learned = f" (Brain extraction failed: {e})"
    if ctx.session.course:
        c = ctx.learner.course(ctx.session.course)
        c["sessions"] = (
            c["sessions"]
            + [
                {
                    "date": datetime.now().strftime("%Y-%m-%d"),
                    "session": ctx.session.id,
                    "summary": args["summary"],
                    "next_steps": args.get("next_steps", ""),
                }
            ]
        )[-20:]
        ctx.learner.save()
    if args.get("title"):
        ctx.session.title = args["title"]
    return ToolResult("Session wrapped up and saved. Next session will pick up from here." + learned, summary="saved", state_changed=True)


def t_reset_focus(args, ctx: ToolContext) -> ToolResult:
    ctx.session.reset_focus()
    return ToolResult("Focus timer reset.", summary="timer reset", state_changed=True)


def t_search_chat(args, ctx: ToolContext) -> ToolResult:
    from .. import older
    from ..search import BM25
    from ..turns import render_messages

    lines = render_messages(ctx.session, 0, older.upto(ctx.session), 3000)
    if not lines:
        return ToolResult("The whole conversation is in front of you.", summary="nothing older")
    scores = BM25(lines).scores(args["query"])
    best = sorted(sorted(range(len(lines)), key=lambda i: -scores[i])[:4])
    hits = [lines[i][:3000] for i in best if scores[i] > 0]
    return ToolResult("\n\n---\n\n".join(hits) or "Nothing in the earlier part matches those words. Try others.", summary=f"{len(hits)} found")


def t_more_tools(args, ctx: ToolContext) -> ToolResult:
    asked = args.get("groups") or []
    asked = [asked] if isinstance(asked, str) else [str(g) for g in asked]
    unknown = [g for g in asked if g not in GROUPS]
    want = [g for g in GROUPS if g in asked]
    if not want:
        return ToolResult(f"Unknown tool group(s): {', '.join(unknown) or 'none given'}. Pick from: {', '.join(GROUPS)}.",
                          is_error=True, summary="unknown group")
    if ctx.load_groups is not None:  # the agent decides what's new (already offered groups aren't loaded twice)
        new = ctx.load_groups(want)
    else:
        new = [g for g in want if g not in ctx.session.tool_groups]
        ctx.session.tool_groups.extend(new)
    lines = [f"Loaded {g}: {', '.join(GROUPS[g]['tools'])}." for g in new]
    lines += [f"Already available: {', '.join(g for g in want if g not in new)}."] if len(new) < len(want) else []
    lines += [f"Unknown (ignored): {', '.join(unknown)}."] if unknown else []
    if new:
        lines.append("They stay loaded for this session; use them from your next step.")
    return ToolResult(" ".join(lines), summary=", ".join(new) or "already loaded")


TOOLS = [
    Tool(
        "search_this_chat",
        "Find the exact wording in the earlier part of this conversation, which is no longer in front of you: what the learner wrote, "
        "a derivation, what a tool returned. Use words that would appear in it.",
        obj({"query": {"type": "string"}}, ["query"]),
        t_search_chat,
        label="Looking back in this chat",
    ),
    Tool(
        "more_tools",
        "Load a tool group that isn't in your tool list yet (listed under 'More tools' in your context): "
        f"{', '.join(GROUPS)}. Load before you need it; it stays loaded for the session.",
        obj({"groups": {"type": "array", "items": {"type": "string", "enum": list(GROUPS)}}}, ["groups"]),
        t_more_tools,
        label="Loading tools",
    ),
    Tool("set_course", "Switch the active course.", obj({"course": {"type": "string"}}, ["course"]), t_set_course, label="Switching course"),
    Tool(
        "park_tangent",
        "Park a side question or idea so it isn't lost but doesn't derail the current step.",
        obj({"text": {"type": "string"}}, ["text"]),
        t_park,
        label="Parking that for later",
    ),
    Tool("unpark", "Take a parked item (1-based index) off the parking lot when you address it.", obj({"index": {"type": "integer"}}, ["index"]), t_unpark, label="Picking up parked item"),
    Tool(
        "commit_answer",
        "BEFORE posing any practice/grill problem with a definite answer: solve it, verify with run_python, then commit "
        "the answer here. It is hidden from the learner and can't drift while you give hints. Grade against it.",
        obj(
            {
                "problem_id": {"type": "string"},
                "summary": {"type": "string", "description": "Short label shown in the sidebar, no spoilers"},
                "answer": {"type": "string"},
                "verification": {"type": "string", "description": "How it was verified (numbers from run_python)"},
            },
            ["summary", "answer"],
        ),
        t_commit,
        label="Locking in the answer",
        secret=True,
    ),
    Tool("reveal_answer", "Retrieve a committed answer when concluding a problem.", obj({"problem_id": {"type": "string"}}, ["problem_id"]), t_reveal, label="Revealing answer", secret=True),
    Tool(
        "load_skill",
        "Switch teaching mode (e.g. teach-me, grill-me, practice, verify, exam-plan). Do this when the learner's request "
        "clearly matches a mode, and tell them which mode you switched to.",
        obj({"name": {"type": "string"}}, ["name"]),
        t_load_skill,
        label="Switching mode",
    ),
    Tool(
        "end_session",
        "Wrap up: save a 2–4 sentence summary of what was covered/learned and concrete next steps, so the next session "
        "starts where this one ended. Call when the learner is done or says bye.",
        obj({"preferences": OBSERVATIONS, "summary": {"type": "string"}, "next_steps": {"type": "string"}, "title": {"type": "string"}}, ["summary"]),
        t_end,
        label="Saving where we stopped",
    ),
    Tool("reset_focus_timer", "Reset the focus timer after the learner takes a break.", obj({}), t_reset_focus, label="Timer reset"),
]
