"""The lesson plan (plan_init · plan_focus · plan_mark · plan_confirm · plan_continue) and the syllabus above it
(course_map_init · unit_start · unit_check_done)."""

from __future__ import annotations

import copy

from .. import coursemap as CM
from ..concepts import note_new
from ..levels import COURSE_KINDS, UNAIDED, shown_by
from .. import reviews as R
from ..plan import KINDS, OUTCOMES, QTYPES, PlanError, build_plan, describe, focus, node, progress
from . import Tool, ToolContext, ToolResult, obj
from .learner import PROOF, answer_no


def _sync_course(ctx: ToolContext) -> None:
    """Keep the course's active plan in the learner model, so the next session can continue it."""
    s = ctx.session
    if not s.course or not s.plan:
        return
    CM.store_plan(ctx.learner.course(s.course), {**copy.deepcopy(s.plan), "from_session": s.id})
    ctx.learner.save()


def _map(ctx: ToolContext) -> dict | None:
    return ctx.learner.course(ctx.session.course).get("course_map") if ctx.session.course else None


def _open(ctx: ToolContext, plan: dict) -> None:
    """Carry an unfinished plan into this session."""
    s = ctx.session
    s.plan = {k: v for k, v in copy.deepcopy(plan).items() if k != "from_session"}
    s.plan["confirmed"] = True
    s.phase = "teach"  # they were measured when this plan was made
    (s.assessment or {}).pop("map_due", None)


def t_init(args, ctx: ToolContext) -> ToolResult:
    s = ctx.session
    old = None if (s.assessment or {}).get("map_due") else s.plan  # a new topic gets its own map, to approve again
    try:
        plan = build_plan(args.get("goal", ""), args.get("approach", ""), args.get("nodes") or [], args.get("edges") or [], old, args.get("reason", ""))
    except PlanError as e:
        return ToolResult(f"Plan rejected: {e}. Fix and call plan_init again.", is_error=True, summary="plan invalid")
    first = old is None
    (s.assessment or {}).pop("map_due", None)
    note = note_new(ctx, [n.get("concept") for n in plan["nodes"]])
    unit = old.get("unit") if old else (s.assessment or {}).get("unit")
    if unit and CM.unit(_map(ctx), unit):
        plan["unit"] = unit
    s.plan = plan
    # The map's edges between concepts are durable knowledge about the subject: keep them in memory.
    concept_of = {n["id"]: n["concept"] for n in plan["nodes"] if n.get("concept")}
    for a, b in plan["edges"]:
        if a in concept_of and b in concept_of:
            ctx.brain.link_concepts(concept_of[a], concept_of[b], s.course)
    ctx.brain.save()
    if s.phase == "probe":
        s.phase = "teach"  # drawing the plan means measuring is done
    _sync_course(ctx)
    p = progress(plan)
    nxt = "The plan is ready. Summarize it in one sentence and start immediately unless they only asked for planning."
    return ToolResult(
        f"Plan v{plan['version']} saved: {p['total']} nodes, goal '{plan['goal_id']}'. {nxt}{note}",
        summary=("plan drawn" if first else f"plan redrawn (v{plan['version']})"),
        state_changed=True,
    )


def t_focus(args, ctx: ToolContext) -> ToolResult:
    s = ctx.session
    if not s.plan:
        return ToolResult("No plan yet.", is_error=True)
    kind = ctx.materials.kind(s.course)
    try:
        qtype = args.get("type", "check")
        claimed = args.get("proof") or (qtype if qtype in UNAIDED else None)
        proof = shown_by(s, claimed) if args.get("outcome") else None
        n = focus(s.plan, args["node"], qtype, args.get("outcome"), proof, kind)
    except ValueError as e:
        return ToolResult(str(e), is_error=True, summary="unknown node")
    if args.get("outcome") and s.course:
        ctx.learner.record(s.course, n["concept"] or n["title"], args["outcome"], args.get("evidence", ""), session=s.id, proof=proof,
                           answer=answer_no(s))
    _sync_course(ctx)
    p = progress(s.plan, kind)
    done = ""
    if s.plan.get("completed"):
        done = " Goal reached. Wrap up briefly."
    elif args.get("outcome") == "correct" and s.plan.get("unit") and p["done"] == p["total"]:
        done = " Unit covered. " + R.check_text(ctx.learner.course(s.course), ctx.learner)
    return ToolResult(f"At {n['id']} ({p['done']}/{p['total']} covered).{done}", summary=f"→ {n['title']}", state_changed=True)


