"""Choosing a chat's modes before (or without) a message."""
import pytest
from fastapi.testclient import TestClient

from uniharness.agent import Agent
from uniharness.config import Config
from uniharness.llm import FakeLLM
from uniharness.server import create_app
from uniharness.session import Session


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("UNIHARNESS_DATA", str(tmp_path / "data"))
    c = Config()
    c.ensure_dirs()
    return c


def test_modes_are_chosen_without_a_message(cfg):
    llm = FakeLLM([[{"type": "text", "text": "hi"}]])
    c = TestClient(create_app(cfg, lambda: llm))
    sid = c.post("/api/sessions").json()["state"]["id"]
    st = c.post(f"/api/sessions/{sid}/skills", json={"names": ["teach-me", "presentation", "teach-me"]}).json()
    assert st["skill"] == "teach-me" and st["extras"] == ["presentation"] and st["phase"] == "probe" and not llm.calls
    s = Session.load(cfg.sessions_dir, sid)
    assert s.extras == ["presentation"] and s.messages == []  # kept, and nothing was said
    c.post(f"/api/sessions/{sid}/chat", data={"text": "lenses"})
    system = llm.calls[0]["system"][1]["text"]
    assert "ACTIVE MODE: teach-me" in system and "## MODE: presentation" in system
    assert "make_slides" in {t["name"] for t in llm.calls[0]["tools"]}
    assert c.post(f"/api/sessions/{sid}/skills", json={"names": ["nope"]}).status_code == 400
    assert c.post(f"/api/sessions/{sid}/skills", json={"names": ["quick", "verify", "practice", "homework", "research"]}).status_code == 400
    st = c.post(f"/api/sessions/{sid}/skills", json={"names": []}).json()
    assert st["skill"] is None and st["extras"] == [] and st["phase"] is None


def test_adding_a_mode_does_not_restart_the_lesson(cfg):
    a = Agent(cfg, FakeLLM([]))
    a.choose_skills(["teach-me"])
    a.session.phase, a.session.assessment = "teach", {"goal": "g"}
    a.choose_skills(["teach-me", "flashcards"])
    assert a.session.phase == "teach" and a.session.assessment == {"goal": "g"}


def test_switching_among_the_chosen_ones_keeps_them_all(cfg):
    a = Agent(cfg, FakeLLM([]))
    a.choose_skills(["teach-me", "practice"])
    a._command("/practice")
    assert a.session.skill == "practice" and a.session.extras == ["teach-me"]
    a._command("/grill")
    assert a.session.skill == "grill-me" and a.session.extras == ["teach-me"]
    a._command("/normal")
    assert a.session.skill is None and a.session.extras == []
