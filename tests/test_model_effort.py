"""Per-conversation model and effort, and the context-window meter."""
import json
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import claude_agent_sdk as sdk
import httpx
import pytest
from fastapi.testclient import TestClient

from uniharness import backends as B
from uniharness.agent import Agent
from uniharness.cli_agents import CLIAgentBackend, parse_codex
from uniharness.config import Config
from uniharness.llm import FakeLLM
from uniharness.openai_compat import OpenAICompatLLM
from uniharness.subscription import SubscriptionBackend

HERE = Path(__file__).parent


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("UNIHARNESS_DATA", str(tmp_path / "data"))
    for k in ("UNIHARNESS_AGENT", "UNIHARNESS_BACKEND", "UNIHARNESS_MODEL", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    c = Config()
    c.ensure_dirs()
    return c


def set_global_effort(cfg, effort):
    s = B.load_settings(cfg)
    s["effort"] = effort
    B.save_settings(cfg, s)


# ---------------------------------------------------------------- precedence
def test_precedence_session_then_settings_then_default(cfg):
    a = Agent(cfg, FakeLLM([]))
    assert B.turn_choice(a, "claude-code") == (None, None)  # nothing chosen: the agent's default
    set_global_effort(cfg, "high")
    assert B.turn_choice(a, "claude-code") == (None, "high")  # global setting
    a.session.model, a.session.effort = "sonnet", "low"
    assert B.turn_choice(a, "claude-code") == ("sonnet", "low")  # the conversation's own choice wins
    a.session.effort = "max"
    assert B.turn_choice(a, "codex")[1] == "xhigh"  # mapped to what each agent supports
    assert B.turn_choice(a, "openai-compatible")[1] == "high"
    assert B.turn_choice(a, "gemini")[1] is None and B.turn_choice(a, "custom")[1] is None
    a.side_call = True  # side/brain work keeps the backend's own model
    assert B.turn_choice(a, "claude-code") == (None, None)


# ---------------------------------------------------------------- endpoint + state
def _app(cfg, make=None):
    from uniharness.server import create_app

    def default():
        f = FakeLLM([[{"type": "text", "text": "ok"}]] * 10)
        f.agent_label = "Claude Code"
        return f

    return TestClient(create_app(cfg, make or default, managed=True))


def test_model_endpoint_sets_validates_and_reports(cfg):
    made = []

    def make():
        f = FakeLLM([[{"type": "text", "text": "ok"}]] * 10)
        f.agent_label = "Claude Code"
        made.append(f)
        return f

    c = _app(cfg, make)
    sid = c.post("/api/sessions").json()["state"]["id"]
    st = c.get(f"/api/sessions/{sid}").json()["state"]
    assert st["model"] == "fake-sonnet" and not st["model_own"] and st["effort"] is None and not st["effort_own"]
    assert st["context"] is None
    r = c.post(f"/api/sessions/{sid}/model", json={"model": "claude-sonnet-5-5", "effort": "max"})
    assert r.status_code == 200, r.text
    st = r.json()["state"]
    assert st["model"] == "claude-sonnet-5-5" and st["model_own"] and st["effort"] == "max" and st["effort_own"]
    # only the given key changes
    st = c.post(f"/api/sessions/{sid}/model", json={"effort": "low"}).json()["state"]
    assert st["model"] == "claude-sonnet-5-5" and st["effort"] == "low"
    # saved with the session
    from uniharness.session import Session

    s = Session.load(cfg.sessions_dir, sid)
    assert (s.model, s.effort) == ("claude-sonnet-5-5", "low")
    # the model gets them on the next turn
    c.post(f"/api/sessions/{sid}/chat", data={"text": "hi"}).read()
    assert (made[0].calls[-1]["model"], made[0].calls[-1]["effort"]) == ("claude-sonnet-5-5", "low")
    # another conversation on the same (shared) backend is untouched
    other = c.post("/api/sessions").json()["state"]["id"]
    c.post(f"/api/sessions/{other}/chat", data={"text": "hi"}).read()
    assert (made[0].calls[-1]["model"], made[0].calls[-1]["effort"]) == (None, None)
    # validation
    for bad in ({"model": "has space"}, {"model": "x" * 81}, {"model": 5}, {"effort": "turbo"}):
        assert c.post(f"/api/sessions/{sid}/model", json=bad).status_code == 400, bad
    # null / "" go back to the default
    set_global_effort(cfg, "medium")
    st = c.post(f"/api/sessions/{sid}/model", json={"model": None, "effort": ""}).json()["state"]
    assert st["model"] == "fake-sonnet" and not st["model_own"] and st["effort"] == "medium" and not st["effort_own"]
    assert c.post("/api/sessions/nope/model", json={"effort": "low"}).status_code == 404


def test_model_endpoint_checks_the_conversations_agent(cfg):
    c = _app(cfg)
    sid = c.post("/api/sessions").json()["state"]["id"]
    assert c.post(f"/api/sessions/{sid}/agent", json={"agent": "codex"}).status_code == 200
    assert c.post(f"/api/sessions/{sid}/model", json={"effort": "max"}).status_code == 400  # Codex tops out at xhigh
    st = c.post(f"/api/sessions/{sid}/model", json={"model": "gpt-6.2", "effort": "xhigh"}).json()["state"]
    assert st["model"] == "gpt-6.2" and st["effort"] == "xhigh"
    assert c.post(f"/api/sessions/{sid}/agent", json={"agent": "gemini"}).status_code == 200
    r = c.post(f"/api/sessions/{sid}/model", json={"effort": "low"})
    assert r.status_code == 400 and "no effort" in r.json()["detail"]
    assert c.get(f"/api/sessions/{sid}").json()["state"]["effort"] is None  # Gemini ignores the earlier choice


def test_model_endpoint_refuses_while_a_reply_streams(cfg):
    started, release = threading.Event(), threading.Event()

    class SlowLLM(FakeLLM):
        def stream(self, *a, **k):
            started.set()
            release.wait(10)
            yield from super().stream(*a, **k)

    def make():
        f = SlowLLM([[{"type": "text", "text": "slow"}]])
        f.agent_label = "Claude Code"
        return f

    c = _app(cfg, make)
    sid = c.post("/api/sessions").json()["state"]["id"]
    t = threading.Thread(target=lambda: c.post(f"/api/sessions/{sid}/chat", data={"text": "hi"}).read())
    t.start()
    try:
        assert started.wait(10)
        assert c.post(f"/api/sessions/{sid}/model", json={"effort": "low"}).status_code == 409
    finally:
        release.set()
        t.join(10)
    assert c.post(f"/api/sessions/{sid}/model", json={"effort": "low"}).status_code == 200


# ---------------------------------------------------------------- settings + capabilities
def test_settings_effort_round_trips_and_capabilities(cfg, tmp_path, monkeypatch):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "no-codex"))  # not this machine's real Codex sign-in
    c = _app(cfg)
    info = c.get("/api/agents").json()
    assert info["settings"]["effort"] == ""
    by = {x["key"]: x for x in info["agents"]}
    assert by["claude-code"]["efforts"] == ["low", "medium", "high", "xhigh", "max"]
    assert by["codex"]["efforts"] == ["low", "medium", "high", "xhigh"]
    assert by["gemini"]["efforts"] == [] and by["custom"]["efforts"] == []
    assert by["openai-compatible"]["efforts"] == ["low", "medium", "high"]
    assert by["anthropic-api"]["efforts"] == ["low", "medium", "high", "xhigh", "max"]
    assert by["claude-code"]["models"] == ["opus", "sonnet", "haiku"]
    assert by["anthropic-api"]["models"][0] == "claude-opus-5-5" and "claude-haiku-5-5" in by["anthropic-api"]["models"]
    assert by["codex"]["models"] == [] and by["openai-compatible"]["models"] == ["qwen3:14b"]
    assert c.put("/api/agents", json={"effort": "high"}).json()["ok"]
    assert c.get("/api/agents").json()["settings"]["effort"] == "high"
    bad = c.put("/api/agents", json={"effort": "ludicrous"})
    assert bad.status_code == 400 and not bad.json()["ok"]
    assert c.put("/api/agents", json={"effort": None}).json()["ok"]
    assert c.get("/api/agents").json()["settings"]["effort"] == ""
    s = B.load_settings(cfg)
    s["agent"], s["model"] = "codex", "gpt-6.2"
    assert B.agent_models("codex", s) == ["gpt-6.2"] and B.agent_models("gemini", s) == []


