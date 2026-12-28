"""plan_init · plan_focus · plan_mark · plan_confirm · plan_continue"""

from __future__ import annotations

import copy

from ..concepts import note_new
from ..plan import KINDS, OUTCOMES, QTYPES, PlanError, build_plan, describe, focus, node, progress
from . import Tool, ToolContext, ToolResult, obj


def _sync_course(ctx: ToolContext) -> None:
    """Keep the course's active plan in the learner model, so the next session can continue it."""
    s = ctx.session
    if not s.course or not s.plan:
        return
    c = ctx.learner.course(s.course)
    if s.plan.get("completed"):
        c.pop("active_plan", None)
    else:
        c["active_plan"] = {**copy.deepcopy(s.plan), "from_session": s.id}
    ctx.learner.save()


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
    s.plan = plan
    # The map's edges between concepts are durable knowledge about the subject: keep them in memory.
    concept_of = {n["id"]: n["concept"] for n in plan["nodes"] if n.get("concept")}
    for a, b in plan["edges"]:
        if a in concept_of and b in concept_of:
            ctx.brain.link_concepts(concept_of[a], concept_of[b], s.course)
    ctx.brain.save()
    if s.phase == "probe":
        s.phase = "teach"  # drawing the map means measuring is done
    _sync_course(ctx)
    p = progress(plan)
    if not plan["confirmed"]:
        nxt = ("The learner now sees the map beside the chat. In your message: explain the approach in a few sentences "
               "(don't redraw or list the map), then ask them to confirm or change it, and STOP: don't teach until they confirm.")
    else:
        nxt = "Map updated (learner already approved the plan; no need to re-confirm). Carry on teaching."
    return ToolResult(
        f"Plan v{plan['version']} saved: {p['total']} nodes, goal '{plan['goal_id']}'. {nxt}{note}",
        summary=("plan drawn" if first else f"plan redrawn (v{plan['version']})"),
        state_changed=True,
    )


def t_focus(args, ctx: ToolContext) -> ToolResult:
    s = ctx.session
    if not s.plan:
        return ToolResult("No plan yet.", is_error=True)
    try:
        n = focus(s.plan, args["node"], args.get("type", "check"), args.get("outcome"))
    except PlanError as e:
        return ToolResult(str(e), is_error=True, summary="unknown node")
    # Answers on a node with a concept also update the learner model.
    if args.get("outcome") and n["concept"] and s.course:
        ctx.learner.record(s.course, n["concept"], args["outcome"], f"plan node {n['id']}: {args.get('evidence', '')}", session=s.id)
    _sync_course(ctx)
    done = " The goal is reached: congratulate briefly, have them state it in their own words, then offer practice or wrap-up." if s.plan.get("completed") else ""
    p = progress(s.plan)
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
    ap = ctx.learner.course(s.course).get("active_plan")
    if not ap:
        return ToolResult("No unfinished plan for this course.", is_error=True)
    s.plan = {k: v for k, v in copy.deepcopy(ap).items() if k != "from_session"}
    s.plan["confirmed"] = True
    s.phase = "teach"  # they were measured when this plan was made
    (s.assessment or {}).pop("map_due", None)
    p = progress(s.plan)
    return ToolResult(
        f"Continuing plan '{s.plan['goal']}' ({p['done']}/{p['total']} covered, last at {s.plan.get('current') or 'the start'}). "
        "Start with a quick review question on where you stopped (plan_focus type review), then go on.\n\n" + describe(s.plan),
        summary="plan continued",
        state_changed=True,
    )


NODE = {
    "type": "object",
    "properties": {
        "id": {"type": "string", "description": "permanent slug: lowercase a-z 0-9 - _ (e.g. pdf-of-sum)"},
        "title": {"type": "string", "description": "short label shown on the map"},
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
        "Draw (or redraw) the learning plan as a dependency MAP the learner sees live beside the chat. Nodes are structural "
        "landmarks: foundations (unconditional truths, taken as given) at the bottom, major stations, and exactly one goal. "
        "Edges {from, to} mean 'from must be understood before to'. Minimal tree: nothing the learner holds is re-taught "
        "(mark those held), nothing off the path to the goal. Redraw whenever teaching shows the map was wrong: same ids keep "
        "their history. The first time, present the approach in prose and ask the learner to confirm before teaching.",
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
        "Tag the map with where the lesson is. Call when you ask a question about a node (type predict before teaching it, "
        "check after), and again with the outcome once the learner answers. This moves 'you are here' on the map. Stay on "
        "a node as long as it needs; move on by asking about the next one.",
        obj(
            {
                "node": {"type": "string"},
                "type": {"type": "string", "enum": list(QTYPES)},
                "outcome": {"type": "string", "enum": list(OUTCOMES), "description": "only after the learner answered"},
                "evidence": {"type": "string"},
            },
            ["node", "type"],
        ),
        t_focus,
        label="Moving on the map",
    ),
    Tool(
        "plan_mark",
        "Mark a node as already held by the learner (they showed it, so skip it) or back to 'to learn'.",
        obj({"node": {"type": "string"}, "held": {"type": "boolean", "default": True}}, ["node"]),
        t_mark,
        label="Updating the map",
    ),
    Tool("plan_confirm", "The learner approved the plan: call this, then start teaching.", obj({}), t_confirm, label="Plan approved"),
    Tool(
        "plan_continue",
        "Continue the unfinished plan from this course's previous session (shown in your context when one exists).",
        obj({}),
        t_continue,
        label="Continuing your plan",
    ),
]
