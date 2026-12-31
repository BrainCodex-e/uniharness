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
    assert a.session.title == "RC filters and cutoff" and not a.session.title_auto  # named from what was studied, not the first message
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


def test_second_wrap_up_summarises_the_whole_chat(cfg):
    llm = FakeLLM([[{"type": "text", "text": "The cutoff of an RC low-pass is $f_c = 1/(2\\pi RC)$. " * 12}],
                   [{"type": "text", "text": "A high-pass swaps R and C. " * 12}]])
    prompts = []

    class Recording(StubBrainLLM):
        def structured(self, system, prompt, schema):
            if "summary" in schema.get("properties", {}):
                prompts.append(prompt)
            return super().structured(system, prompt, schema)

    a = Agent(cfg, llm, brain_llm=Recording())
    chat(a, "/course Signals")
    chat(a, "teach me RC filter cutoff")
    a.wrap_up()
    chat(a, "and what about high-pass?")
    a.wrap_up()
    assert len(prompts) == 2 and "teach me RC filter cutoff" in prompts[1] and "high-pass" in prompts[1]
    assert len(a.learner.course("signals")["sessions"]) == 1  # still one entry for this chat, now of all of it


def test_leaving_a_chat_open_in_another_tab_does_not_wrap_it(cfg):
    import time

    from fastapi.testclient import TestClient

    from uniharness.server import create_app

    brain = StubBrainLLM()
    llm = FakeLLM([[{"type": "text", "text": "Long explanation about impedance. " * 20}]])
    c = TestClient(create_app(cfg, lambda: llm, lambda: brain))
    sid = c.post("/api/sessions").json()["state"]["id"]
    c.post(f"/api/sessions/{sid}/chat", data={"text": "explain impedance"})
    c.post(f"/api/sessions/{sid}/open", params={"tab": "A"})
    c.post(f"/api/sessions/{sid}/open", params={"tab": "B"})
    c.post("/api/sessions", data={"prev": sid, "tab": "A"})  # tab A moves to a new chat; B still has this one
    time.sleep(0.3)
    assert not any("summary" in x for x in brain.calls)
    c.post(f"/api/sessions/{sid}/wrap", params={"tab": "B"})  # B closes: the last tab left, so now it's wrapped
    for _ in range(50):
        if any("summary" in x for x in brain.calls):
            break
        time.sleep(0.05)
    assert any("summary" in x for x in brain.calls)


def test_a_title_the_learner_gave_is_kept_at_wrap_up(cfg):
    from uniharness.library import Library

    llm = FakeLLM([[{"type": "text", "text": "The cutoff of an RC low-pass is $f_c = 1/(2\\pi RC)$. " * 12}]])
    a = Agent(cfg, llm, brain_llm=StubBrainLLM())
    chat(a, "Loading older messages… pasted from a page")
    assert a.session.title_auto
    a.session.save(cfg.sessions_dir)
    lib = Library(cfg, a.brain, a.learner, a.materials, a.memory, agents={a.session.id: a})
    lib.rename_session(a.session.id, "My RC notes")
    a.wrap_up()
    assert a.session.title == "My RC notes"


def test_learning_preferences_follow_the_subject_and_the_learner(cfg):
    from fastapi.testclient import TestClient
    from uniharness.server import create_app
    from uniharness.profile import preferences

    class Observer(StubBrainLLM):
        def structured(self, system, prompt, schema):
            result = super().structured(system, prompt, schema)
            if "preferences" in schema["properties"]:
                result["preferences"] = [
                    {"style": "examples", "basis": "observed", "quote": "The array example helped"},
                    {"style": "short", "basis": "general", "quote": "invented feedback"}]
            return result

    def study():
        a = Agent(cfg, FakeLLM([[{"type": "text", "text": "The filter shifts the array. " * 15}]]), brain_llm=Observer())
        chat(a, "/course Signals")
        chat(a, "The array example helped me see the shift")
        a.wrap_up()
        return a

    fresh = Agent(cfg, FakeLLM([]))
    assert not preferences(fresh.learner)
    a = study()
    assert preferences(a.learner)[0]["confidence"] == "Tentative"
    assert "Start with a concrete example" not in fresh.system_prompt()[1]["text"]
    b = study()
    system = b.system_prompt()[1]["text"]
    assert "Repeated: Start with a concrete example" in system and "The array example helped" not in system
    client = TestClient(create_app(cfg, lambda: FakeLLM([])))
    row, = client.get("/api/teaching").json()
    assert len(row["history"]) == 2
    def change(style):
        return client.post("/api/teaching", data={"key": row["id"], "style": style}).status_code
    assert change("arbitrary") == 400
    assert change("theory") == 200
    assert "Confirmed: Start with the general rule" in study().system_prompt()[1]["text"]
    assert change("forget") == 200 and not preferences(a.learner)


def test_explicit_finish_and_preference_expiry(cfg):
    from uniharness.profile import observe, preferences
    signal = {"style": "detail", "basis": "general", "quote": "Always show intermediate steps"}
    tool = {"type": "tool_use", "name": "end_session", "input": {"summary": "Done", "preferences": [signal]}}
    a = Agent(cfg, FakeLLM([[tool], [{"type": "text", "text": "Done."}]]))
    chat(a, "Always show intermediate steps in every course. Bye.")
    assert "Requested: Expand intermediate steps" in a.system_prompt()[1]["text"]
    observe(a.learner, a.session, [signal], len(a.session.messages))
    row, = preferences(a.learner)
    assert len(row["history"]) == 1 and row["scope"] == "*"
    a.learner.data["teaching"][row["id"]]["history"][0]["date"] = "2000-01-01"
    assert not preferences(a.learner)


def test_expired_request_does_not_block_new_evidence(cfg):
    from uniharness.profile import observe, preferences
    a = Agent(cfg, FakeLLM([]))
    a.session.messages = [{"role": "user", "content": "Keep it brief"}, {"role": "user", "content": "Expanding the steps helped"}]
    observe(a.learner, a.session, [{"style": "short", "basis": "requested", "quote": "Keep it brief"}], 1)
    signal = {"style": "detail", "basis": "observed", "quote": "Expanding the steps helped"}
    observe(a.learner, a.session, [signal], 2)
    row, = preferences(a.learner)
    assert row["style"] == "short"
    a.learner.data["teaching"][row["id"]]["history"][0]["date"] = "2000-01-01"
    observe(a.learner, a.session, [signal], 2)
    row, = preferences(a.learner)
    assert row["style"] == "detail" and row["confidence"] == "Tentative"
