"""The model's reasoning ("thinking"): live events, kept for reload, never fed to another agent, and a setting."""
import json
import queue
from types import SimpleNamespace

import claude_agent_sdk as sdk
import httpx
import pytest

from uniharness import backends as B
from uniharness.agent import Agent, well_formed
from uniharness.cli_agents import CLIAgentBackend, parse_codex
from uniharness.config import Config
from uniharness.llm import FakeLLM
from uniharness.openai_compat import OpenAICompatLLM, to_openai_messages
from uniharness.session import Session
from uniharness.subscription import SubscriptionBackend, thinking_option
from uniharness.turns import TurnRecorder, render_history

SIG = "EqQBCkYIARgCKkBsig=="
THOUGHT = "The learner wants 2+2. I'll check it with Python first."
THOUGHT2 = "Python printed 4, so answer briefly."


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("UNIHARNESS_DATA", str(tmp_path / "data"))
    c = Config()
    c.ensure_dirs()
    return c


def set_show(cfg, on: bool):
    s = B.load_settings(cfg)
    s["show_thinking"] = on
    B.save_settings(cfg, s)


def drain(q):
    out = []
    while not q.empty():
        out.append(q.get())
    return out


def kinds(evs, keep=("thinking", "thinking_done", "text", "tool_start", "tool_end")):
    """Event types in order, with runs of the same streaming type collapsed."""
    out = []
    for e in evs:
        if e["type"] in keep and not (out and out[-1] == e["type"] and e["type"] in ("thinking", "text")):
            out.append(e["type"])
    return out


def api_script():
    return [
        [{"type": "thinking", "thinking": THOUGHT, "signature": SIG},
         {"type": "tool_use", "id": "toolu_1", "name": "run_python", "input": {"code": "print(2+2)"}}],
        [{"type": "thinking", "thinking": THOUGHT2, "signature": SIG + "2"}, {"type": "text", "text": "It's 4."}],
    ]


# ---------------------------------------------------------------- API path (UniHarness runs the loop)
def test_api_path_streams_keeps_and_sends_back_thinking(cfg):
    llm = FakeLLM(api_script())
    a = Agent(cfg, llm)
    evs = list(a.send("what is 2+2?"))
    assert kinds(evs) == ["thinking", "thinking_done", "tool_start", "tool_end", "thinking", "thinking_done", "text"]
    th = [e for e in evs if e["type"] == "thinking"]
    assert "".join(e["text"] for e in th) == THOUGHT + THOUGHT2
    done = [e for e in evs if e["type"] == "thinking_done"]
    assert all(isinstance(e["secs"], float) and e["secs"] >= 0 for e in done)
    # summaries were asked for, and the signed block went back unchanged and first on the next call
    assert llm.calls[0]["thinking"] is True
    sent = llm.calls[1]["messages"]
    assistant = [m for m in sent if m["role"] == "assistant"][-1]
    assert assistant["content"][0] == {"type": "thinking", "thinking": THOUGHT, "signature": SIG}
    assert assistant["content"][1]["type"] == "tool_use"
    # stored for display beside the messages, keyed by the assistant message index
    s = a.session
    assert s.messages[1]["content"][0]["type"] == "thinking"
    assert s.thinking["1"]["text"] == THOUGHT and s.thinking["3"]["text"] == THOUGHT2
    # transcript: the thinking part comes first for each assistant message, raw blocks never show as text
    parts = a.transcript()[-1]["parts"]
    assert [p["kind"] for p in parts] == ["thinking", "tool", "thinking", "text"]
    assert parts[0] == {"kind": "thinking", "text": THOUGHT, "secs": s.thinking["1"]["secs"]}
    assert parts[-1]["text"] == "It's 4."
    # survives a reload from disk
    again = Session.load(cfg.sessions_dir, s.id)
    assert again.thinking == s.thinking
    # other agents never get it: plain-text history and the OpenAI conversion leave it out
    s.messages.append({"role": "user", "content": [{"type": "text", "text": "next"}]})
    hist = render_history(s)
    assert THOUGHT not in hist and THOUGHT2 not in hist and "It's 4." in hist
    oa = to_openai_messages([{"type": "text", "text": "sys"}], s.messages)
    assert THOUGHT not in json.dumps(oa) and SIG not in json.dumps(oa)


