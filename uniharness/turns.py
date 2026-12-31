"""Shared turn plumbing for agent backends that run their own tool loop (Claude Code, Codex, Gemini, …).

TurnRecorder executes UniHarness tools on the agent's behalf, emits UI events, and keeps the session
history in one canonical (Anthropic-style) format no matter which agent produced it, so you can switch
agents mid-course and the transcript, brain extraction and context still work.
"""

from __future__ import annotations

import asyncio
import json
import queue
import time
from typing import TYPE_CHECKING, Any

from .llm import Usage

if TYPE_CHECKING:
    from .agent import Agent

SERVER = "uh"  # MCP server name -> tools appear to agents as e.g. mcp__uh__<name>


# ---------------------------------------------------------------------------- reasoning ("thinking")

def show_thinking(agent) -> bool:
    """The global show_thinking setting for this agent's turn. Side and background calls never show it."""
    if getattr(agent, "side_call", False):
        return False
    cfg = getattr(agent, "cfg", None)
    if cfg is None:
        return False
    from .backends import load_settings

    return bool(load_settings(cfg).get("show_thinking", True))


class Thinking:
    """The model's reasoning for one step as it streams, as UI events:
    {"type": "thinking", "text": delta} while it reasons, then {"type": "thinking_done", "secs": float} when the
    step's first text or tool call arrives (or the turn ends). Off (on=False): no events at all."""

    def __init__(self, on: bool = True):
        self.on = on
        self.text = ""  # everything streamed since the last take()
        self.secs = 0.0  # time spent reasoning since the last take()
        self.open = False
        self._started = 0.0
        self._said = False  # this open stretch emitted text (a thinking_done without thinking would be noise)

    def begin(self) -> None:
        if self.on and not self.open:
            self.open, self._started, self._said = True, time.monotonic(), False

    def add(self, delta: str) -> list[dict]:
        if not self.on or not delta:
            return []
        self.begin()
        self.text += delta
        self._said = True
        return [{"type": "thinking", "text": delta}]

    def close(self) -> list[dict]:
        if not self.open:
            return []
        self.open = False
        secs = time.monotonic() - self._started
        self.secs += secs
        return [{"type": "thinking_done", "secs": round(secs, 1)}] if self._said else []

    def take(self) -> tuple[str, float]:
        """(streamed text, seconds) gathered since the last take; resets both."""
        out = (self.text, self.secs)
        self.text, self.secs = "", 0.0
        return out


def record_thinking(session, idx: int, text: str, secs: float) -> None:
    """Keep reasoning for display, beside (never inside) the messages agents see: session.thinking[str(idx)] for the
    assistant message at idx. Several blocks for one message are joined."""
    if not text or not text.strip():
        return
    key = str(idx)
    cur = session.thinking.get(key)
    if cur:
        cur["text"] = cur["text"] + "\n\n" + text
        cur["secs"] = round(float(cur.get("secs") or 0) + secs, 1)
    else:
        session.thinking[key] = {"text": text, "secs": round(secs, 1)}


def plain_name(name: str) -> str:
    for p in (f"mcp__{SERVER}__", f"{SERVER}__", f"{SERVER}."):
        if name.startswith(p):
            return name[len(p):]
    return name


def to_mcp_content(content: Any) -> list[dict]:
    """ToolResult.content (str or Anthropic blocks) -> MCP content items."""
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    out = []
    for b in content:
        if b.get("type") == "text":
            out.append({"type": "text", "text": b["text"]})
        elif b.get("type") == "image":
            src = b["source"]
            out.append({"type": "image", "data": src["data"], "mimeType": src["media_type"]})
    return out or [{"type": "text", "text": ""}]