# ---------------------------------------------------------------- CLI agents
def test_codex_argv_gets_model_and_reasoning_effort(tmp_path):
    c = CLIAgentBackend("codex", model="gpt-6.2")
    args = ("http://h/mcp/t", ["run_python"], tmp_path, tmp_path / "s.md", tmp_path / "p.md", [])
    argv, _, _ = c.build_command(*args)
    assert argv[argv.index("-m") + 1] == "gpt-6.2" and not any("reasoning" in x for x in argv)  # defaults untouched
    argv, _, _ = c.build_command(*args, model="o9", effort="max")
    assert argv[argv.index("-m") + 1] == "o9"
    i = argv.index('model_reasoning_effort="xhigh"')
    assert argv[i - 1] == "-c"
    argv, _, _ = c.build_command(*args, effort="low")
    assert 'model_reasoning_effort="low"' in argv


def test_gemini_argv_has_model_but_no_effort(tmp_path):
    g = CLIAgentBackend("gemini")
    argv, env, _ = g.build_command("http://h/mcp/t", ["run_python"], tmp_path, tmp_path / "s.md", tmp_path / "p.md", [],
                                   model="gemini-3-pro", effort="high")
    assert argv[argv.index("-m") + 1] == "gemini-3-pro"
    assert not any("effort" in x or "reasoning" in x for x in argv + list(env.values()))


