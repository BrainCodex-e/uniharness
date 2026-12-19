"""Presentation tools: build a deck from a structured spec, edit it, read it back."""

from __future__ import annotations

import json

from .. import deck as D
from . import Tool, ToolContext, ToolResult, obj

SLIDE = {
    "type": "object",
    "description": (
        "One slide. layout + its fields; every slide (except title/section/quote) gets notes. Inline **bold**, *italic*, $LaTeX$ "
        "work in all text. Layouts: "
        "title {kicker, title, subtitle, date} · section {title, subtitle, number} · "
        "bullets {title, points[≤5, 'Label: detail' reads well], visual?: {equation | stat:{value,label} | icon (emoji) | image, caption}} · "
        "cards {title, cards[2-6]:{icon emoji, title, text}} · stats {title, stats[2-4]:{value, label}, takeaway} · "
        "equation {title, equation (LaTeX), explanation, terms[≤5]:{symbol (LaTeX), meaning}} · "
        "compare {title, left:{heading, points}, right:{heading, points}} · steps {title, steps[3-5]:{title, text, icon?}} · "
        "image {title, image, caption, points?} · chart {title, chart:{type bar|hbar|line|pie, labels, series[{name, values}], unit, y_label}, takeaway} · "
        "table {title, header, rows[≤10], caption} · code {title, code (≤15 lines), caption} · quote {quote, by} · "
        "closing {title, points[≤4] (takeaways/next steps), contact}. "
        "image values: a URL from run_python/draw_optics output (/files/<session>/<name>.png) or materials:<course>/<file>."
    ),
    "properties": {"layout": {"type": "string", "enum": D.LAYOUTS}, "title": {"type": "string"}, "notes": {"type": "string"}},
    "required": ["layout"],
    "additionalProperties": True,
}
THEME = {
    "description": f"A palette name ({', '.join(D.PALETTES)}) or {{primary, secondary, accent (hex), fonts: classic|clean|arial|bookish|school}}. "
                   "Pick colours that fit THIS topic; primary dominates (title/closing backgrounds).",
    "anyOf": [{"type": "string"}, {"type": "object", "additionalProperties": True}],
}


def _summary(did: str, spec: dict) -> tuple[str, str]:
    pl = D.plan(spec)
    lines = [f"Deck '{spec.get('title', '')}' (id {did}): {len(spec.get('slides') or [])} slides, about {D.estimate_minutes(spec):g} min"
             + (f" for a {spec['minutes']}-min talk" if spec.get("minutes") else "") + "."]
    for i, s in enumerate(spec.get("slides") or [], 1):
        lines.append(f"  {i}. [{s.get('layout')}] {s.get('title') or s.get('quote', '')[:50]}")
    if pl["issues"]:
        lines.append("FIX BEFORE HANDING OVER (edit_slides):\n" + "\n".join("  - " + x for x in pl["issues"]))
    else:
        lines.append("Checks passed: everything fits, notes present, timing OK.")
    card = (f"**🎞 {spec.get('title', 'Slides')}** · {len(spec.get('slides') or [])} slides · ~{round(D.estimate_minutes(spec))} min\n\n"
            f"[▶ Open the slides](/deck/{did}) · [⤓ PowerPoint](/api/decks/{did}/pptx)"
            + (f"\n\n⚠ {len(pl['issues'])} thing(s) still to fix" if pl["issues"] else ""))
    return "\n".join(lines), card


def _decks(ctx: ToolContext) -> D.Decks:
    return D.Decks(ctx.cfg.data_dir / "decks")


def t_make(args, ctx: ToolContext) -> ToolResult:
    spec = {k: v for k, v in args.items() if k in ("title", "author", "date", "minutes", "theme", "slides", "audience")}
    if not spec.get("slides"):
        return ToolResult("A deck needs slides.", is_error=True)
    spec["course"] = ctx.session.course
    spec["session"] = ctx.session.id
    did = _decks(ctx).create(spec)
    text, card = _summary(did, spec)
    return ToolResult(text, summary=f"{len(spec['slides'])} slides", card=card)


