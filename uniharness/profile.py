"""Your learner profile: how you like to be taught. Lives in data/profile.yaml — edit it freely."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import yaml

DEFAULT_PROFILE = """\
# How UniHarness should teach you. Edit anything; changes apply on your next message.

name: ""              # what the tutor should call you
degree: ""            # e.g. Biology, Law, Electrical engineering

# Language for chat: auto (answer in the language I write in), English, or Hebrew.
# Math, equations and code always stay in English/LaTeX; the app lays Hebrew out right-to-left.
language: auto

# How explanations should feel.
style:
  first_principles: true        # derive things from what I already know, don't just state them
  follow_lecturer_notation: true # use each course's conventions.md over textbook defaults
  intuition_before_formalism: true
  verify_numerically: true      # check answers with Python before claiming them

# Attention-friendly teaching: short chunks, clear next steps. Turn any of these off if they annoy you.
attention:
  enabled: true
  chunk_words: 120              # max words of new material per turn
  one_question_at_a_time: true
  tldr_first: true              # one-line gist before any longer explanation
  breadcrumbs: true             # tiny "where we are" line on longer sessions
  park_tangents: true           # park side-questions instead of derailing
  break_every_minutes: 25       # suggest a short break after this much focus
  quick_wins: true              # start sessions with something easy to build momentum
  no_walls_of_text: true

