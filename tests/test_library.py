"""The library: seeing, moving, deleting and restoring everything that's stored."""
import copy

import pytest
from fastapi.testclient import TestClient

from uniharness.brain import Brain
from uniharness.config import Config
from uniharness.llm import FakeLLM
from uniharness.server import create_app
from uniharness.session import DELETED, Session
from uniharness.tools.learner import LearnerModel
from uniharness.tools.materials import Materials


@pytest.fixture
def lab(tmp_path, monkeypatch):
    monkeypatch.setenv("UNIHARNESS_DATA", str(tmp_path / "data"))
    cfg = Config()
    cfg.ensure_dirs()
    m = Materials(cfg.courses_dir)
    m.create("Guitar")
    m.create("Optics")
    (cfg.courses_dir / "guitar/materials/chords.md").write_text("# Chords\nA major chord has three notes.")
    c = TestClient(create_app(cfg, lambda: FakeLLM([[{"type": "text", "text": "A short reply."}]] * 9), managed=False))
    sid = c.post("/api/sessions", data={"course": "guitar"}).json()["state"]["id"]
    c.post(f"/api/sessions/{sid}/chat", data={"text": "hello"})
    b, lm = Brain.shared(cfg.brain_path), LearnerModel.shared(cfg.learner_path)
    src = {"type": "file", "ref": "guitar/materials/chords.md"}
    b.merge({"propositions": [{"key": "a", "statement": "A major chord has three notes.", "kind": "fact", "concepts": ["chords"]},
                              {"key": "b", "statement": "The third decides whether it sounds major or minor.", "kind": "fact", "concepts": ["chords", "intervals"]}],
             "chains": [{"premises": ["a"], "conclusion": "b", "why": "the middle note"}]}, "guitar", src)
    b.merge({"propositions": [{"key": "s", "statement": "Tuning forks ring at 440 Hz.", "kind": "fact", "concepts": ["tuning"]}], "chains": []}, "guitar", {"type": "session", "ref": sid})
    b.link_concepts("intervals", "chords", "guitar")
    lm.record("guitar", "chords", "wrong", "said two notes", misconception="a chord is two notes", session=sid)
    lm.course("guitar")["exams"].append({"date": "2030-01-01", "kind": "recital", "topics": "chords"})
    b.save()
    lm.save()
    return cfg, c, sid, b, lm


def snap(b, lm):
    return copy.deepcopy((sorted(b.nodes.items()), sorted(b.chains.items()), sorted(b.concept_links.items()), lm.data["courses"].get("guitar")))


def test_new_session_has_no_subject_and_still_works(lab):
    cfg, c, *_ = lab
    st = c.post("/api/sessions").json()["state"]
    assert st["course"] is None
    c.post(f"/api/sessions/{st['id']}/chat", data={"text": "why is the sky blue?"})
    d = c.get(f"/api/sessions/{st['id']}").json()
    assert next(x["name"] for x in d["state"]["courses"] if x["slug"] == "general") == "No subject"
    by = d["transcript"][-1]["by"]
    assert by["agent"] and "model" in by
    row = next(s for s in c.get("/api/library/sessions").json() if s["id"] == st["id"])
    assert row["turns"] == 1 and row["agents"][0]["agent"] == by["agent"]
    r = c.post(f"/api/sessions/{st['id']}/course", json={"course": "optics"})
    assert r.status_code == 200 and c.post(f"/api/sessions/{st['id']}/course", json={"course": "general"}).status_code == 200


def test_overview_and_files_say_what_belongs_where(lab):
    _, c, sid, *_ = lab
    o = c.get("/api/library").json()
    g = next(s for s in o["subjects"] if s["slug"] == "guitar")
    assert (g["facts"], g["sessions"], g["files"], g["concepts"]) == (3, 1, 1, 1)
    f = c.get("/api/library/files", params={"subject": "guitar"}).json()
    assert f[0]["path"] == "materials/chords.md" and f[0]["facts"] == 2 and f[0]["read"] == "no"
    assert "three notes" in c.get("/api/library/file", params={"subject": "guitar", "path": f[0]["path"]}).text
    for bad in ("course.yaml", "../optics/course.yaml", "../../learner.json"):
        assert c.get("/api/library/file", params={"subject": "guitar", "path": bad}).status_code == 400
        assert c.post("/api/library/file", json={"action": "delete", "subject": "guitar", "path": bad}).status_code == 400


