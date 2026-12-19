"""Search index: words + meaning, chat attachments, picture pages, long PDFs."""
import io

import pytest
from fastapi.testclient import TestClient

from uniharness.config import Config
from uniharness.docindex import FULL_PAGES, DocIndex, attachment_blocks
from uniharness.llm import FakeLLM
from uniharness.server import create_app
from uniharness.session import Session
from uniharness.tools.materials import Materials
from uniharness.turns import render_history


class Meaning:
    """Stand-in embedder: knows that a few words in two languages mean the same."""
    ID = "fake"
    TOPICS = [("lens", "עדשה"), ("rust", "חלודה"), ("tide", "גאות")]

    def __init__(self):
        self.seen = []

    def ready(self):
        return True

    installed = ready

    def passages(self, texts):
        import numpy as np
        self.seen += texts
        v = np.array([[float(any(w in t.lower() for w in ws)) for ws in self.TOPICS] + [0.01] for t in texts], dtype="float32")
        return v / np.linalg.norm(v, axis=1, keepdims=True)

    queries = passages


def pdf(*pages: str) -> bytes:
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.backends.backend_pdf import PdfPages
    from matplotlib.figure import Figure
    buf = io.BytesIO()
    with PdfPages(buf) as out:
        for t in pages:
            f = Figure(figsize=(3, 2))
            f.text(0.1, 0.5, t)
            out.savefig(f)
    return buf.getvalue()


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("UNIHARNESS_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("UNIHARNESS_MODELS", str(tmp_path / "models"))
    c = Config()
    c.ensure_dirs()
    return c


@pytest.fixture
def mats(cfg):
    m = Materials(cfg.courses_dir)
    m.create("Optics")
    d = cfg.courses_dir / "optics" / "materials"
    (d / "a.md").write_text("A lens bends light toward a focus.")
    (d / "b.md").write_text("Iron turns to rust in wet air.")
    return m


def test_words_alone_work_without_the_model(mats):
    assert not mats.index.embedder.ready()
    assert [h["file"] for h in mats.search("rust", "optics")] == ["materials/b.md"]
    assert mats.search("עדשה", "optics") == []


def test_meaning_finds_another_language_and_vectors_are_kept(mats):
    ix = mats.index
    ix.embedder = Meaning()
    assert mats.search("מהי עדשה", "optics")[0]["file"] == "materials/a.md"
    n = len(ix.embedder.seen)
    again = DocIndex(ix.data, Meaning())  # a restart: pages come from disk, only the question is embedded
    again.search(again.chunks(mats.all_files("optics")), "חלודה")
    assert n == 3 and len(again.embedder.seen) == 1


def test_a_failing_model_falls_back_to_words(mats):
    class Broken(Meaning):
        def passages(self, texts):
            raise RuntimeError("boom")
        queries = passages
    mats.index.embedder = Broken()
    assert mats.search("rust", "optics")[0]["file"] == "materials/b.md"


def test_changed_file_is_read_again(mats, cfg):
    p = cfg.courses_dir / "optics" / "materials" / "a.md"
    mats.search("lens", "optics")
    p.write_text("Now it is about prisms and rainbows.")
    assert mats.search("prisms", "optics")[0]["file"] == "materials/a.md" and not mats.search("lens", "optics")


def test_long_pdfs_are_looked_up_not_pasted():
    short, long = pdf("one"), pdf(*["x"] * (FULL_PAGES + 1))
    a, b = attachment_blocks([("book.pdf", long), ("hw.pdf", short)])
    assert a["type"] == "text" and a["text"].startswith("[Attached file book.pdf]") and f"{FULL_PAGES + 1} pages" in a["text"]
    assert b["type"] == "document" and b["title"] == "hw.pdf"


def test_chat_attachments_are_searchable_by_any_agent(cfg):
    """The bug: after switching agents, the tutor saw only '+18 attachments' and no way to open them."""
    c = TestClient(create_app(cfg, lambda: FakeLLM([[{"type": "text", "text": "ok"}]] * 4)))
    slug = c.post("/api/library/subject", json={"action": "create", "name": "Sea"}).json()["slug"]
    sid = c.post("/api/sessions", data={"course": slug}).json()["state"]["id"]
    c.post(f"/api/sessions/{sid}/chat", data={"text": "learn this"},
           files=[("files", ("tides.pdf", pdf("The Moon raises tides", "Spring tides"), "application/pdf")),
                  ("files", ("book.pdf", pdf(*["neap tides"] * 30), "application/pdf"))])
    shown = c.get(f"/api/sessions/{sid}").json()["transcript"][0]
    assert shown["attachments"] == 2 and shown["text"] == "learn this"

    s = Session.load(cfg.sessions_dir, sid)
    s.messages.append({"role": "user", "content": [{"type": "text", "text": "go on"}]})
    assert "tides.pdf" in render_history(s) and "book.pdf" in render_history(s)
    m, rel = Materials(cfg.courses_dir), f"chat/{sid}/tides.pdf"
    assert m.search("Moon", slug, session=s)[0]["file"] == rel
    text, images = m.read(slug, rel, "2", look=True, session=s)
    assert "Spring tides" in text and [b["type"] for b in images] == ["image"]
    # other sessions of the subject can use it, unrelated ones can't
    assert m.search("Moon", slug, session=Session(course=slug))
    other = Session(course="general")
    assert not m.search("Moon", "general", session=other)
    with pytest.raises(FileNotFoundError):
        m.read("general", rel, session=other)
    for bad in (f"chat/{sid}/../{sid}.json", f"chat/{sid}/nope.pdf"):
        with pytest.raises(FileNotFoundError):
            m.read(slug, bad, session=s)
    # a branch still reaches the lesson's files, also without a subject
    assert m.search("Moon", "general", session=Session(course="general", parent=sid))


def test_picture_pages_are_described_once_and_then_found(mats, cfg):
    d = cfg.courses_dir / "optics" / "materials"
    (d / "slides.pdf").write_bytes(pdf("Example", "Example 2"))
    (d / "copy.pdf").write_bytes((d / "slides.pdf").read_bytes())
    files, ix = mats.all_files("optics"), mats.index
    assert ix.status(files)["pictures"] == 2 and not mats.search("lensmaker", "optics")  # the copy isn't done twice
    llm = FakeLLM([], structured_script=[{"pages": [{"page": 1, "text": "The lensmaker equation."}, {"page": 9, "text": "made up"}]}])
    r = ix.describe(llm, files)
    assert r["described"] == 1 and r["failed"] == 1
    sent = llm.structured_calls[0]
    assert [b["type"] for b in sent] == ["text", "image", "image"] and "page 1, page 2" in sent[0]["text"]
    hit = mats.search("lensmaker", "optics")[0]
    assert hit["page"] == 1 and "lensmaker" in mats.read("optics", hit["file"], "1")[0]
    assert ix.status(files)["pictures"] == 1  # only what's missing is left to do
    mats.index.describe(FakeLLM([], structured_script=[{"pages": [{"page": 2, "text": "A telescope."}]}]), files)
    after = DocIndex(ix.data)  # a restart: nothing is left, so the model is never called again
    nobody = FakeLLM([])
    assert after.describe(nobody, files)["described"] == 0 and nobody.structured_calls == []
    assert "telescope" in after.search(after.chunks(files), "telescope")[0]["text"]


def test_library_index_endpoints(cfg, monkeypatch):
    c = TestClient(create_app(cfg, lambda: FakeLLM([])))
    slug = c.post("/api/library/subject", json={"action": "create", "name": "Sea"}).json()["slug"]
    c.post(f"/api/courses/{slug}/upload", files=[("files", ("n.md", b"tides", "text/markdown"))])
    st = c.get(f"/api/library/index?subject={slug}").json()
    assert st["pages"] == 1 and st["meaning"] == 0 and st["model"] in ("download", "install")
    assert c.post("/api/library/index", json={"action": "nope"}).status_code == 400


def test_damaged_model_download_is_rejected(tmp_path, monkeypatch):
    import httpx
    from uniharness.docindex import Embedder

    real = httpx.Client
    tr = httpx.MockTransport(lambda req: httpx.Response(200, content=b"not a model"))
    monkeypatch.setattr(httpx, "stream", lambda method, url, **kw: real(transport=tr).stream(method, url))
    e = Embedder(tmp_path / "m")
    with pytest.raises(RuntimeError, match="damaged"):
        e.download()
    assert not any((tmp_path / "m").iterdir())


def test_opening_the_library_and_starting_the_app_prepare_search(cfg, mats, monkeypatch):
    import time

    def wait(done):
        for _ in range(100):
            if done():
                return True
            time.sleep(.02)

    ix = mats.index
    ix.embedder = Meaning()
    c = TestClient(create_app(cfg, lambda: FakeLLM([])))
    assert c.get("/api/library/index?subject=optics").json()["meaning"] == 0
    assert wait(lambda: c.get("/api/library/index?subject=optics").json()["meaning"] == 2)
    (cfg.courses_dir / "optics" / "materials" / "c.md").write_text("The tide follows the Moon.")
    mats.prepare_all()
    assert wait(lambda: ix.missing(ix.chunks(mats.all_files("optics"))) == 0)


def test_hebrew_titles_do_not_pull_in_hebrew_questions(mats, cfg):
    """Titles count in the word search only; a description gets its own vector."""
    ix = mats.index
    ix.embedder = Meaning()
    (cfg.courses_dir / "optics" / "materials" / "עדשה.md").write_text("Iron and wet air.")
    mats.search("x", "optics")
    assert ix.embedder.seen and not any("עדשה" in s for s in ix.embedder.seen)


def test_describing_uses_the_small_model(mats, cfg):
    (cfg.courses_dir / "optics" / "materials" / "s.pdf").write_bytes(pdf("Example"))
    used = []

    class L:
        brain_model, small_model = "big", "small"

        def structured(self, *a):
            used.append(self.brain_model)
            return {"pages": [{"page": 1, "text": "A lens."}]}

    llm = L()
    mats.index.describe(llm, mats.all_files("optics"))
    assert used == ["small"] and llm.brain_model == "big"
