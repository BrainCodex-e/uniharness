from fastapi.testclient import TestClient

from uniharness.agent import well_formed
from uniharness.session import Session
from uniharness.turns import claude_handover


def _conv():
    s = Session()
    s.messages = [
        {"role": "user", "content": [{"type": "text", "text": "what is a pole?"}]},
        {"role": "assistant", "content": [{"type": "text", "text": "A root of the denominator of H(s)."}]},
        {"role": "user", "content": [{"type": "text", "text": "and a zero?"}]},
    ]
    return s


def test_claude_resumes_only_an_up_to_date_session():
    s = _conv()
    new = [{"type": "text", "text": "and a zero?"}]
    resume, content = claude_handover(s, new)  # conversation started with another agent
    assert resume is None and "A root of the denominator" in content[0]["text"] and content[-1] is new[0]
    s.sdk_session_id, s.sdk_synced = "abc", 2  # Claude Code saw both earlier messages
    assert claude_handover(s, new) == ("abc", new)
    s.sdk_synced = 1  # another agent answered since: start fresh with the whole conversation
    resume, content = claude_handover(s, new)
    assert resume is None and "<conversation_so_far>" in content[0]["text"]
    first = Session()
    first.messages = [{"role": "user", "content": new}]
    assert claude_handover(first, new) == (None, new)


def test_history_from_other_agents_is_valid_for_api_agents():
    msgs = [
        {"role": "assistant", "content": [{"type": "text", "text": "stray greeting"}]},
        {"role": "user", "content": [{"type": "text", "text": "q1"}]},
        {"role": "assistant", "content": [{"type": "text", "text": "looking"}, {"type": "tool_use", "id": "t1", "name": "WebSearch", "input": {}}]},
        {"role": "assistant", "content": [{"type": "text", "text": "found it"}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "zz", "content": "orphan"}, {"type": "text", "text": "q2"}]},
    ]
    out = well_formed(msgs)
    roles = [m["role"] for m in out]
    assert roles[0] == "user" and all(a != b for a, b in zip(roles, roles[1:]))
    tr = [b for m in out if m["role"] == "user" for b in m["content"] if b.get("type") == "tool_result"]
    assert [b["tool_use_id"] for b in tr] == ["t1"]
    assert out[-1]["content"][0]["type"] == "tool_result"  # results come first in their message


def test_switch_agent_for_one_conversation(tmp_path, monkeypatch):
    monkeypatch.setenv("UNIHARNESS_DATA", str(tmp_path / "d"))
    from uniharness.config import Config
    from uniharness.llm import FakeLLM
    from uniharness.server import create_app

    cfg = Config()
    cfg.ensure_dirs()

    def make():
        f = FakeLLM([[{"type": "text", "text": "A pole is where H(s) blows up."}]] * 5)
        f.agent_label = "Claude Code"
        return f

    c = TestClient(create_app(cfg, make, managed=True))
    a = c.post("/api/sessions", data={}).json()["state"]["id"]
    b = c.post("/api/sessions", data={}).json()["state"]["id"]
    with c.stream("POST", f"/api/sessions/{a}/chat", data={"text": "what is a pole?"}) as r:
        r.read()
    assert c.get(f"/api/sessions/{a}").json()["state"]["title"] == "what is a pole?"
    r = c.post(f"/api/sessions/{a}/agent", json={"agent": "openai-compatible"})
    assert r.status_code == 200, r.text
    st = r.json()["state"]
    assert st["agent"] == "OpenAI-compatible endpoint" and st["agent_own"] and st["agent_key"] == "openai-compatible"
    assert c.get(f"/api/sessions/{b}").json()["state"]["agent"] == "Claude Code"  # the other conversation is untouched
    back = c.post(f"/api/sessions/{a}/agent", json={"agent": None}).json()
    assert back["state"]["agent"] == "Claude Code" and not back["state"]["agent_own"]
    notes = [m["text"] for m in back["transcript"] if m["role"] == "note"]
    assert notes == []  # switched away and back before anyone spoke: no divider
    c.post(f"/api/sessions/{a}/agent", json={"agent": "openai-compatible"})
    c.post(f"/api/sessions/{a}/agent", json={"agent": "codex"})  # changed my mind before writing anything
    from uniharness.session import Session

    log = Session.load(cfg.sessions_dir, a).agent_log
    assert [(x["agent"], x["from"]) for x in log] == [("Codex", "Claude Code")]
    assert c.post(f"/api/sessions/{a}/agent", json={"agent": "nope"}).status_code == 400


def test_new_agent_receives_the_conversation(tmp_path, monkeypatch):
    monkeypatch.setenv("UNIHARNESS_DATA", str(tmp_path / "d"))
    from uniharness import backends as B
    from uniharness.config import Config
    from uniharness.llm import FakeLLM
    from uniharness.server import create_app

    cfg = Config()
    cfg.ensure_dirs()
    first = FakeLLM([[{"type": "tool_use", "name": "run_python", "input": {"code": "print(1/(2*3.14159*1e3*1e-7))"}}],
                     [{"type": "text", "text": "The cutoff is about 1592 Hz."}]])
    first.agent_label = "Claude Code"
    second = FakeLLM([[{"type": "text", "text": "Doubling C halves it: about 796 Hz."}]])
    monkeypatch.setattr(B, "make_backend", lambda *a, **k: second)
    c = TestClient(create_app(cfg, lambda: first, managed=True))
    sid = c.post("/api/sessions", data={}).json()["state"]["id"]
    with c.stream("POST", f"/api/sessions/{sid}/chat", data={"text": "RC filter, R=1k, C=100n: cutoff?"}) as r:
        r.read()
    assert c.post(f"/api/sessions/{sid}/agent", json={"agent": "codex"}).status_code == 200
    with c.stream("POST", f"/api/sessions/{sid}/chat", data={"text": "and if I double C?"}) as r:
        r.read()
    sent = str(second.calls[-1]["messages"])
    assert "R=1k, C=100n" in sent and "1592 Hz" in sent and "and if I double C?" in sent
    tr = c.get(f"/api/sessions/{sid}").json()["transcript"]
    roles = [m["role"] for m in tr]
    assert roles == ["user", "assistant", "note", "user", "assistant"]
    assert tr[2]["text"] == "Switched to Codex"
