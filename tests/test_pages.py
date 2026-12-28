"""Opening the page the tutor mentions: only files of this chat, and never a path of someone's choosing."""
import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from uniharness.config import Config
from uniharness.llm import FakeLLM
from uniharness.server import create_app
from uniharness.tools.materials import Materials


@pytest.fixture
def lab(tmp_path, monkeypatch):
    monkeypatch.setenv("UNIHARNESS_DATA", str(tmp_path / "data"))
    cfg = Config()
    cfg.ensure_dirs()
    m = Materials(cfg.courses_dir)
    m.create("Optics")
    m.create("Guitar")
    d = cfg.courses_dir / "optics/materials"
    page = Image.new("RGB", (300, 400), "white")
    page.save(d / "עדשה דקה.pdf", save_all=True, append_images=[page, page])
    (d / "notes.md").write_text("# Lenses\n1/f = 1/u + 1/v", encoding="utf-8")
    (d / "broken.pdf").write_bytes(b"not a pdf")
    (cfg.courses_dir / "guitar/materials/chords.md").write_text("three notes")
    c = TestClient(create_app(cfg, lambda: FakeLLM([[{"type": "text", "text": "ok"}]] * 3), managed=False))
    return cfg, c, c.post("/api/sessions", data={"course": "optics"}).json()["state"]["id"]


def page(c, sid, file, course="optics", n=1):
    return c.get(f"/api/sessions/{sid}/page", params={"file": file, "course": course, "n": n})


def test_files_of_this_subject_come_first_and_others_can_be_opened(lab):
    _, c, sid = lab
    files = c.get(f"/api/sessions/{sid}/pages").json()
    assert {f["name"] for f in files[:3]} == {"עדשה דקה.pdf", "notes.md", "broken.pdf"}
    assert ("guitar", "chords.md") in {(f["course"], f["name"]) for f in files}
    assert page(c, sid, "materials/chords.md", "guitar").json()["text"] == "three notes"


def test_a_pdf_page_is_a_picture_and_stays_inside_the_file(lab):
    _, c, sid = lab
    d = page(c, sid, "materials/עדשה דקה.pdf", n=2).json()
    assert (d["n"], d["total"]) == (2, 3) and d["image"].startswith("data:image/jpeg;base64,") and d["url"].endswith("#page=2")
    assert c.get(d["url"].split("#")[0]).status_code == 200
    assert [page(c, sid, "materials/עדשה דקה.pdf", n=n).json()["n"] for n in (0, 99)] == [1, 3]


def test_text_and_unreadable_files(lab):
    _, c, sid = lab
    assert "Lenses" in page(c, sid, "materials/notes.md").json()["text"]
    d = page(c, sid, "materials/broken.pdf").json()
    assert "image" not in d and d["url"]


@pytest.mark.parametrize("file", ["../learner.json", "materials/../../../learner.json", "course.yaml", "/etc/passwd", "chat/x/y.pdf"])
def test_other_paths_are_refused(lab, file):
    _, c, sid = lab
    assert page(c, sid, file).status_code == 404


def test_a_photo_attached_in_the_chat_opens(lab):
    _, c, sid = lab
    b = io.BytesIO()
    Image.new("RGB", (50, 50), "red").save(b, "PNG")
    c.post(f"/api/sessions/{sid}/chat", data={"text": "look"}, files=[("files", ("board.png", b.getvalue(), "image/png"))])
    f = next(f for f in c.get(f"/api/sessions/{sid}/pages").json() if f["name"] == "board.png")
    d = page(c, sid, f["file"], f["course"]).json()
    assert d["image"].startswith("data:image/") and c.get(d["url"]).status_code == 200
