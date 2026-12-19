"""Fake model servers so the real Codex / Gemini CLIs can be tested without accounts."""
import json
import socket
import threading
import time

import uvicorn
from starlette.applications import Starlette
from starlette.responses import JSONResponse, StreamingResponse
from starlette.routing import Route


def _serve(app) -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error", lifespan="off"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.02)
    return port


def fake_codex_server() -> int:
    """OpenAI Responses API: first asks Codex to call tools.mcp__uh__run_python via exec, then answers."""

    async def responses(request):
        body = await request.json()
        inp = body.get("input", [])
        outs = [i for i in inp if isinstance(i, dict) and i.get("type") in ("function_call_output", "custom_tool_call_output")]
        ev = [{"type": "response.created", "response": {"id": "r"}}]
        if not outs:
            js = 'const r = await tools.mcp__uh__run_python({code: "print(6*7)"});\ntext(JSON.stringify(r));'
            ev.append({"type": "response.output_item.done", "item": {"type": "custom_tool_call", "name": "exec", "namespace": "functions", "input": js, "call_id": "c1", "id": "x1"}})
        else:
            ok = "42" in json.dumps(outs)
            ev.append({"type": "response.output_item.done", "item": {"type": "message", "role": "assistant", "id": "m", "content": [{"type": "output_text", "text": f"Checked: the answer is {'42' if ok else '??'}."}]}})
        ev.append({"type": "response.completed", "response": {"id": "r", "usage": {"input_tokens": 5, "input_tokens_details": {"cached_tokens": 0}, "output_tokens": 5, "output_tokens_details": {"reasoning_tokens": 0}, "total_tokens": 10}}})

        async def g():
            for e in ev:
                yield f"event: {e['type']}\ndata: {json.dumps(e)}\n\n"

        return StreamingResponse(g(), media_type="text/event-stream")

    return _serve(Starlette(routes=[Route("/v1/responses", responses, methods=["POST"])]))


def fake_gemini_server() -> int:
    """Gemini API: first calls the harness's run_python tool, then answers from its result."""

    async def any_route(request):
        if "enerateContent" not in request.url.path:
            return JSONResponse({"totalTokens": 1})
        body = await request.json()
        decls = [d["name"] for t in body.get("tools", []) for d in t.get("functionDeclarations", [])]
        resp = [p["functionResponse"] for c in body.get("contents", []) for p in c.get("parts", []) if "functionResponse" in p]
        py = next((d for d in decls if d.endswith("run_python")), None)
        if not resp and py:
            part = {"functionCall": {"name": py, "args": {"code": "print(6*7)"}}}
        else:
            part = {"text": "Checked: the answer is " + ("42" if "42" in json.dumps(resp) else "??") + "."}
        chunk = {"candidates": [{"content": {"parts": [part], "role": "model"}, "finishReason": "STOP", "index": 0}],
                 "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 5, "totalTokenCount": 10}}

        async def g():
            yield "data: " + json.dumps(chunk) + "\r\n\r\n"

        return StreamingResponse(g(), media_type="text/event-stream")

    return _serve(Starlette(routes=[Route("/{p:path}", any_route, methods=["GET", "POST"])]))
