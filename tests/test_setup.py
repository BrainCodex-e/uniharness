"""First-run setup: honest sign-in status, sign-in from the app, the profile form. Uses stand-in CLIs, never a real login."""

import sys
import time

import pytest
import yaml
from fastapi.testclient import TestClient

from uniharness import backends as B
from uniharness import setup as S
from uniharness.config import Config
from uniharness.llm import FakeLLM
from uniharness.profile import DEFAULT_PROFILE
from uniharness.server import create_app


@pytest.fixture
def cfg(tmp_path):
    c = Config(data_dir=tmp_path / "data")
    c.ensure_dirs()
    return c


def client(cfg):
    return TestClient(create_app(cfg, lambda: FakeLLM([]), managed=True))


def fake_claude(tmp_path, monkeypatch, output):
    exe = tmp_path / "claude"
    exe.write_text(f"#!{sys.executable}\nprint({output!r})\n")
    exe.chmod(0o755)
    monkeypatch.setenv("UNIHARNESS_CLAUDE_CLI", str(exe))


posix = pytest.mark.skipif(sys.platform == "win32", reason="stand-in CLI is a script with a shebang")


@posix
@pytest.mark.parametrize("output,signed_in,ready", [
    ('{"loggedIn": false}', False, False),
    ('{"loggedIn": true, "email": "a@b.test"}', True, True),
    ("unknown command", None, True),  # an old Claude Code: can't say, so don't block it
])
def test_claude_is_only_ready_when_signed_in(cfg, tmp_path, monkeypatch, output, signed_in, ready):
    fake_claude(tmp_path, monkeypatch, output)
    st = B.agent_status(cfg, "claude-code")
    assert (st["signed_in"], st["ready"]) == (signed_in, ready)


def test_new_copy_gets_the_wizard_until_finished(cfg):
    c = client(cfg)
    d = c.get("/api/setup").json()
    assert d["done"] is False
    assert d["profile"] == {"name": "", "degree": "", "language": "auto", "about_me": "", "attention": True}
    c.post("/api/sessions")
    assert client(cfg).get("/api/setup").json()["done"] is False  # a restart half-way doesn't skip it
    c.post("/api/setup/done")
    assert client(cfg).get("/api/setup").json()["done"] is True


def test_copy_already_in_use_is_left_alone(cfg):
    (cfg.sessions_dir / "old").mkdir()
    assert client(cfg).get("/api/setup").json()["done"] is True


def test_other_websites_cannot_touch_setup(cfg):
    c = client(cfg)
    evil = {"origin": "https://evil.test"}
    assert c.post("/api/setup/login/codex", headers=evil).status_code == 403
    assert c.put("/api/setup/profile", json={"name": "x"}, headers=evil).status_code == 403
    assert c.post("/api/setup/done", headers={"origin": "http://testserver"}).status_code == 200


def wait(fn):
    end = time.time() + 10
    while time.time() < end:
        if v := fn():
            return v
        time.sleep(0.02)
    raise AssertionError("timed out")


def test_sign_in_shows_link_and_takes_the_code():
    script = ("print('visit:\\nhttps://claude.ai/oauth/authorize?x=1')\n"
              "code = input('Paste code here if prompted > ')\nraise SystemExit(0 if code == 'good' else 'Bad code')")
    s = S.SignIns(lambda kind: [sys.executable, "-u", "-c", script])
    s.start("claude-code")
    st = wait(lambda: (x := s.status("claude-code"))["wants_code"] and x)
    assert st["running"] and st["url"] == "https://claude.ai/oauth/authorize?x=1"
    with pytest.raises(RuntimeError):
        s.code("claude-code", "two\nlines")
    s.code("claude-code", " good ")
    assert wait(lambda: not (x := s.status("claude-code"))["running"] and x)["error"] == ""
    s.start("claude-code")
    s.code("claude-code", "nope")
    assert wait(lambda: not (x := s.status("claude-code"))["running"] and x)["error"].endswith("Bad code")


def test_cancelled_sign_in_stops_quietly():
    s = S.SignIns(lambda kind: [sys.executable, "-c", "import time; time.sleep(60)"])
    s.start("codex")
    s.cancel("codex")
    assert s.status("codex") == {"running": False, "url": "", "wants_code": False, "error": ""}


FORM = {"name": 'Dana "D" #1', "degree": "ביולוגיה", "language": "Hebrew", "about_me": "Examples: first.\nThen theory.", "attention": False}
OLD = "name: X\ndegree: Y\nadhd:\n  chunk_words: 90 # mine\n  enabled: true\nabout_me: |\n  one\n\n  two\nextra: 1\n"


@pytest.mark.parametrize("text,section", [(DEFAULT_PROFILE, "attention"), (OLD, "adhd")])
def test_profile_form_keeps_everything_else(text, section):
    before, new = yaml.safe_load(text), S.update_profile(text, FORM)
    after = yaml.safe_load(new)
    assert {k: after[k] for k in ("name", "degree", "language", "about_me")} == {k: FORM[k] for k in ("name", "degree", "language", "about_me")}
    assert after[section] == {**before[section], "enabled": False}
    assert new.count("#") >= text.count("#")  # comments survive
    assert set(after) == set(before) | {"language"}
    assert yaml.safe_load(S.update_profile(new, FORM)) == after


def test_interview_drafts_but_never_saves(cfg):
    llm = FakeLLM([], structured_script=[{"reply": "מה מפריע לך להתרכז?", "about_me": "אני לומד מדוגמאות.", "done": False}, {}] +
                  [{"reply": "Ready.", "about_me": "Examples first.", "done": False}])
    c = TestClient(create_app(cfg, lambda: llm, managed=True))
    ask = lambda msgs, **kw: c.post("/api/setup/interview", json={"messages": msgs, **kw})  # noqa: E731
    me = {"who": "me", "text": "דוגמאות"}
    d = ask([{"who": "ai", "text": "?"}, me], degree="ביולוגיה", about_me="old text").json()
    assert d == {"reply": "מה מפריע לך להתרכז?", "about_me": "אני לומד מדוגמאות.", "done": False}
    assert "ביולוגיה" in llm.structured_calls[0] and "old text" in llm.structured_calls[0]
    assert ask([me]).status_code == 400  # an empty answer from the AI is an error, not a blank bubble
    assert ask([me] * S.MAX_ANSWERS).json()["done"] is True  # it can't go on forever
    assert ask([]).status_code == 400
    assert c.get("/api/setup").json()["profile"]["about_me"] == ""
    assert c.post("/api/setup/interview", json={"messages": [me]}, headers={"origin": "https://evil.test"}).status_code == 403
