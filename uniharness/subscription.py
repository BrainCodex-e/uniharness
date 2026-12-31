"""Subscription backend: run UniHarness on your Claude plan through Claude Code, with no API key.

The Claude Agent SDK drives the Claude Code CLI that's bundled with it. The CLI signs in with your
Claude account (`claude login`, or a token from `claude setup-token`), so usage counts against your
subscription instead of a pay-per-use API bill.

How it fits the harness
- UniHarness's tools (python, materials, brain, learner model, plan…) become an in-process MCP server.
- Claude Code's own built-in tools (shell, file edits, web) are switched off; the tutor only gets ours.
- Each message is one SDK `query`, resuming the same Claude Code session. The system prompt only
  changes with the mode, subject or tools; what changes every message (memory, learner model, plan) travels with the
  message itself, so everything before it can be reused from the cache.
- Events are translated into the same UI events the API backend produces, so the web app and CLI
  don't know or care which backend is running.
"""

from __future__ import annotations

import asyncio
import json
import os
import queue
import threading
import traceback
from typing import TYPE_CHECKING, Any, Iterator


if TYPE_CHECKING:
    from .agent import Agent

from .llm import Usage
from .turns import SERVER, TurnRecorder, explain_error, plain_name, to_mcp_content  # noqa: F401

_DONE = object()


def mcp_name(name: str) -> str:
    return f"mcp__{SERVER}__{name}"


def thinking_option(show: bool) -> dict | None:
    """ClaudeAgentOptions.thinking for the show_thinking setting. Newer models omit the reasoning text unless the
    summary is asked for, so ask when shown; when hidden, leave Claude Code's own default alone."""
    return {"type": "adaptive", "display": "summarized"} if show else None


def _run_async(coro_factory, events: "queue.Queue", already_reported=lambda: False) -> None:
    """Run an async SDK job on a private event loop in a worker thread, reporting crashes as events."""

    def work():
        try:
            asyncio.run(coro_factory())
        except Exception as e:  # CLI missing, auth failure, process crash…
            if not already_reported():
                traceback.print_exc()
                events.put({"type": "error", "message": explain_error(f"{type(e).__name__}: {e}")})
        finally:
            events.put(_DONE)

    threading.Thread(target=work, daemon=True).start()


