"""How much of the plan is used: read from what the agents report, and never in the way when they can't say."""
from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from uniharness import usage
from uniharness.config import Config
from uniharness.llm import FakeLLM
from uniharness.server import create_app

TEXT = """You are currently using your subscription to power your Claude Code usage

Current session: 4% used · 9m of 5h · resets Dec 28, 5:10pm (Asia/Jerusalem)
Current week (all models): 26% used · day 4 of 7 · resets Dec 31, 9pm (Asia/Jerusalem)
Current week (Opus): 100% used

Last 24h · 214 requests · 31 sessions
  73%  Start fresh when you switch tasks"""
TZ = ZoneInfo("Asia/Jerusalem")
NOW = datetime(2026, 12, 28, 12, 0, tzinfo=TZ).timestamp()


def test_claude_report_is_read():
    a, b, c = usage.read_claude(TEXT, NOW)
    assert (a["window"], a["used"], a["resets"]) == ("5h", 4, datetime(2026, 12, 28, 17, 10, tzinfo=TZ).timestamp())
    assert (b["window"], b["only"], b["used"], b["resets"]) == ("week", "", 26, datetime(2026, 12, 31, 21, 0, tzinfo=TZ).timestamp())
    assert (c["only"], c["used"], c["resets"]) == ("Opus", 100, None)
    assert usage.read_claude("Not signed in") == []


def test_reset_times():
    assert usage.reset_time("Jan 2, 9am (Asia/Jerusalem)", NOW) == datetime(2027, 1, 2, 9, 0, tzinfo=TZ).timestamp()
    assert usage.reset_time("12:30am (Asia/Jerusalem)", NOW) == datetime(2026, 12, 29, 0, 30, tzinfo=TZ).timestamp()
    assert usage.reset_time("soon") is None


def test_codex_report_is_read():
    rows = usage.read_codex({"rateLimits": {"primary": {"usedPercent": 5, "windowDurationMins": 300, "resetsAt": 9}, "secondary": {"usedPercent": 1, "windowDurationMins": 10080, "resetsAt": 10}}})
    assert [(r["window"], r["used"], r["resets"]) for r in rows] == [("5h", 5, 9), ("week", 1, 10)]
    assert usage.read_codex({}) == []


def test_asked_once_a_minute_and_failure_is_quiet(monkeypatch):
    calls = []

    def broken():
        calls.append(1)
        raise OSError("no such program")

    monkeypatch.setattr(usage, "_seen", {})
    monkeypatch.setitem(usage.ASK, "claude-code", broken)
    assert usage.plan_usage("claude-code") == usage.plan_usage("claude-code") == [] and len(calls) == 1
    assert usage.plan_usage("openai-compatible") == []


def test_endpoint_uses_the_default_agent(tmp_path, monkeypatch):
    monkeypatch.setenv("UNIHARNESS_DATA", str(tmp_path / "data"))
    cfg = Config()
    cfg.ensure_dirs()
    monkeypatch.setattr(usage, "plan_usage", lambda kind: [{"window": "5h", "only": "", "used": 7, "resets": None, "k": kind}])
    c = TestClient(create_app(cfg, lambda: FakeLLM([]), managed=False))
    d = c.get("/api/usage").json()
    assert d["agent"] == "Claude Code" and d["limits"][0]["k"] == "claude-code"
    assert c.get("/api/usage?agent=codex").json()["agent"] == "Codex"
    assert c.get("/api/usage?agent=nope").status_code == 400