def t_edit(args, ctx: ToolContext) -> ToolResult:
    dk = _decks(ctx)
    did = args.get("deck") or ""
    spec = dk.get(did)
    if spec is None:
        have = ", ".join(f"{d['id']} ({d['title']})" for d in dk.list()[:8]) or "none"
        return ToolResult(f"No deck '{did}'. Decks: {have}", is_error=True)
    try:
        D.apply_ops(spec, args)
    except (KeyError, IndexError, ValueError, TypeError) as e:
        return ToolResult(f"Couldn't apply that edit: {e}", is_error=True)
    dk.save(did, spec)
    text, card = _summary(did, spec)
    return ToolResult(text, summary="slides updated", card=card if args.get("show") else "")


def t_read(args, ctx: ToolContext) -> ToolResult:
    dk = _decks(ctx)
    did = args.get("deck")
    if not did:
        ds = dk.list()
        return ToolResult("Decks:\n" + "\n".join(f"- {d['id']}: {d['title']} ({d['slides']} slides)" for d in ds) if ds else "No decks yet.")
    spec = dk.get(did)
    if spec is None:
        return ToolResult(f"No deck '{did}'.", is_error=True)
    slim = {k: v for k, v in spec.items() if k not in ("created", "updated", "session")}
    return ToolResult(json.dumps(slim, ensure_ascii=False, indent=1)[:30000], summary=spec.get("title", did))


TOOLS = [
    Tool(
        "make_slides",
        "Build a presentation the learner will give (opens in the app with presenter view; downloads as PowerPoint and PDF). "
        "Only after the outline is agreed (see the presentation method). One message per slide, titles that state the point "
        "('Ours wins at every number of talkers', not 'Results'), a visual on every slide, varied layouts, speaker notes on "
        "every content slide written as what they'll actually say. The result lists anything that doesn't fit or is missing: "
        "fix it with edit_slides before handing over.",
        obj({"title": {"type": "string"}, "author": {"type": "string"}, "date": {"type": "string"},
             "minutes": {"type": "number", "description": "talk length; slides are checked against it (~1.75 min per content slide)"},
             "audience": {"type": "string"}, "theme": THEME, "slides": {"type": "array", "items": SLIDE}}, ["title", "slides"]),
        t_make,
        label="Building slides",
    ),
    Tool(
        "edit_slides",
        "Change a deck (slides numbered from 1): replace [{slide, content}], insert [{before, content}], delete [n], "
        "move [{from, to}], edit [{path, value}] for one field (paths like slides.3.points.1 count from 0), or set title / "
        "minutes / theme. The learner may have edited text in the viewer: read_slides first if unsure. show: true re-posts the "
        "deck card.",
        obj({"deck": {"type": "string"},
             "replace": {"type": "array", "items": {"type": "object", "properties": {"slide": {"type": "integer"}, "content": SLIDE}}},
             "insert": {"type": "array", "items": {"type": "object", "properties": {"before": {"type": "integer"}, "content": SLIDE}}},
             "delete": {"type": "array", "items": {"type": "integer"}},
             "move": {"type": "array", "items": {"type": "object", "properties": {"from": {"type": "integer"}, "to": {"type": "integer"}}}},
             "edit": {"type": "array", "items": {"type": "object", "properties": {"path": {"type": "string"}, "value": {}}}},
             "title": {"type": "string"}, "minutes": {"type": "number"}, "theme": THEME, "show": {"type": "boolean"}}, ["deck"]),
        t_edit,
        label="Editing slides",
    ),
    Tool(
        "read_slides",
        "List the learner's decks, or read one deck's full spec (including their own edits and speaker notes).",
        obj({"deck": {"type": "string"}}),
        t_read,
        label="Reading slides",
    ),
]
