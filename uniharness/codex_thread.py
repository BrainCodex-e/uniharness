"""An isolated, in-memory Codex app-server thread per active UniHarness lesson."""

from __future__ import annotations

import json
import queue
import subprocess
import threading

from . import __version__
from .backends import turn_choice
from .cli_agents import codex_context_window, user_prompt
from .llm import Usage
from .older import upto
from .subscription import _DONE, _run_async
from .turns import explain_error, render_history

RULES = """You are tutoring inside UniHarness. Only use the supplied lesson tools. Use more_tools if a group is missing.
Use search_materials to locate relevant passages before reading. Reuse earlier results and read only the pages needed.
The app_context note updates the lesson state. Unchanged sections remain in effect. Write your reply to the learner."""


class CodexThread:
    def __init__(self, binary, workdir, key):
        self.key = key
        self.synced = -1
        self.told = {}
        self.total = {}
        self.idle = None
        self.closed = False
        self.lines = queue.Queue()
        self.proc = subprocess.Popen(
            [binary, "app-server", "--stdio"], cwd=workdir, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
        )
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        try:
            for line in self.proc.stdout:
                self.lines.put(line)
        finally:
            self.lines.put(None)

    def close(self):
        self.closed = True
        if self.idle:
            self.idle.cancel()
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        self.proc.stdin.close()
        self.proc.stdout.close()

    def send(self, **msg):
        self.proc.stdin.write(json.dumps(msg) + "\n")
        self.proc.stdin.flush()

    def receive(self, timeout=900):  # high effort can reason silently for many minutes
        try:
            line = self.lines.get(timeout=timeout)
        except queue.Empty:
            raise TimeoutError("Codex app-server stopped responding.") from None
        if not line:
            raise RuntimeError("Codex app-server exited. Check your Codex installation and sign-in.")
        msg = json.loads(line)
        if "error" in msg:
            raise RuntimeError(msg["error"]["message"])
        return msg

    def request(self, i, method, params):
        self.send(id=i, method=method, params=params)
        while True:
            msg = self.receive(45)
            if msg.get("id") == i and "result" in msg:
                return msg["result"]
            if "id" in msg:
                self.send(id=msg["id"], error={"code": -32601, "message": "Unsupported request"})

    def start(self, model, system, tools):
        self.request(1, "initialize", {"clientInfo": {"name": "uniharness", "version": __version__},
                                       "capabilities": {"experimentalApi": True}})
        self.send(method="initialized", params={})
        result = self.request(2, "thread/start", {
            "isolatedDynamicTools": True, "ephemeral": True, "environments": [], "model": model,
            "baseInstructions": system, "developerInstructions": RULES,
            "dynamicTools": [{"type": "function", "name": t.name, "description": t.description,
                              "inputSchema": t.schema} for t in tools.values()],
        })
        if not result.get("isolatedDynamicTools"):
            raise RuntimeError("Update Codex to a version supporting isolated dynamic tools (tested with 0.179.0).")
        self.thread = result["thread"]["id"]
        self.model = result["model"]

    async def tool_call(self, rec, tools, params):
        tool = tools.get(params["tool"])
        args = params.get("arguments")
        if not tool or params.get("namespace") or not isinstance(args, dict):
            return {"success": False, "contentItems": [{"type": "inputText", "text": "Unknown tool or invalid arguments."}]}
        reply = await rec.make_handler(tool)(args)
        items = []
        for block in reply["content"]:
            if block["type"] == "text":
                items.append({"type": "inputText", "text": block["text"]})
            elif block["type"] == "image":
                items.append({"type": "inputImage", "imageUrl": f"data:{block['mimeType']};base64,{block['data']}"})
        return {"success": not reply.get("is_error"), "contentItems": items}

    def usage(self, session, usage):
        # Updates are cumulative for this thread, even across separate learner messages.
        total = usage["total"]
        def delta(k):
            n = total.get(k, 0)
            prev = self.total.get(k, 0)
            return n - prev if n >= prev else n
        session.add_usage(Usage.from_codex(delta("inputTokens"), delta("outputTokens"), delta("cachedInputTokens"),
                                          delta("cacheWriteInputTokens")))
        self.total = total
        window = usage.get("modelContextWindow") or codex_context_window(self.model)
        session.set_context(usage["last"]["inputTokens"], window, self.model, False)

    @staticmethod
    def paragraph(rec):
        """Two messages in a row are two paragraphs."""
        last = rec.session.messages[-1]
        if last["role"] == "assistant" and last["content"][-1].get("type") == "text":
            rec.add_text("\n\n")

    async def turn(self, agent, rec, content, tools, effort):
        session = agent.session
        note, told = agent.context_note(self.told)
        history = render_history(session) if self.synced < 0 else ""
        images = [b["source"] for b in content if b.get("type") == "image"]
        inputs = [{"type": "text", "text": user_prompt(content, bool(images), history, note)}]
        inputs.extend({"type": "image", "url": f"data:{s['media_type']};base64,{s['data']}"} for s in images)
        params = {"threadId": self.thread, "input": inputs, "summary": "auto" if rec.thinking.on else "none"}
        if effort:
            params["effort"] = effort
        turn = self.request(3, "turn/start", params)["turn"]["id"]
        streamed = set()
        while True:
            msg = self.receive()
            method, p = msg.get("method"), msg.get("params") or {}
            same = p.get("threadId") == self.thread and p.get("turnId") == turn
            if "id" in msg:
                if same and method == "item/tool/call":
                    self.send(id=msg["id"], result=await self.tool_call(rec, tools, p))
                else:
                    self.send(id=msg["id"], error={"code": -32601, "message": "Unsupported request"})
            elif method == "turn/completed" and p.get("threadId") == self.thread and p["turn"]["id"] == turn:
                if p["turn"]["status"] != "completed":
                    raise RuntimeError((p["turn"].get("error") or {}).get("message") or "Codex turn interrupted.")
                break
            elif not same:
                continue
            elif method == "thread/tokenUsage/updated":
                self.usage(session, p["tokenUsage"])
            elif method == "item/agentMessage/delta":
                if p["itemId"] not in streamed:
                    self.paragraph(rec)
                streamed.add(p["itemId"])
                rec.add_text(p["delta"])
            elif method == "item/reasoning/summaryTextDelta":
                part = (p["itemId"], p.get("summaryIndex"))
                if part not in streamed:
                    rec.thinking_gap()
                streamed |= {p["itemId"], part}
                rec.add_thinking(p["delta"])
            elif method == "item/completed":
                item = p["item"]
                if item["type"] == "agentMessage" and item["id"] not in streamed and item["text"]:
                    self.paragraph(rec)
                    rec.add_text(item["text"])
                elif item["type"] == "reasoning":
                    text = "\n\n".join(item.get("summary") or [])
                    if item["id"] not in streamed:
                        rec.thinking_gap()
                        rec.add_thinking(text)
                    rec.thinking_block(text)  # kept on the reply it came before
            elif method == "error" and not p.get("willRetry"):
                raise RuntimeError(p["error"]["message"])
        rec._flush_results()
        self.synced, self.told = len(session.messages), told


