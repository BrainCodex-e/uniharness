"""Tool host: serves UniHarness's tools to any agent over MCP (streamable HTTP, JSON responses).

Agent CLIs (Codex, Gemini CLI, Claude Code, or anything else that speaks MCP) connect to
    http://127.0.0.1:<port>/mcp/<token>
for one turn. The token maps to the live session, so tools run *in this process* with the real
state (brain, learner model, plan…) and the UI sees every tool call as it happens.

Only the small slice of MCP that tools need is implemented: initialize, tools/list, tools/call, ping.
Responses are plain JSON (no SSE), which the MCP spec allows and every client supports.
"""

from __future__ import annotations

import asyncio
import json
import os
import secrets
import socket
import threading
import time
from typing import Any, Callable

PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")


class TurnBinding:
    """What a token is bound to: the tools and a handler factory for one agent turn."""

    def __init__(self, tools: dict, make_handler: Callable, instructions: str = ""):
        self.tools = tools
        self.make_handler = make_handler
        self.instructions = instructions
        self.handlers = {name: make_handler(t) for name, t in tools.items()}


class ToolHost:
    _instance: "ToolHost | None" = None
    _lock = threading.Lock()

    @classmethod
    def get(cls) -> "ToolHost":
        with cls._lock:
            if cls._instance is None:
                cls._instance = cls()
                cls._instance.start()
            return cls._instance

    def __init__(self):
        self.bindings: dict[str, TurnBinding] = {}
        self.port = 0
        self._ready = threading.Event()

    # ------------------------------------------------------------------ server
    def app(self):
        from starlette.applications import Starlette
        from starlette.requests import Request
        from starlette.responses import JSONResponse, Response
        from starlette.routing import Route

        async def endpoint(request: Request):
            token = request.path_params["token"]
            binding = self.bindings.get(token)
            if binding is None:
                return JSONResponse({"error": "unknown or expired session"}, status_code=404)
            if request.method == "GET":
                return Response(status_code=405)  # no server-initiated stream
            if request.method == "DELETE":
                return Response(status_code=200)
            try:
                body = await request.json()
            except json.JSONDecodeError:
                return JSONResponse(_err(None, -32700, "parse error"), status_code=400)
            msgs = body if isinstance(body, list) else [body]
            out = [r for r in [await self.dispatch(binding, m) for m in msgs] if r is not None]
            if os.environ.get("UNIHARNESS_MCP_DEBUG"):
                with open(os.environ["UNIHARNESS_MCP_DEBUG"], "a") as f:
                    f.write("REQ " + json.dumps(body)[:800] + "\nRES " + json.dumps(out)[:800] + "\n")
            if not out:
                return Response(status_code=202)
            headers = {"Mcp-Session-Id": token}
            return JSONResponse(out if isinstance(body, list) else out[0], headers=headers)

        return Starlette(routes=[Route("/mcp/{token}", endpoint, methods=["GET", "POST", "DELETE"])])

    def start(self) -> None:
        import uvicorn

        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        self.port = s.getsockname()[1]
        s.close()
        config = uvicorn.Config(self.app(), host="127.0.0.1", port=self.port, log_level="warning", lifespan="off")
        server = uvicorn.Server(config)

        def run():
            server.run()

        threading.Thread(target=run, daemon=True, name="uniharness-toolhost").start()
        for _ in range(200):
            if server.started:
                break
            time.sleep(0.02)

    # ---------------------------------------------------------------- protocol
    async def dispatch(self, b: TurnBinding, msg: dict) -> dict | None:
        mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
        if mid is None:  # notification (e.g. notifications/initialized)
            return None
        if method == "initialize":
            v = params.get("protocolVersion")
            return _ok(
                mid,
                {
                    "protocolVersion": v if v in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": "uniharness", "version": "0.3"},
                    **({"instructions": b.instructions} if b.instructions else {}),
                },
            )
        if method == "ping":
            return _ok(mid, {})
        if method == "tools/list":
            return _ok(
                mid,
                {
                    "tools": [
                        {"name": n, "description": t.description, "inputSchema": t.schema} for n, t in b.tools.items()
                    ]
                },
            )
        if method == "tools/call":
            name = params.get("name")
            h = b.handlers.get(name)
            if not h:
                return _ok(mid, {"content": [{"type": "text", "text": f"Unknown tool {name}"}], "isError": True})
            try:
                r = await h(params.get("arguments") or {})
            except Exception as e:  # never let a tool crash kill the agent's turn
                return _ok(mid, {"content": [{"type": "text", "text": f"Tool error: {e}"}], "isError": True})
            text = "\n".join(c.get("text", "") for c in r["content"] if c.get("type") == "text")
            # Always give an object here: some clients (Gemini CLI) otherwise JSON-parse plain text like "42"
            # into structuredContent and then reject it for not being an object.
            return _ok(mid, {"content": r["content"], "structuredContent": {"result": text}, "isError": bool(r.get("is_error"))})
        return _err(mid, -32601, f"method not found: {method}")

    # ------------------------------------------------------------------ tokens
    def bind(self, binding: TurnBinding) -> str:
        token = secrets.token_urlsafe(16)
        self.bindings[token] = binding
        return token

    def unbind(self, token: str) -> None:
        self.bindings.pop(token, None)

    def url(self, token: str) -> str:
        return f"http://127.0.0.1:{self.port}/mcp/{token}"


def _ok(mid: Any, result: dict) -> dict:
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def _err(mid: Any, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}


def run_coro(coro):
    """Run a coroutine from sync code (used in tests)."""
    return asyncio.run(coro)
