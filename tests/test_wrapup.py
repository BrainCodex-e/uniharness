import pytest

from uniharness.agent import Agent
from uniharness.config import Config
from uniharness.llm import FakeLLM


class StubBrainLLM:
    """Answers structured calls by schema: extraction, audit, or the wrap-up summary."""

    def __init__(self):
        self.calls = []

    def structured(self, system, prompt, schema):
        props = schema.get("properties", {})
        self.calls.append(list(props))
        if "summary" in props:
            return {"title": "RC filters and cutoff", "summary": "Covered RC low-pass cutoff.", "next_steps": "Bode plots."}
        if "propositions" in props:
            return {"propositions": [{"key": "p1", "statement": "An RC low-pass has cutoff 1/(2 pi R C).", "kind": "fact", "concepts": ["rc filter"]}], "chains": []}
        return {"same": []}


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("UNIHARNESS_DATA", str(tmp_path / "data"))
    c = Config()
    c.ensure_dirs()
    return c


def chat(a, text):
    return list(a.send(text))


def test_courseless_session_goes_to_general_and_moves_with_progress(cfg):
    llm = FakeLLM([[{"type": "tool_use", "name": "record_learning", "input": {"concept": "RC filter", "outcome": "correct", "evidence": "cutoff right"}}],
                   [{"type": "text", "text": "Nice."}]])
    a = Agent(cfg, llm, brain_llm=StubBrainLLM())
    chat(a, "what's the cutoff of an RC filter?")
    assert a.session.course == "general" and a.materials.exists("general")
    assert "rc-filter" in a.learner.course("general")["concepts"]
    assert "Open session (no subject)" in llm.calls[0]["system"][1]["text"]
    a.materials.create("Signals")
    moved = a.switch_course("signals")
    assert moved == 1 and "rc-filter" in a.learner.course("signals")["concepts"]
    assert "rc-filter" not in a.learner.course("general")["concepts"]


def test_wrap_up_extracts_and_summarises_once(cfg):
    llm = FakeLLM([[{"type": "text", "text": "The cutoff of an RC low-pass is $f_c = 1/(2\\pi RC)$. " * 12}],
                   [{"type": "text", "text": "A high-pass swaps R and C: the cutoff is the same, the slope flips. " * 8}]])
    brain = StubBrainLLM()
    a = Agent(cfg, llm, brain_llm=brain)
    chat(a, "/course Signals")
    chat(a, "teach me RC filter cutoff")
    out = a.wrap_up()
    assert out["brain"] == 1 and out["summary"].startswith("Covered")
    assert a.learner.course("signals")["sessions"][-1]["summary"].startswith("Covered")
    assert a.session.title == "teach me RC filter cutoff" or a.session.title
    assert a.wrap_up() is None  # nothing new: no second summary
    n = len(brain.calls)
    chat(a, "and what about high-pass?")
    a.wrap_up()
    assert len(brain.calls) > n


def test_new_session_wraps_previous_via_server(cfg):
    from fastapi.testclient import TestClient

    from uniharness.server import create_app

    brain = StubBrainLLM()
    llm = FakeLLM([[{"type": "text", "text": "Long explanation about impedance. " * 20}]])
    app = create_app(cfg, lambda: llm, lambda: brain)
    c = TestClient(app)
    sid = c.post("/api/sessions").json()["state"]["id"]
    c.post(f"/api/sessions/{sid}/chat", data={"text": "explain impedance"})
    c.post("/api/sessions", data={"prev": sid})
    import time

    for _ in range(50):
        if any("summary" in x for x in brain.calls):
            break
        time.sleep(0.05)
    assert any("summary" in x for x in brain.calls)


def test_course_lock_blocks_tutor_switching(cfg):
    from uniharness.tools.session_tools import t_set_course
    from uniharness.tools import ToolContext

    a = Agent(cfg, FakeLLM([[{"type": "text", "text": "hi"}]]), brain_llm=StubBrainLLM())
    a.materials.create("Signals")
    a.materials.create("Optics")
    a.session.course = "signals"
    ctx = ToolContext(cfg=cfg, session=a.session, learner=a.learner, materials=a.materials, skills={}, llm=None, brain=a.brain)
    assert cfg.course_locked()  # default: you decide
    r = t_set_course({"course": "optics"}, ctx)
    assert a.session.course == "signals" and "locked" in r.content
    cfg.set_course_lock(False)
    t_set_course({"course": "optics"}, ctx)
    assert a.session.course == "optics"