def run_turn(backend, agent, rec, content, workdir):
    session, tools = agent.session, agent.tools
    model, effort = turn_choice(agent, "codex")
    model = model or backend._model_arg
    system = "\n\n".join(b["text"] for b in agent.system_prompt())
    key = (session.id, model, system, tuple(tools), upto(session))
    thread = agent._codex
    if thread and thread.idle:
        thread.idle.cancel()
    if thread and (thread.closed or thread.proc.poll() is not None or thread.synced != len(session.messages) - 1 or thread.key != key):
        thread.close()
        agent._codex = thread = None
    if not thread:
        agent._codex = thread = CodexThread(backend.binary, workdir, key)

    async def work():
        try:
            if thread.synced < 0:
                thread.start(model, system, tools)
            await thread.turn(agent, rec, content, tools, effort)
        except Exception as e:
            thread.synced = -1
            rec.emit({"type": "error", "message": explain_error(str(e), "Codex", backend.preset.login_hint)})
        finally:
            rec.finish_thinking()
            rec._flush_results()

    _run_async(work, rec.events)
    done = False
    try:
        while (event := rec.events.get()) is not _DONE:
            yield event
        done = True
    finally:
        if not done or thread.synced < 0 or session.ended:
            thread.close()
            agent._codex = None
        else:
            thread.idle = threading.Timer(20 * 60, thread.close)
            thread.idle.daemon = True
            thread.idle.start()