def test_api_path_hidden_when_setting_off(cfg):
    set_show(cfg, False)
    llm = FakeLLM(api_script())
    a = Agent(cfg, llm)
    evs = list(a.send("what is 2+2?"))
    assert not any(e["type"] in ("thinking", "thinking_done") for e in evs)
    assert llm.calls[0]["thinking"] is False  # not asked for
    assert a.session.thinking == {}
    assert all(p["kind"] != "thinking" for p in a.transcript()[-1]["parts"])
    # blocks the API did return still go back unchanged (continuity), just not shown
    assert llm.calls[1]["messages"][1]["content"][0]["signature"] == SIG


def test_backend_without_thinking_argument_still_works(cfg):
    class Old(FakeLLM):
        def stream(self, system, messages, tools, max_tokens, model=None, effort=None):
            yield from super().stream(system, messages, tools, max_tokens, model=model, effort=effort)

    a = Agent(cfg, Old([[{"type": "text", "text": "hi"}]]))
    evs = list(a.send("hello"))
    assert "".join(e.get("text", "") for e in evs if e["type"] == "text") == "hi"


# ---------------------------------------------------------------- AnthropicLLM against a fake client
class _Stream:
    def __init__(self, events, final):
        self.events, self.final = events, final

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def __iter__(self):
        return iter(self.events)

    def get_final_message(self):
        return self.final


def _block(d):
    return SimpleNamespace(model_dump=lambda exclude_none=True: dict(d))


class _ThinkingClient:
    def __init__(self, reject_thinking=False):
        self.calls, self.reject = [], reject_thinking
        self.messages = self

    def stream(self, **kw):
        self.calls.append(kw)
        if self.reject and "thinking" in kw:
            import anthropic

            resp = httpx.Response(400, request=httpx.Request("POST", "https://api.anthropic.com/v1/messages"))
            raise anthropic.BadRequestError("thinking.type adaptive is not supported for this model", response=resp, body=None)
        usage = SimpleNamespace(input_tokens=10, output_tokens=5, cache_read_input_tokens=0, cache_creation_input_tokens=0)
        content = [_block({"type": "thinking", "thinking": THOUGHT, "signature": SIG}),
                   _block({"type": "redacted_thinking", "data": "opaque=="}),
                   _block({"type": "tool_use", "id": "toolu_9", "name": "run_python", "input": {"code": "1"}, "caller": None})]
        evs = [SimpleNamespace(type="thinking", thinking=THOUGHT[:10]), SimpleNamespace(type="thinking", thinking=THOUGHT[10:])]
        return _Stream(evs, SimpleNamespace(usage=usage, content=content, stop_reason="tool_use"))


def _api(monkeypatch, client):
    from uniharness.llm import AnthropicLLM

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    llm = AnthropicLLM("claude-opus-5-5")
    llm.client = client
    return llm


def test_anthropic_llm_requests_summaries_and_keeps_signed_blocks(monkeypatch):
    client = _ThinkingClient()
    llm = _api(monkeypatch, client)
    out = list(llm.stream([], [{"role": "user", "content": "hi"}], [], 1000, thinking=True))
    assert client.calls[0]["thinking"] == {"type": "adaptive", "display": "summarized"}
    assert [k for k, _ in out[:-1]] == ["thinking", "thinking"]
    assert "".join(p for k, p in out if k == "thinking") == THOUGHT
    final = out[-1][1]
    assert final.content[0] == {"type": "thinking", "thinking": THOUGHT, "signature": SIG}
    assert final.content[1] == {"type": "redacted_thinking", "data": "opaque=="}  # untouched
    assert final.content[2] == {"type": "tool_use", "id": "toolu_9", "name": "run_python", "input": {"code": "1"}}
    list(llm.stream([], [{"role": "user", "content": "hi"}], [], 1000))
    assert "thinking" not in client.calls[-1]  # off: not requested


def test_anthropic_llm_drops_thinking_for_models_that_refuse_it(monkeypatch):
    client = _ThinkingClient(reject_thinking=True)
    llm = _api(monkeypatch, client)
    out = list(llm.stream([], [{"role": "user", "content": "hi"}], [], 1000, thinking=True))
    assert out[-1][0] == "final" and not any(k == "notice" for k, _ in out)
    assert "thinking" in client.calls[0] and "thinking" not in client.calls[1]
    list(llm.stream([], [{"role": "user", "content": "hi"}], [], 1000, thinking=True))
    assert len(client.calls) == 3 and "thinking" not in client.calls[2]  # remembered: not asked again


