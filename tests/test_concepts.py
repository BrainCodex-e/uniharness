"""One list of concepts: names for one idea share an id, nothing is joined on a score, and a join can be undone."""
import copy

import pytest
from fastapi.testclient import TestClient

from uniharness.agent import Agent
from uniharness.concepts import ConceptBook, find_doubles, known, note_new, similar
from uniharness.config import Config
from uniharness.llm import FakeLLM
from uniharness.server import create_app
from uniharness.tools import ToolContext
from uniharness.tools.learner import t_record, t_same


@pytest.fixture
def a(tmp_path, monkeypatch):
    monkeypatch.setenv("UNIHARNESS_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("UNIHARNESS_MODELS", str(tmp_path / "models"))
    ag = Agent(Config(), FakeLLM([]))
    ag.session.course = "optics"
    return ag


def ctx(a):
    return ToolContext(a.cfg, a.session, a.learner, a.materials, {}, brain=a.brain)


def test_names_of_one_idea_share_answers_facts_and_mastery(a):
    L, T = a.learner, 1_700_000_000
    L.record("optics", "Fresnel equations", "correct", now=T)
    L.record("optics", "Fresnel coefficients", "wrong", misconception="You mixed up r and t.", now=T + 86400)
    a.brain.add_node("At normal incidence the reflectance of glass is about 4%.", concepts=["Fresnel coefficients"], course="optics")
    m = L.book.join("Fresnel equations", "Fresnel coefficients", L)
    c = L.course("optics")["concepts"]
    assert list(c) == ["fresnel-equations"] and m["name"] == "Fresnel equations"
    one = c["fresnel-equations"]
    # worked out again from both answers in order, exactly as if it had always been one concept
    L.record("other", "x", "correct", now=T), L.record("other", "x", "wrong", now=T + 86400)
    x = L.course("other")["concepts"]["x"]
    assert (one["mastery"], one["interval_days"], one["status"]) == (x["mastery"], x["interval_days"], x["status"])
    assert one["misconceptions"] == ["You mixed up r and t."] and len(one["evidence"]) == 2
    assert L.mastery_map()["fresnel-coefficients"] == one["status"]  # looked up under any name
    L.record("optics", "Fresnel coefficients", "correct")
    assert list(c) == ["fresnel-equations"] and len(one["evidence"]) == 3
    g = a.memory.ensure()
    assert "concept:fresnel-coefficients" not in g.nodes and g.nodes["concept:fresnel-equations"]["names"] == ["Fresnel coefficients"]
    assert ("fact:n1", "concept:fresnel-equations", "about") in g.edges
    assert ConceptBook(L.book.path).key("Fresnel coefficients") == "fresnel-equations"  # survives a restart


def test_undo_puts_everything_back_and_keeps_newer_answers(a):
    L = a.learner
    L.record("optics", "A idea", "correct"), L.record("optics", "B idea", "wrong"), L.record("signals", "B idea", "correct")
    before = copy.deepcopy(L.data["courses"])
    m = L.book.join("A idea", "B idea", L)
    assert "b-idea" not in L.course("signals")["concepts"] and "a-idea" in L.course("signals")["concepts"]
    assert L.book.undo(m["id"], L)
    assert L.data["courses"] == before and L.book.key("B idea") == "b-idea" and L.book.decided("A idea", "B idea")
    m = L.book.join("A idea", "B idea", L)
    L.record("optics", "B idea", "correct")
    L.book.undo(m["id"], L)
    c = L.course("optics")["concepts"]
    assert len(c["a-idea"]["evidence"]) == 2 and c["b-idea"] == before["optics"]["concepts"]["b-idea"]


def test_joins_chain_and_come_apart_newest_first(a):
    L = a.learner
    L.record("optics", "one", "correct")
    m1, m2 = L.book.join("two", "three", L), L.book.join("one", "two", L)
    assert {L.book.key(n) for n in ("one", "two", "three")} == {"one"}
    with pytest.raises(ValueError):
        L.book.undo(m1["id"], L)
    L.book.undo(m2["id"], L)
    assert L.book.key("three") == "two" and L.book.key("one") == "one"
    assert L.book.undo(m1["id"], L) and L.book.key("three") == "three"


def test_long_histories_are_weighed_not_recounted(a):
    L = a.learner
    for i in range(12):
        L.record("optics", "big", "correct", now=1_700_000_000 + i * 86400)
    L.record("optics", "small", "wrong", now=1_700_000_000)
    L.book.join("big", "small", L)
    c = L.course("optics")["concepts"]["big"]
    assert 0.8 < c["mastery"] < 1 and c["next_review"] == 1_700_000_000 + 43200 and len(c["evidence"]) == 12


def test_only_spacing_and_punctuation_joins_by_itself(a):
    L = a.learner
    L.record("optics", "Plane wave in a medium: ω fixed, k = nω/c", "correct")
    L.record("optics", "Plane wave in a medium (ω fixed, k=nω/c)", "correct")
    L.record("optics", "Plane wave in a vacuum", "correct")
    assert len(L.course("optics")["concepts"]) == 2


class Near:
    """An embedder that finds everything nearly identical: the worst case for a score."""
    def ready(self): return True
    def passages(self, texts):
        import numpy as np
        return np.ones((len(texts), 1))


def test_a_score_only_suggests(a, monkeypatch):
    L = a.learner
    L.record("optics", "Coherence", "correct")
    assert similar(L.book, Near(), "Zone plates", known(L, a.brain)) == ["Coherence"]
    from uniharness.docindex import DocIndex
    monkeypatch.setattr(DocIndex.of(a.cfg.data_dir), "embedder", Near())
    r = t_record({"concept": "Brewster angle", "outcome": "correct"}, ctx(a))
    assert "“Coherence”" in r.content and "same_concept" in r.content and len(L.course("optics")["concepts"]) == 2
    assert note_new(ctx(a), ["Brewster angle"]) == ""  # asked once, while the name was new


def test_the_tutor_joins_when_sure_and_asks_the_learner_when_not(a):
    L = a.learner
    for n in ("critical angle", "זווית קריטית", "total reflection"):
        L.record("optics", n, "correct")
    assert t_same({"concept": "made up", "existing": "critical angle", "sure": True}, ctx(a)).is_error
    t_same({"concept": "total reflection", "existing": "critical angle", "sure": False, "why": "They come together."}, ctx(a))
    assert len(L.course("optics")["concepts"]) == 3 and len(L.book.asks) == 1
    r = t_same({"concept": "זווית קריטית", "existing": "critical angle", "sure": True}, ctx(a))
    assert r.state_changed and L.book.key("זווית קריטית") == "critical-angle" and L.book.merges[-1]["by"] == "tutor"


def test_clean_up_proposes_and_the_learner_decides(a):
    L = a.learner
    for n in ("critical angle", "זווית קריטית", "lens", "lenses"):
        L.record("optics", n, "correct")
    pairs = {"pairs": [{"a": 1, "b": 2, "why": "A translation."}, {"a": 3, "b": 4, "why": "Plural."}, {"a": 1, "b": 99, "why": "x"}, {"a": 2, "b": 2, "why": "x"}]}
    app = create_app(a.cfg, lambda: FakeLLM([], structured_script=[pairs, pairs]))
    with TestClient(app) as c:
        before = copy.deepcopy(L.data["courses"])
        assert c.post("/api/concepts/same/find").json() == {"names": 4, "found": 2}
        assert L.data["courses"] == before  # nothing joined yet
        x, y = c.get("/api/concepts/same").json()["asks"]
        assert x["a"] == {"name": "critical angle", "id": "critical-angle", "answers": 1}
        c.post(f"/api/concepts/same/{x['id']}", json={"same": True}), c.post(f"/api/concepts/same/{y['id']}", json={"same": False})
        d = c.get("/api/concepts/same").json()
        assert d["asks"] == [] and d["joined"][0]["other"] == "זווית קריטית" and len(L.course("optics")["concepts"]) == 3
        assert c.post(f"/api/concepts/joined/{d['joined'][0]['id']}/undo").json() == {"ok": True}
        assert len(L.course("optics")["concepts"]) == 4
        c.post("/api/concepts/same/find")
        assert c.get("/api/concepts/same").json()["asks"] == []  # decided pairs don't come back
        assert c.post("/api/concepts/same/nope", json={"same": True}).status_code == 404


def test_mistakes_follow_the_concept(a):
    import json
    from uniharness.mistakes import about

    q = {"id": "q1", "kind": "number", "prompt": "Critical angle?", "correct": 41.8, "answer": {"number": 30}, "asked": 5, "role": "check"}
    msgs = [{"role": "user", "content": [{"type": "text", "text": "[Answer to q1] 30"}]},
            {"role": "assistant", "content": [{"type": "tool_use", "id": "t", "name": "record_learning", "input": {"concept": "זווית קריטית", "outcome": "wrong"}}]}]
    a.session.questions, a.session.messages = {"q1": q}, msgs
    a.session.save(a.cfg.sessions_dir)
    L = a.learner
    L.record("optics", "critical angle", "correct"), L.record("optics", "זווית קריטית", "wrong")
    assert about(a.cfg, "critical-angle") == []
    L.book.join("critical angle", "זווית קריטית", L)
    assert [x["qid"] for x in about(a.cfg, "critical-angle")] == ["q1"] and json.dumps(L.data)
