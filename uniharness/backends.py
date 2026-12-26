"""Which agent runs the tutor. Pick in the app (🤖 button) or in data/settings.yaml.

    claude-code        Claude Code on your Claude plan (default)
    codex              OpenAI Codex CLI on your ChatGPT plan
    gemini             Gemini CLI on your Google account
    custom             any command-line agent that speaks MCP (you give the command)
    openai-compatible  Ollama / LM Studio / OpenRouter / OpenAI / Gemini API / any /v1/chat/completions
    anthropic-api      Anthropic API key (pay as you go)

The teaching system (probe, brain, learner model, skills, tools) is identical for all of them.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import yaml

AGENTS = {
    "claude-code": {"label": "Claude Code", "type": "Coding agent (CLI) · subscription", "plan": "your Claude plan", "login": "run `claude`, then /login"},
    "codex": {"label": "Codex", "type": "Coding agent (CLI) · subscription", "plan": "your ChatGPT plan", "login": "run `codex login`"},
    "gemini": {"label": "Gemini CLI", "type": "Coding agent (CLI) · Google account", "plan": "your Google account", "login": "run `gemini` once and sign in"},
    "custom": {"label": "Custom agent", "type": "Coding agent (CLI) · your own command", "plan": "the agent's own account", "login": "depends on the agent"},
    "openai-compatible": {"label": "OpenAI-compatible endpoint", "type": "Model server · local or API key", "plan": "local model or API key", "login": "set the endpoint below"},
    "anthropic-api": {"label": "Anthropic API key", "type": "Model API · pay as you go", "plan": "pay as you go", "login": "set ANTHROPIC_API_KEY"},
}

EFFORTS = ["low", "medium", "high", "xhigh", "max"]
# Effort levels each agent understands (the UI offers these; a conversation's choice is validated against them).
AGENT_EFFORTS = {
    "claude-code": EFFORTS,
    "codex": ["low", "medium", "high", "xhigh"],
    "gemini": [],  # Gemini CLI has no effort option
    "custom": [],
    "openai-compatible": ["low", "medium", "high"],  # OpenAI-style reasoning_effort
    "anthropic-api": EFFORTS,
}
ANTHROPIC_DEFAULT_MODEL = "claude-opus-5-5"
MODEL_RE = re.compile(r"[A-Za-z0-9._:/@+-]{1,80}")

DEFAULT_SETTINGS = {
    "agent": "claude-code",
    "model": "",  # empty = the agent's default
    "effort": "",  # empty = the agent's default; otherwise one of EFFORTS (mapped to what each agent supports)
    "brain_agent": "same",  # which agent extracts knowledge into the brain in the background
    "brain_model": "",
    "openai_compatible": {"preset": "ollama", "base_url": "http://localhost:11434/v1", "api_key_env": "", "model": "qwen3:14b"},
    "custom": {"command": "", "label": "Custom agent"},
    # Web research: harness tools for every agent + each agent's own web search where it has one.
    "web": {"enabled": True, "provider": "auto", "native": True},
    # Show the model's reasoning (summaries are requested from agents that can give them) live and after a reload.
    "show_thinking": True,
}

LEGACY = {"subscription": "claude-code", "api": "anthropic-api"}


def settings_path(cfg) -> Path:
    return cfg.data_dir / "settings.yaml"


def load_settings(cfg) -> dict:
    p = settings_path(cfg)
    s = {}
    if p.exists():
        try:
            s = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError:
            s = {}
    merged = {**DEFAULT_SETTINGS, **s}
    for k in ("openai_compatible", "custom", "web"):
        merged[k] = {**DEFAULT_SETTINGS[k], **(s.get(k) or {})}
    # Environment variables win (handy for scripts): UNIHARNESS_AGENT / legacy UNIHARNESS_BACKEND / UNIHARNESS_MODEL
    env_agent = os.environ.get("UNIHARNESS_AGENT") or os.environ.get("UNIHARNESS_BACKEND")
    if env_agent:
        merged["agent"] = LEGACY.get(env_agent, env_agent)
    if os.environ.get("UNIHARNESS_MODEL"):
        merged["model"] = os.environ["UNIHARNESS_MODEL"]
    if os.environ.get("UNIHARNESS_BRAIN_MODEL"):
        merged["brain_model"] = os.environ["UNIHARNESS_BRAIN_MODEL"]
    if merged["agent"] not in AGENTS:
        merged["agent"] = "claude-code"
    if merged.get("effort") not in EFFORTS:
        merged["effort"] = ""
    if not isinstance(merged.get("show_thinking"), bool):
        merged["show_thinking"] = DEFAULT_SETTINGS["show_thinking"]
    return merged


# ---------------------------------------------------------------------------- model & effort per conversation

def map_effort(kind: str | None, effort: str | None) -> str | None:
    """An effort level as this agent understands it; None leaves it to the agent. Levels above what an agent
    offers become its strongest one (Codex: max -> xhigh; OpenAI-style: xhigh/max -> high)."""
    if not effort or effort not in EFFORTS:
        return None
    if kind not in AGENT_EFFORTS:  # a backend we don't know (tests, fakes): pass it through
        return effort
    ok = AGENT_EFFORTS[kind]
    if not ok:
        return None
    return effort if effort in ok else ok[-1]


def backend_kind(llm) -> str | None:
    return getattr(llm, "agent_kind", None)


def turn_choice(agent, kind: str | None) -> tuple[str | None, str | None]:
    """(model, effort) for one turn of this conversation: the conversation's own choice, else the global setting,
    else None (the agent's default). Read when the turn runs, because backends are shared between conversations.

    The global `model` setting is already the backend's own configured model (make_backend), so None here means
    "use the backend's model"."""
    if getattr(agent, "side_call", False):  # background/side calls keep their own model and effort
        return None, None
    sess = getattr(agent, "session", None)
    model = getattr(sess, "model", None) or None
    effort = getattr(sess, "effort", None) or None
    if not effort and getattr(agent, "cfg", None) is not None:
        effort = load_settings(agent.cfg).get("effort") or None
    return model, map_effort(kind, effort)


def configured_model(llm) -> str | None:
    """The model a backend runs when the conversation doesn't pick one (None: the agent's own default)."""
    if hasattr(llm, "_model_arg"):  # Claude Code / CLI agents: None or "" means the agent decides
        return getattr(llm, "_model_arg") or None
    return getattr(llm, "model", None) or None


def valid_model(name) -> bool:
    return isinstance(name, str) and bool(MODEL_RE.fullmatch(name))


def agent_models(kind: str, s: dict) -> list[str]:
    """Model name suggestions for the UI (any other name can be typed)."""
    own = s.get("model") if s.get("agent") == kind else ""
    if kind == "claude-code":
        out = ["opus", "sonnet", "haiku"]
    elif kind == "anthropic-api":
        out = [own or ANTHROPIC_DEFAULT_MODEL, "claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"]
    elif kind == "openai-compatible":
        out = [own or (s.get("openai_compatible") or {}).get("model") or ""]
    elif kind == "codex":  # what this ChatGPT account offers, as Codex itself lists it
        from .cli_agents import codex_models

        out = [own or "", *(m["id"] for m in codex_models())]
    else:  # gemini, custom
        out = [own or ""]
    return list(dict.fromkeys(m for m in out if m))


def agent_model_info(kind: str) -> tuple[dict, str | None]:
    """({model: "Label · description"} for the UI, the model the agent runs by default if we know it)."""
    if kind == "codex":
        from .cli_agents import codex_default_model, codex_models

        return ({m["id"]: m["label"] + (f" · {m['description']}" if m["description"] else "") for m in codex_models()},
                codex_default_model())
    return {}, None


def save_settings(cfg, s: dict) -> None:
    clean = {k: s.get(k, v) for k, v in DEFAULT_SETTINGS.items()}
    settings_path(cfg).parent.mkdir(parents=True, exist_ok=True)
    settings_path(cfg).write_text(
        "# Which agent runs your tutor. Edit here or with the 🤖 button in the app.\n" + yaml.safe_dump(clean, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )


def make_backend(cfg, s: dict | None = None, kind: str | None = None, model: str | None = None):
    s = s or load_settings(cfg)
    kind = kind or s["agent"]
    model = model if model is not None else (s.get("model") or None)
    if kind == "claude-code":
        if os.environ.pop("ANTHROPIC_API_KEY", None):
            print("ℹ  Ignoring ANTHROPIC_API_KEY so Claude Code uses your Claude subscription.")
        from .subscription import SubscriptionBackend

        brain_model = s.get("brain_model") or "sonnet"
        w = s.get("web") or {}
        b = SubscriptionBackend(model, brain_model, os.environ.get("UNIHARNESS_CLAUDE_CLI"),
                                   native_web=bool(w.get("enabled", True) and w.get("native", True)))
        b.small_model = cfg.small_model  # for easy background work, e.g. describing slides
        return b
    if kind in ("codex", "gemini", "custom"):
        from .cli_agents import CLIAgentBackend

        c = s.get("custom") or {}
        w = s.get("web") or {}
        return CLIAgentBackend(kind, model, command=c.get("command") if kind == "custom" else None,
                               native_web=bool(w.get("enabled", True) and w.get("native", True)))
    if kind == "openai-compatible":
        from .openai_compat import OpenAICompatLLM

        o = dict(s["openai_compatible"])
        if model:
            o["model"] = model
        return OpenAICompatLLM.from_settings(o)
    if kind == "anthropic-api":
        if not os.environ.get("ANTHROPIC_API_KEY"):
            raise RuntimeError("Set ANTHROPIC_API_KEY to use the Anthropic API.")
        from .llm import AnthropicLLM

        return AnthropicLLM(model or ANTHROPIC_DEFAULT_MODEL, cfg.small_model, s.get("brain_model") or "claude-sonnet-5-5")
    raise RuntimeError(f"Unknown agent {kind}")


def make_brain_backend(cfg, s: dict | None = None):
    """Background knowledge extraction can use a different (e.g. cheaper or local) agent."""
    s = s or load_settings(cfg)
    if s.get("brain_agent") in (None, "", "same"):
        return None
    return make_backend(cfg, s, kind=s["brain_agent"], model=s.get("brain_model") or None)


def _run(argv: list[str], timeout: int = 8) -> tuple[int, str]:
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout + p.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, str(e)


def agent_status(cfg, kind: str, s: dict | None = None) -> dict:
    """Is this agent usable right now? Cheap checks only (no model calls)."""
    s = s or load_settings(cfg)
    info = {"key": kind, **AGENTS[kind], "ready": False, "detail": "",
            "installed": True, "signed_in": None, "account": "",  # signed_in None: this agent can't tell us
            "efforts": list(AGENT_EFFORTS[kind]), "models": agent_models(kind, s)}
    info["model_labels"], info["default_model"] = agent_model_info(kind)
    if kind == "claude-code":
        try:
            import claude_agent_sdk  # noqa: F401

            from .setup import claude_login

            login = claude_login()
            info["signed_in"], info["account"] = login["signed_in"], login["account"]
            info["ready"] = login["signed_in"] is not False  # an old CLI that can't say gets the benefit of the doubt
            info["detail"] = {True: "Signed in", False: "Not signed in yet"}.get(
                login["signed_in"], "Installed. Couldn't check the sign-in: run `claude`, then /login, if it doesn't answer.")
        except ImportError:
            info["detail"] = "pip install claude-agent-sdk"
    elif kind in ("codex", "gemini"):
        exe = shutil.which(kind)
        if not exe:
            pkg = "@openai/codex" if kind == "codex" else "@google/gemini-cli"
            info["installed"] = False
            info["detail"] = f"Not installed: npm install -g {pkg}"
        else:
            info["ready"] = True
            if kind == "codex":
                rc, out = _run([exe, "login", "status"])
                info["detail"] = out.splitlines()[-1] if out else "installed"
                info["ready"] = info["signed_in"] = rc == 0
                if rc != 0:
                    info["detail"] = "Installed, not signed in: run `codex login`"
            else:
                info["detail"] = "Installed. Sign in by running `gemini` once."
    elif kind == "custom":
        cmd = (s.get("custom") or {}).get("command", "")
        info["ready"] = bool(cmd)
        info["detail"] = "Command: " + cmd if cmd else "Give a command template, e.g. `myagent --mcp {mcp_url} --prompt-file {prompt_file}`"
    elif kind == "openai-compatible":
        o = s["openai_compatible"]
        key_env = o.get("api_key_env")
        if key_env and not os.environ.get(key_env):
            info["detail"] = f"{key_env} is not set"
        elif not o.get("model"):
            info["detail"] = "Pick a model"
        else:
            info["ready"] = True
            info["detail"] = f"{o.get('base_url')} · {o.get('model')}"
    elif kind == "anthropic-api":
        info["ready"] = bool(os.environ.get("ANTHROPIC_API_KEY"))
        info["detail"] = "ANTHROPIC_API_KEY is set" if info["ready"] else "ANTHROPIC_API_KEY is not set"
    return info