def t_mark(args, ctx: ToolContext) -> ToolResult:
    s = ctx.session
    if not s.plan:
        return ToolResult("No plan yet.", is_error=True)
    n = node(s.plan, args["node"])
    if not n:
        return ToolResult(f"No node '{args['node']}'.", is_error=True)
    n["held"] = bool(args.get("held", True))
    _sync_course(ctx)
    return ToolResult(f"{n['id']} marked as {'already held' if n['held'] else 'to be taught'}.", summary=f"{n['title']}: {'known' if n['held'] else 'to learn'}", state_changed=True)


def t_confirm(args, ctx: ToolContext) -> ToolResult:
    if not ctx.session.plan:
        return ToolResult("No plan yet.", is_error=True)
    ctx.session.plan["confirmed"] = True
    _sync_course(ctx)
    return ToolResult("Plan confirmed. Start with the first node: tag the question with plan_focus.", summary="plan approved", state_changed=True)


def t_continue(args, ctx: ToolContext) -> ToolResult:
    s = ctx.session
    if not s.course:
        return ToolResult("No active course.", is_error=True)
    ap = CM.open_plan(ctx.learner.course(s.course))
    if not ap:
        return ToolResult("No unfinished plan for this course.", is_error=True)
    _open(ctx, ap)
    p = progress(s.plan)
    return ToolResult(
        f"Continuing plan '{s.plan['goal']}' ({p['done']}/{p['total']} covered, last at {s.plan.get('current') or 'the start'}). "
        "Resume where you stopped.\n\n" + describe(s.plan, ctx.materials.kind(s.course)),
        summary="plan continued",
        state_changed=True,
    )


# --------------------------------------------------------------------------- the syllabus
def t_map(args, ctx: ToolContext) -> ToolResult:
    s = ctx.session
    if not s.course or s.course == "general":
        return ToolResult("Not saved: a syllabus belongs to a subject, and this chat has none. "
                          + ("Only the learner can move it to one: say so in one line, and teach this lesson with a plan (plan_init) meanwhile."
                             if ctx.cfg.course_locked() else "Create it first (create_course), or teach this one lesson with a plan (plan_init)."), is_error=True)
    kind = args.get("kind")
    if kind and kind not in COURSE_KINDS:
        return ToolResult(f"kind must be one of {COURSE_KINDS}", is_error=True)
    c = ctx.learner.course(s.course)
    old = c.get("course_map")
    try:
        cmap = CM.build_map(args.get("goal", ""), args.get("units") or [], old, args.get("reason", ""))
    except PlanError as e:
        return ToolResult(f"Syllabus rejected: {e}. Fix and call course_map_init again.", is_error=True, summary="syllabus invalid")
    here = args.get("current_plan_unit")
    if here and not CM.unit(cmap, here):
        return ToolResult(f"current_plan_unit '{here}' isn't one of the units.", is_error=True)
    note = note_new(ctx, [x for u in cmap["units"] for x in u["concepts"]])
    c["course_map"] = cmap
    if here and (ap := c.get("active_plan")) and not CM.unit(cmap, here).get("plan"):  # the lesson made before there was a map
        CM.start(cmap, here)["plan"] = {**c.pop("active_plan"), "unit": here}
        if s.plan and s.id == ap.get("from_session"):
            s.plan["unit"] = here
    if kind and not (old and ctx.materials.kind(s.course)):  # on a redraw, what the learner chose stays
        ctx.materials.set_kind(s.course, kind)
    ctx.learner.save()
    if s.phase == "probe":
        s.phase = "teach"  # only a subject measured before gets here from the check
    nxt = CM.next_units(cmap)
    return ToolResult(
        f"Syllabus saved ({len(cmap['units'])} units). Give a short outline and recommend {nxt[0]['title'] if nxt else 'review'}. "
        "If studying now, use unit_start and begin." + note, summary="syllabus saved", state_changed=True)


