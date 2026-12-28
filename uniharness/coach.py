"""The next teaching move, worked out in code from the learner's own answers.

The model teaches; this only answers "what now?" the same way every time: repair a miss before moving on, check weak
ground before building on it, ask for the proof that is still missing, go on when a step is mastered, and bring back what's due. It's a suggestion in the tutor's
context: what the learner asks for always comes first.
"""

from __future__ import annotations

import re

from . import plan as P
from .levels import UNAIDED, missing

ANSWER = re.compile(r"^\[Answer to (q\d+)\]")


def _short(t: str, n: int = 220) -> str:
    t = " ".join(str(t).split())
    return t if len(t) <= n else t[: n - 1] + "…"


def picture_move(session) -> str:
    """With anatomy on: when a step needs a picture. Telling the tutor once, up front, wasn't enough; it wrote a table instead."""
    s, plan = session, session.plan
    if "anatomy" not in s.extras or s.phase == "probe" or not plan or not plan.get("confirmed") or plan.get("completed"):
        return ""
    step = P.node(plan, plan["current"]) if plan.get("current") else None
    if not step or step["id"] in s.pictures:
        return ""
    q, last = _just_answered(s), plan["visits"].get(step["id"], {}).get("last")
    if (q and q.get("role") != "probe" and q.get("verdict") != "correct") or last in ("wrong", "partial"):
        return (f"They chose anatomy and “{step['title']}” has no picture yet. Unless their answer was right, build one now, before explaining in words: a "
                "quick-size anatomy machine (figure_read the dial-indicator example, figure_write, run_node, figure_show) whose control shows exactly what "
                "they got wrong. Then a question card on what it does.")
    return f"They chose anatomy: if “{step['title']}” has a mechanism (parts that move, fit, block, split or combine), show it as a quick-size anatomy machine."


def picture_due(session) -> str | None:
    """The step they just missed that still has no picture, when anatomy is on."""
    q = _just_answered(session)
    if q and q.get("role") != "probe" and q.get("verdict") != "correct" and picture_move(session).startswith("They chose anatomy and"):
        return session.plan["current"]
    return None


def _just_answered(session) -> dict | None:
    """The question card the learner's newest message answers, if it answers one. While the tutor is replying, its own steps
    (and their tool results) come after that message."""
    for m in reversed(session.messages):
        blocks = m["content"] if isinstance(m["content"], list) else [{"type": "text", "text": str(m["content"])}]
        texts = [b["text"] for b in blocks if b.get("type") == "text"] if m["role"] == "user" else []
        if texts:
            return next((session.questions.get(hit.group(1)) for t in texts if (hit := ANSWER.match(t))), None)
    return None


def _repair(plan: dict, n: dict, held) -> str:
    """They missed a step: the likeliest cause first."""
    misses = plan["visits"].get(n["id"], {}).get("wrong", 0)
    weak = next((x for x in (P.node(plan, p) for p in P.prereqs(plan, n["id"])) if not x["held"] and held(x) and held(x)["status"] == "shaky"), None)
    if weak:
        return (f"Don't move on. “{n['title']}” builds on “{weak['title']}”, which they don't hold yet: go back there with one small question, "
                "then return.")
    wrong = (held(n) or {}).get("misconceptions") or []
    if wrong:
        return (f"Don't move on. They've shown this wrong idea before: “{_short(wrong[-1])}”. Ask something small where that idea and the "
                "right one give different answers, and let them see the clash.")
    if misses >= 2:
        return f"Don't move on, and don't explain “{n['title']}” the same way again: use another route (a picture, a concrete number, an extreme case), then re-check."
    return f"Don't move on. Find the exact point where their reasoning on “{n['title']}” broke, repair that one step, then re-check with a different question."


