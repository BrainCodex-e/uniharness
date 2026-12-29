"""Harnessing any agent: tool server, OpenAI-compatible loop, CLI agents, settings & switching."""
import json
import shutil
import sys
from pathlib import Path

import httpx
import pytest

from uniharness import backends as B
from uniharness.agent import Agent
from uniharness.cli_agents import CLIAgentBackend, parse_codex, parse_gemini
from uniharness.config import Config
from uniharness.llm import FakeLLM
from uniharness.openai_compat import OpenAICompatLLM, to_openai_messages
from uniharness.toolhost import ToolHost, TurnBinding
from uniharness.turns import TurnRecorder, render_history

HERE = Path(__file__).parent


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("UNIHARNESS_DATA", str(tmp_path / "data"))
    for k in ("UNIHARNESS_AGENT", "UNIHARNESS_BACKEND", "UNIHARNESS_MODEL", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    c = Config()
    c.ensure_dirs()
    return c


def events_of(agent, text):
    return list(agent.send(text))


# ---------------------------------------------------------------- MCP tool host
def test_toolhost_speaks_mcp(cfg):
    import queue

    a = Agent(cfg, FakeLLM([]))
    rec = TurnRecorder(a, queue.Queue())
    host = ToolHost.get()
    tok = host.bind(TurnBinding(a.tools, rec.make_handler))
    url = host.url(tok)
    r = httpx.post(url, json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25"}})
    assert r.json()["result"]["protocolVersion"] == "2025-06-18"
    assert httpx.post(url, json={"jsonrpc": "2.0", "method": "notifications/initialized"}).status_code == 202
    tools = httpx.post(url, json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"}).json()["result"]["tools"]
    assert {"run_python", "brain_add", "probe_done"} <= {t["name"] for t in tools}
    res = httpx.post(url, json={"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "run_python", "arguments": {"code": "print(6*7)"}}}).json()["result"]
    assert res["content"][0]["text"].strip() == "42" and res["structuredContent"]["result"].strip() == "42" and not res["isError"]
    # the call was recorded into the session like any other tool call
    assert a.session.tool_meta and a.session.messages[-1]["role"] == "assistant"
    host.unbind(tok)
    assert httpx.post(url, json={"jsonrpc": "2.0", "id": 4, "method": "tools/list"}).status_code == 404


# ---------------------------------------------------------------- OpenAI-compatible
def sse(chunks):
    return "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"


def test_openai_compatible_runs_the_tool_loop(cfg):
    calls = []

    def handler(request: httpx.Request):
        body = json.loads(request.content)
        calls.append(body)
        if len(calls) == 1:
            chunks = [
                {"choices": [{"delta": {"content": "Let me check. "}}]},
                {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "c1", "function": {"name": "run_python", "arguments": '{"code": "pri'}}]}}]},
                {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": 'nt(6*7)"}'}}]}, "finish_reason": "tool_calls"}]},
                {"choices": [], "usage": {"prompt_tokens": 100, "completion_tokens": 9}},
            ]
        else:
            tool_msg = [m for m in body["messages"] if m["role"] == "tool"][0]
            chunks = [{"choices": [{"delta": {"content": f"It's {tool_msg['content'].strip()}."}, "finish_reason": "stop"}]}]
        return httpx.Response(200, text=sse(chunks), headers={"content-type": "text/event-stream"})

    llm = OpenAICompatLLM("http://local/v1", "qwen3:14b", transport=httpx.MockTransport(handler))
    a = Agent(cfg, llm)
    evs = events_of(a, "6 times 7?")
    text = "".join(e["text"] for e in evs if e["type"] == "text")
    assert text == "Let me check. It's 42."
    assert calls[0]["tools"][0]["type"] == "function" and calls[0]["messages"][0]["role"] == "system"
    assert [m["role"] for m in calls[1]["messages"]][-3:] == ["user", "assistant", "tool"]
    st = [e for e in evs if e["type"] == "state"][-1]["state"]
    assert st["cost_usd"] == 0 and st["billing"] == "local"