def test_cli_turn_uses_the_conversations_choice(cfg, monkeypatch):
    seen = {}

    class Spy(CLIAgentBackend):
        def build_command(self, *a, **k):
            seen.update(k)
            return super().build_command(*a, **k)

    cmd = f"{sys.executable} {HERE / 'fake_agent.py'} {{mcp_url}} {{prompt_file}}"
    a = Agent(cfg, Spy("custom", command=cmd))
    a.session.model, a.session.effort = "my-model", "high"
    list(a.send("6*7?"))
    assert seen == {"model": "my-model", "effort": None}  # custom agents get the model ({model}) but no effort
    # stateless agents: the context is an estimate of what was sent
    ctx = a.session.context
    prompt = (cfg.data_dir / "agent_work" / a.session.id / "prompt.md").read_text(encoding="utf-8")
    assert ctx["estimated"] and ctx["window"] is None and ctx["model"] == "my-model"
    assert ctx["used"] >= len(prompt.encode()) // 4  # prompt + tool schemas


def test_codex_context_window_only_when_reported(cfg):
    import queue

    from uniharness.turns import TurnRecorder

    a = Agent(cfg, FakeLLM([]))
    rec, st = TurnRecorder(a, queue.Queue()), {}
    parse_codex({"type": "turn.completed", "usage": {"input_tokens": 5, "output_tokens": 2}}, rec, st)
    assert "context_window" not in st
    parse_codex({"type": "turn.completed", "usage": {"input_tokens": 5}, "model_context_window": 272000}, rec, st)
    assert st["context_window"] == 272000


# ---------------------------------------------------------------- Claude Code
def _result(**kw):
    base = dict(subtype="success", duration_ms=1, duration_api_ms=1, is_error=False, num_turns=2, session_id="sdk-1",
                usage={"input_tokens": 999, "output_tokens": 20}, result="ok")
    base.update(kw)
    return sdk.ResultMessage(**base)


def test_claude_code_options_get_model_and_effort(cfg, monkeypatch):
    captured = []

    async def fake_query(prompt, options):
        captured.append(options)
        if not isinstance(prompt, str):
            async for _ in prompt:
                pass
        yield _result()

    monkeypatch.setattr(sdk, "query", fake_query)
    b = SubscriptionBackend("opus", "sonnet")
    a = Agent(cfg, b)
    assert b.turn_model_effort(a) == ("opus", None)  # pure helper: backend's model, no effort
    list(a.send("hello"))
    assert captured[-1].model == "opus" and captured[-1].effort is None
    set_global_effort(cfg, "high")
    list(a.send("again"))
    assert captured[-1].model == "opus" and captured[-1].effort == "high"
    a.session.model, a.session.effort = "haiku", "max"
    assert b.turn_model_effort(a) == ("haiku", "max")
    list(a.send("more"))
    assert captured[-1].model == "haiku" and captured[-1].effort == "max"
    b.complete("side question")  # side calls keep their own model
    assert captured[-1].model == "sonnet" and captured[-1].effort is None