PROVE = {
    "recall": "vary the practice while it still teaches them something, then have them bring it back from a blank box, with nothing in sight (role recall).",
    "explain": "have them put it in their own words (role explain).",
    "hard": "give them a hard one, without hints: several steps, a context they haven't met, combined with another idea (role hard).",
    "say": "have them build it and say or write it from their own language, with no word bank (role say).",
    "apply": "give them a new case (role apply).",
}


def _onward(plan: dict, n: dict, held, kind: str | None = None, q: dict | None = None) -> str:
    proofs = [*plan["visits"].get(n["id"], {}).get("proofs", []), *([q["role"]] if q and q.get("role") in UNAIDED else [])]  # this answer isn't recorded yet
    if left := missing(proofs, kind):
        ask = PROVE.get(left[0], "have them use it: a hard problem (role hard), saying it themselves (say) or a new case (apply), whichever fits the subject.")
        return f"Stay on “{n['title']}”: {ask} If they'd rather go on, tell them honestly how well they hold it, and go on."
    st = P.progress(plan)["statuses"]
    ready = [P.node(plan, i) for i in plan["order"] if st[i] == "ready" and i != n["id"]]
    if not ready:
        if plan.get("unit") and all(s in ("held", "visited", "current") for s in st.values()):
            return "Every step of this unit has been covered: offer the unit check (mixed questions over all of it, one from an earlier unit, then unit_check_done)."
        if n["id"] == plan["goal_id"]:
            return "The goal itself is in reach: have them use it in a situation they haven't seen, then offer to wrap up."
        return f"“{n['title']}” has landed. Check what's still missing before the goal and take the smallest open step."
    nxt = ready[0]
    rec = held(nxt)
    if rec and rec["status"] == "solid":
        return f"“{n['title']}” has landed, and they already hold “{nxt['title']}”: confirm it with one quick question and pass on, no re-teaching."
    old = (rec or {}).get("misconceptions") or []
    return (f"“{n['title']}” has landed: go on to “{nxt['title']}”, with a prediction before you explain."
            + (f" Watch for this older wrong idea: “{_short(old[-1])}”." if old else ""))


def next_move(session, learner, kind: str | None = None) -> str:
    """One or two sentences for the tutor, or '' when there's nothing worth steering."""
    s = session
    if s.phase == "probe" or (s.exam and not s.exam.get("finished")) or s.parent:
        return ""
    concepts = learner.course(s.course)["concepts"] if s.course else {}

    def held(n):
        return concepts.get(learner.book.key(n["concept"])) if n and n.get("concept") else None

    plan = s.plan
    if plan and plan.get("confirmed") and not plan.get("completed") and plan.get("current"):
        n = P.node(plan, plan["current"])
        if not n:
            return ""
        q = _just_answered(s)
        if q and (not q.get("node") or q["node"] == n["id"]):
            if q.get("role") == "predict":
                return f"That was a guess made before being taught, so it isn't a mistake: show what really happens in “{n['title']}”, starting from what they expected."
            if q.get("verdict") == "correct":
                return f"If their reasoning holds up too: {_onward(plan, n, held, kind, q)}"
            if q.get("verdict") == "incorrect":
                return _repair(plan, n, held)
            return f"Judge their answer first. If it's right: {_onward(plan, n, held, kind, q)} If not: {_repair(plan, n, held)}"
        last = plan["visits"].get(n["id"], {}).get("last")
        if last in ("wrong", "partial"):
            return _repair(plan, n, held)
        if last == "correct":
            return _onward(plan, n, held, kind)
        return ""
    if plan and plan.get("completed"):
        return "They reached the goal. Use it in a new situation, or offer to wrap up."
    turns = sum(m["role"] == "user" and isinstance(m["content"], list) and any(b.get("type") == "text" for b in m["content"]) for m in s.messages)
    if s.course and not plan and not s.skill and turns <= 1:
        due = [d for d in learner.due(s.course) if d.get("evidence")]
        if due:
            return f"“{due[0]['name']}” is due for review. If their message leaves room for it, open with one quick question on it."
    return ""
