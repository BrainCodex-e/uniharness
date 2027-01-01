"""The subscription backend, replaying realistic Claude Agent SDK message sequences (no CLI, no login)."""
import asyncio
import queue

import claude_agent_sdk as sdk
import pytest

from uniharness.agent import Agent
from uniharness.config import Config
from uniharness.llm import FakeLLM
from uniharness.subscription import SubscriptionBackend
from uniharness.turns import TurnRecorder, explain_error, to_mcp_content


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("UNIHARNESS_DATA", str(tmp_path / "data"))
    c = Config()
    c.ensure_dirs()
    return c


def drain(q):
    out = []
    while not q.empty():
        out.append(q.get())
    return out


def delta(t):
    return sdk.StreamEvent(uuid="u", session_id="s", event={"type": "content_block_delta", "delta": {"type": "text_delta", "text": t}}, parent_tool_use_id=None)


def assistant(blocks, mid):
    return sdk.AssistantMessage(content=blocks, model="m", message_id=mid)


def result(**kw):
    base = dict(subtype="success", duration_ms=1, duration_api_ms=1, is_error=False, num_turns=2, session_id="sdk-123",
                usage={"input_tokens": 100, "output_tokens": 20}, result="ok")
    base.update(kw)
    return sdk.ResultMessage(**base)


def test_turn_recorder_full_tool_cycle(cfg):
    a = Agent(cfg, FakeLLM([]))
    a.session.messages.append({"role": "user", "content": [{"type": "text", "text": "check 2+2"}]})
    q = queue.Queue()
    rec = TurnRecorder(a, q)
    # model streams text, then announces a tool call
    rec.handle(delta("Let me "))
    rec.handle(delta("check."))
    rec.handle(assistant([sdk.TextBlock("Let me check."),
                          sdk.ToolUseBlock(id="tu1", name="mcp__uh__run_python", input={"code": "print(2+2)"})], "m1"))
    # Claude Code executes the tool through our MCP handler
    out = asyncio.run(rec.make_handler(a.tools["run_python"])({"code": "print(2+2)"}))
    assert out["content"][0]["text"].strip() == "4"
    # secret tool: inputs hidden from UI
    asyncio.run(rec.make_handler(a.tools["commit_answer"])({"summary": "s", "answer": "4"}))
    rec.handle(assistant([sdk.TextBlock("It's 4.")], "m2"))
    rec.handle(result())
    evs = drain(q)
    text = "".join(e["text"] for e in evs if e["type"] == "text")
    assert text == "Let me check.It's 4."  # streamed once, second block shown from the final message
    starts = [e for e in evs if e["type"] == "tool_start"]
    assert starts[0]["id"] == "tu1" and starts[0]["name"] == "run_python"
    assert starts[1]["secret"] and starts[1]["input"] is None
    # history is in Anthropic format, so transcript + context trimming keep working
    roles = [m["role"] for m in a.session.messages]
    # announced call -> result; the unannounced (CLI-style) call gets its own tool_use turn
    assert roles == ["user", "assistant", "user", "assistant", "user", "assistant"]
    assert a.session.messages[3]["content"][0]["name"] == "commit_answer"
    assert a.session.messages[2]["content"][0]["tool_use_id"] == "tu1"
    assert a.session.sdk_session_id == "sdk-123"
    assert a.session.usage["input_tokens"] == 100
    t = a.transcript()
    assert any(p.get("kind") == "tool" and p["name"] == "run_python" for p in t[-1]["parts"])


def test_error_result_shown_once_and_explained(cfg):
    a = Agent(cfg, FakeLLM([]))
    q = queue.Queue()
    rec = TurnRecorder(a, q)
    rec.handle(sdk.AssistantMessage(content=[sdk.TextBlock("Authentication error")], model="m", error="authentication_failed"))
    rec.handle(result(is_error=True, subtype="error_during_execution", result="Authentication error · please /login"))
    evs = drain(q)
    assert [e["type"] for e in evs] == ["error"]
    assert "isn't signed in" in evs[0]["message"] and rec.errored
    assert "usage limit" in explain_error("Claude usage limit reached")


def test_images_become_mcp_images():
    blocks = [{"type": "text", "text": "plot"}, {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "AAA"}}]
    assert to_mcp_content(blocks)[1] == {"type": "image", "data": "AAA", "mimeType": "image/png"}
    assert to_mcp_content("hi") == [{"type": "text", "text": "hi"}]


def test_agent_routes_to_run_turn_and_hides_cost(cfg):
    class StubBackend(SubscriptionBackend):
        def run_turn(self, agent, content):
            agent.session.messages.append({"role": "assistant", "content": [{"type": "text", "text": "hello"}]})
            yield {"type": "text", "text": "hello"}

    a = Agent(cfg, StubBackend())
    evs = list(a.send("/course Chemistry"))
    evs = list(a.send("hi"))
    assert "".join(e.get("text", "") for e in evs if e["type"] == "text") == "hello"
    st = [e for e in evs if e["type"] == "state"][-1]["state"]
    assert st["billing"] == "subscription" and st["cost_usd"] == 0


def test_options_disable_builtin_tools(cfg, monkeypatch):
    captured = {}

    async def fake_query(prompt, options):
        captured["options"] = options
        async for m in prompt:
            captured["prompt"] = m
        yield result()

    monkeypatch.setattr(sdk, "query", fake_query)
    a = Agent(cfg, SubscriptionBackend(None, "sonnet"))
    list(a.send("hello"))
    o = captured["options"]
    assert o.tools == ["WebSearch", "WebFetch"] and o.setting_sources == []  # read-only web, no shell/edits
    assert o.strict_mcp_config and list(o.mcp_servers) == ["uh"]  # no connectors from the learner's Claude account
    assert "WebSearch" in o.allowed_tools and "Bash" not in o.allowed_tools
    assert "mcp__uh__run_python" in o.allowed_tools and "mcp__uh__brain_add" in o.allowed_tools
    assert "Learn through conversation" in o.system_prompt["prompt"] and "PHASE: PROBE" not in o.system_prompt["prompt"]
    assert o.system_prompt["snapshot"] is False  # else a resumed chat keeps its first instructions for good
    assert captured["prompt"]["message"]["content"][-1]["text"] == "hello"
    # second message resumes the same Claude Code session
    list(a.send("again"))
    assert captured["options"].resume == "sdk-123"
    a2 = Agent(cfg, SubscriptionBackend(None, "sonnet", native_web=False))
    list(a2.send("hi"))
    assert captured["options"].tools == []


def test_structured_via_output_format(monkeypatch):
    async def fake_query(prompt, options):
        assert options.output_format["type"] == "json_schema"
        yield result(structured_output={"propositions": [], "chains": [{"premises": ["a"], "conclusion": "b"}]})

    monkeypatch.setattr(sdk, "query", fake_query)
    out = SubscriptionBackend(None, "sonnet").structured("sys", "text", {"type": "object"})
    assert out["chains"][0]["conclusion"] == "b"
