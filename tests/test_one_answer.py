"""One answer from the learner is one piece of evidence, however many tools note it."""
import pytest

from uniharness.agent import Agent
from uniharness.config import Config
from uniharness.llm import FakeLLM


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("UNIHARNESS_DATA", str(tmp_path / "data"))
    c = Config()
    c.ensure_dirs()
    return c


def use(name, **kw): return {"type": "tool_use", "name": name, "input": kw}
def say(t): return [{"type": "text", "text": t}]
def noted(outcome, **kw): return use("record_learning", concept="Snell", outcome=outcome, evidence="their answer", **kw)
def focus(outcome, **kw): return use("plan_focus", node="s", outcome=outcome, evidence="same answer", **kw)


PLAN = use("plan_init", goal="Lenses", nodes=[{"id": "s", "title": "Snell", "concept": "Snell"}, {"id": "g", "title": "Lens", "kind": "goal"}],
           edges=[{"from": "s", "to": "g"}])


def lesson(cfg, *turns):
    a = Agent(cfg, FakeLLM([step for t in turns for step in (t, say("Next."))]))
    list(a.send("/course Optics"))
    a.session.assessment = {"goal": "g"}
    for i in range(len(turns)):
        list(a.send(f"my answer {i}"))
    return a, a.learner.course("optics")["concepts"]["snell"]


@pytest.mark.parametrize("both", [[noted("correct"), focus("correct")], [focus("correct"), noted("correct")]])
def test_two_tools_noting_one_answer_count_once(cfg, both):
    _, c = lesson(cfg, [PLAN], both)
    assert c["reps"] == 1 and len(c["evidence"]) == 1 and c["interval_days"] == 1.0


def test_the_second_note_can_still_add_what_the_first_left_out(cfg):
    _, c = lesson(cfg, [PLAN], [focus("wrong"), noted("wrong", misconception="adds the angles", confidence=5)])
    assert len(c["evidence"]) == 1 and c["evidence"][0]["confidence"] == 5 and c["misconceptions"] == ["adds the angles"]


def test_separate_answers_still_count_separately(cfg):
    _, c = lesson(cfg, [PLAN], [noted("correct")], [noted("correct")])
    assert c["reps"] == 2 and len(c["evidence"]) == 2


def test_different_results_in_one_message_are_both_kept(cfg):
    _, c = lesson(cfg, [PLAN], [noted("wrong"), noted("taught")])
    assert [e["outcome"] for e in c["evidence"]] == ["wrong", "taught"]


def test_the_check_summary_adds_only_what_was_not_saved_yet(cfg):
    a, c = lesson(cfg, [noted("correct")])
    done = {"goal": "Lenses", "strands": [{"concept": "Snell", "level": "solid", "evidence": "summary"},
                                          {"concept": "Focus", "level": "gap", "evidence": "summary"}]}
    a._run_tool(a.all_tools["probe_done"], {"name": "probe_done", "input": done})
    cs = a.learner.course("optics")["concepts"]
    assert cs["snell"]["reps"] == 1 and len(cs["snell"]["evidence"]) == 1
    assert [e["s"] for e in cs["focus"]["evidence"]] == [a.session.id]


def test_a_new_check_counts_after_older_answers(cfg):
    a, c = lesson(cfg, [noted("correct")])
    c["evidence"][0]["t"] = "2026-01-01 10:00"
    a.session.questions["q1"] = {"id": "q1", "kind": "start", "asked": 1_790_000_000}
    a.session.start_card = "q1"
    list(a.send("a later answer"))
    a._run_tool(a.all_tools["probe_done"], {"name": "probe_done", "input": {"goal": "g", "strands": [{"concept": "Snell", "level": "gap", "evidence": "forgot"}]}})
    assert [e["outcome"] for e in a.learner.course("optics")["concepts"]["snell"]["evidence"]] == ["correct", "wrong"]


def test_unsolicited_explanation_is_remembered_without_an_extra_question(cfg):
    note = focus("correct", type="explain")
    a = Agent(cfg, FakeLLM([[PLAN], say("Light enters glass."), [note], say("Exactly.")]))
    list(a.send("/course Optics"))
    list(a.send("/drill refraction"))
    list(a.send("The ray bends toward the normal because the larger index makes the sine smaller."))
    assert not a.session.questions
    assert a.session.plan["visits"]["s"]["proofs"] == ["explain"]
    b = Agent(cfg, FakeLLM([]))
    c = b.learner.course("optics")["concepts"]["snell"]
    assert c["reps"] == 1 and c["evidence"][-1]["k"] == "explain"
    assert "shown: explain" in b.memory.context_for("Snell", "optics", step=["Snell"])


def test_assisted_answers_do_not_become_independent_explanations(cfg):
    a, c = lesson(cfg, [PLAN], *[[focus("correct", type="explain", proof="assisted")] for _ in range(8)])
    assert c["reps"] == 8 and c["status"] != "solid"
    assert c["proofs"] == a.session.plan["visits"]["s"]["proofs"] == ["assisted"]


def test_plan_step_without_concept_keeps_the_explanation(cfg):
    plan = use("plan_init", goal="Refraction", nodes=[{"id": "s", "title": "Snell"}], edges=[])
    a, c = lesson(cfg, [plan], [use("plan_focus", node="s", type="explain", outcome="correct"), noted("correct")])
    assert len(c["evidence"]) == 1
    e = c["evidence"][0]
    assert e["k"] == "explain" and e["note"] == "their answer"
    assert a.session.messages[e["a"]]["role"] == "user"