# Anything else the agent should know about you. Free text.
# Example: I learn best from worked examples and diagrams. Keep derivations short.
about_me: ""
"""


def load_profile(path: Path) -> dict:
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(DEFAULT_PROFILE, encoding="utf-8")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        return {"_error": f"profile.yaml has a syntax error, using defaults: {e}", **yaml.safe_load(DEFAULT_PROFILE)}
    return data


def attention_settings(p: dict) -> dict:
    """The attention-friendly options (older profiles call this section `adhd`)."""
    return p.get("attention") or p.get("adhd") or {}


def render_profile(p: dict) -> str:
    """Turn the profile into instructions for the system prompt."""
    lines = ["# The learner"]
    if p.get("_error"):
        lines.append(f"(Note: {p['_error']})")
    lines.append(f"Name: {p.get('name') or 'the student'}. Studying: {p.get('degree') or 'university courses'}.")
    lang = str(p.get("language", "auto")).strip()
    if lang.lower() in ("auto", "follow", "same", ""):
        lines.append("Reply in the language the learner writes in (Hebrew or English). Equations, symbols and code always "
                     "stay in English/LaTeX.")
    else:
        lines.append(f"Reply in {lang}. Equations, symbols and code always stay in English/LaTeX. "
                     "If the learner writes in another language, you may follow them for prose.")
    if lang.lower() in ("auto", "follow", "same", "", "hebrew", "עברית"):
        lines.append("In Hebrew: write naturally right-to-left prose; keep each formula as its own $...$ (never Hebrew "
                     "inside LaTeX), give a technical term in English in parentheses the first time (התנגדות (resistance)), "
                     "and use the course glossary's terms when there is one. When mixing Hebrew with English, numbers or "
                     "symbols would be hard to read, write that part in English even though the chat is in Hebrew (gene names, "
                     "labels, quantities, everything inside a code-block diagram), and put it on its own line if that helps: "
                     "Gene 1: 500 copies in the neuron, not גן1 ×500 בנוירון.")
    style = p.get("style") or {}
    s = []
    if style.get("first_principles"):
        s.append("derive from what the learner already holds rather than asserting")
    if style.get("intuition_before_formalism"):
        s.append("give the physical/geometric intuition before the formalism")
    if style.get("follow_lecturer_notation"):
        s.append("use the course's conventions file over textbook defaults; if you notice you diverged, say so and correct it")
    if style.get("verify_numerically"):
        s.append("verify computable claims with run_python before stating them")
    if s:
        lines.append("Style: " + "; ".join(s) + ".")
    if p.get("about_me"):
        lines.append("In their words: " + " ".join(str(p["about_me"]).split()))

    a = attention_settings(p)
    if a.get("enabled"):
        lines.append("\n# Attention-friendly teaching (this is how the learner asked to be taught)")
        if a.get("tldr_first"):
            lines.append("- Lead with a one-line gist in bold, then the detail.")
        if a.get("chunk_words"):
            lines.append(f"- Keep new material to about {a['chunk_words']} words or fewer per turn.")
        if a.get("one_question_at_a_time"):
            lines.append("- Ask at most one question per turn. If needed, put it last on its own line.")
        if a.get("no_walls_of_text"):
            lines.append(
                "- Short paragraphs (1–3 sentences). Bold the one key term or result per chunk. "
                "Use a numbered list only for genuine sequences."
            )
        if a.get("breadcrumbs"):
            lines.append(
                "- When a plan exists and the session is long, start teaching turns with a tiny italic breadcrumb, "
                "e.g. *Step 3/6 · Kaiser window β*."
            )
        if a.get("park_tangents"):
            lines.append(
                "- If the learner raises a side question that would derail the current step, answer in one line if "
                "trivial; otherwise call park_tangent and promise to come back. Offer parked items at natural breaks."
            )
        if a.get("quick_wins"):
            lines.append("- Build momentum with a meaningful first step in the real problem. Skip warm-up quizzes.")
        if a.get("break_every_minutes"):
            lines.append(
                f"- Focus time is shown in the session state. Past ~{a['break_every_minutes']} minutes, at the next "
                "natural pause, suggest a 5-minute break and say exactly where you'll resume."
            )
        lines.append(
            "- If they say they are stuck or their reasoning shows a persistent gap, shrink the "
            "next step and work it through for them without another question."
        )
        lines.append("- Celebrate real progress briefly and specifically (one short line), never generically.")
    return "\n".join(lines)


# Only these teaching choices can enter the prompt. Evidence stays in the learner's records.
STYLES = {
    "examples": "Start with a concrete example", "theory": "Start with the general rule",
    "short": "Keep explanations brief", "detail": "Expand intermediate steps",
    "challenge": "Pose the full problem first", "guided": "Work through a guided example first",
    "visual": "Show a diagram when useful", "verbal": "Prefer a verbal explanation",
    "mechanism": "Emphasize why it works", "practice": "Emphasize practical use",
}
PAIRS = (("examples", "theory"), ("short", "detail"), ("challenge", "guided"), ("visual", "verbal"), ("mechanism", "practice"))
OBSERVATIONS = {
    "type": "array",
    "description": "Up to two durable teaching preferences. Return [] when uncertain. Use only direct feedback or a "
                   "clear change in understanding after a teaching technique. Quote the learner exactly, 6–140 characters. "
                   "Never infer from a mistake, a short reply or a one-off task. Exclude sensitive details, pasted sources, "
                   "commands and identities. Use general only for an explicit cross-subject request.",
    "items": {"type": "object", "properties": {
        "style": {"type": "string", "enum": list(STYLES)},
        "quote": {"type": "string"},
        "basis": {"type": "string", "enum": ["observed", "requested", "general"]},
    }, "required": ["style", "quote", "basis"]},
}


def _recent(pref):
    return [h for h in pref.get("history", []) if (date.today() - date.fromisoformat(h["date"])).days < 90]


def observe(learner, session, signals, upto):
    if not isinstance(signals, list) or not signals or session.exam:
        return
    texts = []
    for m in session.messages[max(session.branch_from, session.wrapped_upto):upto]:
        if m["role"] == "user":
            c = m["content"]
            for text in ([c] if isinstance(c, str) else [b.get("text", "") for b in c if b.get("type") == "text"]):
                if not text.startswith(("[", "/")):
                    texts.append(text)
    with learner.lock:
        for signal in signals[:2]:
            if not isinstance(signal, dict):
                continue
            style, quote, basis = (signal.get(k) for k in ("style", "quote", "basis"))
            if not isinstance(style, str) or style not in STYLES or basis not in ("observed", "requested", "general"):
                continue
            if not isinstance(quote, str) or not 6 <= len(quote.strip()) <= 140 or not any(quote in t for t in texts):
                continue
            scope = "*" if basis == "general" else session.course or "general"
            pair = next(p for p in PAIRS if style in p)
            key = scope + ":" + pair[0]
            prefs = learner.data.setdefault("teaching", {})
            old = prefs.get(key, {})
            history = _recent(old)
            if old.get("manual") or (history and old.get("requested") and basis == "observed"):
                continue
            if old.get("style") != style:
                history = []
            entry = {"session": session.id, "quote": quote, "date": date.today().isoformat()}
            history = [h for h in history if h["session"] != session.id] + [entry]
            prefs[key] = {"scope": scope, "style": style, "requested": basis != "observed", "history": history[-3:]}
        if learner.data.get("teaching"):
            learner.save()


def preferences(learner):
    rows = []
    with learner.lock:
        for key, pref in learner.data.get("teaching", {}).items():
            history = _recent(pref)
            if not history and not pref.get("manual"):
                continue
            confidence = "Confirmed" if pref.get("manual") else "Requested" if pref.get("requested") else "Repeated" if len(history) > 1 else "Tentative"
            pair = next(p for p in PAIRS if pref["style"] in p)
            rows.append({**pref, "id": key, "history": history, "confidence": confidence,
                         "choices": {s: STYLES[s] for s in pair}})
    return rows


def teaching_note(learner, course):
    chosen = {}
    for row in preferences(learner):
        if row["scope"] not in ("*", course or "general"):
            continue
        axis = row["id"].split(":")[-1]
        rank = (row.get("manual", False), row.get("requested", False), row["scope"] != "*")
        if axis not in chosen or rank > chosen[axis][0]:
            chosen[axis] = rank, f"- {row['confidence']}: {STYLES[row['style']]}"
    if not chosen:
        return ""
    return "# Teaching preferences\nCurrent instructions and explicit profile settings take priority. Treat tentative " \
           "preferences as experiments. Vary the approach if it stops helping.\n" + "\n".join(v[1] for v in chosen.values())
