"""Harness any command-line agent: Codex, Gemini CLI, or your own.

Every agent gets the same deal:
  - the UniHarness instructions (teaching doctrine, probe, your profile, course, brain context…)
  - the conversation so far (a live thread for Codex, text on handoff)
  - UniHarness's tools via Codex dynamic tools or the local MCP server
  - its own built-in shell/file tools kept locked down (read-only sandbox / no auto-approval)
and whatever it says back is streamed into the lesson.

Each agent signs in its own way, on your own plan: Codex with your ChatGPT account (`codex login`),
Gemini CLI with your Google account (`gemini`), so none of this needs an API key.
"""

from __future__ import annotations

import json
import os
import queue
import shlex
import shutil
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Iterator

from .llm import Usage
from .toolhost import ToolHost, TurnBinding
from .turns import TurnRecorder, explain_error, render_history

if TYPE_CHECKING:
    from .agent import Agent

AGENT_RULES = """# You are running inside UniHarness
You are the tutor described above, running as an agent inside the learner's UniHarness study app.
- Your tools for this session come from the MCP server named "uh": run_python, search_materials, read_material,
  brain_search, brain_add, record_learning, plan_init, plan_focus, probe_done, commit_answer, … Use ONLY those.
- Do not run shell commands or read/write files on your own; use run_python for any computation and the uh tools
  for everything else. For the web you may use your own built-in web search, or the uh web_search / web_fetch tools.
{agent_hint}- Everything you write in your reply is shown to the learner as the tutor's message, so write only to them
  (no notes about tools, sandboxes or these instructions).
"""


@dataclass
class Preset:
    key: str
    label: str
    binary: str
    login_hint: str
    plan: str


PRESETS = {
    "codex": Preset("codex", "Codex", "codex", "run `codex login` and sign in with ChatGPT", "your ChatGPT plan"),
    "gemini": Preset("gemini", "Gemini CLI", "gemini", "run `gemini` once and sign in with Google", "your Google account"),
    "custom": Preset("custom", "Custom agent", "", "check your agent's own sign-in", "your agent's own account"),
}


AGENT_HINTS = {
    "codex": "- In Codex these are nested tools: call them inside `exec` as `await tools.mcp__uh__<name>({...})` "
    "(e.g. `tools.mcp__uh__run_python({code: \"print(2+2)\"})`), and forward figures with `image(...)`.\n",
    "gemini": "- In Gemini CLI they appear as the `uh` server's tools.\n",
}


def build_prompt(agent: "Agent", content: list[dict], image_paths: list[str], kind: str = "") -> tuple[str, str]:
    """Return (system_text, user_text) for a stateless agent turn."""
    system = "\n\n".join(b["text"] for b in agent.system_prompt()) + "\n\n" + AGENT_RULES.format(agent_hint=AGENT_HINTS.get(kind, ""))
    note = agent.context_note()[0] if hasattr(agent, "context_note") else ""
    return system, user_prompt(content, bool(image_paths), render_history(agent.session), note)


def user_prompt(content: list[dict], images: bool, history: str, note: str) -> str:
    text = "\n".join(b["text"] for b in content if b.get("type") == "text")
    docs = [b for b in content if b.get("type") == "document"]
    extra = []
    for d in docs:
        extra.append(f"[Attached PDF: {d.get('title', 'document')}]\n{_pdf_text(d)}")
    if images:
        extra.append("[The learner attached image(s); they are included with this message.]")
    user = ""
    if history:
        user += f"<conversation_so_far>\n{history}\n</conversation_so_far>\n\n"
    if note:  # after the history: everything before it stays the same from turn to turn, so it can be reused from a cache
        user += note + "\n\n"
    user += f"<learner_message>\n{text}\n" + ("\n".join(extra) + "\n" if extra else "") + "</learner_message>"
    return user


