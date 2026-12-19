"""Any OpenAI-compatible chat endpoint: local models (Ollama, LM Studio, llama.cpp, vLLM) or hosted ones
(OpenRouter, OpenAI, Groq, Gemini's OpenAI endpoint…). UniHarness runs the tool loop itself here.

History is stored in Anthropic-style blocks everywhere in UniHarness; this module translates both ways.
"""

from __future__ import annotations

import base64
import io
import json
import os
from typing import Iterator

from .llm import TurnResult, Usage

ENDPOINT_PRESETS = {
    "ollama": {"label": "Ollama (local)", "base_url": "http://localhost:11434/v1", "api_key_env": "", "model": "qwen3:14b"},
    "lmstudio": {"label": "LM Studio (local)", "base_url": "http://localhost:1234/v1", "api_key_env": "", "model": ""},
    "openrouter": {"label": "OpenRouter", "base_url": "https://openrouter.ai/api/v1", "api_key_env": "OPENROUTER_API_KEY", "model": ""},
    "openai": {"label": "OpenAI API", "base_url": "https://api.openai.com/v1", "api_key_env": "OPENAI_API_KEY", "model": ""},
    "gemini-api": {"label": "Gemini API", "base_url": "https://generativelanguage.googleapis.com/v1beta/openai", "api_key_env": "GEMINI_API_KEY", "model": ""},
}


def _doc_text(block: dict, limit: int = 20000) -> str:
    try:
        from pypdf import PdfReader

        r = PdfReader(io.BytesIO(base64.b64decode(block["source"]["data"])))
        t = "\n".join((p.extract_text() or "") for p in r.pages)
        return f"[Attached PDF: {block.get('title', 'document')}]\n" + t[:limit]
    except Exception as e:
        return f"[Attached PDF could not be read: {e}]"


def to_openai_messages(system: list[dict], messages: list[dict]) -> list[dict]:
    out: list[dict] = [{"role": "system", "content": "\n\n".join(b["text"] for b in system)}]
    for m in messages:
        blocks = m["content"] if isinstance(m["content"], list) else [{"type": "text", "text": m["content"]}]
        if m["role"] == "assistant":  # text and tool calls only: Anthropic thinking blocks are dropped here
            text = "".join(b["text"] for b in blocks if b.get("type") == "text")
            calls = [
                {"id": b["id"], "type": "function", "function": {"name": b["name"], "arguments": json.dumps(b.get("input") or {})}}
                for b in blocks
                if b.get("type") == "tool_use"
            ]
            msg = {"role": "assistant", "content": text or None}
            if calls:
                msg["tool_calls"] = calls
            out.append(msg)
            continue
        parts, images_from_tools = [], []
        for b in blocks:
            t = b.get("type")
            if t == "tool_result":
                c = b.get("content")
                if isinstance(c, list):
                    txt = "\n".join(x.get("text", "") for x in c if x.get("type") == "text")
                    images_from_tools += [x for x in c if x.get("type") == "image"]
                else:
                    txt = str(c)
                out.append({"role": "tool", "tool_call_id": b["tool_use_id"], "content": ("ERROR: " if b.get("is_error") else "") + txt})
            elif t == "text":
                parts.append({"type": "text", "text": b["text"]})
            elif t == "image":
                s = b["source"]
                parts.append({"type": "image_url", "image_url": {"url": f"data:{s['media_type']};base64,{s['data']}"}})
            elif t == "document":
                parts.append({"type": "text", "text": _doc_text(b)})
        if images_from_tools:  # tool messages can't carry images in this API: show them as a user turn
            parts = [{"type": "text", "text": "(figures produced by the tool call above)"}] + [
                {"type": "image_url", "image_url": {"url": f"data:{x['source']['media_type']};base64,{x['source']['data']}"}}
                for x in images_from_tools
            ] + parts
        if parts:
            if all(p["type"] == "text" for p in parts):
                out.append({"role": "user", "content": "\n".join(p["text"] for p in parts)})
            else:
                out.append({"role": "user", "content": parts})
    return out


def to_openai_tools(tools: list[dict]) -> list[dict]:
    return [{"type": "function", "function": {"name": t["name"], "description": t["description"], "parameters": t["input_schema"]}} for t in tools]