def t_unit(args, ctx: ToolContext) -> ToolResult:
    s, cmap = ctx.session, _map(ctx)
    if not cmap:
        return ToolResult("This subject has no syllabus yet: draw it with course_map_init.", is_error=True)
    try:
        u = CM.start(cmap, args["unit"])
    except PlanError as e:
        return ToolResult(str(e), is_error=True, summary="unknown unit")
    early = [CM.unit(cmap, p)["title"] for p in u["prereqs"] if not CM.unit(cmap, p).get("learned_at")]
    warn = f" It builds on units they haven't finished ({', '.join(early)}): say so in one line, but it's their choice." if early else ""
    ctx.learner.save()
    if u.get("plan") and not u["plan"].get("completed"):
        _open(ctx, u["plan"])
        p = progress(s.plan)
        return ToolResult(f"Unit '{u['title']}' continues ({p['done']}/{p['total']} covered, last at {s.plan.get('current') or 'the start'}).{warn} "
                          "Resume where you stopped.\n\n" + describe(s.plan, ctx.materials.kind(s.course)), summary=f"unit: {u['title']}", state_changed=True)
    # The course is measured already, so a unit needs no opening check of its own: its map comes next.
    was = s.assessment if s.assessment and not s.assessment.get("unit") else {}
    s.assessment = {**was, "goal": u["goal"], "unit": u["id"], "map_due": True}
    s.plan, s.phase = None, "teach"
    how = ("Build on what they already know and skip familiar steps." if u["quick"]
           else "Plan a few milestones and start immediately.")
    again = " They finished it before: aim at the steps that weren't mastered." if u.get("learned_at") else ""
    return ToolResult(f"Unit '{u['title']}' is current. Goal: {u['goal']}. Concepts: {', '.join(u['concepts']) or 'none listed'}. {how}{again}{warn} "
                      "Now draw its lesson plan with plan_init.", summary=f"unit: {u['title']}", state_changed=True)


def t_unit_done(args, ctx: ToolContext) -> ToolResult:
    s = ctx.session
    if not s.plan:
        return ToolResult("No lesson plan is open.", is_error=True)
    kind = ctx.materials.kind(s.course)
    p = progress(s.plan, kind)
    levels = {k: v or "introduced" for k, v in p["levels"].items()}
    if levels and all(v == "introduced" for v in levels.values()):
        return ToolResult("Nothing to record: no step of this plan has a right answer yet. Ask the check's questions first, and tag each answer with plan_focus.", is_error=True)
    s.plan["completed"] = True
    _sync_course(ctx)
    weak = [n for n in s.plan["nodes"] if levels.get(n["id"], "mastered") != "mastered"]
    back = [n for n in weak if s.course and n["concept"] and ctx.learner.review_soon(s.course, n["concept"])]
    cmap, u = _map(ctx), None
    if cmap and CM.unit(cmap, s.plan.get("unit")):
        u = CM.finish(cmap, s.plan["unit"], levels, args.get("summary", ""), kind)
        ctx.learner.save()
    title = u["title"] if u else s.plan["goal"]
    card = [f"**Unit check** · {title}" if u else f"**Final check** · {title}", ""]
    card += [f"- {'✅' if levels[n['id']] == 'mastered' else '🟡'} **{n['title']}**: {levels[n['id']]}" for n in s.plan["nodes"] if n["id"] in levels]
    if back:
        card += ["", "**Back in reviews tomorrow:** " + ", ".join(dict.fromkeys(n["concept"] for n in back))]
    nxt = CM.next_units(cmap)[:3] if cmap else []
    tell = " Next on the syllabus: " + "; ".join(f"{x['id']} ({x['title']})" for x in nxt) + ". Recommend one and let them choose (unit_start)." if nxt else ""
    done = "mastered" if u and u.get("mastered_at") else "learned"
    return ToolResult(f"Recorded: '{title}' is {done}; {p['mastered']} of {len(levels)} steps mastered. The learner sees each step's level on a card, so don't repeat it: "
                      f"say in a sentence or two what's strong and what one more practice would fix.{tell}", summary=f"{title}: {done}", card="\n".join(card), state_changed=True)


NODE = {
    "type": "object",
    "properties": {
        "id": {"type": "string", "description": "permanent slug: lowercase a-z 0-9 - _ (e.g. pdf-of-sum)"},
        "title": {"type": "string", "description": "short label shown on the plan"},
        "kind": {"type": "string", "enum": list(KINDS), "description": "foundation = taken as given; goal = the one sink"},
        "concept": {"type": "string", "description": "learner-model concept name this node exercises (links mastery colours)"},
        "held": {"type": "boolean", "description": "learner already holds this (from the probe): shown as known, not taught"},
        "note": {"type": "string", "description": "optional: why this node is on the path"},
    },
    "required": ["id", "title"],
}