class TurnRecorder:
    """Turns SDK messages into UI events and Anthropic-format history for the session transcript."""

    def __init__(self, agent: "Agent", events: "queue.Queue"):
        self.agent = agent
        self.session = agent.session
        self.events = events
        self.pending_uses: list[dict] = []  # tool_use blocks announced but not yet executed
        self.pending_results: list[dict] = []  # tool_result blocks waiting to be recorded
        self.last_msg_id: str | None = None
        self.streamed_text = False
        self.errored = False  # an error was already shown for this turn
        self.last_usage: dict | None = None  # usage of the latest top-level request (= the current context size)
        self.last_model: str | None = None
        self.model_hint: str | None = None  # the model we asked for, if the messages don't name one
        self.thinking = Thinking(show_thinking(agent))
        self.streamed_thinking = False  # thinking deltas arrived for the current block (don't show its final copy again)
        self.pending_thinking: list[str] = []  # full reasoning blocks not yet tied to an assistant message
        self.turn_start = len(self.session.messages)  # messages from here on belong to this turn

    def emit(self, ev: dict) -> None:
        self.events.put(ev)

    # --- reasoning ---------------------------------------------------------
    def add_thinking(self, delta: str) -> None:
        """Live reasoning text (a delta, or a whole summary from agents that only give it at the end)."""
        for e in self.thinking.add(delta):
            self.emit(e)

    def thinking_gap(self) -> None:
        """A new reasoning block in the same stretch: separate it live the way the stored copy is joined."""
        if self.thinking.open and self.thinking.text and not self.thinking.text.endswith("\n\n"):
            self.add_thinking("\n\n")

    def thinking_block(self, text: str) -> None:
        """The complete text of one reasoning block, kept for reload on the assistant message it precedes."""
        if self.thinking.on and text:
            self.pending_thinking.append(text)

    def close_thinking(self) -> None:
        for e in self.thinking.close():
            self.emit(e)

    def _attach_thinking(self, idx: int) -> None:
        streamed, secs = self.thinking.take()
        text = "\n\n".join(self.pending_thinking) or streamed
        self.pending_thinking = []
        if self.thinking.on and text:
            record_thinking(self.session, idx, text, secs)

    def finish_thinking(self) -> None:
        """End of the turn: close any open reasoning and keep what's left with this turn's last reply. Idempotent."""
        self.close_thinking()
        if not self.pending_thinking and not self.thinking.text:
            return
        msgs = self.session.messages
        for i in range(len(msgs) - 1, self.turn_start - 1, -1):
            if msgs[i]["role"] == "assistant":
                self._attach_thinking(i)
                return
        self.pending_thinking, _ = [], self.thinking.take()  # nothing in this turn to hang it on

    def _flush_results(self) -> None:
        if self.pending_results:
            self.session.messages.append({"role": "user", "content": self.pending_results})
            self.pending_results = []

    # --- SDK message handling ---------------------------------------------
    def handle(self, msg: Any) -> None:
        import claude_agent_sdk as sdk

        if isinstance(msg, sdk.StreamEvent):
            if msg.parent_tool_use_id:
                return
            ev = msg.event or {}
            et = ev.get("type")
            if et == "content_block_start":
                if (ev.get("content_block") or {}).get("type") in ("thinking", "redacted_thinking"):
                    self.thinking_gap()
                    self.thinking.begin()  # times the reasoning from its start, not from its first summary chunk
                else:
                    self.close_thinking()
            elif et == "content_block_delta":
                d = ev.get("delta") or {}
                if d.get("type") == "thinking_delta":
                    self.streamed_thinking = True
                    self.add_thinking(d.get("thinking") or "")
                elif d.get("type") == "text_delta":
                    self.close_thinking()
                    self.streamed_text = True
                    self.emit({"type": "text", "text": d["text"]})
        elif isinstance(msg, sdk.AssistantMessage):
            if msg.parent_tool_use_id or msg.error:
                return  # sub-agent chatter, or an API error the ResultMessage will report
            if msg.usage:  # per request, unlike the ResultMessage's turn total: the last one is the live context
                self.last_usage, self.last_model = dict(msg.usage), msg.model or self.last_model
            blocks = []
            for b in msg.content:
                if isinstance(b, sdk.ThinkingBlock):
                    # Shown and kept for display only: never part of the history other agents are given.
                    if not self.streamed_thinking:  # no partial events arrived: show the whole block
                        self.thinking_gap()
                        self.add_thinking(b.thinking)
                    self.thinking_block(b.thinking)
                    self.streamed_thinking = False
                    continue
                self.close_thinking()  # any other block ends this step's reasoning
                if isinstance(b, sdk.TextBlock):
                    blocks.append({"type": "text", "text": b.text})
                    if not self.streamed_text:  # no partial events arrived: show the whole block
                        self.emit({"type": "text", "text": b.text})
                elif isinstance(b, sdk.ToolUseBlock):
                    use = {"type": "tool_use", "id": b.id, "name": plain_name(b.name), "input": b.input or {}}
                    blocks.append(use)
                    self.pending_uses.append(use)
            if not blocks:
                return
            same = msg.message_id and msg.message_id == self.last_msg_id
            if same and self.session.messages and self.session.messages[-1]["role"] == "assistant":
                self.session.messages[-1]["content"] += blocks
            else:
                self._flush_results()
                self.session.messages.append({"role": "assistant", "content": blocks})
            if self.pending_thinking:
                self._attach_thinking(len(self.session.messages) - 1)
            self.last_msg_id = msg.message_id
            self.streamed_text = False
        elif isinstance(msg, sdk.ResultMessage):
            self.finish_thinking()
            self._flush_results()
            if msg.session_id:
                self.session.sdk_session_id = msg.session_id
            u = msg.usage or {}
            self.session.add_usage(
                Usage(
                    u.get("input_tokens", 0) or 0,
                    u.get("output_tokens", 0) or 0,
                    u.get("cache_read_input_tokens", 0) or 0,
                    u.get("cache_creation_input_tokens", 0) or 0,
                )
            )
            self._record_context(msg)
            if msg.subtype == "error_max_turns":
                self.emit({"type": "text", "text": "\n\n*(I hit my step limit for one message. Say “continue” to keep going.)*"})
            elif msg.is_error:
                detail = msg.result or "; ".join(map(str, msg.errors or [])) or msg.subtype
                self.emit({"type": "error", "message": explain_error(str(detail))})
                self.errored = True

    def _record_context(self, result) -> None:
        """Context after a Claude Code turn: the last request's prompt (input + cache read + cache write); the window
        from model_usage (the entry that read the most input, i.e. the main model rather than a helper)."""
        u = self.last_usage
        if not u:
            return
        used = sum(int(u.get(k, 0) or 0) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
        window, best = None, -1
        for name, mu in (getattr(result, "model_usage", None) or {}).items():
            mu = mu if isinstance(mu, dict) else getattr(mu, "__dict__", {})
            n = int(mu.get("inputTokens", 0) or 0)
            if n > best:
                best, window = n, mu.get("contextWindow") or None
        self.session.set_context(used, window, self.last_model or self.model_hint or "", False)

    # --- tool execution ----------------------------------------------------
    def _claim_use(self, name: str, args: dict) -> dict:
        """Match an executing tool call to the tool_use block that announced it (same name + input)."""
        for i, u in enumerate(self.pending_uses):
            if u["name"] == name and u["input"] == args:
                return self.pending_uses.pop(i)
        for i, u in enumerate(self.pending_uses):
            if u["name"] == name:
                return self.pending_uses.pop(i)
        use = {"type": "tool_use", "id": f"local_{len(self.session.tool_meta)}_{len(self.pending_results)}", "name": name, "input": args}
        self._record_unannounced(use)
        return use

    def add_text(self, text: str) -> None:
        """Text from agents that don't give us structured assistant messages (CLI streams)."""
        if not text:
            return
        self.close_thinking()
        self.emit({"type": "text", "text": text})
        msgs = self.session.messages
        if self.pending_results:
            self._flush_results()
        if msgs and msgs[-1]["role"] == "assistant":
            last = msgs[-1]["content"]
            if last and last[-1].get("type") == "text":
                last[-1]["text"] += text
            else:
                last.append({"type": "text", "text": text})
        else:
            msgs.append({"role": "assistant", "content": [{"type": "text", "text": text}]})
        if self.pending_thinking:
            self._attach_thinking(len(msgs) - 1)

    def _record_unannounced(self, use: dict) -> None:
        """The agent called a tool we never saw announced (CLI agents): record the tool_use ourselves."""
        msgs = self.session.messages
        if self.pending_results:
            self._flush_results()
            msgs.append({"role": "assistant", "content": [use]})
        elif msgs and msgs[-1]["role"] == "assistant":
            msgs[-1]["content"].append(use)
        else:
            msgs.append({"role": "assistant", "content": [use]})
        if self.pending_thinking:
            self._attach_thinking(len(msgs) - 1)

    def make_handler(self, tool):
        async def handler(args: dict) -> dict:
            self.close_thinking()
            use = self._claim_use(tool.name, args or {})
            self.emit(
                {
                    "type": "tool_start",
                    "id": use["id"],
                    "name": tool.name,
                    "label": tool.label or tool.name,
                    "secret": tool.secret,
                    "input": None if tool.secret else _preview(args or {}),
                }
            )
            r = await asyncio.to_thread(self.agent._run_tool, tool, use)
            self.session.tool_meta[use["id"]] = {"summary": r.summary, "images": r.images, "card": r.card, "question": r.question, "demo": r.demo, "circuit": r.circuit, "audio": r.audio}
            self.pending_results.append(
                {"type": "tool_result", "tool_use_id": use["id"], "content": r.content, **({"is_error": True} if r.is_error else {})}
            )
            self.emit(
                {
                    "type": "tool_end",
                    "id": use["id"],
                    "ok": not r.is_error,
                    "summary": r.summary,
                    "images": r.images,
                    "card": r.card,
                    "question": r.question,
                    "demo": r.demo,
                    "circuit": r.circuit,
                    "audio": r.audio,
                    "secret": tool.secret,
                }
            )
            if r.state_changed:
                self.emit(self.agent._state_event())
            return {"content": to_mcp_content(r.content), **({"is_error": True} if r.is_error else {})}

        return handler


def _preview(inp: dict) -> str:
    if "code" in inp:
        return inp["code"]
    s = json.dumps(inp, ensure_ascii=False, indent=1)
    return s if len(s) < 1500 else s[:1500] + "…"




def _preview(inp: dict) -> str:
    if "code" in inp:
        return inp["code"]
    s = json.dumps(inp, ensure_ascii=False, indent=1)
    return s if len(s) < 1500 else s[:1500] + "…"


def explain_error(detail: str, agent_name: str = "Claude Code", login_hint: str = "run `claude` and use /login (or `claude setup-token` and set CLAUDE_CODE_OAUTH_TOKEN)") -> str:
    import re

    low = detail.lower()
    if any(k in low for k in ("login", "authenticat", "401", "oauth", "credential", "not logged", "unauthorized", "sign in")) or re.search(r"\bauth\b", low):
        return f"{agent_name} isn't signed in. In a terminal, {login_hint}, then try again.\n\nDetail: " + detail[:300]
    if ("rate" in low and "limit" in low) or "usage limit" in low or "quota" in low:
        return "You've hit your plan's usage limit for now. It resets after a while.\n\nDetail: " + detail[:300]
    return detail[:800]


def handover_note(session) -> str:
    """A line for an agent that picks up a conversation others started, or '' if there was no switch."""
    if not getattr(session, "agent_log", None):
        return ""
    return ("# Taking over\nSome earlier TUTOR replies were written by other AI agents; the learner switched agents mid-conversation. "
            "You are the same tutor continuing: keep the plan, the level and what was agreed, don't greet or "
            "re-introduce yourself, and pick up exactly where the conversation left off.")


def claude_handover(session, content: list[dict]) -> tuple[str | None, list[dict]]:
    """Claude Code keeps its own copy of the conversation. Resume it only if it has seen every message so far; otherwise
    (another agent answered in between, or the conversation started elsewhere) start fresh with the whole history."""
    n_before = len(session.messages) - 1  # everything before the new user message
    from .older import upto

    if session.sdk_session_id and session.sdk_synced == n_before and session.sdk_from == upto(session):  # (more of it is left to the brain now: start again)
        # Rebuild only older SDK conversations that still contain the retired quiz checklist.
        if session.sent.get("clean_plan_history") or not any(
            history_result(b) != b.get("content")
            for m in session.messages if m["role"] == "user" and isinstance(m["content"], list)
            for b in m["content"] if b.get("type") == "tool_result"
        ):
            return session.sdk_session_id, content
    hist = render_history(session) if n_before > 0 else ""
    if not hist:
        return None, content
    lead = {"type": "text", "text": "<conversation_so_far>\n" + hist + "\n</conversation_so_far>\n\n"
            "Continue this conversation seamlessly; the learner's new message follows."}
    return None, [lead] + list(content)


HISTORY_CHARS = 160_000  # ~40k tokens: small next to any agent's window, so a handover rarely trims anything
HISTORY_HEAD = 0.2  # when trimming, this share of the budget keeps the start (the goal, what was agreed)
RESULT_CHARS = 400  # how much of each tool result an agent taking over sees


def history_result(block: dict):
    """Keep progress from older plans without replaying their retired quiz instructions."""
    content = block.get("content")
    if isinstance(content, str) and content.startswith("At ") and " covered). Level on this step: " in content:
        return content.partition(" Level on this step: ")[0]
    return content


def _result_text(block: dict, limit: int) -> str:
    c = history_result(block)
    if isinstance(c, list):
        c = " ".join(x.get("text", "") for x in c if isinstance(x, dict) and x.get("type") == "text")
    c = " ".join(str(c or "").split())
    return c[:limit] + ("…" if len(c) > limit else "")


def render_messages(session, start: int, end: int, result_chars: int = RESULT_CHARS) -> list[str]:
    """Messages start..end as plain text, one entry each: text, tool calls with the start of their results, and a line where
    the agent changed. Reasoning (thinking / redacted_thinking blocks, session.thinking) is never passed on."""
    msgs = session.messages[:end]
    results = {b.get("tool_use_id"): b for m in session.messages if m["role"] == "user" and isinstance(m["content"], list)
               for b in m["content"] if b.get("type") == "tool_result"}
    changes: dict[int, list[str]] = {}
    for c in getattr(session, "agent_log", None) or []:
        if isinstance(c, dict) and isinstance(c.get("at"), int):
            changes.setdefault(c["at"], []).append(f"[— the learner switched the tutor from {c.get('from') or 'another agent'} "
                                                   f"to {c.get('agent') or 'another agent'} here —]")
    lines = []
    for i, m in enumerate(msgs):
        if i < start:
            continue
        lines.extend(changes.get(i, []))
        blocks = m["content"] if isinstance(m["content"], list) else [{"type": "text", "text": m["content"]}]
        if m["role"] == "user":
            if all(b.get("type") == "tool_result" for b in blocks):
                continue
            t = " ".join(b.get("text", "") for b in blocks if b.get("type") == "text").strip()
            att = sum(b.get("type") in ("image", "document") for b in blocks)
            names = [b["title"] for b in blocks if b.get("type") == "document" and b.get("title")]
            lines.append(f"LEARNER: {t}" + (f" [+{att} attachment(s)" + (f": {', '.join(names)}; open them with search_materials / read_material" if names else "") + "]" if att else ""))
        else:
            parts = []
            for b in blocks:
                if b.get("type") == "text" and b["text"].strip():
                    parts.append(b["text"].strip())
                elif b.get("type") == "tool_use":
                    meta = session.tool_meta.get(b["id"], {})
                    line = f"[used {b['name']}{': ' + meta['summary'] if meta.get('summary') else ''}"
                    r = results.get(b["id"])
                    out = _result_text(r, result_chars) if r else ""
                    parts.append(line + (f" → {out}]" if out else "]"))
            if parts:
                lines.append("TUTOR: " + "\n".join(parts))
    if end >= len(session.messages) - 1:
        for at in sorted(k for k in changes if k >= len(msgs)):  # switched just before the newest message
            lines.extend(changes[at])
    return lines


def render_history(session, max_chars: int = HISTORY_CHARS) -> str:
    """Earlier conversation as plain text, for stateless agents that get the whole context each turn, and for an
    agent taking over from another one. A long chat starts with what the brain holds of its older part (older.py).
    Over budget, whole messages are dropped from the middle: the start and the most recent part are kept."""
    from .older import lead, upto

    lines = render_messages(session, upto(session), len(session.messages) - 1)  # the newest user message is sent separately
    if earlier := lead(session):
        lines.insert(0, earlier)
    text = "\n\n".join(lines)
    if len(text) <= max_chars:
        return text
    marker = "[…part of the conversation trimmed…]"
    head, used = [], 0
    for ln in lines:  # the opening, up to its share of the budget
        if used + len(ln) + 2 > max_chars * HISTORY_HEAD:
            break
        head.append(ln)
        used += len(ln) + 2
    tail, room = [], max_chars - used - len(marker) - 4
    for ln in reversed(lines[len(head):]):  # then as much of the recent part as fits
        if len(ln) + 2 > room:
            if not tail:  # a single huge message: keep its end
                tail.append("…" + ln[-max(room - 1, 0):])
            break
        tail.append(ln)
        room -= len(ln) + 2
    return "\n\n".join(head + [marker] + tail[::-1])
