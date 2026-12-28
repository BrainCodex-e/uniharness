"""Long chats, kept short: the older part is looked up in the brain instead of being reread.

An agent rereads the whole chat with every message, including PDFs, pictures and tool output from an hour ago. But what was
taught is in the brain, and what the learner got right or wrong is in the learner model. So once a chat has grown past
Config.compact_tokens and its older part is in the brain, agents get a page read from there in its place (Claude Code by
starting a fresh session of its own). No model writes that page: it's the brain's own facts, the recorded answers, and what
the learner asked for in their own words, which the brain doesn't keep. brain_search finds more, and search_this_chat finds
the exact wording. The chat itself is never changed: the learner sees all of it.

Kept on the session as older = {"text", "upto", "t"}: messages before `upto` are left to the brain. The page is saved rather
than rebuilt for every message, because each change to it means one full reread.
"""

from __future__ import annotations

import re
import time

KEEP_TURNS = 5  # the learner's latest messages, with the replies to them, always stay word for word
FRESH_TURNS = 5  # don't move the line again before this many more of their messages have aged
FACTS, FACT_CHARS = 40, 6000
ANSWERS, ASKED, MADE = 15, 25, 10
LOOKUPS = {"brain_search", "search_materials", "read_material", "list_courses", "read_slides", "more_tools", "search_this_chat",
           "web_search", "web_fetch", "run_python", "brain_add", "record_learning", "learner_overview", "due_reviews"}


def _own(m: dict) -> bool:
    """A message the learner wrote (not tool results or the app's notes)."""
    if m["role"] != "user":
        return False
    c = m["content"] if isinstance(m["content"], list) else [{"type": "text", "text": str(m["content"])}]
    return any(b.get("type") in ("image", "document") or (b.get("type") == "text" and not str(b.get("text", "")).startswith("[tutor-only]")) for b in c)


def upto(session) -> int:
    """Messages before this index are left to the brain."""
    n = int((getattr(session, "older", None) or {}).get("upto") or 0)
    return n if n < len(session.messages) else 0


def lead(session) -> str:
    """What the brain holds of the older part, as it's given to an agent in place of those messages."""
    return session.older["text"] if upto(session) else ""


def cut_for(session, limit_tokens: int) -> int:
    """Where the older part should end, or 0 when the chat doesn't need shortening now."""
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


def in_brain(session, cut: int, spare: int = 0) -> bool:
    """Has what the tutor taught before `cut` been read into the brain (all but `spare` characters)?"""
    return sum(len(b["text"].strip()) for m in session.messages[session.brain_upto:cut] if m["role"] == "assistant"
               for b in (m["content"] if isinstance(m["content"], list) else []) if b.get("type") == "text") <= spare


def _clip(text: str, n: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[:n].rstrip() + "…"


def _asked(session, cut: int) -> list[str]:
    """The learner's own messages, shortened. The first one (the goal) always stays; a bare "yes" says nothing by itself."""
    said = []
    for m in session.messages[:cut]:
        if _own(m):
            c = m["content"] if isinstance(m["content"], list) else [{"type": "text", "text": str(m["content"])}]
            text = " ".join(b.get("text", "") for b in c if b.get("type") == "text" and not b.get("text", "").startswith("[tutor-only]"))
            if len(text.strip()) >= 12 and (not (hit := re.match(r"\[Answer to (q\d+)\]", text)) or session.questions.get(hit.group(1), {}).get("kind") == "start"):
                said.append(text)
    return [_clip(t, 600 if i == 0 else 240) for i, t in enumerate(said[:1] + said[1:][-(ASKED - 1):])]


def _made(session, cut: int) -> list[str]:
    out = {}
    for m in session.messages[:cut]:
        for b in m["content"] if m["role"] == "assistant" and isinstance(m["content"], list) else []:
            if b.get("type") == "tool_use" and b["name"] not in LOOKUPS and (s := (session.tool_meta.get(b["id"]) or {}).get("summary")):
                line = f"{b['name']}: {_clip(str(s), 100)}"
                out.pop(line, None)
                out[line] = 1
    return list(out)[-MADE:]


def look_up(session, brain, learner, cut: int) -> bool:
    """Leave the messages before `cut` to the brain: read out what it holds of this chat. No model is involved.
    If the brain kept nothing from this chat there's nothing to look up, so the whole chat stays."""
    chats = {session.id, session.parent, *session.lineage} - {None}  # a branch starts with its lesson's messages
    facts = list({n["id"]: n for c in chats for n in brain.session_nodes(c)}.values())
    if not facts:
        return False
    facts.sort(key=lambda n: n.get("created", 0))
    shown, room = [], FACT_CHARS
    for n in reversed(facts[-FACTS:]):
        if (room := room - len(n["statement"])) < 0:
            break
        shown.insert(0, f"- {n['statement']}")
    if len(shown) < len(facts):
        shown.insert(0, f"({len(facts) - len(shown)} earlier ones are left out: brain_search finds them)")
    answers = sorted((e["t"], f"- {c['name']}: {e['outcome']}" + (f" ({_clip(e['note'], 200)})" if e.get("note") else ""))
                     for co in list(learner.data["courses"].values()) for c in list(co["concepts"].values())
                     for e in c.get("evidence") or [] if e.get("s") in chats)
    parts = [("Taught here (from the brain)", shown),
             ("Their answers here (from the learner model)", [a for _, a in answers[-ANSWERS:]]),
             ("What they asked for, in their own words, oldest first", [f"- {t}" for t in _asked(session, cut)]),
             ("Made or shown here", [f"- {t}" for t in _made(session, cut)]),
             ("Files they attached", [f"- {f}" for f in session.attached()])]
    text = "\n\n".join(f"{h}:\n" + "\n".join(rows) for h, rows in parts if rows)
    session.older = {"upto": cut, "t": time.time(), "text": (
        "[The earlier part of this conversation isn't here word for word. This is what the brain and the chat hold of it. Look up what "
        "you need instead of guessing: brain_search for what was taught, search_this_chat for the exact wording, a derivation or "
        "a tool's result.]\n\n" + text + "\n[End of the earlier part]")}
    return True
