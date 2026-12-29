"""Model access. The agent only needs one operation: stream one assistant turn.

`stream()` is a generator that yields ("text", delta) while the model writes and finally
("final", TurnResult); it may also yield ("thinking", delta) while the model reasons (before the text it precedes)
and ("notice", message) for something the learner should know (e.g. the model didn't accept the effort setting).
A backend whose stream() takes a `thinking` argument is asked for reasoning summaries when the learner shows them.
Swapping providers (or the fake used in tests) means writing one class.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterator, Protocol

# Rough $/million-token prices for the cost meter. Edit if prices change.
PRICES = {
    "opus": (5.0, 25.0),
    "sonnet": (3.0, 15.0),
    "haiku": (1.0, 5.0),
}


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read: int = 0
    cache_write: int = 0

    @classmethod
    def from_codex(cls, inputs, outputs, cached, written=0) -> "Usage":
        # Codex includes cache hits and writes in input. Our four counters are disjoint.
        inputs = max(0, inputs or 0)
        cached = min(inputs, max(0, cached or 0))
        written = min(inputs - cached, max(0, written or 0))
        return cls(inputs - cached - written, outputs or 0, cached, written)

    def add(self, other: "Usage") -> None:
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        self.cache_read += other.cache_read
        self.cache_write += other.cache_write

    def cost(self, model: str) -> float:
        tier = next((k for k in PRICES if k in model), "sonnet")
        p_in, p_out = PRICES[tier]
        return (
            self.input_tokens * p_in
            + self.cache_write * p_in * 1.25
            + self.cache_read * p_in * 0.1
            + self.output_tokens * p_out
        ) / 1e6

    def to_dict(self) -> dict:
        return dict(self.__dict__)


def estimate_tokens(*parts: str) -> int:
    """Rough token count for text we sent (about 4 UTF-8 bytes per token)."""
    return sum(len((p or "").encode("utf-8")) for p in parts) // 4


def _effort_rejected(e: Exception) -> bool:
    """A 400 from the API that is about the effort setting (the model doesn't support it, or not that level)."""
    if getattr(e, "status_code", None) != 400:
        return False
    low = str(e).lower()
    return "effort" in low or "output_config" in low


def _thinking_rejected(e: Exception) -> bool:
    """A 400 from the API about the thinking setting (e.g. a model without adaptive thinking)."""
    return getattr(e, "status_code", None) == 400 and "thinking" in str(e).lower()


THINKING_SUMMARIZED = {"type": "adaptive", "display": "summarized"}  # newer models omit the text unless asked


@dataclass
class TurnResult:
    content: list[dict]  # Anthropic-format content blocks (thinking / redacted_thinking / text / tool_use)
    stop_reason: str
    usage: Usage = field(default_factory=Usage)


class LLM(Protocol):
    model: str

    def stream(
        self, system: list[dict], messages: list[dict], tools: list[dict], max_tokens: int,
        model: str | None = None, effort: str | None = None,
    ) -> Iterator[tuple[str, Any]]: ...

    def complete(self, prompt: str, max_tokens: int = 400) -> str: ...

    def structured(self, system: str, prompt: str, schema: dict) -> dict: ...


def cache_marks(messages: list[dict]) -> list[dict]:
    """Mark the end of the chat before the learner's newest message (reused by their next one: the note beside the newest message
    is gone by then) and the very end (reused by the next step of this reply)."""
    messages = [m if isinstance(m["content"], list) else {**m, "content": [{"type": "text", "text": m["content"]}]} for m in messages]
    newest = max((i for i, m in enumerate(messages) if m["role"] == "user" and any(b.get("type") != "tool_result" for b in m["content"])), default=0)
    out = list(messages)
    for i in {newest - 1, len(messages) - 1}:
        if i < 0:
            continue
        content = list(out[i]["content"])
        j = next((j for j in range(len(content) - 1, -1, -1) if content[j].get("type") not in ("thinking", "redacted_thinking")), None)
        if j is not None:
            content[j] = {**content[j], "cache_control": {"type": "ephemeral"}}
            out[i] = {**out[i], "content": content}
    return out


class AnthropicLLM:
    agent_kind = "anthropic-api"

    def __init__(self, model: str, small_model: str | None = None, brain_model: str | None = None, api_key: str | None = None):
        import anthropic  # imported lazily so tests run without credentials

        self.client = anthropic.Anthropic(api_key=api_key) if api_key else anthropic.Anthropic()
        self.model = model
        self.small_model = small_model or model
        self.brain_model = brain_model or model
        self.side_usage = Usage()  # background work (knowledge extraction)
        self._no_thinking: set[str] = set()  # models that refused the thinking setting (asked once, not every step)

    @staticmethod
    def context_window(model: str) -> int | None:
        return 200_000 if str(model).startswith("claude") else None

    def stream(self, system, messages, tools, max_tokens, model: str | None = None, effort: str | None = None,
               thinking: bool = False):
        """model/effort: this conversation's choice for this turn (the backend is shared, so never stored on it).
        thinking: ask for summarized adaptive thinking; it streams as ("thinking", delta) and the final content keeps
        the signed thinking blocks, which must go back unchanged on the next call."""
        # The system blocks carry cache marks (they cover the tools too); the chat gets two, so long sessions stay cheap.
        messages = cache_marks(messages)
        kw = dict(model=model or self.model, max_tokens=max_tokens, system=system, messages=messages, tools=tools)
        if effort:  # sent as raw body so older SDK versions without the typed parameter still work
            kw["extra_body"] = {"output_config": {"effort": effort}}
        if thinking and kw["model"] not in self._no_thinking:
            kw["thinking"] = dict(THINKING_SUMMARIZED)
        started = False
        while True:
            try:
                with self.client.messages.stream(**kw) as s:
                    for event in s:
                        if event.type == "text":
                            started = True
                            yield ("text", event.text)
                        elif event.type == "thinking":
                            started = True
                            yield ("thinking", event.thinking)
                    final = s.get_final_message()
                break
            except Exception as e:
                if started:
                    raise
                if "thinking" in kw and _thinking_rejected(e):
                    # this model doesn't take adaptive thinking: answer without it (nothing to show, nothing lost)
                    self._no_thinking.add(kw["model"])
                    kw.pop("thinking")
                    continue
                if "extra_body" in kw and _effort_rejected(e):
                    # this model doesn't take that effort level: answer without it, and say so
                    yield ("notice", f"{kw['model']} doesn't support the effort setting “{effort}”, so this reply uses the model's default effort.")
                    kw.pop("extra_body")
                    continue
                raise
        u = final.usage
        usage = Usage(
            input_tokens=u.input_tokens or 0,
            output_tokens=u.output_tokens or 0,
            cache_read=getattr(u, "cache_read_input_tokens", 0) or 0,
            cache_write=getattr(u, "cache_creation_input_tokens", 0) or 0,
        )
        content = [b.model_dump(exclude_none=True) for b in final.content]
        # Keep only the fields the API accepts back on the next turn.
        clean = []
        for b in content:
            if b["type"] == "text":
                clean.append({"type": "text", "text": b["text"]})
            elif b["type"] == "tool_use":
                clean.append({"type": "tool_use", "id": b["id"], "name": b["name"], "input": b["input"]})
            else:  # thinking (with its signature) / redacted_thinking: exactly as received, in place
                clean.append(b)
        yield ("final", TurnResult(content=clean, stop_reason=final.stop_reason or "end_turn", usage=usage))

    def complete(self, prompt: str, max_tokens: int = 400) -> str:
        msg = self.client.messages.create(
            model=self.small_model,
            max_tokens=max_tokens,
            messages=[{"role": "user", "content": prompt}],
        )
        return "".join(b.text for b in msg.content if b.type == "text").strip()

    def structured(self, system: str, prompt: str, schema: dict) -> dict:
        """Force a JSON object matching `schema` by making the model call a single tool."""
        msg = self.client.messages.create(
            model=self.brain_model,
            max_tokens=8000,
            system=system,
            messages=[{"role": "user", "content": prompt}],
            tools=[{"name": "submit", "description": "Submit the result.", "input_schema": schema}],
            tool_choice={"type": "tool", "name": "submit"},
        )
        u = msg.usage
        self.side_usage.add(Usage(u.input_tokens or 0, u.output_tokens or 0))
        for b in msg.content:
            if b.type == "tool_use":
                return dict(b.input)
        return {}


class FakeLLM:
    """Scripted model for tests and offline demos.

    `script` is a list of turns; each turn is a list of blocks such as
    {"type": "text", "text": "hi"}, {"type": "tool_use", "name": "run_python", "input": {...}} or
    {"type": "thinking", "thinking": "...", "signature": "..."} (streamed as thinking deltas, kept in the content).
    """

    def __init__(self, script: list[list[dict]], model: str = "fake-sonnet", structured_script: list[dict] | None = None):
        self.script = list(script)
        self.structured_script = list(structured_script or [])
        self.structured_calls: list[str] = []
        self.side_usage = Usage()
        self.model = model
        self.calls: list[dict] = []
        self._n = 0

    def stream(self, system, messages, tools, max_tokens, model: str | None = None, effort: str | None = None,
               thinking: bool = False):
        import copy

        self.calls.append({"system": system, "messages": copy.deepcopy(messages), "tools": tools, "model": model, "effort": effort,
                           "thinking": thinking})
        turn = self.script.pop(0) if self.script else [{"type": "text", "text": "(no more script)"}]
        content = []
        for b in turn:
            if b["type"] == "thinking":
                for i in range(0, len(b["thinking"]), 7):
                    yield ("thinking", b["thinking"][i : i + 7])
                content.append(b)
            elif b["type"] == "redacted_thinking":
                content.append(b)
            elif b["type"] == "text":
                for i in range(0, len(b["text"]), 7):
                    yield ("text", b["text"][i : i + 7])
                content.append(b)
            elif b["type"] == "tool_use":
                self._n += 1
                content.append({"id": b.get("id", f"toolu_{self._n}"), **b})
        stop = "tool_use" if any(b["type"] == "tool_use" for b in content) else "end_turn"
        yield ("final", TurnResult(content=content, stop_reason=stop, usage=Usage(100, 20)))

    def complete(self, prompt: str, max_tokens: int = 400) -> str:
        return "Fake summary"

    def structured(self, system: str, prompt: str, schema: dict) -> dict:
        self.structured_calls.append(prompt)
        return self.structured_script.pop(0) if self.structured_script else {"propositions": [], "chains": []}
