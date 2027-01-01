"""All memory as one graph: projection, graph-RAG retrieval, caching, tools and API."""
import pytest

from uniharness.agent import Agent
from uniharness.config import Config
from uniharness.llm import FakeLLM
from uniharness.session import Session
from uniharness.tools import ToolContext
from uniharness.tools.brain_tools import t_link_subjects, t_node, t_search


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("UNIHARNESS_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("UNIHARNESS_MODELS", str(tmp_path / "models"))
    c = Config()
    c.ensure_dirs()
    return c


def P(k, s, c, kind="fact"):
    return {"key": k, "statement": s, "kind": kind, "concepts": c}


@pytest.fixture
def world(cfg):
    """Two courses, a past lesson, a caught misconception, a lecture source, a plan-learned prerequisite, a midterm."""
    a = Agent(cfg, FakeLLM([]))
    a.materials.create("Signals and Systems")
    a.materials.create("Probability")
    old = Session(title="Convolution & LTI systems", course="signals-and-systems")
    old.save(cfg.sessions_dir)
    a.brain.merge({"propositions": [
        P("a", "The output of an LTI system is the convolution of the input with the impulse response.", ["convolution"], "result"),
        P("b", "Convolution in time corresponds to multiplication in frequency.", ["convolution theorem"], "result")],
        "chains": [{"premises": ["a"], "conclusion": "b", "why": "exponentials are eigenfunctions"}]},
        "signals-and-systems", {"type": "session", "ref": old.id})
    a.brain.merge({"propositions": [P("c", "The PDF of a sum of independent random variables is the convolution of their PDFs.", ["sum of random variables"], "result")]},
                  "probability", {"type": "file", "ref": "probability/materials/lecture4.pdf"})
    a.brain.link_concepts("convolution", "sum of random variables", "probability")
    a.brain.save()
    a.learner.record("signals-and-systems", "convolution", "correct", session=old.id)
    a.learner.record("probability", "sum of random variables", "wrong", "said PDFs add", confidence=5,
                     misconception="thinks the PDF of a sum is the sum of the PDFs")
    c = a.learner.course("probability")
    c["exams"] = [{"date": "2026-12-21", "topics": "sums of random variables, characteristic functions", "kind": "midterm"}]
    c["sessions"].append({"date": "2026-12-08", "session": old.id, "summary": "Built convolution from superposition.", "next_steps": ""})
    a.learner.save()
    return a, old


def test_projection_has_every_kind_of_memory(world):
    a, old = world
    m = a.memory.ensure()
    counts = m.export()["counts"]
    assert counts == {"fact": 3, "concept": 3, "misconception": 1, "session": 1, "source": 1, "course": 2, "exam": 1, "unit": 0}
    kinds = {k for _, _, k in m.edges}
    assert {"because", "about", "mistake", "needed_for", "taught", "practised", "from", "covers", "tests", "in"} <= kinds
    assert ("concept:convolution", "concept:sum-of-random-variables", "needed_for") in set(m.edges)
    assert (f"session:{old.id}", "concept:convolution", "practised") in set(m.edges)


def test_graph_rag_crosses_courses_and_memory_types(world):
    a, _ = world
    ctx = a.memory.context_for("what's the distribution of X+Y for independent X and Y?", "probability")
    # the lexical match alone is one probability fact; walking the graph brings in:
    assert "LTI system is the convolution" in ctx                       # facts from another course, via a prerequisite link
    assert "exponentials are eigenfunctions" in ctx                     # with their reasoning chains
    assert "sum of random variables: probability: shaky" in ctx and "builds on: convolution" in ctx
    assert "thinks the PDF of a sum is the sum of the PDFs" in ctx      # the old misconception, to re-check
    assert "Convolution & LTI systems: Built convolution from superposition." in ctx  # the past lesson
    assert "lecture4.pdf" in ctx and "midterm 2026-12-21" in ctx        # source to cite, deadline


def test_cache_rebuilds_only_when_memory_changes(world):
    a, _ = world
    m = a.memory.ensure()
    sig = m._sig
    m.ensure()
    assert m._sig == sig
    a.brain.merge({"propositions": [P("d", "Characteristic functions are Fourier transforms of PDFs.", ["characteristic function"])]}, "probability", None)
    m.ensure()
    assert m._sig != sig and m.export()["counts"]["fact"] == 4


def test_hybrid_memory_finds_another_language_and_refreshes(world):
    from test_docindex import Meaning

    a, _ = world
    a.brain.merge({"propositions": [P("lens", "A lens focuses rays of light.", ["lens"])]}, "optics", None)
    m = a.memory.ensure()
    m.embedder = Meaning()
    result = m.retrieve("עדשה", "optics")
    assert any("lens focuses" in m.nodes[n]["text"] for n in result["fact"])
    old = "A lens focuses rays of light."
    assert old in m._vectors
    nid = next(n for n, v in a.brain.nodes.items() if v["statement"] == old)
    a.brain.delete_node(nid)
    m.ensure()
    assert old not in m._vectors


def test_memory_vectors_are_kept_in_a_local_file(world, cfg):
    from test_docindex import Meaning

    from uniharness.memory import MemoryGraph

    a, _ = world

    def restart():
        m = MemoryGraph(cfg, a.brain, a.learner, a.materials)
        m.embedder = Meaning()
        m.ensure()
        m.seeds("עדשה")
        return m

    first = restart()
    path = cfg.data_dir / "index" / "memory_vectors.npz"
    assert len(first.embedder.seen) > 1 and path.is_file()
    again = restart()
    assert again.embedder.seen == ["עדשה"] and again._vectors.keys() == first._vectors.keys()  # only the question
    a.brain.merge({"propositions": [P("tide", "The Moon raises tides.", ["tide"])]}, "optics", None)
    assert "The Moon raises tides." in restart().embedder.seen and len(restart().embedder.seen) == 1
    path.write_bytes(b"damaged")
    assert len(restart().embedder.seen) > 1  # made again, no crash


def test_hybrid_memory_falls_back_when_embedding_fails(world):
    from test_docindex import Meaning

    class Broken(Meaning):
        def passages(self, texts):
            raise RuntimeError("embedding failed")

    a, _ = world
    m = a.memory.ensure()
    m.embedder = Broken()
    assert m.seeds("convolution", "probability")
    assert not m._vectors


def test_plan_maps_teach_memory_prerequisites(cfg):
    nodes = [{"id": "a", "title": "Integrals", "concept": "integration"}, {"id": "g", "title": "Convolution", "kind": "goal", "concept": "convolution"}]
    llm = FakeLLM([[{"type": "tool_use", "name": "plan_init", "input": {"goal": "g", "nodes": nodes, "edges": [{"from": "a", "to": "g"}]}}],
                   [{"type": "text", "text": "ok"}]])
    a = Agent(cfg, llm)
    a.session.assessment = {"goal": "g"}  # already measured: this is about the map
    list(a.send("/course Signals"))
    list(a.send("plan it"))
    assert "integration>convolution" in a.brain.concept_links
    assert ("concept:integration", "concept:convolution", "needed_for") in set(a.memory.ensure().edges)


def test_tools_search_and_open_any_node(world):
    a, old = world
    a.session.course = "probability"
    ctx = ToolContext(a.cfg, a.session, a.learner, a.materials, a.skills(), llm=a.llm, brain=a.brain)
    r = t_search({"query": "sum of independent random variables"}, ctx)
    assert "Misconceptions caught before" in r.content and r.summary.startswith("memory:")
    r = t_node({"id": "concept:sum-of-random-variables"}, ctx)
    assert "mistake" in r.content and "needed_for" in r.content
    r = t_node({"id": f"session:{old.id}"}, ctx)
    assert "taught" in r.content and "practised" in r.content


def test_memory_api(world, cfg):
    from fastapi.testclient import TestClient

    from uniharness.server import create_app

    a, old = world
    c = TestClient(create_app(cfg, lambda: FakeLLM([])))
    g = c.get("/api/memory").json()
    assert g["counts"]["misconception"] == 1 and any(e["kind"] == "needed_for" for e in g["edges"])
    only = c.get("/api/memory", params={"types": "concept,misconception"}).json()
    assert {n["type"] for n in only["nodes"]} == {"concept", "misconception"}
    q = c.get("/api/memory", params={"q": "independent random variables sum"}).json()
    assert any(n["type"] == "session" for n in q["nodes"])
    d = c.get("/api/memory/node/concept:sum-of-random-variables").json()
    assert d["type"] == "concept" and "←mistake" in d["links"] and "probability" in d["per_course"]
    f = c.get("/api/memory/node/fact:n1").json()
    assert f["fact"]["leads_to"]
    s = c.get("/api/memory", params={"session": old.id}).json()
    assert {n["type"] for n in s["nodes"]} >= {"session", "fact", "concept"}


def test_session_index(cfg):
    s = Session(title="hello", course="x")
    s.save(cfg.sessions_dir)
    s.title = "renamed"
    s.save(cfg.sessions_dir)
    lst = Session.list(cfg.sessions_dir)
    assert lst[0]["title"] == "renamed" and len(lst) == 1


def test_recall_is_recorded_for_the_firing_animation(world):
    a, _ = world
    list(a.send("/course Probability"))
    a.llm.script = [[{"type": "text", "text": "ok"}]]
    evs = list(a.send("distribution of a sum of independent random variables"))
    rec = [e for e in evs if e["type"] == "state"][-1]["state"]["recall"]
    assert rec["seq"] >= 1 and rec["nodes"][0]["a"] == 1.0
    assert any(n["seed"] for n in rec["nodes"]) and all(not n["id"].startswith("course:") for n in rec["nodes"])
    ids = {n["id"] for n in rec["nodes"]}
    assert "concept:convolution" in ids and all(a_ in ids and b_ in ids for a_, b_ in rec["edges"])


# ------------------------------------------------- memory stays in its subject
@pytest.fixture
def apart(world):
    """The world above, plus two subjects with no known connection to it: EEG and Spanish."""
    a, old = world
    a.brain.merge({"propositions": [
        P("e1", "The distribution of EEG amplitudes across independent channels is close to Gaussian.", ["EEG signals"]),
        P("e2", "Causal claims about EEG channel counts need the processing held fixed.", ["causal inference"], "pitfall")]},
        "brain-activity", None)
    a.brain.merge({"propositions": [P("s1", "In Spanish, 'I want' is 'quiero', from querer.", ["Spanish verbs"])]}, "spanish", None)
    a.brain.save()
    return a, old


def test_a_subject_never_sees_an_unconnected_subject(apart):
    a, _ = apart
    q = "what's the distribution of X+Y for independent X and Y?"
    ctx = a.memory.context_for(q, "probability")
    assert "EEG" not in ctx                              # similar words, but no known connection
    assert "LTI system is the convolution" in ctx        # the known one (a probability plan builds on convolution) still works
    assert "EEG amplitudes" in a.memory.context_for(q, None)  # with no subject, memory is searched as a whole
    assert "EEG amplitudes" in a.memory.context_for(q, "general")  # and a chat filed under "general" has no subject


def test_untested_concepts_belong_to_the_subjects_of_their_facts(apart):
    m = apart[0].memory.ensure()
    assert m.home["concept:causal-inference"] == {"brain-activity"}  # never tested, so no mastery to tell its subject
    assert m.home["concept:convolution"] == {"signals-and-systems", "probability"}
    assert m.bridges["probability"] == {"signals-and-systems"} and "brain-activity" not in m.bridges


def test_a_new_subject_gets_no_memory_note(apart):
    a, _ = apart
    a.materials.create("Italian")
    assert a.memory.context_for("I want to learn Italian", "italian", step=[""]) == ""  # not Spanish's 'I want' fact


def test_a_confirmed_link_opens_the_other_subject(apart):
    a, _ = apart
    a.materials.create("Italian")
    a.session.course = "italian"
    ctx = ToolContext(a.cfg, a.session, a.learner, a.materials, a.skills(), llm=a.llm, brain=a.brain)
    r = t_link_subjects({"other": "spanish", "why": "Italian verbs work like Spanish ones"}, ctx)
    assert not r.is_error and "spanish" in a.memory.ensure().bridges["italian"]
    assert "quiero" in a.memory.context_for("how do I say I want", "italian")
    assert "EEG" not in a.memory.context_for("how do I say I want", "italian")
    t_link_subjects({"other": "spanish", "remove": True}, ctx)
    assert "quiero" not in a.memory.context_for("how do I say I want", "italian")
    assert t_link_subjects({"other": "italian"}, ctx).is_error  # a subject can't link to itself


def test_an_explained_page_connection_links_subjects(apart, cfg):
    from uniharness.store import write_json

    a, _ = apart
    write_json(cfg.data_dir / "brain" / "links.json", {"x~y": {"status": "explained", "same": "s", "different": "d",
               "pages": [{"course": "probability", "file": "l.pdf", "page": 1}, {"course": "brain-activity", "file": "e.pdf", "page": 2}]}})
    m = a.memory.ensure()
    assert "brain-activity" in m.bridges["probability"]
    assert "EEG amplitudes" in a.memory.context_for("what's the distribution of X+Y for independent X and Y?", "probability")


def test_brain_search_stays_in_the_subject_unless_asked(apart):
    a, _ = apart
    a.session.course = "probability"
    ctx = ToolContext(a.cfg, a.session, a.learner, a.materials, a.skills(), llm=a.llm, brain=a.brain)
    assert "EEG" not in t_search({"query": "distribution of independent channels"}, ctx).content
    assert "EEG" in t_search({"query": "distribution of independent channels", "scope": "all"}, ctx).content


def test_a_pair_waiting_on_same_idea_joins_the_two_languages(apart):
    """A Hebrew lesson and an English one leave two copies of one idea. Until the learner decides, the walk crosses."""
    a, _ = apart
    a.materials.create("Optics")
    a.brain.merge({"propositions": [
        P("h1", "בזווית קריטית האור נשבר במקביל לגבול.", ["זווית קריטית"]),
        P("en1", "Snell's law n1 sin θ1 = n2 sin θ2 gives the critical angle: sin θc = n2/n1.", ["critical angle"])]}, "optics", None)
    a.brain.save()
    q = "מה קורה בזווית קריטית?"
    assert "Snell's law" not in a.memory.context_for(q, "optics")      # two islands: nothing links them
    assert a.learner.book.ask("זווית קריטית", "critical angle", "the same angle, in Hebrew and English")
    assert "Snell's law" in a.memory.context_for(q, "optics")          # the waiting pair is a way across
    m = a.memory.ensure()
    assert m.home["concept:critical-angle"] == {"optics"} and "optics" not in m.bridges


def test_a_waiting_pair_never_opens_another_subject(apart):
    a, _ = apart
    a.learner.book.ask("EEG signals", "sum of random variables", "a wrong guess")
    ctx = a.memory.context_for("what's the distribution of X+Y for independent X and Y?", "probability")
    assert "EEG" not in ctx and "brain-activity" not in a.memory.ensure().bridges.get("probability", set())


def test_concept_evidence_is_local_to_detail(world, cfg):
    from fastapi.testclient import TestClient
    from uniharness.server import create_app

    a, old = world
    old.messages = [{"role": "user", "content": [{"type": "text", "text": "I shift and sum"},
                                                {"type": "text", "text": "[tutor-only] hidden"}]}]
    old.save(cfg.sessions_dir)
    a.learner.record(old.course, "convolution", "correct", "plan node n: Explained the sum",
                     session=old.id, answer=0, proof="explain")
    c = TestClient(create_app(cfg, lambda: FakeLLM([])))
    url = "/api/memory/node/concept:convolution"
    state = c.get(url).json()["per_course"][old.course]
    latest, earlier = state["evidence"]
    assert latest["reply"] == "I shift and sum" and latest["session"] == old.id and latest["index"] == 0
    assert latest["proof"] == "explain" and latest["note"] == "Explained the sum"
    assert earlier["proof"] is None and "reply" not in earlier
    assert "I shift and sum" not in c.get("/api/memory").text
    old.exam = {"finished": False}
    old.save(cfg.sessions_dir)
    assert not c.get(url).json()["per_course"][old.course]["evidence"]
