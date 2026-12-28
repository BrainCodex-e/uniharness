"""career_roadmap · career_update"""

from __future__ import annotations

from ..career import MILESTONE_STATUS, PRIORITY, SKILL_STATUS, STAGES, CareerError, build_roadmap, describe, markdown, update
from . import Tool, ToolContext, ToolResult, obj


def _save_note(ctx: ToolContext, road: dict) -> None:
    p = ctx.materials.root / ctx.session.course / "notes" / "career-roadmap.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(f"# Career roadmap\n\n{markdown(road)}\n", encoding="utf-8")


def t_roadmap(args, ctx: ToolContext) -> ToolResult:
    s = ctx.session
    if s.course == "general" and ctx.cfg.course_locked():  # only the learner moves a chat to another subject
        return ToolResult("Not saved: a roadmap is kept in the job's own subject, and only the learner can move this chat there. Create it if it doesn't exist "
                          "(create_course, e.g. 'Junior Data Engineer'), show them the roadmap in a few lines, and end your turn by asking them to pick that "
                          "subject in the Subject menu at the top of the sidebar and tell you when it's done. Then call career_roadmap again. Don't teach before that.",
                          is_error=True, summary="pick the job's subject first")
    if not s.course or s.course == "general":
        return ToolResult("No course for this job yet. Create one for this job first (create_course, e.g. 'Junior Data Engineer'), then save the roadmap.",
                          is_error=True)
    c = ctx.learner.course(s.course)
    old = c.get("career")
    try:
        road = build_roadmap(args, old)
    except CareerError as e:
        return ToolResult(f"Roadmap rejected: {e}. Fix and call career_roadmap again.", is_error=True, summary="roadmap invalid")
    if args.get("posting"):
        p = ctx.materials.root / s.course / "materials" / "job-posting.md"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f"# Job posting: {road['role']}\n\n{str(args['posting'])[:20000]}\n", encoding="utf-8")
    c["career"] = road
    ctx.learner.save()
    _save_note(ctx, road)
    first = old is None
    return ToolResult(
        ("Roadmap saved" if first else f"Roadmap updated (v{road['version']})") + " and kept in notes/career-roadmap.md. "
        + ("Show the learner the order and why in a few lines, and ask them to confirm or change it before teaching." if first else "")
        + "\n\n" + describe(road),
        summary="roadmap saved" if first else "roadmap updated",
        card=markdown(road) if first else "",
        state_changed=True,
    )


def t_update(args, ctx: ToolContext) -> ToolResult:
    s = ctx.session
    road = ctx.learner.course(s.course).get("career") if s.course else None
    if not road:
        return ToolResult("No career roadmap in this course yet: save one with career_roadmap.", is_error=True)
    try:
        what = update(road, args.get("skill"), args.get("status"), args.get("milestone"), args.get("stage"))
    except CareerError as e:
        return ToolResult(str(e), is_error=True)
    ctx.learner.save()
    _save_note(ctx, road)
    return ToolResult(f"{what}.\n\n{describe(road)}", summary=what, state_changed=True)


SKILL = {
    "type": "object",
    "properties": {
        "id": {"type": "string", "description": "permanent slug, e.g. sql-joins"},
        "name": {"type": "string"},
        "priority": {"type": "string", "enum": list(PRIORITY), "description": "must = required by the posting, nice = a plus"},
        "level": {"type": "string", "description": "what the job concretely needs, e.g. 'write window queries over 10M rows'"},
        "evidence": {"type": "string", "description": "the posting's words that ask for it"},
        "concept": {"type": "string", "description": "learner-model concept name it maps to"},
        "status": {"type": "string", "enum": list(SKILL_STATUS), "description": "held = they already have it (shown by the probe)"},
    },
    "required": ["name"],
}
MILESTONE = {
    "type": "object",
    "properties": {
        "id": {"type": "string"},
        "title": {"type": "string"},
        "skills": {"type": "array", "items": {"type": "string"}, "description": "skill ids this milestone shows off"},
        "done_when": {"type": "string", "description": "a checkable finish line"},
        "status": {"type": "string", "enum": list(MILESTONE_STATUS)},
    },
    "required": ["title"],
}

TOOLS = [
    Tool(
        "career_roadmap",
        "Save (or re-save) the course's career roadmap: the target job, the skills its posting asks for in learning order, and "
        "later the capstone project with milestones. Ids already saved keep their status. Pass the posting's text once, as "
        "`posting`, to keep it in the course materials. The roadmap is shown to you every session of this course.",
        obj(
            {
                "role": {"type": "string"},
                "company": {"type": "string"},
                "source": {"type": "string", "description": "posting URL, or where it came from"},
                "posting": {"type": "string", "description": "the full posting text (first save only)"},
                "hours_per_week": {"type": "number"},
                "target_date": {"type": "string", "description": "YYYY-MM-DD, when they want to apply"},
                "skills": {"type": "array", "items": SKILL},
                "order": {"type": "array", "items": {"type": "string"}, "description": "skill ids in learning order (prerequisites first)"},
                "project": {"type": "object", "properties": {"title": {"type": "string"}, "pitch": {"type": "string"},
                                                              "milestones": {"type": "array", "items": MILESTONE}}},
                "stage": {"type": "string", "enum": list(STAGES)},
            },
            ["role", "skills"],
        ),
        t_roadmap,
        label="Saving your career roadmap",
    ),
    Tool(
        "career_update",
        "Move one thing on the career roadmap: a skill's status (after evidence, not on a promise), a capstone milestone's "
        "status, and/or the stage (skills → project → prep → done).",
        obj(
            {
                "skill": {"type": "string"},
                "milestone": {"type": "string"},
                "status": {"type": "string", "description": f"skill: {', '.join(SKILL_STATUS)}; milestone: {', '.join(MILESTONE_STATUS)}"},
                "stage": {"type": "string", "enum": list(STAGES)},
            },
        ),
        t_update,
        label="Updating your roadmap",
    ),
]