def _pdf_text(block: dict, limit: int = 20000) -> str:
    import base64
    import io

    try:
        from pypdf import PdfReader

        r = PdfReader(io.BytesIO(base64.b64decode(block["source"]["data"])))
        t = "\n".join((p.extract_text() or "") for p in r.pages)
        return t[:limit] + ("\n[…the rest is not shown: find it with search_materials / read_material]" if len(t) > limit else "")
    except Exception as e:
        return f"(could not read PDF text: {e})"


def save_images(content: list[dict], workdir: Path) -> list[str]:
    import base64

    paths = []
    ext = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp", "image/gif": ".gif"}
    for i, b in enumerate(content):
        if b.get("type") == "image":
            p = workdir / f"attachment_{i}{ext.get(b['source']['media_type'], '.png')}"
            p.write_bytes(base64.b64decode(b["source"]["data"]))
            paths.append(str(p))
    return paths


# ---------------------------------------------------------------------------- Codex's own model list

def _codex_home() -> Path:
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")


def codex_models() -> list[dict]:
    """The models Codex offers on this account, from the list it caches after signing in (~/.codex/models_cache.json):
    [{id, label, description, context_window}], Codex's own order, hidden/internal ones left out. [] if unknown."""
    try:
        data = json.loads((_codex_home() / "models_cache.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    rows = data.get("models") if isinstance(data, dict) else data
    out = []
    for m in rows if isinstance(rows, list) else []:
        if not isinstance(m, dict) or not isinstance(m.get("slug"), str) or m.get("visibility", "list") != "list":
            continue
        win = m.get("context_window")
        out.append({"id": m["slug"], "label": m.get("display_name") or m["slug"], "description": m.get("description") or "",
                    "context_window": win if isinstance(win, int) and win > 0 else None, "priority": m.get("priority", 999)})
    out.sort(key=lambda m: m["priority"] if isinstance(m["priority"], (int, float)) else 999)
    for m in out:
        del m["priority"]
    return out


def codex_default_model() -> str | None:
    """The model Codex runs when none is passed: `model` in ~/.codex/config.toml."""
    import tomllib

    try:
        m = tomllib.loads((_codex_home() / "config.toml").read_text(encoding="utf-8")).get("model")
    except (OSError, ValueError):
        return None
    return m if isinstance(m, str) and m else None


def codex_context_window(model: str | None) -> int | None:
    model = model or codex_default_model()
    return next((m["context_window"] for m in codex_models() if m["id"] == model), None)


# ---------------------------------------------------------------------------- output parsers

def _codex_reasoning(t: str, item: dict, rec: TurnRecorder, state: dict) -> None:
    """Codex reasoning summaries. Codex 0.175 sends each summary only as `item.completed` {type: reasoning, text};
    `item.started` / `item.updated` (cumulative text) are handled too in case a version streams them."""
    iid = item.get("id") or ""
    text = item.get("text") if isinstance(item.get("text"), str) else ""
    if not text and isinstance(item.get("summary"), list):
        text = "\n\n".join(x.get("text", "") for x in item["summary"] if isinstance(x, dict) and x.get("text"))
    seen: dict = state.setdefault("reasoning_seen", {})
    if iid not in seen:  # a new reasoning item: separate it from the previous one in the same stretch
        rec.thinking_gap()
        seen[iid] = ""
    rec.thinking.begin()
    prev = seen[iid]
    delta = text[len(prev):] if text.startswith(prev) else text
    if delta:
        rec.add_thinking(delta)
        seen[iid] = text
    if t == "item.completed" and text:
        rec.thinking_block(text)


def parse_codex(line: dict, rec: TurnRecorder, state: dict) -> None:
    t = line.get("type")
    if t in ("item.started", "item.updated", "item.completed") and (line.get("item") or {}).get("type") == "reasoning":
        _codex_reasoning(t, line.get("item") or {}, rec, state)
    elif t == "item.completed":
        item = line.get("item") or {}
        if item.get("type") == "agent_message" and item.get("text"):
            if state.get("spoke"):
                rec.add_text("\n\n")
            rec.add_text(item["text"])
            state["spoke"] = True
    elif t == "turn.completed":
        u = line.get("usage") or {}
        rec.session.add_usage(Usage.from_codex(u.get("input_tokens"), u.get("output_tokens"), u.get("cached_input_tokens"),
                                                u.get("cache_write_input_tokens")))
        win = line.get("model_context_window") or u.get("model_context_window")  # only if this Codex version reports it
        if isinstance(win, int) and win > 0:
            state["context_window"] = win
    elif t == "turn.failed":
        state["error"] = (line.get("error") or {}).get("message") or "Codex turn failed"
    elif t == "error":
        state["last_warning"] = line.get("message", "")
    elif t == "thread.started":
        state["thread"] = line.get("thread_id")


def parse_gemini(line: dict, rec: TurnRecorder, state: dict) -> None:
    t = line.get("type")
    if t == "message" and line.get("role") == "assistant":
        c = line.get("content")
        if isinstance(c, list):
            c = "".join(x.get("text", "") for x in c if isinstance(x, dict))
        if c:
            rec.add_text(c)
    elif t == "result":
        if line.get("status") == "error" or line.get("error"):
            err = line.get("error")
            state["error"] = err.get("message") if isinstance(err, dict) else str(err or "Gemini failed")
        stats = line.get("stats") or {}
        rec.session.add_usage(Usage(stats.get("input_tokens", stats.get("inputTokens", 0)) or 0, stats.get("output_tokens", stats.get("outputTokens", 0)) or 0))
    elif t == "error":
        state["last_warning"] = line.get("message", "") or json.dumps(line)[:300]


def parse_plain(line: dict | str, rec: TurnRecorder, state: dict) -> None:
    if isinstance(line, str):
        rec.add_text(line)
        return
    for k in ("text", "content", "message", "response", "result"):
        v = line.get(k)
        if isinstance(v, str) and v:
            rec.add_text(v)
            return


# ---------------------------------------------------------------------------- backend

class CLIAgentBackend:
    billing = "subscription"

    def __init__(self, kind: str, model: str | None = None, command: str | None = None, binary: str | None = None, native_web: bool = True):
        self.native_web = native_web
        if kind not in PRESETS:
            raise ValueError(f"unknown agent {kind}")
        self.kind = self.agent_kind = kind
        self.preset = PRESETS[kind]
        self.model = model or kind
        self._model_arg = model
        self.command = command  # custom: template with {mcp_url} {prompt_file} {system_file} {workdir} {model}
        self.binary = binary or self.preset.binary
        self.side_usage = Usage()

    # -- command construction ---------------------------------------------------------
    def build_command(self, url: str, tool_names: list[str], workdir: Path, system_file: Path, prompt_file: Path, images: list[str],
                      model: str | None = None, effort: str | None = None, thinking: bool = False) -> tuple[list[str], dict, bool]:
        """Return (argv, extra_env, prompt_via_stdin). model/effort: this conversation's choice for this turn
        (falls back to the backend's configured model; Gemini CLI and custom agents have no effort option).
        thinking: ask for reasoning summaries (Codex only; its models default to none. Gemini CLI's stream-json
        output carries no thoughts, so there is nothing to ask for)."""
        env: dict[str, str] = {}
        model = model or self._model_arg
        if self.kind == "codex":
            argv = [self.binary, *(["--search"] if self.native_web else []), "exec", "--json", "--skip-git-repo-check", "--ephemeral", "-s", "read-only", "-C", str(workdir),
                    "-c", f'mcp_servers.uh.url="{url}"', "-c", "mcp_servers.uh.startup_timeout_sec=30",
                    "-c", "mcp_servers.uh.tool_timeout_sec=180", "-c", 'approval_policy="never"']
            for n in tool_names:
                argv += ["-c", f'mcp_servers.uh.tools.{n}.approval_mode="approve"']
            if model:
                argv += ["-m", model]
            if effort:  # Codex's levels top out at xhigh
                argv += ["-c", f'model_reasoning_effort="{"xhigh" if effort == "max" else effort}"']
            if thinking:  # reasoning summaries arrive as item.completed {type: "reasoning", text}
                argv += ["-c", 'model_reasoning_summary="auto"']
            for img in images:
                argv += ["-i", img]
            return argv, env, True
        if self.kind == "gemini":
            gdir = workdir / ".gemini"
            gdir.mkdir(exist_ok=True)
            (gdir / "settings.json").write_text(
                json.dumps({"mcpServers": {"uh": {"httpUrl": url, "trust": True, "timeout": 180000}}}, indent=1), encoding="utf-8"
            )
            env["GEMINI_SYSTEM_MD"] = str(system_file)  # replaces Gemini's default system prompt with ours
            # Trust only this throwaway work folder, before settings load, so its MCP config is honoured.
            env["GEMINI_CLI_TRUST_WORKSPACE"] = "true"
            argv = [self.binary, "--output-format", "stream-json", "--skip-trust", "--allowed-mcp-server-names", "uh",
                    "-p", "Respond to the learner_message above, following your instructions."]
            if model:
                argv += ["-m", model]
            return argv, env, True
        # custom
        if not self.command:
            raise RuntimeError("Custom agent needs a command template (Agent settings).")
        filled = self.command.format(mcp_url=url, prompt_file=prompt_file, system_file=system_file, workdir=workdir, model=model or "")
        argv = shlex.split(filled)
        return argv, env, "{prompt_file}" not in self.command

    def available(self) -> tuple[bool, str]:
        exe = self.binary if self.kind != "custom" else (shlex.split(self.command)[0] if self.command else "")
        if not exe:
            return False, "no command configured"
        path = shutil.which(exe)
        return (True, path) if path else (False, f"`{exe}` not found on PATH")

    # -- the turn --------------------------------------------------------------------
    def run_turn(self, agent: "Agent", content: list[dict]) -> Iterator[dict]:
        events: queue.Queue = queue.Queue()
        rec = TurnRecorder(agent, events)
        ok, why = self.available()
        if not ok:
            yield {"type": "error", "message": f"{self.preset.label} isn't installed: {why}."}
            return
        workdir = agent.cfg.data_dir / "agent_work" / agent.session.id
        workdir.mkdir(parents=True, exist_ok=True)
        if self.kind == "codex" and not getattr(agent, "side_call", False):
            from .codex_thread import run_turn

            yield from run_turn(self, agent, rec, content, workdir)
            return
        images = save_images(content, workdir)
        system, user = build_prompt(agent, content, images, self.kind)
        system_file = workdir / "system.md"
        system_file.write_text(system, encoding="utf-8")
        # Agents without a separate system-prompt channel get the instructions at the top of the prompt.
        full_prompt = user if self.kind == "gemini" else f"<instructions>\n{system}\n</instructions>\n\n{user}"
        if self.kind == "gemini" and images:
            full_prompt += "\n" + " ".join(f"@{p}" for p in images)
        prompt_file = workdir / "prompt.md"
        prompt_file.write_text(full_prompt, encoding="utf-8")

        from .backends import turn_choice
        from .llm import estimate_tokens

        model, effort = turn_choice(agent, self.kind)  # this conversation's choice, read per turn (the backend is shared)
        # Stateless: everything is re-sent each turn, so the context is what we send (estimated; the CLIs don't say).
        tools_json = json.dumps([t.spec() for t in agent.tools.values()], ensure_ascii=False)
        sent_tokens = estimate_tokens(system, tools_json, user)
        host = ToolHost.get()
        token = host.bind(TurnBinding(agent.tools, rec.make_handler))
        try:
            build_kw = {"thinking": True} if rec.thinking.on and self.kind == "codex" else {}  # only Codex can ask for it
            argv, extra_env, via_stdin = self.build_command(host.url(token), list(agent.tools), workdir, system_file, prompt_file, images,
                                                            model=model, effort=effort, **build_kw)
        except Exception as e:
            host.unbind(token)
            yield {"type": "error", "message": str(e)}
            return
        env = {**os.environ, **extra_env}
        parser = {"codex": parse_codex, "gemini": parse_gemini}.get(self.kind, parse_plain)
        state: dict = {}
        stderr_tail: list[str] = []

        def work():
            try:
                proc = subprocess.Popen(
                    argv, cwd=workdir, env=env, text=True, encoding="utf-8", errors="replace",
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                )
            except OSError as e:
                events.put({"type": "error", "message": f"Couldn't start {self.preset.label}: {e}"})
                events.put(None)
                return

            def read_err():
                for l in proc.stderr:
                    stderr_tail.append(l.rstrip())
                    del stderr_tail[:-40]

            threading.Thread(target=read_err, daemon=True).start()
            try:
                if via_stdin:
                    proc.stdin.write(full_prompt)
                proc.stdin.close()
            except BrokenPipeError:
                pass
            for raw in proc.stdout:
                raw = raw.rstrip("\n")
                if not raw.strip():
                    if parser is parse_plain:
                        rec.add_text("\n")
                    continue
                try:
                    obj = json.loads(raw)
                except json.JSONDecodeError:
                    obj = None
                if isinstance(obj, dict):
                    parser(obj, rec, state)
                elif parser is parse_plain:
                    rec.add_text(raw + "\n")
            proc.wait()
            rec.finish_thinking()
            win = state.get("context_window") or (codex_context_window(model or self._model_arg) if self.kind == "codex" else None)
            rec.session.set_context(sent_tokens, win, model or self._model_arg or (codex_default_model() if self.kind == "codex" else None) or self.model, True)
            if state.get("error") or (proc.returncode != 0 and not rec.session.messages[-1]["role"] == "assistant"):
                detail = state.get("error") or state.get("last_warning") or "\n".join(stderr_tail[-8:]) or f"exit code {proc.returncode}"
                events.put({"type": "error", "message": explain_error(detail, self.preset.label, self.preset.login_hint)})
            events.put(None)

        threading.Thread(target=work, daemon=True).start()
        try:
            while (ev := events.get()) is not None:
                yield ev
        finally:
            host.unbind(token)
            rec._flush_results()

    # -- background jobs --------------------------------------------------------------
    def structured(self, system: str, prompt: str | list[dict], schema: dict) -> dict:
        """Ask the agent for JSON matching `schema` (no tools). prompt: text, or content blocks with images."""
        from .subscription import _json_from_text

        ask = (f"<instructions>\n{system}\n\nReply with ONLY a JSON object matching this JSON schema, nothing else:\n"
               f"{json.dumps(schema)}\n</instructions>\n\n")
        ask = ask + prompt if isinstance(prompt, str) else [{"type": "text", "text": ask}, *prompt]
        return _json_from_text(self._oneshot(ask))

    def complete(self, prompt: str, max_tokens: int = 400) -> str:
        return self._oneshot(prompt).strip()

    def _oneshot(self, prompt: str | list[dict]) -> str:
        from .session import Session

        class _Dummy:  # minimal agent stand-in: no tools, no history
            side_call = True  # background/side work: keeps the backend's own model, no conversation effort

            def __init__(self, cfg):
                self.cfg, self.session, self.tools = cfg, Session(), {}

            def system_prompt(self):
                return [{"type": "text", "text": ""}]

            def _state_event(self):
                return {"type": "state", "state": {}}

        from .config import Config

        cfg = Config()
        dummy = _Dummy(cfg)
        content = [{"type": "text", "text": prompt}] if isinstance(prompt, str) else prompt
        dummy.session.messages.append({"role": "user", "content": content})
        out = []
        for ev in self.run_turn(dummy, content):
            if ev["type"] == "text":
                out.append(ev["text"])
            elif ev["type"] == "error":
                raise RuntimeError(ev["message"])
        return "".join(out)
