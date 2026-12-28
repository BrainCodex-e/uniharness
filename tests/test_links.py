"""Connections between subjects: they follow the files, and the tutor's verdict on them is kept."""
from types import SimpleNamespace

import numpy as np
import pytest

from uniharness import links
from uniharness.config import Config
from uniharness.links import Connections, describe
from uniharness.tools.materials import Materials, t_save_connection, t_search

IDEAS = ["filter", "lens", "neuron", "magnet", "electrode"]


class Meaning:
    ID = "fake"

    def ready(self):
        return True

    installed = ready

    def passages(self, texts):
        v = np.array([[float(w in t.lower()) for w in IDEAS] + [0.3] for t in texts], dtype="float32")
        return v / np.linalg.norm(v, axis=1, keepdims=True)

    queries = passages


def page(idea, n):
    return f"This page number {n} explains the {idea} with several more words so that it counts, version {'abcdefghij'[n]}{idea}."


@pytest.fixture
def mats(tmp_path, monkeypatch):
    monkeypatch.setenv("UNIHARNESS_DATA", str(tmp_path / "data"))
    monkeypatch.setattr(links, "MIN_PAGES", 6)
    cfg = Config()
    cfg.ensure_dirs()
    m = Materials(cfg.courses_dir)
    m.index.embedder = Meaning()
    for course, ideas in (("Optics", ["filter", "lens", "lens"]), ("Brain", ["neuron", "magnet", "electrode"])):
        m.create(course)
        for i, idea in enumerate(ideas):
            put(m, course.lower(), f"{idea}{i}.md", page(idea, i))
    return m


def put(m, course, name, text):
    (m.root / course / "materials" / name).write_text(text)
    m.index.embed(m.index.chunks(m.all_files(course)))


def found(m, start=("optics", "materials/filter0.md", 1)):
    return [(x["there"]["course"], x["there"]["file"], x["status"]) for x in Connections(m).of([start])]


def test_links_grow_and_shrink_with_the_files(mats):
    assert found(mats) == []
    put(mats, "brain", "eeg.md", page("filter", 5))
    assert found(mats) == [("brain", "materials/eeg.md", "suggested")]
    mats.create("Signals")  # a subject added later joins in by itself
    put(mats, "signals", "s.md", page("filter", 6))
    assert {c for c, *_ in found(mats)} == {"brain", "signals"}
    (mats.root / "brain/materials/eeg.md").unlink()
    assert {c for c, *_ in found(mats)} == {"signals"}


def test_verdicts_are_kept_even_when_a_file_is_renamed(mats):
    put(mats, "brain", "eeg.md", page("filter", 5))
    here, there = ("optics", "materials/filter0.md", 1), ("brain", "materials/eeg.md", 1)
    c = Connections(mats)
    with pytest.raises(ValueError, match="same and what is different"):
        c.decide(here, there, True, "both filter")
    with pytest.raises(ValueError, match="same subject"):
        c.decide(here, here, False)
    with pytest.raises(ValueError, match="No page 9"):
        c.decide(here, ("brain", "materials/eeg.md", 9), False)
    c.decide(here, there, True, "Both keep some frequencies.", "Space in an image, time in EEG.")
    d = mats.root / "brain/materials"
    (d / "eeg.md").rename(d / "renamed.md")
    assert found(mats) == [("brain", "materials/renamed.md", "explained")]
    assert "Different: Space in an image" in describe(c.of([here]))
    c.decide(here, ("brain", "materials/renamed.md", 1), False)
    assert found(mats) == []


def test_repeated_pages_and_a_missing_model_give_no_links(mats):
    put(mats, "brain", "eeg.md", page("filter", 5))
    for i in range(3):
        put(mats, "optics", f"licence{i}.md", f"{i}\nCopyright filter page that ends every single file of this course, with terms.")
    assert not any("licence" in p["file"] for p in Connections(mats).pages())
    mats.index.embedder = SimpleNamespace(ready=lambda: False, installed=lambda: False, ID="fake")
    assert found(mats) == []


def test_the_tutor_sees_links_and_saves_what_it_learned(mats):
    put(mats, "brain", "eeg.md", page("filter", 5))
    ctx = SimpleNamespace(materials=mats, session=SimpleNamespace(course="optics", id="x", parent=None, attached=lambda: []))
    r = t_search({"query": "filter", "k": 1}, ctx).content
    assert "[brain] materials/eeg.md p.1 (a guess" in r and "save_connection" in r
    args = {"file": "optics/materials/filter0.md", "page": 1, "other_course": "brain", "other_file": "materials/eeg.md", "other_page": 1}
    assert not t_save_connection({**args, "related": True, "same": "Filtering.", "different": "Space against time."}, ctx).is_error
    r = t_search({"query": "filter", "k": 1}, ctx).content
    assert "Different: Space against time." in r and "guess" not in r
    assert t_save_connection({**args, "other_page": 4, "related": False}, ctx).is_error
