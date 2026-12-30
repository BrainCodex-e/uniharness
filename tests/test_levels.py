"""Understanding levels: what each kind of answer proves, for a concept and for a step of the map."""
import json

import pytest

from uniharness.agent import Agent
from uniharness.config import Config
from uniharness.levels import level, missing, shown_by
from uniharness.llm import FakeLLM
from uniharness.plan import build_plan, focus, progress
from uniharness.tools.learner import LearnerModel

NODES = [{"id": "a", "title": "A", "concept": "alpha"}, {"id": "b", "title": "B", "kind": "goal", "concept": "beta"}]
EDGES = [{"from": "a", "to": "b"}]


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("UNIHARNESS_DATA", str(tmp_path / "data"))
    c = Config()
    c.ensure_dirs()
    return c


@pytest.fixture
def lm(tmp_path):
    return LearnerModel(tmp_path / "learner.json")


def test_levels_by_kind_of_course():
    assert [level(p) for p in ([], ["choice"], ["recall"], ["explain"])] == ["introduced", "recognises", "recalls", "explains"]
    assert level(["recall", "explain", "hard"], "engineering") == "mastered"
    assert level(["recall", "explain", "say"], "engineering") == "explains"  # a language proof isn't an engineering one
    assert level(["recall", "explain", "hard"], "language") == "explains" and level(["recall", "explain", "say"], "language") == "mastered"
    assert level(["explain", "hard"], "engineering") == "explains" and missing(["explain", "hard"], "engineering") == ["recall"]


def test_right_picks_alone_are_never_solid(lm):
    for _ in range(30):
        c = lm.record("es", "greetings", "correct", proof="choice")
    assert c["mastery"] > 0.9 and c["status"] == "learning" and level(c["proofs"], "language") == "recognises"
    assert lm.record("es", "greetings", "correct", proof="say")["status"] == "solid"


def test_a_wrong_review_takes_mastery_back(lm):
    for p in ("recall", "explain", "hard", "hard", "hard"):
        c = lm.record("optics", "snell", "correct", proof=p)
    assert level(c["proofs"], "engineering") == "mastered" and c["status"] == "solid"
    c = lm.record("optics", "snell", "wrong", proof="recall")
    assert level(c["proofs"], "engineering") == "explains" and c["status"] == "learning"


def test_answers_from_before_proofs_still_count(lm):
    lm.data["courses"]["x"] = {"concepts": {"old": {"name": "old", "mastery": 0.8, "status": "solid", "interval_days": 3, "reps": 5, "misconceptions": [],
                                                    "evidence": [{"t": "2026-12-01 10:00", "outcome": "correct", "note": ""}]}}}
    assert lm.record("x", "old", "correct", proof="choice")["status"] == "solid"


def test_steps_are_covered_by_right_answers_only():
    p = build_plan("g", "", NODES, EDGES)
    focus(p, "a", "check")  # asking isn't covering
    focus(p, "a", "check", "wrong")
    focus(p, "b", "predict", "correct")  # nor is a good guess before the teaching
    pr = progress(p)
    assert pr["statuses"]["a"] == "ready" and pr["done"] == 0 and pr["levels"] == {"a": "introduced", "b": "introduced"}
    focus(p, "a", "recall", "correct")
    assert progress(p)["levels"]["a"] == "recalls" and progress(p)["done"] == 1
    focus(p, "b", "check", "correct", "choice")
    assert not p["completed"]  # a choice alone is weak evidence
    for t in ("recall", "explain", "hard"):
        focus(p, "b", t, "correct", kind="engineering")
    assert p["completed"] and progress(p, "engineering")["mastered"] == 1


def test_a_plan_saved_before_levels_keeps_its_progress():
    p = build_plan("g", "", NODES, EDGES)
    p["visits"] = {"a": {"check": 1, "correct": 1, "last": "correct"}}
    assert progress(p)["statuses"]["a"] == "visited" and progress(p)["levels"]["a"] == "recognises"
    focus(p, "a", "review", "correct", "recall")
    assert progress(p)["levels"]["a"] == "recalls"


def ask(**kw):
    return [{"type": "tool_use", "name": "ask_question", "input": kw}]


def test_the_card_decides_what_an_answer_proves(cfg):
    note = [{"type": "tool_use", "name": "plan_focus", "input": {"node": "a", "type": "check", "outcome": "correct", "proof": "hard"}}]
    say = [{"type": "text", "text": "ok"}]
    llm = FakeLLM([ask(prompt="Which?", kind="choice", options=[{"id": "x", "text": "1"}, {"id": "y", "text": "2"}], correct="x", node="a"), say, note, say,
                   ask(prompt="Bring it back", kind="free", role="recall", node="a"), say])
    a = Agent(cfg, llm)
    list(a.send("/course Optics"))
    a.materials.set_kind("optics", "engineering")
    a.session.assessment = {"goal": "g"}
    a.session.plan = {**build_plan("g", "", NODES, EDGES), "confirmed": True}
    list(a.send("go"))
    list(a.send("", answer={"qid": "q1", "choice": "x"}))  # the tutor claims "hard", but it was a pick
    assert progress(a.session.plan)["levels"]["a"] == "recognises"
    assert a.learner.course("optics")["concepts"]["alpha"]["proofs"] == ["choice"]
    list(a.send("next"))  # a proof question without a model answer is refused
    assert "model_answer" in json.dumps(llm.calls[-1]["messages"][-1]["content"]) and "q2" not in a.session.questions


def test_a_lesson_can_finish_before_mastery():
    plan = build_plan("g", "", NODES, EDGES)
    focus(plan, "a", "check", "correct")
    focus(plan, "b", "explain", "correct")
    assert plan["completed"]
    assert progress(plan)["levels"]["b"] == "explains"


def test_actual_hint_usage_overrides_a_claim_of_independent_work(cfg):
    s = Agent(cfg, FakeLLM([])).session
    s.questions["q1"] = {"kind": "solve", "hints_used": 1}
    s.messages = [{"role": "user", "content": "[Answer to q1] My working: 12"}]
    assert shown_by(s, "hard") == "assisted"
    s.messages.append({"role": "user", "content": "Here is why this works..."})
    assert shown_by(s, "explain") == "explain"
