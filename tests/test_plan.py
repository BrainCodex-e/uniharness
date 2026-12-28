"""The learning plan map: validation, statuses, tools, carrying it into the next session."""
import pytest

from conftest import note_of

from uniharness.agent import Agent
from uniharness.config import Config
from uniharness.llm import FakeLLM
from uniharness.plan import PlanError, build_plan, focus, progress

NODES = [
    {"id": "conv", "title": "Convolution", "kind": "foundation", "concept": "convolution"},
    {"id": "pdf-sum", "title": "PDF of a sum is a convolution", "concept": "sum of random variables"},
    {"id": "fourier", "title": "Fourier turns convolution into product", "held": True},
    {"id": "char-fn", "title": "Characteristic functions", "kind": "goal", "concept": "characteristic function"},
]
EDGES = [{"from": "conv", "to": "pdf-sum"}, {"from": "pdf-sum", "to": "char-fn"}, {"from": "fourier", "to": "char-fn"}]


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("UNIHARNESS_DATA", str(tmp_path / "data"))
    c = Config()
    c.ensure_dirs()
    return c


def test_validation_errors():
    with pytest.raises(PlanError, match="bad node id"):
        build_plan("g", "", [{"id": "Bad Id", "title": "x"}], [])
    with pytest.raises(PlanError, match="cycle"):
        build_plan("g", "", [{"id": "a", "title": "a"}, {"id": "b", "title": "b"}], [{"from": "a", "to": "b"}, {"from": "b", "to": "a"}])
    with pytest.raises(PlanError, match="mark the goal"):
        build_plan("g", "", [{"id": "a", "title": "a"}, {"id": "b", "title": "b"}], [])
    with pytest.raises(PlanError, match="don't lead to the goal"):
        build_plan("g", "", [{"id": "a", "title": "a"}, {"id": "z", "title": "z", "kind": "goal"}, {"id": "x", "title": "x"}, {"id": "y", "title": "y"}],
                   [{"from": "a", "to": "z"}, {"from": "x", "to": "y"}])
    with pytest.raises(PlanError, match="unknown node"):
        build_plan("g", "", [{"id": "a", "title": "a", "kind": "goal"}], [{"from": "q", "to": "a"}])


def test_goal_inferred_foundations_and_statuses():
    p = build_plan("goal", "approach", [{"id": "a", "title": "A"}, {"id": "b", "title": "B"}], [{"from": "a", "to": "b"}])
    assert p["goal_id"] == "b" and p["nodes"][0]["kind"] == "foundation"
    p = build_plan("Characteristic functions", "", NODES, EDGES)
    st = progress(p)["statuses"]
    assert st == {"conv": "ready", "pdf-sum": "later", "fourier": "held", "char-fn": "later"}
    focus(p, "conv", "check", "correct")
    st = progress(p)["statuses"]
    assert st["conv"] == "current" and st["pdf-sum"] == "ready"
    focus(p, "pdf-sum", "predict")
    assert progress(p)["statuses"]["conv"] == "visited" and progress(p)["done"] == 2  # conv covered + fourier held
    focus(p, "char-fn", "check", "correct")
    assert not p["completed"]  # one right answer isn't the end
    for proof in ("recall", "explain", "hard"):
        focus(p, "char-fn", proof, "correct")
    assert p["completed"]


def test_redraw_keeps_history_and_approval():
    p = build_plan("g", "", NODES, EDGES)
    p["confirmed"] = True
    focus(p, "conv", "check", "wrong")
    nodes = NODES + [{"id": "integrals", "title": "Integrals over shifted functions", "kind": "foundation"}]
    p2 = build_plan("g", "", nodes, EDGES + [{"from": "integrals", "to": "conv"}], old=p, reason="missing integral skills")
    assert p2["version"] == 2 and p2["confirmed"] and p2["visits"]["conv"]["wrong"] == 1
    assert p2["current"] == "conv" and p2["history"][-1]["reason"] == "missing integral skills"
    assert p2["nodes"][0]["kind"] == "step"  # conv now has a prerequisite