class OpenAICompatLLM:
    """Implements the same stream() interface as AnthropicLLM, so the normal agent loop drives it."""

    agent_kind = "openai-compatible"

    def __init__(self, base_url: str, model: str, api_key: str | None = None, label: str = "OpenAI-compatible", transport=None):
        import httpx

        self.base_url = base_url.rstrip("/")
        self.model = model
        self.label = label
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self.http = httpx.Client(timeout=httpx.Timeout(600, connect=10), headers=headers, transport=transport)
        self.side_usage = Usage()
        self.billing = "api" if api_key else "local"

    @classmethod
    def from_settings(cls, s: dict) -> "OpenAICompatLLM":
        key_env = s.get("api_key_env") or ""
        key = os.environ.get(key_env) if key_env else None
        if key_env and not key:
            raise RuntimeError(f"Set {key_env} in your environment for this endpoint.")
        if not s.get("model"):
            raise RuntimeError("Pick a model name for this endpoint in Agent settings.")
        return cls(s["base_url"], s["model"], key, s.get("label", "OpenAI-compatible"))

    def stream(self, system, messages, tools, max_tokens, model: str | None = None, effort: str | None = None) -> Iterator:
        """model/effort: this conversation's choice for this turn. Effort goes out as OpenAI-style reasoning_effort
        (low/medium/high; local servers usually ignore fields they don't know)."""
        body = {
            "model": model or self.model,
            "messages": to_openai_messages(system, messages),
            "stream": True,
            "max_tokens": max_tokens,
            "stream_options": {"include_usage": True},
        }
        if effort:
            body["reasoning_effort"] = effort if effort in ("low", "medium", "high") else "high"
        if tools:
            body["tools"] = to_openai_tools(tools)
        text, calls, usage, finish = "", {}, Usage(), "stop"
        with self.http.stream("POST", f"{self.base_url}/chat/completions", json=body) as r:
            if r.status_code >= 400:
                r.read()
                raise RuntimeError(f"{self.label} returned {r.status_code}: {r.text[:500]}")
            for line in r.iter_lines():
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    chunk = json.loads(data)
                except json.JSONDecodeError:
                    continue
                if chunk.get("usage"):
                    u = chunk["usage"]
                    usage = Usage(u.get("prompt_tokens", 0) or 0, u.get("completion_tokens", 0) or 0)
                for ch in chunk.get("choices") or []:
                    d = ch.get("delta") or {}
                    # Local reasoning models: llama.cpp / vLLM / LM Studio send reasoning_content, Ollama / OpenRouter
                    # reasoning. Shown only; never stored in the history (to_openai_messages ignores it).
                    r = d.get("reasoning_content") or d.get("reasoning")
                    if isinstance(r, str) and r:
                        yield ("thinking", r)
                    if d.get("content"):
                        text += d["content"]
                        yield ("text", d["content"])
                    for tc in d.get("tool_calls") or []:
                        slot = calls.setdefault(tc.get("index", 0), {"id": "", "name": "", "args": ""})
                        slot["id"] = tc.get("id") or slot["id"]
                        fn = tc.get("function") or {}
                        slot["name"] += fn.get("name") or ""
                        slot["args"] += fn.get("arguments") or ""
                    if ch.get("finish_reason"):
                        finish = ch["finish_reason"]
        content: list[dict] = [{"type": "text", "text": text}] if text else []
        for i, c in sorted(calls.items()):
            try:
                args = json.loads(c["args"]) if c["args"].strip() else {}
            except json.JSONDecodeError:
                args = {"_raw": c["args"]}
            content.append({"type": "tool_use", "id": c["id"] or f"call_{i}", "name": c["name"], "input": args})
        stop = "tool_use" if any(b["type"] == "tool_use" for b in content) else ("max_tokens" if finish == "length" else "end_turn")
        yield ("final", TurnResult(content=content, stop_reason=stop, usage=usage))

    def _chat(self, messages: list[dict], max_tokens: int = 4000) -> str:
        r = self.http.post(f"{self.base_url}/chat/completions", json={"model": self.model, "messages": messages, "max_tokens": max_tokens})
        if r.status_code >= 400:
            raise RuntimeError(f"{self.label} returned {r.status_code}: {r.text[:300]}")
        j = r.json()
        u = j.get("usage") or {}
        self.side_usage.add(Usage(u.get("prompt_tokens", 0) or 0, u.get("completion_tokens", 0) or 0))
        return (j["choices"][0]["message"].get("content") or "").strip()

    def structured(self, system: str, prompt: str, schema: dict) -> dict:
        from .subscription import _json_from_text

        content = prompt if isinstance(prompt, str) else [
            {"type": "text", "text": b["text"]} if b["type"] == "text" else
            {"type": "image_url", "image_url": {"url": f"data:{b['source']['media_type']};base64,{b['source']['data']}"}} for b in prompt]
        sys = system + "\n\nReply with ONLY a JSON object matching this JSON schema:\n" + json.dumps(schema)
        return _json_from_text(self._chat([{"role": "system", "content": sys}, {"role": "user", "content": content}], 8000))

    def complete(self, prompt: str, max_tokens: int = 400) -> str:
        return self._chat([{"role": "user", "content": prompt}], max_tokens)
