from fastapi.testclient import TestClient

from uniharness.brain import Brain


def test_set_courses_and_course_nodes(tmp_path):
    b = Brain(tmp_path / "brain.json")
    a, _ = b.add_node("Size factors normalise library depth in DESeq2.", course="genomics", source={"type": "session", "ref": "s1"})
    c, _ = b.add_node("A thin lens obeys 1/f = 1/s + 1/s'.", course="genomics", source={"type": "session", "ref": "s2"})
    assert {x["id"] for x in b.course_nodes("genomics")} == {a, c}
    assert b.set_courses([c], "move", "optics") == 1 and b.nodes[c]["courses"] == ["optics"]
    b.set_courses([a], "add", "optics")
    assert b.nodes[a]["courses"] == ["genomics", "optics"]
    b.set_courses([a], "remove", from_course="genomics")
    assert b.nodes[a]["courses"] == ["optics"] and b.course_nodes("genomics") == []
    b.set_courses([a], "remove", from_course="optics")
    assert [x["id"] for x in b.course_nodes(None)] == [a]
    b.set_courses([a], "delete")
    assert a not in b.nodes


def test_endpoints(tmp_path, monkeypatch):
    monkeypatch.setenv("UNIHARNESS_DATA", str(tmp_path / "d"))
    from uniharness.config import Config
    from uniharness.llm import FakeLLM
    from uniharness.server import create_app
    from uniharness.tools.materials import Materials

    cfg = Config()
    cfg.ensure_dirs()
    m = Materials(cfg.courses_dir)
    m.create("Genomics")
    m.create("Optics")
    app = create_app(cfg, lambda: FakeLLM([[{"type": "text", "text": "hi"}]] * 5), managed=False)
    c = TestClient(app)
    sid = c.post("/api/sessions", data={"course": "genomics"}).json()["state"]["id"]
    b = Brain.shared(cfg.brain_path)
    nid, _ = b.add_node("Snell's law: n1 sin(t1) = n2 sin(t2).", course="genomics", source={"type": "session", "ref": sid})
    d = c.get("/api/brain/course", params={"course": "genomics"}).json()
    assert [f["id"] for f in d["facts"]] == [nid] and d["sessions"][0]["id"] == sid
    r = c.post(f"/api/sessions/{sid}/course", json={"course": "optics"}).json()
    assert r["moved"] == 1 and b.nodes[nid]["courses"] == ["optics"]
    assert c.get(f"/api/sessions/{sid}").json()["state"]["course"] == "optics"
    assert c.post("/api/brain/courses", json={"ids": [nid], "action": "move", "course": "nope"}).status_code == 404
    assert c.post("/api/brain/courses", json={"ids": [nid], "action": "delete"}).json()["changed"] == 1
