"""How much of your plan is used, as the agent itself reports it. Asking is free: no model is called.

Claude Code prints it for `/usage`; Codex answers `account/rateLimits/read`. Other agents don't say.
"""

from __future__ import annotations

import json
import queue
import re
import shutil
import subprocess
import tempfile
import threading
import time
from datetime import datetime, timedelta

from .setup import _claude_env, claude_cli

FRESH = 60  # seconds an answer is reused
LINE = re.compile(r"^Current (session|week)(?: \(([^)]+)\))?: (\d+)% used(?:.*?\bresets (.+))?$", re.M)
WHEN = re.compile(r"^(?:([A-Z][a-z]{2}) (\d{1,2}),? (?:at )?)?(\d{1,2})(?::(\d{2}))?(am|pm)(?: \(([\w/+-]+)\))?$")


def reset_time(text: str, now: float | None = None) -> float | None:
    """'Dec 28, 5:10pm (Asia/Jerusalem)' or '5:10pm' as a timestamp: the next time that moment comes round."""
    from zoneinfo import ZoneInfo

    m = WHEN.match(text.strip())
    if not m:
        return None
    mon, day, hour, minute, half, zone = m.groups()
    try:
        here = datetime.fromtimestamp(now or time.time(), ZoneInfo(zone) if zone else None)
        at = here.replace(hour=int(hour) % 12 + (12 if half == "pm" else 0), minute=int(minute or 0), second=0, microsecond=0)
        if mon:
            at = at.replace(month=datetime.strptime(mon, "%b").month, day=int(day))
            if at < here - timedelta(days=30):  # December looking at January
                at = at.replace(year=at.year + 1)
        elif at < here:
            at += timedelta(days=1)
        return at.timestamp()
    except (ValueError, KeyError, OSError):
        return None


def read_claude(text: str, now: float | None = None) -> list[dict]:
    out = []
    for kind, what, used, resets in LINE.findall(text):
        out.append({"window": "5h" if kind == "session" else "week", "only": "" if what in ("", "all models") else what,
                    "used": min(100, int(used)), "resets": reset_time(resets, now) if resets else None})
    return out


def read_codex(result: dict) -> list[dict]:
    limits, out = result.get("rateLimits") or {}, []
    for w in (limits.get("primary"), limits.get("secondary")):
        if w and w.get("usedPercent") is not None:
            mins = w.get("windowDurationMins") or 0
            out.append({"window": "5h" if mins == 300 else "week" if mins == 10080 else f"{round(mins / 60)}h", "only": "",
                        "used": min(100, round(w["usedPercent"])), "resets": w.get("resetsAt")})
    return out


def ask_claude() -> list[dict]:
    exe = claude_cli()
    if not exe:
        return []
    p = subprocess.run([exe, "-p", "/usage", "--output-format", "json", "--no-session-persistence", "--setting-sources", "", "--strict-mcp-config"],
                       capture_output=True, text=True, encoding="utf-8", timeout=20, env=_claude_env(), stdin=subprocess.DEVNULL, cwd=tempfile.gettempdir())
    return read_claude(str(json.loads(p.stdout).get("result") or ""))


def ask_codex() -> list[dict]:
    exe = shutil.which("codex")
    if not exe:
        return []
    p = subprocess.Popen([exe, "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8", cwd=tempfile.gettempdir())
    lines: queue.Queue = queue.Queue()
    threading.Thread(target=lambda: [lines.put(x) for x in p.stdout] and None, daemon=True).start()
    try:
        for m in ({"id": 1, "method": "initialize", "params": {"clientInfo": {"name": "uniharness", "version": "1"}}},
                  {"method": "initialized"}, {"id": 2, "method": "account/rateLimits/read"}):
            p.stdin.write(json.dumps(m) + "\n")
        p.stdin.flush()
        end = time.time() + 15
        while time.time() < end:
            d = json.loads(lines.get(timeout=max(0.1, end - time.time())))
            if d.get("id") == 2:
                return read_codex(d.get("result") or {})
        return []
    finally:
        p.kill()
        p.wait()


ASK = {"claude-code": ask_claude, "codex": ask_codex}
_seen: dict[str, tuple[float, list]] = {}
_locks = {k: threading.Lock() for k in ASK}


def plan_usage(kind: str) -> list[dict]:
    """[{window: "5h"/"week", only: a model name or "", used: percent, resets: timestamp or None}]; empty when the agent can't say."""
    if kind not in ASK:
        return []
    with _locks[kind]:  # two open pages ask once
        at, rows = _seen.get(kind, (0, []))
        if time.time() - at > FRESH:
            try:
                rows = ASK[kind]()
            except (OSError, ValueError, AttributeError, subprocess.SubprocessError, queue.Empty):
                rows = []
            _seen[kind] = (time.time(), rows)
        return rows
