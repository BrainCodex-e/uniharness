"""Branches: dig into a topic in its own conversation without touching the lesson."""
import json

import pytest
from fastapi.testclient import TestClient

from conftest import note_of

from uniharness.branches import close_branch, make_branch, returned_prompt
from uniharness.config import Config
from uniharness.llm import FakeLLM
from uniharness.server import create_app
from uniharness.session import Session


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("UNIHARNESS_DATA", str(tmp_path / "data"))
    for k in ("UNIHARNESS_AGENT", "UNIHARNESS_BACKEND"):
        monkeypatch.delenv(k, raising=False)
    c = Config()
    c.ensure_dirs()
    return c


def events(r):
    return [json.loads(l[6:]) for l in r.text.split("\n\n") if l.startswith("data: ")]


def lesson() -> Session:
    s = Session(title="Root locus", course="control")
    s.messages = [{"role": "user", "content": [{"type": "text", "text": "teach me root locus"}]},
                  {"role": "assistant", "content": [{"type": "text", "text": "Poles move as K grows."}]}]
    s.tool_groups = ["plan"]
    return s


def test_make_branch_copies_the_lesson_as_hidden_context():
    p = lesson()
    c = make_branch(p, "  why do poles  start at open-loop poles? ", quote="Poles move as K grows.")
    assert c.parent == p.id and c.branch_topic == "why do poles start at open-loop poles?"
    assert c.messages == p.messages and c.messages is not p.messages
    assert c.branch_from == c.brain_upto == c.wrapped_upto == 2  # the lesson's part is never extracted twice
    assert c.tool_groups == ["plan"] and c.course == "control" and c.title.startswith("🌿")
    assert p.branches == [{"id": c.id, "topic": c.branch_topic, "at": 2, "status": "open", "started": p.branches[0]["started"]}]
    assert len(p.messages) == 2  # the lesson itself is untouched


def test_returned_prompt_is_fresh_only_until_the_lesson_moves_on():
    p = lesson()
    c = make_branch(p, "the angle condition")
    assert returned_prompt(p) == ""
    close_branch(p, c, "They can now derive the angle condition.")
    assert c.ended
    txt = returned_prompt(p)
    assert "the angle condition" in txt and "derive the angle condition" in txt and "JUST come back" in txt
    p.messages += [{"role": "user", "content": [{"type": "text", "text": "ok"}]},
                   {"role": "assistant", "content": [{"type": "text", "text": "next"}]}]
    assert "JUST come back" not in returned_prompt(p)
    assert "derive the angle condition" in returned_prompt(p)


def test_branch_and_back_over_the_api(cfg):
    llm = FakeLLM([[{"type": "text", "text": "Poles move as K grows."}],
                   [{"type": "text", "text": "At K=0 the closed-loop poles are the open-loop poles, because 1+KG=0 needs G=∞."}],
                   [{"type": "text", "text": "Right, back to the lesson."}]],
                  structured_script=[{"summary": "Saw why branches start at open-loop poles (K=0)."}])
    c = TestClient(create_app(cfg, lambda: llm))
    sid = c.post("/api/sessions").json()["state"]["id"]
    events(c.post(f"/api/sessions/{sid}/chat", data={"text": "what is the root locus?"}))

    assert c.post(f"/api/sessions/{sid}/branch", json={"topic": ""}).status_code == 400
    d = c.post(f"/api/sessions/{sid}/branch", json={"topic": "why K=0 gives the open-loop poles", "quote": "Poles move"}).json()
    bid = d["state"]["id"]
    assert bid != sid and d["state"]["branch"] == {"parent": sid, "topic": "why K=0 gives the open-loop poles"}
    assert "why K=0" in d["first"] and "Poles move" in d["first"]
    # the branch shows only its own chat, after a note pointing at the lesson
    assert d["transcript"] == [{"role": "note", "kind": "branch_of", "sid": sid, "topic": "why K=0 gives the open-loop poles",
                                "parent_title": "what is the root locus?"}]

    events(c.post(f"/api/sessions/{bid}/chat", data={"text": d["first"]}))
    call = llm.calls[1]
    assert "You're in a branch" in call["system"][1]["text"] and "what is the root locus?" in call["system"][1]["text"]
    sent = json.dumps(call["messages"])
    assert "what is the root locus?" in sent and "Poles move as K grows." in sent  # the tutor has the lesson as context
    tr = c.get(f"/api/sessions/{bid}").json()["transcript"]
    assert [m["role"] for m in tr] == ["note", "user", "assistant"]

    # the lesson shows the open branch and is otherwise unchanged
    les = c.get(f"/api/sessions/{sid}").json()
    assert [m.get("kind") or m["role"] for m in les["transcript"]] == ["user", "assistant", "branch"]
    assert les["state"]["branches"][0]["status"] == "open"

    back = c.post(f"/api/sessions/{bid}/back").json()
    assert back["state"]["id"] == sid
    assert back["state"]["branches"][0] == {"id": bid, "topic": "why K=0 gives the open-loop poles", "status": "back",
                                            "summary": "Saw why branches start at open-loop poles (K=0)."}
    assert c.post(f"/api/sessions/{sid}/back").status_code == 400  # the lesson isn't a branch

    events(c.post(f"/api/sessions/{sid}/chat", data={"text": "ok, where were we?"}))
    sys = llm.calls[2]["system"][1]["text"]
    assert "Saw why branches start at open-loop poles" in note_of(llm.calls[2]) and "JUST come back" in sys + note_of(llm.calls[2])
    assert "You're in a branch" not in sys
    assert "why K=0" not in json.dumps(llm.calls[2]["messages"]).replace(json.dumps(note_of(llm.calls[2])), "")  # the branch's chat stays in the branch


def test_branch_in_the_library(cfg):
    """A branch counts only its own messages, and survives its lesson being deleted and restored."""
    llm = FakeLLM([[{"type": "text", "text": "Lesson."}], [{"type": "text", "text": "Branch."}]], structured_script=[{"summary": "Done."}])
    c = TestClient(create_app(cfg, lambda: llm))
    sid = c.post("/api/sessions").json()["state"]["id"]
    events(c.post(f"/api/sessions/{sid}/chat", data={"text": "teach me"}))
    d = c.post(f"/api/sessions/{sid}/branch", json={"topic": "why"}).json()
    bid = d["state"]["id"]
    events(c.post(f"/api/sessions/{bid}/chat", data={"text": d["first"]}))
    assert {s["id"]: s["turns"] for s in c.get("/api/library/sessions").json()} == {sid: 1, bid: 1}
    reply = c.get(f"/api/sessions/{bid}").json()["transcript"][-1]
    assert reply["role"] == "assistant" and reply["by"]["agent"]
    gone = c.post("/api/library/sessions", json={"action": "delete", "ids": [sid]}).json()
    r = c.post(f"/api/sessions/{bid}/back")
    assert r.status_code == 404 and "trash" in r.json()["detail"]
    assert c.get(f"/api/sessions/{bid}").status_code == 200
    c.post("/api/library/trash", json={"action": "restore", "id": gone["trash"][0]})
    assert c.post(f"/api/sessions/{bid}/back").json()["state"]["id"] == sid