def test_stored_web_pages_are_never_run_in_the_app(lab):
    cfg, c, *_ = lab
    (cfg.courses_dir / "guitar/materials/x.html").write_text("<script>alert(1)</script>")
    r = c.get("/api/library/file", params={"subject": "guitar", "path": "materials/x.html"})
    assert r.headers["content-type"].startswith("text/plain")


@pytest.mark.parametrize("kinds", [["fact"], ["concept"], ["misconception"], ["exam"], ["source"], ["fact", "concept", "misconception", "exam", "source"]])
def test_any_memory_can_be_deleted_and_comes_back_exactly(lab, kinds):
    _, c, _, b, lm = lab
    before, items = snap(b, lm), c.get("/api/library/memory").json()
    ids = [i["id"] for i in items if i["type"] in kinds]
    assert ids
    r = c.post("/api/library/memory/delete", json={"ids": ids}).json()
    left = {i["id"] for i in c.get("/api/library/memory").json()}
    assert not left & set(ids)
    assert all(p in b.nodes for ch in b.chains.values() for p in [*ch["premises"], ch["conclusion"]])
    assert c.post("/api/library/trash", json={"action": "restore", "id": r["trash"]}).status_code == 200
    assert snap(b, lm) == before and c.get("/api/library/trash").json() == []


def test_forgetting_a_source_keeps_facts_known_from_elsewhere(lab):
    _, c, sid, b, _ = lab
    b.merge({"propositions": [{"key": "a", "statement": "A major chord has three notes.", "kind": "fact", "concepts": []}], "chains": []}, "guitar", {"type": "session", "ref": sid})
    c.post("/api/library/memory/delete", json={"ids": ["source:file:guitar/materials/chords.md"]})
    assert [n["statement"] for n in b.nodes.values() if "chord" in n["statement"]] == ["A major chord has three notes."]


def test_file_moves_with_its_facts_and_deletes_to_trash(lab):
    cfg, c, _, b, _ = lab
    (cfg.courses_dir / "optics/materials/chords.md").write_text("another file with the same name")
    r = c.post("/api/library/file", json={"action": "move", "subject": "guitar", "path": "materials/chords.md", "to": "optics"}).json()
    assert r == {"path": "materials/chords (2).md", "facts": 2}
    assert sum("optics" in n["courses"] for n in b.nodes.values()) == 2
    r = c.post("/api/library/file", json={"action": "delete", "subject": "optics", "path": r["path"], "forget": True}).json()
    assert r["facts"] == 2 and len(b.nodes) == 1
    c.post("/api/library/trash", json={"action": "restore", "id": r["trash"]})
    assert len(b.nodes) == 3 and "three notes" in (cfg.courses_dir / "optics/materials/chords (2).md").read_text()


def test_deleted_session_stays_deleted_and_restores(lab):
    cfg, c, sid, b, _ = lab
    late = Session.load(cfg.sessions_dir, sid)
    r = c.post("/api/library/sessions", json={"action": "delete", "ids": [sid]}).json()
    assert c.get(f"/api/sessions/{sid}").status_code == 404
    late.save(cfg.sessions_dir)  # background work finishing late
    assert c.get(f"/api/sessions/{sid}").status_code == 404 and sid in DELETED
    c.post("/api/library/trash", json={"action": "restore", "id": r["trash"][0]})
    assert c.get(f"/api/sessions/{sid}").json()["state"]["course"] == "guitar" and len(b.nodes) == 3
    assert c.post("/api/library/sessions", json={"action": "delete", "ids": ["../learner"]}).status_code == 400


@pytest.mark.parametrize("forget", [False, True])
def test_subject_delete_and_restore(lab, forget):
    cfg, c, sid, b, lm = lab
    before = snap(b, lm)
    r = c.post("/api/library/subject", json={"action": "delete", "subject": "guitar", "forget": forget}).json()
    assert len(b.nodes) == (0 if forget else 3) and not (cfg.courses_dir / "guitar").exists()
    assert c.get(f"/api/sessions/{sid}").json()["state"]["course"] is None
    c.post("/api/library/trash", json={"action": "restore", "id": r["trash"]})
    assert snap(b, lm) == before and c.get(f"/api/sessions/{sid}").json()["state"]["course"] == "guitar"
    assert c.post("/api/library/subject", json={"action": "delete", "subject": "general"}).status_code == 400


