"""Tools for the brain (knowledge graph) and for the probe (measuring what the learner knows)."""

from __future__ import annotations

import time

from ..brain import EXTRACT_SCHEMA, import_files, unimported_files
from ..concepts import note_new
from . import Tool, ToolContext, ToolResult, obj
from .learner import answer_no

LEVELS = {"solid": "✅", "partial": "🟡", "gap": "⭕", "untested": "·"}


# --------------------------------------------------------------------- brain
def t_search(args, ctx: ToolContext) -> ToolResult:
    from ..memory import memory_for

    mem = memory_for(ctx.cfg, ctx.brain, ctx.learner, ctx.materials)
    course = None if args.get("scope") == "all" else ctx.session.course
    text = mem.context_for(args["query"], course)
    if not text:
        return ToolResult("Nothing in memory matches yet.", summary="no matches")
    n = text.count("\n- ") + text.count("\n[")
    return ToolResult(text, summary=f"memory: {n} related")


def t_add(args, ctx: ToolContext) -> ToolResult:
    payload = {"propositions": args.get("propositions") or [], "chains": args.get("chains") or []}
    note = note_new(ctx, [c for p in payload["propositions"] for c in p.get("concepts") or []])
    r = ctx.brain.merge(payload, ctx.session.course, {"type": "session", "ref": ctx.session.id})
    msg = f"{len(r['created'])} new, {len(r['reused'])} already known, {len(r['chains'])} chain(s)."
    ids = ", ".join(r["created"] + r["reused"])
    return ToolResult(f"{msg} Node ids: {ids}{note}", summary=f"+{len(r['created'])} to brain", state_changed=True)


def t_link_subjects(args, ctx: ToolContext) -> ToolResult:
    here = args.get("course") or ctx.session.course
    if not here:
        return ToolResult("No subject in this chat: name both subjects.", is_error=True)
    try:
        ctx.brain.link_courses(here, args["other"], args.get("why", ""), remove=bool(args.get("remove")))
    except ValueError as e:
        return ToolResult(str(e), is_error=True)
    if args.get("remove"):
        return ToolResult(f"{here} and {args['other']} are no longer linked.", summary="subjects unlinked", state_changed=True)
    return ToolResult(f"Linked {here} ↔ {args['other']}: memory search in either now also looks at the other.",
                      summary="subjects linked", state_changed=True)


def t_node(args, ctx: ToolContext) -> ToolResult:
    if ":" in args["id"]:  # any memory node: concept:…, session:…, source:…, mis:…
        from ..memory import memory_for

        d = memory_for(ctx.cfg, ctx.brain, ctx.learner, ctx.materials).detail(args["id"])
        if not d:
            return ToolResult("No such memory node.", is_error=True)
        lines = [f"{d['type']}: {d['text']}"] + [f"{k}: " + "; ".join(f"[{x['id']}] {x['label']}" for x in v) for k, v in d["links"].items()]
        return ToolResult("\n".join(lines), summary=d["label"][:40])
    d = ctx.brain.node_detail(args["id"])
    if not d:
        return ToolResult("No such node.", is_error=True)
    lines = [f"[{d['id']}] {d['statement']}", f"kind: {d['kind']} · concepts: {', '.join(d['concepts'])} · courses: {', '.join(d['courses'])}"]
    for b in d["because"]:
        lines.append("because: " + " + ".join(f"[{p['id']}] {p['statement']}" for p in b["premises"]) + (f" ({b['why']})" if b["why"] else ""))
    for l in d["leads_to"]:
        lines.append(f"leads to: [{l['id']}] {l['statement']}")
    lines.append("sources: " + "; ".join(f"{s.get('type')}:{s.get('ref', '')}" for s in d["sources"]))
    return ToolResult("\n".join(lines), summary=d["id"])


def t_import(args, ctx: ToolContext) -> ToolResult:
    course = ctx.materials.resolve(args.get("course", "")) if args.get("course") else ctx.session.course
    if not course:
        return ToolResult("No active course.", is_error=True)
    pending = unimported_files(ctx.brain, ctx.materials, course)
    files = args.get("files") or pending
    if not files:
        return ToolResult("All course files are already in the brain.", summary="up to date")
    files = files[:3]  # keep one tool call short; the UI's import button handles bulk imports
    r = import_files(ctx.llm, ctx.brain, ctx.materials, course, files)
    left = len([f for f in pending if f not in files])
    return ToolResult(
        f"Imported {', '.join(files)}: {r['created']} new propositions, {r['chains']} chains."
        + (f" {left} more file(s) not yet imported." if left else ""),
        summary=f"+{r['created']} from files",
        state_changed=True,
    )