# ---------------------------------------------------------------- well_formed / trimming
def test_well_formed_keeps_thinking_and_redacted_blocks_in_place():
    th = {"type": "thinking", "thinking": THOUGHT, "signature": SIG}
    red = {"type": "redacted_thinking", "data": "opaque=="}
    empty_th = {"type": "thinking", "thinking": "", "signature": "omitted-sig"}  # display omitted: text empty, signature kept
    msgs = [
        {"role": "user", "content": [{"type": "text", "text": "q"}]},
        {"role": "assistant", "content": [th, red, {"type": "text", "text": "Let me check."},
                                          {"type": "tool_use", "id": "t1", "name": "run_python", "input": {}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "4"}]},
        {"role": "assistant", "content": [empty_th, {"type": "text", "text": "4."}]},
        {"role": "assistant", "content": [dict(th, signature="s3"), {"type": "text", "text": " Done."}]},  # merged, in place
    ]
    out = well_formed(json.loads(json.dumps(msgs)))
    assert out[1]["content"][:2] == [th, red]
    assert out[3]["content"] == [empty_th, {"type": "text", "text": "4."}, dict(th, signature="s3"), {"type": "text", "text": " Done."}]


def test_trimmed_messages_keep_thinking(cfg):
    a = Agent(cfg, FakeLLM([]))
    th = {"type": "thinking", "thinking": THOUGHT, "signature": SIG}
    a.session.messages = [
        {"role": "user", "content": [{"type": "text", "text": "q"}]},
        {"role": "assistant", "content": [th, {"type": "tool_use", "id": "t1", "name": "run_python", "input": {}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "4"}]},
    ]
    assert a._trimmed_messages()[1]["content"][0] == th


# ---------------------------------------------------------------- Claude Code (TurnRecorder over SDK messages)
def ev(event):
    return sdk.StreamEvent(uuid="u", session_id="s", event=event, parent_tool_use_id=None)


def result():
    return sdk.ResultMessage(subtype="success", duration_ms=1, duration_api_ms=1, is_error=False, num_turns=1,
                             session_id="sdk-1", usage={"input_tokens": 10, "output_tokens": 2}, result="ok")


def test_turn_recorder_streams_and_stores_thinking(cfg):
    a = Agent(cfg, FakeLLM([]))
    a.session.messages.append({"role": "user", "content": [{"type": "text", "text": "q"}]})
    q = queue.Queue()
    rec = TurnRecorder(a, q)
    rec.handle(ev({"type": "content_block_start", "index": 0, "content_block": {"type": "thinking", "thinking": ""}}))
    rec.handle(ev({"type": "content_block_delta", "index": 0, "delta": {"type": "thinking_delta", "thinking": "The learner "}}))
    rec.handle(ev({"type": "content_block_delta", "index": 0, "delta": {"type": "thinking_delta", "thinking": "wants 2+2."}}))
    rec.handle(sdk.AssistantMessage(content=[sdk.ThinkingBlock("The learner wants 2+2.", SIG)], model="m", message_id="m1"))
    rec.handle(ev({"type": "content_block_start", "index": 1, "content_block": {"type": "text", "text": ""}}))
    rec.handle(ev({"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": "It's 4."}}))
    rec.handle(sdk.AssistantMessage(content=[sdk.TextBlock("It's 4.")], model="m", message_id="m1"))
    rec.handle(result())
    evs = drain(q)
    assert [e["type"] for e in evs] == ["thinking", "thinking", "thinking_done", "text"]
    assert evs[0]["text"] == "The learner " and isinstance(evs[2]["secs"], float)
    assert a.session.messages[1] == {"role": "assistant", "content": [{"type": "text", "text": "It's 4."}]}  # no raw block
    assert a.session.thinking == {"1": {"text": "The learner wants 2+2.", "secs": a.session.thinking["1"]["secs"]}}
    assert a.transcript()[-1]["parts"][0]["kind"] == "thinking"


def test_turn_recorder_without_partial_events_and_tools(cfg):
    import asyncio

    a = Agent(cfg, FakeLLM([]))
    a.session.messages.append({"role": "user", "content": [{"type": "text", "text": "q"}]})
    q = queue.Queue()
    rec = TurnRecorder(a, q)
    rec.handle(sdk.AssistantMessage(content=[sdk.ThinkingBlock(THOUGHT, SIG),
                                             sdk.ToolUseBlock(id="tu1", name="mcp__uh__run_python", input={"code": "print(2+2)"})],
                                    model="m", message_id="m1"))
    asyncio.run(rec.make_handler(a.tools["run_python"])({"code": "print(2+2)"}))
    rec.handle(sdk.AssistantMessage(content=[sdk.ThinkingBlock("first", "s1"), sdk.ThinkingBlock("second", "s2"),
                                             sdk.TextBlock("It's 4.")], model="m", message_id="m2"))
    rec.handle(result())
    evs = drain(q)
    assert kinds(evs) == ["thinking", "thinking_done", "tool_start", "tool_end", "thinking", "thinking_done", "text"]
    assert evs[0]["text"] == THOUGHT  # shown whole when no deltas arrived
    assert "".join(e["text"] for e in evs if e["type"] == "thinking") == THOUGHT + "first\n\nsecond"  # live matches stored
    assert a.session.thinking["1"]["text"] == THOUGHT
    assert a.session.thinking["3"]["text"] == "first\n\nsecond"  # several blocks for one message are joined
    assert all(b["type"] != "thinking" for m in a.session.messages for b in m["content"])


