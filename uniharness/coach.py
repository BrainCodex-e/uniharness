"""The next teaching move, worked out in code from the learner's own answers.

Keep mastery evidence separate from pacing. The learner's current request and reasoning come first.
"""

from __future__ import annotations

import re

from . import plan as P
from . import reviews as R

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
    visit = plan["visits"].get(n["id"], {})
    if visit.get("wrong", 0) + visit.get("partial", 0) >= 2:
        return f"Stop quizzing on “{n['title']}”. Explain it another way with a worked example, then carry on and revisit later if useful."
    weak = next((x for x in (P.node(plan, p) for p in P.prereqs(plan, n["id"])) if not x["held"] and held(x) and held(x)["status"] == "shaky"), None)
    if weak:
        return f"Briefly explain how “{weak['title']}” supports “{n['title']}” using their example."
    wrong = (held(n) or {}).get("misconceptions") or []
    if wrong:
        return f"Address this earlier misconception if relevant: “{_short(wrong[-1])}”. Show a counterexample."
    return f"Find the exact point where their reasoning on “{n['title']}” broke. Explain that link directly."


def _onward(plan: dict, n: dict, held, check: str) -> str:
    st = P.progress(plan)["statuses"]
    ready = [P.node(plan, i) for i in plan["order"] if st[i] == "ready" and i != n["id"]]
    if not ready:
        if plan.get("unit") and all(s in ("held", "visited", "current") for s in st.values()):
            return f"Every step of this unit has been covered: finish from existing answers ({check})."
        if n["id"] == plan["goal_id"]:
            return "If their answer demonstrates the goal, wrap up without another question."
        return f"“{n['title']}” has landed. Continue to the next idea."
    nxt = ready[0]
    rec = held(nxt)
    if rec and rec["status"] == "solid":
        return f"“{n['title']}” has landed, and they already hold “{nxt['title']}”: skip it without another check."
    old = (rec or {}).get("misconceptions") or []
    return (f"“{n['title']}” has landed: go on to “{nxt['title']}”."
            + (f" Watch for this older wrong idea: “{_short(old[-1])}”." if old else ""))


def next_move(session, learner, kind: str | None = None, lesson: bool = False) -> str:
    """One or two sentences for the tutor, or '' when there's nothing worth steering. lesson: the chosen mode teaches something new."""
    s = session
    if s.phase == "probe" or (s.exam and not s.exam.get("finished")) or s.parent:
        return ""
    concepts = learner.course(s.course)["concepts"] if s.course else {}

    def held(n):
        return concepts.get(learner.book.key(n["concept"])) if n and n.get("concept") else None

    plan, answered = s.plan, _just_answered(s)
    if (not s.skill or lesson) and R.under_way(s) and not (plan and plan.get("completed")) and not (answered and answered.get("node")):
        if first := R.opening_text(R.opening(s, learner)):
            return first
    check = R.check_text(learner.course(s.course), learner) if plan and plan.get("unit") and s.course else ""
    if plan and plan.get("confirmed") and not plan.get("completed") and plan.get("current"):
        n = P.node(plan, plan["current"])
        if not n:
            return ""
        q = answered
        if q and (not q.get("node") or q["node"] == n["id"]):
            if q.get("role") == "predict":
                return f"That was a guess made before being taught, so it isn't a mistake: show what really happens in “{n['title']}”, starting from what they expected."
            if q.get("verdict") == "correct":
                return f"If their reasoning holds up too: {_onward(plan, n, held, check)}"
            if q.get("verdict") == "incorrect":
                return _repair(plan, n, held)
            return f"Judge their answer first. If it's right: {_onward(plan, n, held, check)} If not: {_repair(plan, n, held)}"
        last = plan["visits"].get(n["id"], {}).get("last")
        if last in ("wrong", "partial"):
            return "Only if the same gap is still present: " + _repair(plan, n, held)
        if last == "correct":
            return "If the current answer shows understanding, " + _onward(plan, n, held, check)
        return ""
    if plan and plan.get("completed"):
        return "They reached the goal. Wrap up briefly unless they want to continue."
    return ""