# --------------------------------------------------------------------- probe
def t_begin_probe(args, ctx: ToolContext) -> ToolResult:
    from .interaction_tools import WAYS

    s = ctx.session
    intro = str(args.get("intro") or "").strip()
    if len(intro) < 40:
        return ToolResult("Give an intro: 2-4 plain sentences on what this topic is and why it matters, for someone who has never met it. "
                          "It's shown on the start card, before any question.", is_error=True, summary="needs an intro")
    s.phase, s.assessment = "probe", None
    if s.channel == "phone":  # no cards there
        s.start_card = "phone"
        return ToolResult("Probe phase on. In your message: give the intro, then let them choose: " + " / ".join(w for w, _ in WAYS.values())
                          + ". Wait for their choice.", summary="measuring", state_changed=True)
    qid = f"q{len(s.questions) + 1}"
    opts = [{"id": chr(97 + i), "text": str(t)} for i, t in enumerate([t for t in args.get("focus_options") or [] if str(t).strip()][:5])]
    public = {"id": qid, "kind": "start", "role": "start", "goal": str(args.get("goal") or ""), "prompt": intro, "options": opts,
              "ways": [{"id": k, "text": v[0]} for k, v in WAYS.items()], "thinking": False, "confidence": False, "node": None}
    s.questions[qid] = {**public, "answer": None, "asked": time.time()}
    s.start_card = qid
    return ToolResult("The start card is shown: your intro, what they can focus on, and how to begin (check first, or overview "
                      "first). End your turn now with at most one short line; their choice arrives as the next message.",
                      summary="start card", question=public, state_changed=True)


def t_not_a_lesson(args, ctx: ToolContext) -> ToolResult:
    s = ctx.session
    if s.skill and s.is_lesson(ctx.skills):
        return ToolResult(f"They chose the {s.skill} mode, so this is a lesson: go on with the opening check.", is_error=True)
    if s.start_card or (s.assessment or {}).get("map_due"):
        return ToolResult("A lesson is under way. Answer their side question in a line or two, then carry on with it.", is_error=True)
    s.direct = True
    if s.phase == "probe":
        s.phase = None
        if "plan" not in s.tool_groups:
            s.tool_groups.append("plan")  # the tool list stays as it was: changing it makes the agent read everything again
    return ToolResult("Fine: answer them directly now.", summary=str(args.get("why") or "")[:60], state_changed=True)


def _answers_so_far(s) -> list[str]:
    """The opening questions with what was right and wrong, for the assessment card."""
    from .interaction_tools import right_answer

    ids = list(s.questions)
    ids = ids[ids.index(s.start_card) + 1:] if s.start_card in ids else ids
    asked, out = [s.questions[i] for i in ids if s.questions[i].get("role") == "probe" and s.questions[i].get("answer")], []
    for n, q in enumerate(asked, 1):
        if q.get("verdict"):
            a = q["answer"]
            yours = next((o["text"] for o in q["options"] if o["id"] == str(a.get("choice"))), "") if q["kind"] == "choice" else f"{a.get('number', '')} {q.get('unit') or ''}"
            ok = q["verdict"] == "correct"
            out.append(f"- {'✓' if ok else '✗'} **{n}.** {' '.join(yours.split())}" + ("" if ok else f" → {' '.join(right_answer(q).split())}"))
    return out


def t_probe_done(args, ctx: ToolContext) -> ToolResult:
    s = ctx.session
    strands = args.get("strands") or []
    course = s.course
    note = note_new(ctx, [st.get("concept") for st in strands])
    since = (s.questions.get(s.start_card or "") or {}).get("asked") or 0.0
    for st in strands:
        lvl = st.get("level")
        if not course or lvl == "untested" or not st.get("concept"):
            continue
        outcome = {"solid": "correct", "partial": "partial", "gap": "wrong"}.get(lvl)
        # This sums the check up: answers already saved as they came in aren't new evidence.
        if outcome and not ctx.learner.answered_since(course, st["concept"], s.id, since):
            ctx.learner.record(course, st["concept"], outcome, "probe: " + st.get("evidence", ""), session=s.id, answer=answer_no(s))
    s.assessment = {k: args.get(k) for k in ("goal", "strands", "floor", "ceiling", "start_from")}
    s.assessment["map_due"] = True  # nothing is taught before the map is drawn
    s.phase = "teach"
    lines = [f"**Where you are** · goal: {args.get('goal', '')}"]
    for st in strands:
        lines.append(f"- {LEVELS.get(st.get('level'), '·')} **{st.get('concept', '')}**: {st.get('evidence', '')}")
    if done := _answers_so_far(s):
        lines += ["", "**Your answers**"] + done
    lines.append("")
    if args.get("floor"):
        lines.append(f"**Solid ground:** {args['floor']}  ")
    if args.get("ceiling"):
        lines.append(f"**Edge:** {args['ceiling']}  ")
    if args.get("start_from"):
        lines.append(f"**Starting from:** {args['start_from']}")
    card = "\n".join(lines)
    return ToolResult(
        "Assessment saved and shown to the learner as a card. Now plan. If they're learning a whole subject that has no course map yet, draw that first (course_map_init), agree on the first unit and open it (unit_start). Then draw the lesson map with plan_init from start_from to the goal (mark strands they hold as held), explain the approach, and ask them to confirm." + note,
        summary="assessment",
        card=card,
        state_changed=True,
    )


PROP_ITEM = EXTRACT_SCHEMA["properties"]["propositions"]["items"]
CHAIN_ITEM = EXTRACT_SCHEMA["properties"]["chains"]["items"]