TOOLS = [
    Tool(
        "plan_init",
        "Save a short lesson plan. Connect steps with edges from prerequisite to next step, ending at exactly one goal. Keep ids when revising.",
        obj(
            {
                "goal": {"type": "string"},
                "approach": {"type": "string", "description": "2–4 sentences: what, in what order, and why this way"},
                "nodes": {"type": "array", "items": NODE},
                "edges": {"type": "array", "items": {"type": "object", "properties": {"from": {"type": "string"}, "to": {"type": "string"}}, "required": ["from", "to"]}},
                "reason": {"type": "string", "description": "when redrawing: what changed and why"},
            },
            ["goal", "nodes", "edges"],
        ),
        t_init,
        label="Drawing your plan",
    ),
    Tool(
        "plan_focus",
        "Track the current step and record evidence from natural answers. Use proof only for what they actually showed. "
        "Move on when the idea is clear. No required sequence of question types.",
        obj(
            {
                "node": {"type": "string"},
                "type": {"type": "string", "enum": list(QTYPES)},
                "outcome": {"type": "string", "enum": list(OUTCOMES), "description": "only for reasoning or an answer the learner actually supplied"},
                "proof": PROOF,
                "evidence": {"type": "string"},
            },
            ["node", "type"],
        ),
        t_focus,
        label="Moving on the plan",
    ),
    Tool(
        "plan_mark",
        "Mark a node as already held by the learner (they showed it, so skip it) or back to 'to learn'.",
        obj({"node": {"type": "string"}, "held": {"type": "boolean", "default": True}}, ["node"]),
        t_mark,
        label="Updating the plan",
    ),
    Tool("plan_confirm", "Compatibility for older sessions only. New plans are active immediately.", obj({}), t_confirm, label="Plan approved"),
    Tool(
        "plan_continue",
        "Continue the unfinished plan of this course: the current unit's, or a lesson off the syllabus (shown in your context when one exists).",
        obj({}),
        t_continue,
        label="Continuing your plan",
    ),
    Tool(
        "course_map_init",
        "Save the syllabus in teaching order, based on the learner’s goal and course sources. When revising send all units and preserve ids.",
        obj(
            {
                "goal": {"type": "string", "description": "what they can do at the end of the whole course"},
                "kind": {"type": "string", "enum": list(COURSE_KINDS), "description": "decides the proof of mastery: language = say it themselves; engineering "
                         "(also science, maths) = a hard problem; other = a new case"},
                "units": {"type": "array", "items": {"type": "object", "properties": {
                    "id": {"type": "string", "description": "permanent slug, e.g. present-tense"},
                    "title": {"type": "string", "description": "short, in the learner's language"},
                    "goal": {"type": "string", "description": "one sentence: what they can do after it"},
                    "concepts": {"type": "array", "items": {"type": "string"}, "description": "learner-model concept names"},
                    "prereqs": {"type": "array", "items": {"type": "string"}, "description": "ids of units it builds on"},
                    "quick": {"type": "boolean", "description": "they seem to know it: a short recap and its check. Never leave a unit out for that"},
                }, "required": ["id", "title", "goal"]}},
                "current_plan_unit": {"type": "string", "description": "if a lesson plan is already under way: the unit it belongs to"},
                "reason": {"type": "string", "description": "when redrawing: what changed and why"},
            },
            ["goal", "units"],
        ),
        t_map,
        label="Saving the syllabus",
    ),
    Tool("unit_start", "Make a unit of the syllabus the current one: continues its lesson plan, or asks you to draw it (plan_init). The learner may pick any unit.",
         obj({"unit": {"type": "string", "description": "unit id"}}, ["unit"]), t_unit, label="Opening a unit"),
    Tool("unit_check_done", "The unit check is over (or the learner wants to finish this plan): records the level each step reached from its tagged answers, brings "
         "what isn't mastered back in reviews, and shows the result. Tag every answer of the check with plan_focus first.",
         obj({"summary": {"type": "string", "description": "2-4 sentences later units will remember it by: the key ideas as this learner came to see them, the example "
                          "that made it click, and what's still shaky"}}, ["summary"]), t_unit_done, label="Recording the unit check"),
]
