"""Branches: dig into a new topic without derailing the lesson.

A branch is a new session that starts with a copy of the lesson's conversation, so the tutor knows exactly where the
learner was and why they asked. The copied part is hidden in the branch's transcript (it's context, not new chat) and
is never extracted into the brain a second time. The lesson itself is not touched: no message is added to it while the
branch is open. Going back records a short summary on the lesson, which its tutor sees from then on.

    lesson ──┬── … the lesson continues here, unchanged
             └── 🌿 branch: "why does the DFT wrap around?"  (starts with the lesson as context)
"""
from __future__ import annotations

import copy
import time

from .session import Session

KEEP_RETURNED = 5  # how many finished branches the lesson's tutor is reminded of


def make_branch(parent: Session, topic: str, quote: str = "") -> Session:
    """A new session that carries the lesson's conversation as context. Records the branch on the parent."""
    topic = " ".join(topic.split())[:200]
    child = Session(title="🌿 " + (topic[:60] + ("…" if len(topic) > 60 else "")), course=parent.course)
    child.messages = copy.deepcopy(parent.messages)
    n = len(child.messages)
    child.parent, child.branch_topic, child.branch_quote, child.branch_from = parent.id, topic, quote.strip()[:400], n
    child.brain_upto = child.wrapped_upto = n  # the lesson's part belongs to the lesson's memory, not the branch's
    child.older = dict(parent.older)
    child.lineage = [*parent.lineage, parent.id]
    child.tool_groups = list(parent.tool_groups)
    child.agent, child.model, child.effort = parent.agent, parent.model, parent.effort
    parent.branches.append({"id": child.id, "topic": topic, "at": len(parent.messages), "status": "open", "started": time.time()})
    return child


def first_message(child: Session) -> str:
    """What the learner 'says' to open the branch."""
    if child.branch_quote:
        return f"I want to dig into this: {child.branch_topic}\n\n(about: \u201c{child.branch_quote}\u201d)"
    return f"I want to dig into this: {child.branch_topic}"


def close_branch(parent: Session, child: Session, summary: str) -> dict | None:
    """Mark the branch finished on the parent, with what it covered. Safe to repeat (the summary is replaced)."""
    for b in parent.branches:
        if b["id"] == child.id:
            b.update(status="back", summary=summary.strip()[:600], back_at=len(parent.messages), back=time.time())
            child.ended = True
            return b
    return None


def branch_prompt(child: Session, parent_title: str) -> str:
    """System-prompt section for a tutor working inside a branch."""
    return (f"# You're in a branch\nThe learner branched off their lesson \u201c{parent_title}\u201d to dig into: "
            f"\u201c{child.branch_topic}\u201d. Everything before their first message here is that lesson, kept for context: "
            "it is NOT this conversation's job to continue it. Don't resume its plan, its open questions or its next step. "
            "Go into the branch topic properly (as deep as they want, with checks), connecting it to the lesson where that "
            "helps. The lesson waits exactly where they left it. When the topic feels settled, say in one line that they "
            "can go back to the lesson with \u21a9 Back to lesson.")


def returned_prompt(parent: Session) -> str:
    """System-prompt section for the lesson's tutor: branches the learner explored and came back from."""
    done = [b for b in parent.branches if b.get("status") == "back"][-KEEP_RETURNED:]
    if not done:
        return ""
    newest = max(done, key=lambda b: b.get("back_at", 0))
    fresh = newest.get("back_at", -1) >= len(parent.messages) - 1  # nothing said in the lesson since they came back
    lines = [f"- \u201c{b['topic']}\u201d: {b.get('summary') or '(no summary)'}" for b in done]
    head = ("# Branches the learner explored from this lesson\nThey dug into these in separate branch conversations and "
            "came back. Treat what's listed as covered; build on it, don't re-teach it.\n")
    tail = ("\nThey have JUST come back from the last one: in a sentence, link it to where the lesson stands, then carry on "
            "exactly where the lesson left off." if fresh else "")
    return head + "\n".join(lines) + tail