def test_rename_and_empty_trash(lab):
    cfg, c, sid, *_ = lab
    c.post("/api/library/subject", json={"action": "rename", "subject": "guitar", "name": "Music"})
    c.post("/api/library/sessions", json={"action": "rename", "ids": [sid], "title": "First chords"})
    assert next(s["name"] for s in c.get("/api/library").json()["subjects"] if s["slug"] == "guitar") == "Music"
    assert c.get(f"/api/sessions/{sid}").json()["state"]["title"] == "First chords"
    c.post("/api/library/file", json={"action": "delete", "subject": "guitar", "path": "materials/chords.md"})
    assert c.post("/api/library/trash", json={"action": "empty", "ids": [".."]}).status_code in (400, 404)
    assert c.post("/api/library/trash", json={"action": "empty", "ids": ["."]}).status_code == 400
    assert c.post("/api/library/trash", json={"action": "empty"}).json() == {"deleted": 1}
    assert (cfg.courses_dir / "guitar").exists() and not list((cfg.data_dir / "trash").iterdir())


def test_sessions_from_older_versions_show_their_agent(lab):
    cfg, c, *_ = lab
    s = Session(title="Old one", sdk_session_id="x", context={"model": "some-model"}, messages=[{"role": "user", "content": [{"type": "text", "text": "hi"}]}])
    s.save(cfg.sessions_dir)
    idx = cfg.sessions_dir / "_index.json"
    import json
    d = json.loads(idx.read_text())
    d[s.id] = {k: d[s.id][k] for k in ("id", "title", "course", "skill", "last_active", "ended")}
    idx.write_text(json.dumps(d))
    row = next(x for x in c.get("/api/library/sessions").json() if x["id"] == s.id)
    assert row["agents"] == [{"agent": "Claude Code", "kind": "claude-code", "model": "some-model"}] and row["turns"] == 1
    s.agent_log = [{"at": 1, "from": "Claude Code", "agent": "Codex"}]
    assert [(x["agent"], x["model"]) for x in s.agents_used()] == [("Claude Code", ""), ("Codex", "")]


def test_agents_page_names_types_and_use(lab):
    _, c, *_ = lab
    d = c.get("/api/library/agents").json()
    assert {a["label"] for a in d["agents"]} >= {"Claude Code", "Codex", "Gemini CLI"} and all(a["type"] and "used_in" in a for a in d["agents"])


@pytest.mark.parametrize("reported,shown", [("codex", ""), ("gpt-x", "gpt-x")])
def test_agent_name_is_never_shown_as_the_model(lab, monkeypatch, reported, shown):
    """Agents that don't report a model fall back to their own name internally; the learner should not see that as a model."""
    from uniharness import backends as B
    cfg, *_ = lab
    monkeypatch.setattr(B, "backend_kind", lambda llm: "codex")
    c = TestClient(create_app(cfg, lambda: FakeLLM([[{"type": "text", "text": "Hi."}]], model=reported)))
    sid = c.post("/api/sessions").json()["state"]["id"]
    c.post(f"/api/sessions/{sid}/chat", data={"text": "hello"})
    assert c.get(f"/api/sessions/{sid}").json()["transcript"][-1]["by"]["model"] == shown


def test_files_attached_in_a_chat_are_listed_and_can_be_kept(lab):
    cfg, *_ = lab
    c = TestClient(create_app(cfg, lambda: FakeLLM([[{"type": "text", "text": "Got it."}]] * 3)))
    slug = c.post("/api/library/subject", json={"action": "create", "name": "Tides"}).json()["slug"]
    sid = c.post("/api/sessions", data={"course": slug}).json()["state"]["id"]
    pdf = b"%PDF-1.4 one"
    c.post(f"/api/sessions/{sid}/chat", data={"text": "learn from these"}, files=[
        ("files", ("a.pdf", pdf, "application/pdf")), ("files", ("twin.pdf", pdf, "application/pdf")), ("files", ("n.txt", b"notes", "text/plain"))])
    (cfg.sessions_dir / f"{sid}_files" / "plot.png").write_bytes(b"made by the tutor")

    rows = c.get(f"/api/library/chat-files?subject={slug}").json()
    assert {r["name"]: r["same_as"] for r in rows} == {"a.pdf": None, "twin.pdf": "a.pdf", "n.txt": None}  # no plots
    assert next(s for s in c.get("/api/library").json()["subjects"] if s["slug"] == slug)["chat_files"] == 3
    assert c.get("/api/library/file", params={"subject": slug, "path": rows[0]["path"]}).content == pdf
    for bad in (f"chat/{sid}/plot.png", f"chat/{sid}/../{sid}.json", "chat/x"):
        assert c.get("/api/library/file", params={"subject": slug, "path": bad}).status_code >= 400

    r = c.post("/api/library/file", json={"action": "keep", "subject": slug, "paths": [x["path"] for x in rows]}).json()
    assert r == {"added": ["a.pdf", "n.txt"], "skipped": 1}  # the identical copy is added once
    assert sorted(f["name"] for f in c.get(f"/api/library/files?subject={slug}").json()) == ["a.pdf", "n.txt"]
    assert all(x["kept"] for x in c.get(f"/api/library/chat-files?subject={slug}").json())