class SubscriptionBackend:
    """Drop-in replacement for AnthropicLLM that runs on your Claude plan via Claude Code."""

    billing = "subscription"
    agent_kind = "claude-code"

    def __init__(self, model: str | None = None, brain_model: str | None = None, cli_path: str | None = None, native_web: bool = True):
        self.native_web = native_web  # Claude Code's own WebSearch/WebFetch (read-only) on top of ours
        self.model = model or "default"
        self._model_arg = model
        self.brain_model = brain_model
        self.cli_path = cli_path
        self.side_usage = Usage()

    def _base_options(self, **kw):
        import claude_agent_sdk as sdk

        opts = dict(
            tools=[],  # no built-in Claude Code tools (shell, edits, web): only UniHarness tools
            setting_sources=[],  # don't pull in your global CLAUDE.md / settings
            strict_mcp_config=True,  # nor the connectors of your Claude account: hundreds of unrelated tools, ~280k tokens a time
            permission_mode="default",
            # Claude Code echoes whole messages back (PDFs, photos, plots in tool results); the SDK's 1 MB default
            # makes a single big attachment fail the turn with "JSON message exceeded maximum buffer size".
            max_buffer_size=64 * 1024 * 1024,
        )
        if self.cli_path:
            opts["cli_path"] = self.cli_path
        opts.update(kw)
        return sdk.ClaudeAgentOptions(**opts)

    def turn_model_effort(self, agent: "Agent") -> tuple[str | None, str | None]:
        """Model and effort for this conversation's turn (conversation -> global settings -> Claude Code's default).
        Side and brain calls don't come through here: they keep brain_model."""
        from .backends import turn_choice

        model, effort = turn_choice(agent, self.agent_kind)
        return model or self._model_arg, effort

    # -- the teaching loop --------------------------------------------------
    def run_turn(self, agent: "Agent", content: list[dict]) -> Iterator[dict]:
        import claude_agent_sdk as sdk

        events: queue.Queue = queue.Queue()
        sess = agent.session
        from .turns import claude_handover

        from .older import upto

        resume, content = claude_handover(sess, content)
        started_from = upto(sess)  # if the older part is left to the brain while this reply runs, that's for the next one
        note, told = agent.context_note(sess.sent if resume else {})
        content = [{"type": "text", "text": note}, *content] if note else content
        model, effort = self.turn_model_effort(agent)
        rec = TurnRecorder(agent, events)
        rec.model_hint = model or self.model
        tools = [
            sdk.SdkMcpTool(name=t.name, description=t.description, input_schema=t.schema, handler=rec.make_handler(t))
            for t in agent.tools.values()
        ]
        server = sdk.create_sdk_mcp_server(SERVER, tools=tools)
        system = "\n\n".join(b["text"] for b in agent.system_prompt())
        native = ["WebSearch", "WebFetch"] if self.native_web else []
        which = model or self.model or ""
        no_thinking = self.__dict__.setdefault("_no_thinking", set())  # models that rejected the thinking option
        thinking = thinking_option(rec.thinking.on and which not in no_thinking)
        options = self._base_options(
            tools=native,  # only read-only web tools from Claude Code itself; no shell, no file edits
            # Without snapshot=False a resumed session keeps the instructions of its first message and silently ignores these:
            # a mode, subject or phase chosen later would never reach the tutor.
            system_prompt={"type": "custom", "prompt": system, "snapshot": False},
            mcp_servers={SERVER: server},
            allowed_tools=[mcp_name(t.name) for t in agent.tools.values()] + native,
            model=model,
            **({"effort": effort} if effort else {}),  # only when chosen: older SDKs have no effort option
            **({"thinking": thinking} if thinking else {}),
            max_turns=agent.cfg.max_steps,
            resume=resume,
            include_partial_messages=True,
            cwd=str(agent.cfg.data_dir),
        )

        async def prompt():
            yield {"type": "user", "message": {"role": "user", "content": content}, "parent_tool_use_id": None}

        async def main():
            try:
                async for msg in sdk.query(prompt=prompt(), options=options):
                    rec.handle(msg)
            finally:
                rec.finish_thinking()  # close and keep reasoning even if the stream ended without a result

        _run_async(main, events, lambda: rec.errored)
        while True:
            ev = events.get()
            if ev is _DONE:
                break
            if thinking and ev.get("type") == "error" and "thinking" in str(ev.get("message", "")).lower():
                no_thinking.add(which)  # don't fail every message on a model that can't show its reasoning
                yield ev
                yield {"type": "text", "text": "\n\n*(This model doesn't support showing its thinking, so I've turned that off for it. Send your message again.)*"}
                continue
            yield ev
        rec._flush_results()
        if sess.sdk_session_id and not rec.errored:
            sess.sdk_synced, sess.sent = len(sess.messages), {**told, "clean_plan_history": True}
            if not resume:
                sess.sdk_from = started_from

    # -- background jobs (brain extraction) ----------------------------------
    def structured(self, system: str, prompt: str | list[dict], schema: dict) -> dict:
        import claude_agent_sdk as sdk

        result: dict = {}
        events: queue.Queue = queue.Queue()
        options = self._base_options(
            system_prompt=system,
            model=self.brain_model,
            max_turns=4,
            output_format={"type": "json_schema", "schema": schema},
        )

        async def main():
            async def blocks():
                yield {"type": "user", "message": {"role": "user", "content": prompt}, "parent_tool_use_id": None}

            async for msg in sdk.query(prompt=prompt if isinstance(prompt, str) else blocks(), options=options):
                if isinstance(msg, sdk.ResultMessage):
                    if msg.structured_output:
                        result.update(msg.structured_output)
                    elif msg.result:
                        result.update(_json_from_text(msg.result))

        _run_async(main, events)
        while (ev := events.get()) is not _DONE:
            if ev.get("type") == "error":
                raise RuntimeError(ev["message"])
        return result

    def complete(self, prompt: str, max_tokens: int = 400) -> str:
        import claude_agent_sdk as sdk

        out: list[str] = []
        events: queue.Queue = queue.Queue()

        async def main():
            async for msg in sdk.query(prompt=prompt, options=self._base_options(model=self.brain_model, max_turns=1)):
                if isinstance(msg, sdk.ResultMessage) and msg.result:
                    out.append(msg.result)

        _run_async(main, events)
        while events.get() is not _DONE:
            pass
        return "".join(out).strip()


def _json_from_text(text: str) -> dict:
    a, b = text.find("{"), text.rfind("}")
    if a < 0 or b <= a:
        return {}
    try:
        return json.loads(text[a : b + 1])
    except json.JSONDecodeError:
        return {}


def check_login(cli_path: str | None = None) -> str | None:
    """Return a warning if an API key would override the subscription login."""
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "ANTHROPIC_API_KEY is set: Claude Code would bill that API key instead of your subscription."
    return None
