"""The focus timer counts study time, not time that passes."""

import json

import pytest
from fastapi.testclient import TestClient

from uniharness import session as M
from uniharness.config import Config
from uniharness.llm import FakeLLM
from uniharness.server import create_app


@pytest.fixture
def clock(monkeypatch):
    class Clock:
        now = 1_800_000_000.0

        def __call__(self):
            return self.now

    c = Clock()
    monkeypatch.setattr(M.time, "time", c)
    return c


def study(s, clock, minutes, every=30):
    for _ in range(int(minutes * 60 / every)):
        clock.now += every
        s.touch_focus()


def test_only_time_you_were_here_counts(clock):
    s = M.Session()
    s.reset_focus()  # start on the pretend clock
    study(s, clock, 20)
    assert s.focus_minutes() == 20
    clock.now += 7 * 60  # stepped out for a moment: paused, not lost
    assert s.touch_focus() == 20
    study(s, clock, 3)
    assert s.focus_minutes() == 23
    clock.now += 16 * 24 * 3600
    assert s.focus_minutes() == 0  # already right before you do anything
    s.touch_focus()  # back again: this starts the count
    study(s, clock, 2)
    assert s.focus_minutes() == 2
    s.reset_focus()
    assert s.focus_minutes() == 0


def test_a_clock_set_back_does_no_harm(clock):
    s = M.Session()
    s.reset_focus()  # start on the pretend clock
    study(s, clock, 5)
    clock.now -= 3600
    assert s.touch_focus() == 5


def test_old_session_files_start_from_zero(tmp_path):
    (tmp_path / "old.json").write_text(json.dumps({"id": "old", "focus_started_at": 1.0}))
    assert M.Session.load(tmp_path, "old").focus_minutes() == 0


def test_the_page_reports_activity(tmp_path):
    c = TestClient(create_app(Config(data_dir=tmp_path / "d"), lambda: FakeLLM([])))
    sid = c.post("/api/sessions").json()["state"]["id"]
    assert c.post(f"/api/sessions/{sid}/active").json() == {"focus_minutes": 0}
    assert c.post("/api/sessions/nope/active").status_code == 404