TOOLS = [
    Tool(
        "brain_search",
        "Search the learner's memory graph: facts with their reasoning chains, their mastery of the concepts involved, "
        "misconceptions caught before, past lessons on it, the sources, related deadlines. Retrieval follows links a few steps "
        "out, so it surfaces connected things too. By default it searches this subject and the subjects known to be connected "
        "to it. Use scope 'all' only when the learner asks about their other subjects or wants to connect them.",
        obj(
            {
                "query": {"type": "string"},
                "scope": {"type": "string", "enum": ["all", "course"], "default": "course"},
                "k": {"type": "integer", "default": 10},
            },
            ["query"],
        ),
        t_search,
        label="Searching your brain",
    ),
    Tool(
        "brain_add",
        "Store knowledge in the brain once a teaching step has landed: atomic, self-contained, objective propositions "
        "(define symbols inside the statement; no 'this'/'it'; nothing about the learner) and reasoning chains "
        "(premises jointly ⇒ conclusion, with a one-line why). Premises/conclusions may be your keys (p1…) or existing "
        "node ids (n42…). Link new ideas to existing nodes whenever there is a real reasoning step: that's what makes the "
        "brain a graph and not a list. Duplicates are merged automatically.",
        obj(
            {
                "propositions": {"type": "array", "items": PROP_ITEM},
                "chains": {"type": "array", "items": CHAIN_ITEM},
            },
            ["propositions"],
        ),
        t_add,
        label="Adding to your brain",
    ),
    Tool(
        "link_subjects",
        "Link two subjects so memory search in one also looks at the other (and remove: true to undo). Memory search never "
        "looks at another subject without a known connection, so this is how a connection the learner sees becomes one, e.g. "
        "'Italian builds on my Spanish'. Propose it in a sentence and call it only after the learner agrees.",
        obj(
            {
                "other": {"type": "string", "description": "the other subject's slug"},
                "why": {"type": "string", "description": "one sentence: what connects them"},
                "course": {"type": "string", "description": "this subject's slug (default: the chat's subject)"},
                "remove": {"type": "boolean"},
            },
            ["other"],
        ),
        t_link_subjects,
        label="Linking subjects",
    ),
    Tool(
        "brain_node",
        "Look at one memory node in full: a fact (n12: why it holds, what it leads to, where it came from) or any other "
        "node id from brain_search (concept:…, session:…, source:…).",
        obj({"id": {"type": "string"}}, ["id"]),
        t_node,
        label="Looking in your brain",
    ),
    Tool(
        "brain_import",
        "Read course files (lecture notes, PDFs) into the brain so their knowledge is searchable as a graph. Imports up to "
        "3 not-yet-imported files per call (or the files you list). Mention that the 🧠 button can import everything.",
        obj({"files": {"type": "array", "items": {"type": "string"}}, "course": {"type": "string"}}),
        t_import,
        label="Reading files into your brain",
    ),
    Tool(
        "begin_probe",
        "Start a new learning goal. Shows a start card: your short intro to the topic, what they could focus on, and a menu of how to begin "
        "(quick check / overview first). Always call it before the first opening question. After calling it, END YOUR TURN.",
        obj({
            "goal": {"type": "string", "description": "the topic or goal in a few words; the card's title"},
            "intro": {"type": "string", "description": "2-4 plain sentences for someone new to it: what it is, why it matters, what it lets you do. Leave out the rules and results you are about to ask about. In the lesson's language."},
            "focus_options": {"type": "array", "items": {"type": "string"}, "description": "2-5 concrete things they could want from it, a few words each; they can pick several or write their own"},
        }, ["goal", "intro"]),
        t_begin_probe,
        label="Measuring what you know",
    ),
    Tool(
        "not_a_lesson",
        "Every chat starts as a lesson: opening check, then a plan. Call this first when the learner's message isn't one: a quick factual question, "
        "small talk, something personal, or a given piece of work (homework, a file, a text to fix). Then just answer. Not for a topic they "
        "want explained or taught, however short their message is.",
        obj({"why": {"type": "string", "description": "a few words"}}, ["why"]),
        t_not_a_lesson,
        label="Answering directly",
    ),
    Tool(
        "probe_done",
        "End the probe with an assessment. For each strand the goal depends on: level solid/partial/gap/untested with "
        "the evidence (what their answer showed about their reasoning). floor = what they can reliably reason from; "
        "ceiling = where their reasoning ran out; start_from = where teaching should begin. Shown to the learner as a card.",
        obj(
            {
                "goal": {"type": "string"},
                "strands": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "concept": {"type": "string"},
                            "level": {"type": "string", "enum": list(LEVELS)},
                            "evidence": {"type": "string"},
                        },
                        "required": ["concept", "level"],
                    },
                },
                "floor": {"type": "string"},
                "ceiling": {"type": "string"},
                "start_from": {"type": "string"},
            },
            ["goal", "strands", "start_from"],
        ),
        t_probe_done,
        label="Assessment",
    ),
]