def test_claude_code_context_from_last_request(cfg):
    import queue

    from uniharness.turns import TurnRecorder

    a = Agent(cfg, FakeLLM([]))
    a.session.messages.append({"role": "user", "content": [{"type": "text", "text": "q"}]})
    rec = TurnRecorder(a, queue.Queue())
    rec.handle(sdk.AssistantMessage(content=[sdk.TextBlock("thinking")], model="claude-opus-5-5", message_id="m1",
                                    usage={"input_tokens": 10, "cache_read_input_tokens": 1000, "cache_creation_input_tokens": 50}))
    rec.handle(sdk.AssistantMessage(content=[sdk.TextBlock("done")], model="claude-opus-5-5", message_id="m2",
                                    usage={"input_tokens": 20, "cache_read_input_tokens": 1500, "cache_creation_input_tokens": 80}))
    rec.handle(_result(model_usage={
        "claude-haiku-5-5": {"inputTokens": 30, "outputTokens": 1, "contextWindow": 100000},
        "claude-opus-5-5": {"inputTokens": 3000, "outputTokens": 9, "contextWindow": 1000000},
    }))
    ctx = a.session.context
    assert ctx["used"] == 1600 and ctx["window"] == 1000000 and ctx["model"] == "claude-opus-5-5" and not ctx["estimated"]


# ---------------------------------------------------------------- Anthropic API
class _Stream:
    def __init__(self, text, usage):
        self.text, self.usage = text, usage

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def __iter__(self):
        yield SimpleNamespace(type="text", text=self.text)

    def get_final_message(self):
        block = SimpleNamespace(model_dump=lambda exclude_none=True: {"type": "text", "text": self.text})
        return SimpleNamespace(usage=self.usage, content=[block], stop_reason="end_turn")


class _Client:
    def __init__(self, fail_with=None):
        self.calls, self.fail_with = [], fail_with
        self.messages = self

    def stream(self, **kw):
        self.calls.append(kw)
        if self.fail_with is not None and "extra_body" in kw:
            raise self.fail_with
        return _Stream("Hi.", SimpleNamespace(input_tokens=12, output_tokens=3, cache_read_input_tokens=3000, cache_creation_input_tokens=200))


def _bad_request(msg):
    import anthropic

    resp = httpx.Response(400, request=httpx.Request("POST", "https://api.anthropic.com/v1/messages"))
    return anthropic.BadRequestError(msg, response=resp, body=None)


def _api_llm(monkeypatch, client):
    from uniharness.llm import AnthropicLLM

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    llm = AnthropicLLM("claude-opus-5-5")
    llm.client = client
    return llm


def test_anthropic_api_gets_model_and_effort(cfg, monkeypatch):
    client = _Client()
    a = Agent(cfg, _api_llm(monkeypatch, client))
    list(a.send("hello"))
    assert client.calls[-1]["model"] == "claude-opus-5-5" and "extra_body" not in client.calls[-1]
    a.session.model, a.session.effort = "claude-sonnet-5-5", "xhigh"
    evs = list(a.send("again"))
    assert client.calls[-1]["model"] == "claude-sonnet-5-5"
    assert client.calls[-1]["extra_body"] == {"output_config": {"effort": "xhigh"}}
    ctx = a.session.context
    assert ctx == {**ctx, "used": 3212, "window": 200000, "model": "claude-sonnet-5-5", "estimated": False}
    assert [e for e in evs if e["type"] == "state"][-1]["state"]["context"]["used"] == 3212


def test_anthropic_api_retries_without_effort(cfg, monkeypatch):
    client = _Client(fail_with=_bad_request("output_config.effort: this model does not support effort"))
    a = Agent(cfg, _api_llm(monkeypatch, client))
    a.session.effort = "max"
    evs = list(a.send("hello"))
    assert len(client.calls) == 2 and "extra_body" in client.calls[0] and "extra_body" not in client.calls[1]
    notes = [e["message"] for e in evs if e["type"] == "error"]
    assert len(notes) == 1 and "effort" in notes[0]
    assert "".join(e["text"] for e in evs if e["type"] == "text") == "Hi."
    assert a.session.messages[-1]["content"] == [{"type": "text", "text": "Hi."}]


def test_anthropic_api_other_400s_are_not_retried(monkeypatch):
    client = _Client(fail_with=_bad_request("messages: roles must alternate"))
    llm = _api_llm(monkeypatch, client)
    with pytest.raises(Exception, match="alternate"):
        list(llm.stream([], [{"role": "user", "content": "x"}], [], 100, effort="high"))
    assert len(client.calls) == 1


