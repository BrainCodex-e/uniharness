"""Long chats, kept short: a written summary of the older part, and the recent exchanges word for word.

An agent rereads the whole chat with every message, including PDFs, pictures and tool output from an hour ago. Once a chat
has grown past Config.compact_tokens, the older part is summarised in the background and every agent gets the summary
instead (Claude Code by starting a fresh session of its own). The chat itself is never changed: the learner sees all of it,
and the tutor can look things up in it with search_this_chat.

Kept on the session as digest = {"text", "upto", "t"}: messages before `upto` are covered by the text. It's refreshed rarely,
because each refresh means one full reread.
"""

from __future__ import annotations

import time

KEEP_TURNS = 5  # the learner's latest messages, with the replies to them, always stay word for word
FRESH_TURNS = 5  # don't summarise again before this many more of their messages have aged
CHUNK = 90_000

SCHEMA = {"type": "object", "properties": {"summary": {"type": "string"}}, "required": ["summary"]}

SYSTEM = """You write the handover note for the older part of a tutoring chat. The same tutor continues from your note and the most recent messages, without the older part, so whatever you leave out is lost to them. Use only what the chat says. Write in the lesson's language, in short bullet points under these headings (skip an empty one), at most 600 words:

Goal: what the learner wants, and anything agreed about how to work.
Covered: what was explained or worked out, with the exact formulas, numbers, signs, notation and conventions in use.
Showed they know: what they got right by themselves.
Got wrong: each mistake in their own words, and whether it was cleared up.
Pictures and files: what was drawn, shown or read, in a few words each.
Open: unanswered questions, promises made, what comes next.

If an earlier note is given, fold it in: keep what still matters, and correct what the newer part changed."""


def _own(m: dict) -> bool:
    """A message the learner wrote (not tool results or the app's notes)."""
    if m["role"] != "user":
        return False
    c = m["content"] if isinstance(m["content"], list) else [{"type": "text", "text": str(m["content"])}]
    return any(b.get("type") in ("image", "document") or (b.get("type") == "text" and not str(b.get("text", "")).startswith("[tutor-only]")) for b in c)


def upto(session) -> int:
    """Messages before this index are covered by the summary."""
    n = int((getattr(session, "digest", None) or {}).get("upto") or 0)
    return n if n < len(session.messages) else 0


def lead(session) -> str:
    """The summary, as it's given to an agent in place of the older messages."""
    if not upto(session):
        return ""
    return ("[Summary of the earlier part of this conversation. What follows it is word for word; search_this_chat finds the exact wording of the rest.]\n"
            + session.digest["text"] + "\n[End of the summary]")


def cut_for(session, limit_tokens: int) -> int:
    """Where a new summary should end, or 0 when the chat doesn't need one now."""
    from .turns import render_history

    start, own = upto(session), [i for i, m in enumerate(session.messages) if _own(m)]
    if len(own) <= KEEP_TURNS:
        return 0
    cut = own[-KEEP_TURNS]
    if sum(start <= i < cut for i in own) < (FRESH_TURNS if start else 2):
        return 0
    if (session.context or {}).get("used", 0) < limit_tokens and len(render_history(session, 10**9)) < limit_tokens * 3:
        return 0
    return cut


def write(llm, session, cut: int) -> bool:
    """Summarise the messages before `cut` (folding in the summary so far). Nothing changes if that fails."""
    from .turns import render_messages

    text, note = "\n\n".join(render_messages(session, upto(session), cut, 1500)), (session.digest or {}).get("text", "")
    for i in range(0, len(text), CHUNK):
        r = llm.structured(SYSTEM, (f"EARLIER NOTE:\n{note}\n\n" if note else "") + f"THE CHAT{' (continued)' if i else ''}:\n<<<\n{text[i:i + CHUNK]}\n>>>", SCHEMA) or {}
        new = str(r.get("summary") or "").strip()
        if len(new) < 80:
            return False  # no usable summary: better the whole chat than a bad note
        note = new[:8000]
    if not note:
        return False
    session.digest = {"text": note, "upto": cut, "t": time.time()}
    return True
