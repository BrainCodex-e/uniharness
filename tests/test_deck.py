import io
import json
from pathlib import Path

import pytest

from uniharness import deck as D

SPEC = json.loads((Path(__file__).parent / "deck_spec.json").read_text())


def test_every_layout_plans_cleanly():
    spec = {**SPEC, "minutes": 20}
    pl = D.plan(spec)
    assert pl["issues"] == []
    assert {s["layout"] for s in pl["slides"]} == set(D.LAYOUTS) - {"image"}
    for s in pl["slides"]:  # everything is on the canvas
        for e in s["elements"]:
            if e["t"] != "rect":
                assert -0.01 <= e["x"] and e["x"] + e["w"] <= D.W + 0.01 and -0.01 <= e["y"] and e["y"] + e["h"] <= D.H + 0.01, e


def test_checks_catch_overflow_timing_notes_and_titles():
    long = "This sentence is far too long for a single slide bullet and keeps going on and on " * 4
    spec = {"title": "T", "minutes": 5, "slides": [
        {"layout": "title", "title": "Hi"},
        {"layout": "bullets", "title": "A title with a period.", "points": [long] * 6},
        *[{"layout": "stats", "title": f"S{i}", "stats": [{"value": "1", "label": "x"}], "notes": "n"} for i in range(5)],
    ]}
    issues = " | ".join(D.plan(spec)["issues"])
    assert "slide 2: the points don't fit" in issues
    assert "titles don't end with a period" in issues
    assert "slide 2: no speaker notes" in issues
    assert "three 'stats' slides in a row" in issues
    assert "for a 5-min talk" in issues


def test_siblings_share_a_size():
    spec = {"title": "T", "slides": [{"layout": "cards", "title": "C", "notes": "n", "cards": [
        {"title": "a", "text": "short"}, {"title": "b", "text": "a much longer description that needs more room " * 2}]}]}
    sizes = {e["size"] for e in D.plan(spec)["slides"][0]["elements"] if (e.get("path") or "").endswith(".text")}
    assert len(sizes) == 1


def test_pptx_is_real_and_editable():
    from pptx import Presentation

    data, issues = D.to_pptx({**SPEC, "minutes": 20})
    assert issues == []
    prs = Presentation(io.BytesIO(data))
    assert len(prs.slides) == len(SPEC["slides"])
    texts = [sh.text_frame.text for sh in prs.slides[0].shapes if sh.has_text_frame]
    assert "Moving heat instead of making it" in texts
    s8 = prs.slides[7]
    assert any(sh.has_chart for sh in s8.shapes)  # a native, editable chart
    assert "example values" in s8.notes_slide.notes_text_frame.text
    assert any(sh.name == "equation" for sh in prs.slides[4].shapes)  # LaTeX typeset as a picture


def test_hebrew_paragraphs_are_rtl():
    from pptx import Presentation

    spec = {"title": "ה", "slides": [{"layout": "bullets", "title": "סינון תדרים", "points": ["מסנן מעביר נמוכים: $f_c = 1/2\\pi RC$"], "notes": "n"}]}
    prs = Presentation(io.BytesIO(D.to_pptx(spec)[0]))
    xml = prs.slides[0].shapes._spTree.xml
    assert 'rtl="1"' in xml


def test_ops_and_storage(tmp_path):
    dk = D.Decks(tmp_path)
    did = dk.create(json.loads(json.dumps(SPEC)))
    spec = dk.get(did)
    D.apply_ops(spec, {"delete": [12], "move": [{"from": 2, "to": 1}], "edit": [{"path": "slides.1.title", "value": "New"}],
                       "insert": [{"before": 1, "content": {"layout": "quote", "quote": "q"}}]})
    assert spec["slides"][0]["layout"] == "quote" and spec["slides"][1]["title"] == "New" and spec["slides"][2]["layout"] == "title" and len(spec["slides"]) == 13
    dk.save(did, spec)
    assert dk.undo(did)["slides"][0]["layout"] == "title"
    with pytest.raises(ValueError):
        dk.path("../etc")


def test_server_endpoints(tmp_path, monkeypatch):
    monkeypatch.setenv("UNIHARNESS_DATA", str(tmp_path / "d"))
    from fastapi.testclient import TestClient

    from uniharness.config import Config
    from uniharness.llm import FakeLLM
    from uniharness.server import create_app

    cfg = Config()
    cfg.ensure_dirs()
    did = D.Decks(cfg.data_dir / "decks").create(json.loads(json.dumps(SPEC)))
    c = TestClient(create_app(cfg, lambda: FakeLLM([[{"type": "text", "text": "hi"}]]), managed=False))
    assert c.get(f"/deck/{did}").status_code == 200
    d = c.get(f"/api/decks/{did}/plan").json()
    assert len(d["plan"]["slides"]) == 13
    assert c.get(f"/api/decks/{did}/plan", params={"since": d["spec"]["updated"]}).status_code == 204
    r = c.post(f"/api/decks/{did}/edit", json={"path": "slides.1.title", "value": "Edited"})
    assert r.json()["spec"]["slides"][1]["title"] == "Edited"
    assert c.post(f"/api/decks/{did}/edit", json={"path": "__class__", "value": 1}).status_code == 400
    assert c.post(f"/api/decks/{did}/undo").json()["spec"]["slides"][1]["title"] != "Edited"
    r = c.get(f"/api/decks/{did}/pptx")
    assert r.status_code == 200 and r.content[:2] == b"PK" and ".pptx" in r.headers["content-disposition"]
    assert c.get(f"/api/decks/{did}/asset", params={"src": "../../../etc/passwd"}).status_code == 404
    assert [x["id"] for x in c.get("/api/decks").json()] == [did]


def test_tutor_tools(tmp_path, monkeypatch):
    monkeypatch.setenv("UNIHARNESS_DATA", str(tmp_path / "d"))
    from uniharness.agent import Agent
    from uniharness.config import Config
    from uniharness.llm import FakeLLM
    from uniharness.tools import ToolContext
    from uniharness.tools.deck_tools import t_edit, t_make, t_read

    cfg = Config()
    cfg.ensure_dirs()
    a = Agent(cfg, FakeLLM([[{"type": "text", "text": "hi"}]]))
    ctx = ToolContext(cfg=cfg, session=a.session, learner=a.learner, materials=a.materials, skills={})
    r = t_make(json.loads(json.dumps(SPEC)), ctx)
    assert "13 slides" in r.content and "/deck/" in r.card and "FIX BEFORE" in r.content  # 15 min is too short for this deck
    did = r.card.split("/deck/")[1].split(")")[0]
    r = t_edit({"deck": did, "minutes": 20}, ctx)
    assert "Checks passed" in r.content
    assert '"layout": "title"' in t_read({"deck": did}, ctx).content
    assert t_edit({"deck": "nope"}, ctx).is_error