def test_openai_message_translation():
    msgs = [
        {"role": "user", "content": [{"type": "text", "text": "hi"}, {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "AAA"}}]},
        {"role": "assistant", "content": [{"type": "text", "text": "plot"}, {"type": "tool_use", "id": "t1", "name": "run_python", "input": {"code": "x"}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": [{"type": "text", "text": "ok"}, {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "BBB"}}]}]},
    ]
    out = to_openai_messages([{"type": "text", "text": "sys"}], msgs)
    assert out[1]["content"][1]["image_url"]["url"].startswith("data:image/png;base64,AAA")
    assert out[2]["tool_calls"][0]["function"]["arguments"] == '{"code": "x"}'
    assert out[3] == {"role": "tool", "tool_call_id": "t1", "content": "ok"}
    assert out[4]["role"] == "user" and "BBB" in out[4]["content"][1]["image_url"]["url"]  # figure re-shown to the model


# ---------------------------------------------------------------- CLI agents
def test_custom_cli_agent_end_to_end(cfg):
    cmd = f"{sys.executable} {HERE / 'fake_agent.py'} {{mcp_url}} {{prompt_file}}"
    a = Agent(cfg, CLIAgentBackend("custom", command=cmd))
    events_of(a, "/course Physics")
    evs = events_of(a, "what's 6*7?")
    text = "".join(e["text"] for e in evs if e["type"] == "text")
    assert "Python says 6*7 = 42." in text and "mention UniHarness: True" in text
    assert [e["name"] for e in evs if e["type"] == "tool_start"] == ["run_python"]
    assert [m["role"] for m in a.session.messages] == ["user", "assistant", "user", "assistant"]
    # stateless agents get the earlier conversation each turn
    evs = events_of(a, "and again?")
    prompt = next((cfg.data_dir / "agent_work" / a.session.id).glob("prompt.md")).read_text()
    assert "LEARNER: what's 6*7?" in prompt and "[used run_python" in prompt


def test_codex_and_gemini_commands(cfg, tmp_path):
    c = CLIAgentBackend("codex", model="gpt-6.2")
    argv, env, stdin = c.build_command("http://h/mcp/t", ["run_python", "brain_add"], tmp_path, tmp_path / "s.md", tmp_path / "p.md", ["/x.png"])
    joined = " ".join(argv)
    assert 'mcp_servers.uh.url="http://h/mcp/t"' in joined and "-s read-only" in joined and stdin
    assert 'mcp_servers.uh.tools.run_python.approval_mode="approve"' in joined and "-i /x.png" in joined
    g = CLIAgentBackend("gemini")
    argv, env, stdin = g.build_command("http://h/mcp/t", ["run_python"], tmp_path, tmp_path / "s.md", tmp_path / "p.md", [])
    assert env["GEMINI_CLI_TRUST_WORKSPACE"] == "true" and env["GEMINI_SYSTEM_MD"].endswith("s.md")
    assert json.loads((tmp_path / ".gemini" / "settings.json").read_text())["mcpServers"]["uh"]["trust"] is True
    assert "--allowed-mcp-server-names" in argv and "stream-json" in argv


def test_stream_parsers(cfg):
    import queue

    a = Agent(cfg, FakeLLM([]))
    a.session.messages.append({"role": "user", "content": [{"type": "text", "text": "q"}]})
    rec, st = TurnRecorder(a, queue.Queue()), {}
    parse_codex({"type": "item.completed", "item": {"type": "agent_message", "text": "Hi."}}, rec, st)
    parse_codex({"type": "turn.completed", "usage": {"input_tokens": 5, "output_tokens": 2}}, rec, st)
    parse_gemini({"type": "message", "role": "assistant", "content": " More.", "delta": True}, rec, st)
    parse_gemini({"type": "result", "status": "error", "error": {"message": "quota exceeded"}}, rec, st)
    assert a.session.messages[-1]["content"][0]["text"] == "Hi. More."
    assert st["error"] == "quota exceeded" and a.session.usage["input_tokens"] == 5
    a.session.messages.append({"role": "user", "content": [{"type": "text", "text": "newest"}]})
    h = render_history(a.session)
    assert "LEARNER: q" in h and "TUTOR: Hi. More." in h and "newest" not in h  # newest is sent separately


def test_codex_cached_tokens_count_once(cfg):
    import queue

    a = Agent(cfg, FakeLLM([]))
    rec = TurnRecorder(a, queue.Queue())
    parse_codex({"type": "turn.completed", "usage": {"input_tokens": 403574, "cached_input_tokens": 346598,
                 "cache_write_input_tokens": 100, "output_tokens": 2062}}, rec, {})
    assert a.session.usage == dict(input_tokens=56876, cache_read=346598, cache_write=100, output_tokens=2062)
    assert a.session.ui_state("codex")["tokens"] == 405636


def test_codex_thread_keeps_messages_and_reasoning_apart(cfg):
    import asyncio
    import queue

    from uniharness.codex_thread import CodexThread

    ids = {"threadId": "t", "turnId": "u"}
    note = lambda method, **p: {"method": method, "params": {**ids, **p}}  # noqa: E731
    think = lambda item, i, text: note("item/reasoning/summaryTextDelta", itemId=item, summaryIndex=i, delta=text)  # noqa: E731
    msgs = iter([
        think("r1", 0, "One"), think("r1", 0, "."), think("r1", 1, "Two."),
        note("item/completed", item={"id": "r1", "type": "reasoning", "summary": ["One.", "Two."]}),
        note("item/agentMessage/delta", itemId="m1", delta="Let me"), note("item/agentMessage/delta", itemId="m1", delta=" check."),
        note("item/completed", item={"id": "m1", "type": "agentMessage", "text": "Let me check."}),
        note("item/completed", item={"id": "m2", "type": "agentMessage", "text": "It's 42."}),
        {"method": "turn/completed", "params": {"threadId": "t", "turn": {"id": "u", "status": "completed"}}},
    ])
    t = CodexThread.__new__(CodexThread)
    t.thread, t.synced, t.told = "t", -1, {}
    t.request, t.receive = lambda *a: {"turn": {"id": "u"}}, lambda: next(msgs)
    a = Agent(cfg, FakeLLM([]))
    a.session.messages.append({"role": "user", "content": [{"type": "text", "text": "6*7?"}]})
    rec = TurnRecorder(a, queue.Queue())
    asyncio.run(t.turn(a, rec, a.session.messages[-1]["content"], {}, None))
    assert a.session.messages[-1]["content"] == [{"type": "text", "text": "Let me check.\n\nIt's 42."}]
    assert a.session.thinking["1"]["text"] == "One.\n\nTwo."
    assert "".join(e["text"] for e in list(rec.events.queue) if e["type"] == "thinking") == "One.\n\nTwo."


def test_missing_cli_is_reported(cfg):
    a = Agent(cfg, CLIAgentBackend("codex", binary="definitely-not-installed-xyz"))
    evs = events_of(a, "hi")
    assert any(e["type"] == "error" and "isn't installed" in e["message"] for e in evs)


# ---------------------------------------------------------------- settings & switching
def test_settings_and_factory(cfg, monkeypatch):
    s = B.load_settings(cfg)
    assert s["agent"] == "claude-code"
    s["agent"] = "openai-compatible"
    s["openai_compatible"] = {"preset": "openrouter", "base_url": "https://openrouter.ai/api/v1", "api_key_env": "OPENROUTER_API_KEY", "model": "x/y"}
    B.save_settings(cfg, s)
    assert B.load_settings(cfg)["agent"] == "openai-compatible"
    with pytest.raises(RuntimeError, match="OPENROUTER_API_KEY"):
        B.make_backend(cfg)
    monkeypatch.setenv("OPENROUTER_API_KEY", "k")
    assert isinstance(B.make_backend(cfg), OpenAICompatLLM)
    monkeypatch.setenv("UNIHARNESS_BACKEND", "subscription")  # legacy names still work
    assert B.load_settings(cfg)["agent"] == "claude-code"
    assert {x["key"] for x in [B.agent_status(cfg, k) for k in B.AGENTS]} == set(B.AGENTS)


def test_switch_agent_from_the_api(cfg, monkeypatch):
    from fastapi.testclient import TestClient

    from uniharness.server import create_app

    c = TestClient(create_app(cfg, lambda: FakeLLM([[{"type": "text", "text": "hi"}]]), managed=True))
    sid = c.post("/api/sessions").json()["state"]["id"]
    info = c.get("/api/agents").json()
    assert info["settings"]["agent"] == "claude-code" and len(info["agents"]) == 6 and "ollama" in info["endpoint_presets"]
    cmd = f"{sys.executable} {HERE / 'fake_agent.py'} {{mcp_url}} {{prompt_file}}"
    r = c.put("/api/agents", json={"agent": "custom", "custom": {"command": cmd, "label": "Mine"}})
    assert r.json()["ok"]
    out = c.post(f"/api/sessions/{sid}/chat", data={"text": "6*7?"}).text
    assert "Python says 6*7 = 42." in out
    bad = c.put("/api/agents", json={"agent": "anthropic-api"})
    assert bad.status_code == 400 and "ANTHROPIC_API_KEY" in bad.json()["error"]


# ---------------------------------------------------------------- real CLIs against fake model servers
needs_codex = pytest.mark.skipif(not shutil.which("codex"), reason="codex CLI not installed")
needs_gemini = pytest.mark.skipif(not shutil.which("gemini"), reason="gemini CLI not installed")


@needs_codex
def test_real_codex_cli_calls_harness_tools(cfg, tmp_path, monkeypatch):
    from fakes import fake_codex_server

    requests = []
    port = fake_codex_server(requests)
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    (tmp_path / "config.toml").write_text(f'''model_provider="fake"
[model_providers.fake]
name="fake"
base_url="http://127.0.0.1:{port}/v1"
wire_api="responses"
requires_openai_auth=false
''')
    a = Agent(cfg, CLIAgentBackend("codex"))
    a.session.model, a.session.effort = "gpt-6.2-sol", "low"
    a.session.parked = [{"text": "a remembered detail"}]
    try:
        evs = events_of(a, "6*7?")
        assert not [e for e in evs if e["type"] == "error"]
        assert [e["name"] for e in evs if e["type"] == "tool_start"] == ["run_python"]
        assert "the answer is 42" in "".join(e.get("text", "") for e in evs if e["type"] == "text")
        assert a.session.context["used"] == 5 and not a.session.context["estimated"]
        assert a.session.context["usage"] == dict(input_tokens=4, cache_read=6, cache_write=0, output_tokens=10)
        assert a.session.ui_state("codex")["tokens"] == 20
        thread = a._codex.thread
        evs = events_of(a, "and now?")
        assert not [e for e in evs if e["type"] == "error"]
        assert a._codex.thread == thread and len(requests) == 3
        assert "conversation_so_far" not in json.dumps(requests[-1]["input"])
        assert json.dumps(requests[-1]["input"]).count("a remembered detail") == 1
        assert "ask_code" not in json.dumps(requests[0])
        assert requests[0]["reasoning"]["effort"] == "low"
        assert a.session.context["usage"]["cache_read"] == 3
        assert a.session.ui_state("codex")["tokens"] == 30
        a._codex.close()
        evs = events_of(a, "again?")
        assert not [e for e in evs if e["type"] == "error"]
        assert a._codex.thread != thread and "conversation_so_far" in json.dumps(requests[-1]["input"])
        assert "a remembered detail" in json.dumps(requests[-1]["input"])
        thread = a._codex.thread
        evs = events_of(a, "give me a Python exercise")
        assert not [e for e in evs if e["type"] == "error"]
        assert a._codex.thread != thread and "ask_code" in json.dumps(requests[-1])
    finally:
        if a._codex:
            a._codex.close()


@needs_gemini
def test_real_gemini_cli_calls_harness_tools(cfg, tmp_path, monkeypatch):
    from fakes import fake_gemini_server

    port = fake_gemini_server()
    home = tmp_path / "home"
    (home / ".gemini").mkdir(parents=True)
    (home / ".gemini" / "settings.json").write_text(json.dumps({"security": {"auth": {"selectedType": "gemini-api-key"}}}))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("GEMINI_API_KEY", "fake")
    monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", f"http://127.0.0.1:{port}")
    monkeypatch.setenv("GEMINI_CLI_NO_RELAUNCH", "true")
    a = Agent(cfg, CLIAgentBackend("gemini", model="gemini-2.5-flash"))
    evs = events_of(a, "6*7?")
    assert [e["name"] for e in evs if e["type"] == "tool_start"] == ["run_python"]
    assert "the answer is 42" in "".join(e.get("text", "") for e in evs if e["type"] == "text")
