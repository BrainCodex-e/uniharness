"""The tutor's voice: words the learner can hear and say back, and two-host audio lessons."""

from __future__ import annotations

from .. import podcast, voice
from . import Tool, ToolContext, ToolResult, obj

LANG = {"type": "string", "enum": list(voice.LANGS)}


def _missing(lang: str) -> ToolResult | None:
    if lang in voice.VOICE.languages():
        return None
    what = "Hebrew voices aren't" if lang == "he" else "Voice isn't"
    return ToolResult(f"{what} set up on this computer yet. Tell the learner in one line: click 🎧 Talk under the message box to download it once. "
                      "Meanwhile teach it in text.", is_error=True, summary="voice isn't set up")


def t_say_words(args, ctx: ToolContext) -> ToolResult:
    lang = args.get("lang") if args.get("lang") in voice.LANGS else "en"
    if m := _missing(lang):
        return m
    words = [{"text": str(w.get("text", "")).strip()[:200], "meaning": str(w.get("meaning", "")).strip()[:200], "sounds": str(w.get("sounds", "")).strip()[:120]}
             for w in (args.get("words") or []) if isinstance(w, dict) and str(w.get("text", "")).strip()][:12]
    if not words:
        return ToolResult("Give at least one word or phrase.", is_error=True, summary="no words")
    return ToolResult(f"The learner sees {len(words)} word(s), each with a listen button, a slow one, and a microphone to say it back. Don't list them again in text.",
                      summary=", ".join(w["text"] for w in words[:3]), audio={"kind": "words", "lang": lang, "words": words})


def t_podcast(args, ctx: ToolContext) -> ToolResult:
    lang = args.get("lang") if args.get("lang") in voice.LANGS else "en"
    if m := _missing(lang):
        return m
    lines = [{"who": "B" if str(x.get("who", "A")).upper() == "B" else "A", "text": str(x["text"]).strip()}
             for x in (args.get("lines") or []) if isinstance(x, dict) and str(x.get("text") or "").strip()]
    if len(lines) < 4:
        return ToolResult("Too short: write a real conversation between A and B.", is_error=True, summary="too short")
    if len(lines) > podcast.MAX_LINES or sum(len(x["text"]) for x in lines) > podcast.MAX_CHARS:
        return ToolResult(f"Too long: at most {podcast.MAX_LINES} lines and {podcast.MAX_CHARS} characters (about 15 minutes). Shorten it, or make two episodes.",
                          is_error=True, summary="too long")
    title = str(args.get("title") or "Audio lesson")[:120]
    folder = ctx.cfg.sessions_dir / f"{ctx.session.id}_files"
    n = podcast.create(folder, title, lang, lines)
    podcast.start(voice.VOICE, folder, n)
    return ToolResult(f"'{title}' is being recorded now; the player is in the chat and fills in by itself. Don't repeat the script. Say in one or two lines what it "
                      "covers and what to listen for.", summary=title, audio={"kind": "podcast", "n": n, "title": title})


TOOLS = [
    Tool(
        name="say_words",
        label="Words to hear",
        description=("Give the learner words or phrases to hear out loud and say back: vocabulary, pronunciation, names and terms. Each gets a listen button, "
                     "a slow one, and a microphone that shows what was understood."),
        schema=obj({"lang": {**LANG, "description": "The language of the words."},
                    "words": {"type": "array", "maxItems": 12, "items": obj({
                        "text": {"type": "string", "description": "Exactly what is said, in its own spelling."},
                        "meaning": {"type": "string", "description": "What it means, in the learner's language."},
                        "sounds": {"type": "string", "description": "Optional: how it sounds, spelled for the learner."}}, ["text"])}}, ["lang", "words"]),
        fn=t_say_words,
    ),
    Tool(
        name="make_podcast",
        label="Recording an audio lesson",
        description=("Record an audio lesson: two hosts, A and B, talking the material through. You write the whole script. Aim for 5 minutes (about 700 words, "
                     "40 to 60 lines) unless they ask for another length; 15 minutes at most."),
        schema=obj({"title": {"type": "string"}, "lang": LANG,
                    "lines": {"type": "array", "items": obj({"who": {"type": "string", "enum": ["A", "B"]}, "text": {
                        "type": "string", "description": "One to three spoken sentences. No Markdown, symbols or formulas: write them as you'd say them."}}, ["who", "text"])}},
                   ["title", "lang", "lines"]),
        fn=t_podcast,
    ),
]