def test_turn_recorder_hides_thinking_when_off(cfg):
    set_show(cfg, False)
    a = Agent(cfg, FakeLLM([]))
    a.session.messages.append({"role": "user", "content": [{"type": "text", "text": "q"}]})
    q = queue.Queue()
    rec = TurnRecorder(a, q)
    rec.handle(ev({"type": "content_block_delta", "index": 0, "delta": {"type": "thinking_delta", "thinking": "hmm"}}))
    rec.handle(sdk.AssistantMessage(content=[sdk.ThinkingBlock("hmm", SIG), sdk.TextBlock("Hi.")], model="m", message_id="m1"))
    rec.handle(result())
    assert [e["type"] for e in drain(q)] == ["text"]
    assert a.session.thinking == {}


def test_claude_code_options_ask_for_summaries_per_setting(cfg, monkeypatch):
    assert thinking_option(True) == {"type": "adaptive", "display": "summarized"}
    assert thinking_option(False) is None
    captured = {}

    async def fake_query(prompt, options):
        captured["options"] = options
        async for _ in prompt:
            pass
        yield result()

    monkeypatch.setattr(sdk, "query", fake_query)
    a = Agent(cfg, SubscriptionBackend(None, "sonnet"))
    list(a.send("hello"))
    assert captured["options"].thinking == {"type": "adaptive", "display": "summarized"}
    set_show(cfg, False)
    list(a.send("again"))
    assert captured["options"].thinking is None  # Claude Code's own default (newer models: omitted)


# ---------------------------------------------------------------- Codex
def test_parse_codex_reasoning_items(cfg):
    a = Agent(cfg, FakeLLM([]))
    a.session.messages.append({"role": "user", "content": [{"type": "text", "text": "q"}]})
    q, st = queue.Queue(), {}
    rec = TurnRecorder(a, q)
    # the shape codex 0.175 `exec --json` prints with model_reasoning_summary="auto"
    parse_codex({"type": "item.completed", "item": {"id": "item_0", "type": "reasoning", "text": "**Planning**\nCheck 2+2."}}, rec, st)
    parse_codex({"type": "item.completed", "item": {"id": "item_1", "type": "reasoning", "text": "**Answer**\nIt's 4."}}, rec, st)
    parse_codex({"type": "item.completed", "item": {"id": "item_2", "type": "agent_message", "text": "It's 4."}}, rec, st)
    rec.finish_thinking()
    evs = drain(q)
    assert kinds(evs) == ["thinking", "thinking_done", "text"]
    assert "".join(e["text"] for e in evs if e["type"] == "thinking") == "**Planning**\nCheck 2+2.\n\n**Answer**\nIt's 4."
    assert a.session.thinking["1"]["text"] == "**Planning**\nCheck 2+2.\n\n**Answer**\nIt's 4."
    assert a.session.messages[1]["content"] == [{"type": "text", "text": "It's 4."}]


def test_parse_codex_streamed_reasoning_updates(cfg):
    a = Agent(cfg, FakeLLM([]))
    a.session.messages.append({"role": "user", "content": [{"type": "text", "text": "q"}]})
    q, st = queue.Queue(), {}
    rec = TurnRecorder(a, q)
    parse_codex({"type": "item.started", "item": {"id": "r", "type": "reasoning", "text": ""}}, rec, st)
    parse_codex({"type": "item.updated", "item": {"id": "r", "type": "reasoning", "text": "Check"}}, rec, st)
    parse_codex({"type": "item.completed", "item": {"id": "r", "type": "reasoning", "text": "Check 2+2."}}, rec, st)
    parse_codex({"type": "item.completed", "item": {"id": "m", "type": "agent_message", "text": "4"}}, rec, st)
    evs = drain(q)
    assert [e.get("text") for e in evs if e["type"] == "thinking"] == ["Check", " 2+2."]
    assert a.session.thinking["1"]["text"] == "Check 2+2."