def test_pdfs_attached_before_uploads_were_noted_are_found(lab):
    cfg, c, *_ = lab
    import json
    s = Session(title="Old", messages=[{"role": "user", "content": [{"type": "document", "title": "old.pdf", "source": {}}]}])
    s.save(cfg.sessions_dir)
    d = cfg.sessions_dir / f"{s.id}_files"
    d.mkdir(exist_ok=True)
    (d / "old.pdf").write_bytes(b"%PDF")
    assert c.get(f"/api/sessions/{s.id}").status_code == 200  # open in the app
    idx = cfg.sessions_dir / "_index.json"
    rows = json.loads(idx.read_text())
    rows[s.id].pop("uploads")
    idx.write_text(json.dumps(rows))
    assert [f["name"] for f in c.get("/api/library/chat-files?subject=general").json()] == ["old.pdf"]


def test_memory_belongs_to_the_subject_not_the_chat(lab):
    """Deleting a chat in a subject keeps its facts and lesson summary, whatever is asked; without a subject they can go."""
    cfg, c, sid, b, lm = lab
    lm.course("guitar")["sessions"].append({"session": sid, "date": "2030-01-01", "summary": "Tuning.", "next_steps": "Chords."})
    r = c.post("/api/library/sessions", json={"action": "delete", "ids": [sid], "forget": True}).json()
    assert r["facts"] == 0 and len(b.nodes) == 3
    kept = lambda: [x["next_steps"] for x in lm.course("guitar")["sessions"] if x["session"] == sid]
    assert "Chords." in kept() or len(kept()) == 1  # still there (or refreshed by the final save)
    c.post("/api/library/trash", json={"action": "restore", "id": r["trash"][0]})
    assert len(kept()) == 1  # and not doubled

    free = c.post("/api/sessions").json()["state"]["id"]
    c.post(f"/api/sessions/{free}/chat", data={"text": "hello"})
    b.merge({"propositions": [{"key": "x", "statement": "The sky scatters blue light most.", "kind": "fact", "concepts": ["sky"]}], "chains": []}, None, {"type": "session", "ref": free})
    assert c.post("/api/library/sessions", json={"action": "delete", "ids": [free], "forget": True}).json()["facts"] == 1


def test_unsaved_teaching_is_saved_to_the_subject_when_its_chat_is_deleted(lab):
    import time
    cfg, _, _, _, lm = lab
    llm = FakeLLM([[{"type": "text", "text": "Barre chords press every string with one finger. " * 12}]])
    llm.structured_script = [{"propositions": [], "chains": []}, {"summary": "Barre chords.", "next_steps": "Try F major."}]
    c = TestClient(create_app(cfg, lambda: llm))
    sid = c.post("/api/sessions", data={"course": "guitar"}).json()["state"]["id"]
    c.post(f"/api/sessions/{sid}/chat", data={"text": "teach me barre chords"})
    c.post("/api/library/sessions", json={"action": "delete", "ids": [sid]})
    for _ in range(50):
        if any(x["session"] == sid for x in lm.course("guitar")["sessions"]):
            break
        time.sleep(0.05)
    assert lm.course("guitar")["sessions"][-1]["next_steps"] == "Try F major." and c.get(f"/api/sessions/{sid}").status_code == 404


@pytest.mark.parametrize("drop", [False, True])
def test_deleting_a_chat_keeps_its_files_in_the_subject_unless_asked(lab, drop):
    cfg, *_ = lab
    c = TestClient(create_app(cfg, lambda: FakeLLM([[{"type": "text", "text": "Got it."}]])))
    sid = c.post("/api/sessions", data={"course": "optics"}).json()["state"]["id"]
    c.post(f"/api/sessions/{sid}/chat", data={"text": "read"}, files=[("files", ("lens.txt", b"notes", "text/plain"))])
    assert next(s for s in c.get("/api/library/sessions").json() if s["id"] == sid)["loose"] == 1
    c.post("/api/library/sessions", json={"action": "delete", "ids": [sid], "drop_files": drop})
    assert [f["name"] for f in c.get("/api/library/files?subject=optics").json()] == ([] if drop else ["lens.txt"])