# ---------------------------------------------------------------- context on the API path
def test_context_recorded_for_api_path(cfg):
    a = Agent(cfg, FakeLLM([[{"type": "text", "text": "hi"}]]))
    evs = list(a.send("hello"))
    ctx = a.session.context
    assert ctx["used"] == 100 and ctx["window"] is None and ctx["model"] == "fake-sonnet" and not ctx["estimated"] and ctx["at"] > 0
    assert [e for e in evs if e["type"] == "state"][-1]["state"]["context"] == ctx


def _sse(chunks):
    return "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"


def test_openai_compatible_effort_model_and_estimated_context(cfg):
    bodies = []

    def handler(request):
        bodies.append(json.loads(request.content))
        return httpx.Response(200, text=_sse([{"choices": [{"delta": {"content": "ok"}, "finish_reason": "stop"}]}]),
                              headers={"content-type": "text/event-stream"})

    llm = OpenAICompatLLM("http://x/v1", "qwen3:14b", transport=httpx.MockTransport(handler))
    a = Agent(cfg, llm)
    list(a.send("hello"))
    assert bodies[-1]["model"] == "qwen3:14b" and "reasoning_effort" not in bodies[-1]
    ctx = a.session.context
    assert ctx["estimated"] and ctx["used"] > 100 and ctx["window"] is None  # no usage reported: estimated
    a.session.model, a.session.effort = "qwen3:32b", "max"
    list(a.send("again"))
    assert bodies[-1]["model"] == "qwen3:32b" and bodies[-1]["reasoning_effort"] == "high"

    def with_usage(request):
        return httpx.Response(200, text=_sse([{"choices": [{"delta": {"content": "ok"}, "finish_reason": "stop"}]},
                                              {"choices": [], "usage": {"prompt_tokens": 777, "completion_tokens": 1}}]),
                              headers={"content-type": "text/event-stream"})

    a.llm = OpenAICompatLLM("http://x/v1", "m", transport=httpx.MockTransport(with_usage))
    list(a.send("third"))
    assert a.session.context["used"] == 777 and not a.session.context["estimated"]


def test_effort_refusal_is_remembered(tmp_path, monkeypatch):
    """A model that refuses an effort level is asked once, not on every turn."""
    monkeypatch.setenv("UNIHARNESS_DATA", str(tmp_path / "d"))
    from uniharness.agent import Agent
    from uniharness.config import Config
    from uniharness.llm import FakeLLM

    cfg = Config()
    cfg.ensure_dirs()

    class Refuses(FakeLLM):
        def stream(self, system, messages, tools, max_tokens, model=None, effort=None):
            if effort:
                yield ("notice", "no effort here")
            yield from super().stream(system, messages, tools, max_tokens, model=model, effort=None)

    llm = Refuses([[{"type": "text", "text": "a"}], [{"type": "text", "text": "b"}]])
    a = Agent(cfg, llm)
    a.session.effort = "high"
    first = list(a.send("one"))
    second = list(a.send("two"))
    assert sum(e["type"] == "error" for e in first) == 1
    assert not any(e["type"] == "error" for e in second)


# ---------------------------------------------------------------- Codex's own model list
def test_codex_models_come_from_its_cache(cfg, tmp_path, monkeypatch):
    home = tmp_path / "codex"
    home.mkdir()
    monkeypatch.setenv("CODEX_HOME", str(home))
    (home / "models_cache.json").write_text(json.dumps({"models": [
        {"slug": "gpt-b", "display_name": "GPT-B", "description": "Fast.", "visibility": "list", "priority": 2, "context_window": 500000},
        {"slug": "gpt-a", "display_name": "GPT-A", "description": "Smart.", "visibility": "list", "priority": 1, "context_window": 272000},
        {"slug": "internal", "display_name": "Internal", "visibility": "hide", "priority": 0},
    ]}))
    (home / "config.toml").write_text('model = "gpt-b"\n')
    from uniharness.cli_agents import codex_context_window

    by = {x["key"]: x for x in _app(cfg).get("/api/agents").json()["agents"]}
    assert by["codex"]["models"] == ["gpt-a", "gpt-b"]  # Codex's order, hidden ones left out
    assert by["codex"]["model_labels"]["gpt-a"] == "GPT-A · Smart."
    assert by["codex"]["default_model"] == "gpt-b"
    assert codex_context_window(None) == 500000 and codex_context_window("gpt-a") == 272000
    (home / "models_cache.json").write_text("not json")
    by = {x["key"]: x for x in _app(cfg).get("/api/agents").json()["agents"]}
    assert by["codex"]["models"] == []