def test_plan_tools_flow_and_next_session(cfg):
    llm = FakeLLM([
        [{"type": "tool_use", "name": "plan_init", "input": {"goal": "Characteristic functions", "approach": "From convolution to products.", "nodes": NODES, "edges": EDGES}}],
        [{"type": "text", "text": "Here's my plan. Does it look right?"}],
        [{"type": "tool_use", "name": "plan_confirm", "input": {}}, {"type": "tool_use", "name": "plan_focus", "input": {"node": "conv", "type": "predict"}}],
        [{"type": "text", "text": "What is (f*g)(t)?"}],
        [{"type": "tool_use", "name": "plan_focus", "input": {"node": "conv", "type": "check", "outcome": "correct", "evidence": "wrote the integral"}}],
        [{"type": "text", "text": "Right."}],
    ])
    a = Agent(cfg, llm)
    a.session.assessment = {"goal": "g"}  # already measured: this is about the map
    list(a.send("/course Probability"))
    evs = list(a.send("I want to understand characteristic functions"))
    tool_res = a.session.messages[2]["content"][0]["content"]
    assert "NOT" not in tool_res and "confirm" in tool_res and "STOP" in tool_res
    st = [e for e in evs if e["type"] == "state"][-1]["state"]
    assert st["plan"]["version"] == 1 and st["plan_progress"]["total"] == 4 and not st["plan"]["confirmed"]
    list(a.send("The plan looks good, let's start."))
    assert "NOT YET CONFIRMED" in note_of(llm.calls[2])
    assert a.session.plan["confirmed"] and a.session.plan["current"] == "conv"
    evs = list(a.send("f*g = ∫ f(τ) g(t−τ) dτ"))
    st = [e for e in evs if e["type"] == "state"][-1]["state"]
    assert st["plan_progress"]["statuses"]["conv"] == "current"
    assert a.learner.course("probability")["concepts"]["convolution"]["status"] in ("learning", "shaky")
    assert st["plan_mastery"]["conv"] is not None
    # next session in the same course: unfinished plan is offered and can be continued
    b = Agent(cfg, FakeLLM([[{"type": "tool_use", "name": "plan_continue", "input": {}}], [{"type": "text", "text": "Welcome back."}]]))
    list(b.send("/course Probability"))
    st = [e for e in list(b.send("let's continue")) if e["type"] == "state"][-1]["state"]
    assert "Unfinished plan" in note_of(b.llm.calls[0])
    assert b.session.plan["goal"] == "Characteristic functions" and b.session.plan["confirmed"]
    assert b.session.plan["visits"]["conv"]["correct"] == 1


def test_invalid_plan_is_reported_to_the_tutor(cfg):
    llm = FakeLLM([[{"type": "tool_use", "name": "plan_init", "input": {"goal": "g", "nodes": [{"id": "a", "title": "a"}, {"id": "b", "title": "b"}], "edges": [{"from": "a", "to": "b"}, {"from": "b", "to": "a"}]}}],
                   [{"type": "text", "text": "fixing"}]])
    a = Agent(cfg, llm)
    a.session.assessment = {"goal": "g"}  # already measured: this is about the map
    evs = list(a.send("plan"))
    end = next(e for e in evs if e["type"] == "tool_end")
    assert not end["ok"] and a.session.plan is None
    assert "cycle" in str(llm.calls[1]["messages"][-1]["content"][0]["content"])


def test_phase_rules_apply_to_every_agent(cfg):
    llm = FakeLLM([
        [{"type": "tool_use", "name": "plan_init", "input": {"goal": "g", "nodes": NODES, "edges": EDGES}}],
        [{"type": "text", "text": "q?"}],
    ])
    a = Agent(cfg, llm)
    list(a.send("/course Probability"))
    evs = list(a.send("/teach characteristic functions"))  # starts in the probe
    end = next(e for e in evs if e["type"] == "tool_end")
    assert not end["ok"] and a.session.plan is None
    assert "probe_done" in str(llm.calls[1]["messages"][-1]["content"][0]["content"])
    # after the probe, a drawn but unapproved plan can't be taught from yet
    a.session.phase = "teach"
    from uniharness.plan import build_plan
    a.session.plan = build_plan("g", "", NODES, EDGES)
    assert "approved" in a._phase_block("plan_focus", {"node": "conv"})
    assert a._phase_block("ask_question", {"role": "check"}) is None  # an off-map question is fine
    a.session.plan["confirmed"] = True
    assert a._phase_block("plan_focus", {"node": "conv"}) is None
