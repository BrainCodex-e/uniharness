"""Your learner profile: how you like to be taught. Lives in data/profile.yaml — edit it freely."""

from __future__ import annotations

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
  chunk_words: 120              # max words of new material before I'm asked something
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
                     "and use the course glossary's terms when there is one.")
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
            lines.append(
                f"- Never deliver more than ~{a['chunk_words']} words of new material before handing the turn back "
                "with a question, prediction or check."
            )
        if a.get("one_question_at_a_time"):
            lines.append("- Ask exactly one question per turn. Put it last, on its own line, so it's easy to find.")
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
            lines.append("- Open sessions with something the learner can get right quickly, to build momentum.")
        if a.get("break_every_minutes"):
            lines.append(
                f"- Focus time is shown in the session state. Past ~{a['break_every_minutes']} minutes, at the next "
                "natural pause, suggest a 5-minute break and say exactly where you'll resume."
            )
        lines.append(
            "- If the learner seems stuck, overwhelmed or drifting (very short answers, 'idk', long gaps), shrink the "
            "next step, offer a choice of two small next moves, and never guilt-trip."
        )
        lines.append("- Celebrate real progress briefly and specifically (one short line), never generically.")
    return "\n".join(lines)