def test_codex_command_asks_for_summaries_only_when_shown(tmp_path):
    c = CLIAgentBackend("codex")
    args = ("http://h/mcp/t", [], tmp_path, tmp_path / "s.md", tmp_path / "p.md", [])
    assert 'model_reasoning_summary="auto"' in c.build_command(*args, thinking=True)[0]
    assert not any("model_reasoning_summary" in x for x in c.build_command(*args)[0])
    g = CLIAgentBackend("gemini")
    assert not any("reasoning" in x for x in g.build_command(*args, thinking=True)[0])  # stream-json has no thoughts


# ---------------------------------------------------------------- OpenAI-compatible endpoints
def _sse(chunks):
    return ("".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n").encode()


def _compat(chunks):
    def handler(request):
        return httpx.Response(200, content=_sse(chunks), headers={"content-type": "text/event-stream"})

    return OpenAICompatLLM("http://local/v1", "qwen3", transport=httpx.MockTransport(handler))


def test_openai_compat_reasoning_deltas(cfg):
    chunks = [
        {"choices": [{"delta": {"role": "assistant", "reasoning_content": "Okay, "}}]},
        {"choices": [{"delta": {"reasoning_content": "2+2 is 4."}}]},
        {"choices": [{"delta": {"reasoning": "Ollama-style."}}]},
        {"choices": [{"delta": {"content": "It's 4."}}]},
        {"choices": [{"delta": {}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 3, "completion_tokens": 4}},
    ]
    out = list(_compat(chunks).stream([{"type": "text", "text": "sys"}], [{"role": "user", "content": "q"}], [], 100))
    assert out[:4] == [("thinking", "Okay, "), ("thinking", "2+2 is 4."), ("thinking", "Ollama-style."), ("text", "It's 4.")]
    assert out[-1][1].content == [{"type": "text", "text": "It's 4."}]  # reasoning is never put in the history
    a = Agent(cfg, _compat(chunks))
    evs = list(a.send("q"))
    assert kinds(evs) == ["thinking", "thinking_done", "text"]
    assert a.session.thinking["1"]["text"] == "Okay, 2+2 is 4.Ollama-style."
    assert a.transcript()[-1]["parts"][0]["kind"] == "thinking"
    set_show(cfg, False)
    b = Agent(cfg, _compat(chunks))
    assert kinds(list(b.send("q"))) == ["text"] and b.session.thinking == {}


# ---------------------------------------------------------------- the setting over HTTP
def test_show_thinking_setting_in_agents_api(cfg):
    from fastapi.testclient import TestClient

    from uniharness.server import create_app

    c = TestClient(create_app(cfg, lambda: FakeLLM([[{"type": "text", "text": "hi"}]]), managed=True))
    assert c.get("/api/agents").json()["settings"]["show_thinking"] is True
    assert c.put("/api/agents", json={"show_thinking": False}).json()["ok"]
    assert c.get("/api/agents").json()["settings"]["show_thinking"] is False
    assert B.load_settings(cfg)["show_thinking"] is False
    bad = c.put("/api/agents", json={"show_thinking": "yes"})
    assert bad.status_code == 400 and "show_thinking" in bad.json()["error"]
    assert c.put("/api/agents", json={"show_thinking": True}).json()["ok"]
    assert B.load_settings(cfg)["show_thinking"] is True


def test_old_thinking_is_dropped_but_current_step_keeps_it(tmp_path, monkeypatch):
    monkeypatch.setenv("UNIHARNESS_DATA", str(tmp_path / "d"))
    from uniharness.agent import Agent
    from uniharness.config import Config
    from uniharness.llm import FakeLLM

    cfg = Config()
    cfg.ensure_dirs()
    a = Agent(cfg, FakeLLM([[{"type": "text", "text": "x"}]]))
    th = {"type": "thinking", "thinking": "hmm", "signature": "sig"}
    a.session.messages = [
        {"role": "user", "content": [{"type": "text", "text": "q1"}]},
        {"role": "assistant", "content": [th, {"type": "text", "text": "a1"}]},
        {"role": "user", "content": [{"type": "text", "text": "q2"}]},
        {"role": "assistant", "content": [dict(th), {"type": "tool_use", "id": "t1", "name": "run_python", "input": {}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "1"}]},
    ]
    out = a._trimmed_messages()
    assert all(b["type"] != "thinking" for b in out[1]["content"])  # older turn: dropped
    assert out[3]["content"][0] == th  # current tool-use step: kept, unchanged, first
