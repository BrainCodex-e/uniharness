import json
import time

import pytest

from conftest import note_of

from uniharness.agent import Agent
from uniharness.brain import Brain, extract_into_brain, extract_session
from uniharness.config import Config
from uniharness.llm import FakeLLM


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("UNIHARNESS_DATA", str(tmp_path / "data"))
    c = Config()
    c.ensure_dirs()
    return c


def run(agent, text):
    return list(agent.send(text))


def test_nodes_dedupe_and_cross_course(cfg):
    b = Brain(cfg.brain_path)
    a, new = b.add_node("Convolution in time corresponds to multiplication in frequency.", "result", ["convolution"], "dsp")
    assert new
    a2, new2 = b.add_node("Convolution in time corresponds to multiplication in frequency", "result", ["Fourier"], "probability")
    assert a2 == a and not new2
    n = b.nodes[a]
    assert n["courses"] == ["dsp", "probability"] and set(n["concepts"]) == {"convolution", "Fourier"}
    assert b.stats()["cross_course"] == 1


def test_merge_chains_search_expand_persist(cfg):
    b = Brain(cfg.brain_path)
    r = b.merge(
        {
            "propositions": [
                {"key": "p1", "statement": "A causal LTI system is BIBO stable iff all its poles lie in the open left half-plane.", "kind": "result", "concepts": ["stability"]},
                {"key": "p2", "statement": "The closed-loop poles are the roots of 1 + L(s) = 0.", "kind": "fact", "concepts": ["closed loop"]},
                {"key": "p3", "statement": "Closed-loop stability can be judged by counting encirclements of -1 by the Nyquist plot of L(s).", "kind": "method", "concepts": ["Nyquist stability criterion"]},
            ],
            "chains": [{"premises": ["p1", "p2"], "conclusion": "p3", "why": "argument principle on 1+L"}],
        },
        "control",
        {"type": "session", "ref": "s1"},
    )
    assert len(r["created"]) == 3 and len(r["chains"]) == 1
    # a later chain can reference existing ids
    r2 = b.merge({"propositions": [{"key": "x", "statement": "A Nyquist plot passing through -1 means poles on the imaginary axis.", "kind": "fact", "concepts": []}],
                  "chains": [{"premises": [r["created"][1]], "conclusion": "x"}]}, "control", None)
    assert r2["chains"]
    hits = b.search("nyquist encirclement")
    assert hits[0][0] == r["created"][2]
    nodes, chains = b.expand([hits[0][0]])
    assert set(r["created"]) <= set(nodes) and chains
    text = b.describe(nodes, chains, {"stability": "solid"})
    assert "⇒" in text and "stability solid" in text
    d = b.node_detail(r["created"][2])
    assert len(d["because"][0]["premises"]) == 2
    assert [n["id"] for n in b.session_nodes("s1")] == r["created"]
    # persisted, then delete cascades to chains
    b2 = Brain(cfg.brain_path)
    assert len(b2.nodes) == 4 and len(b2.chains) == 2
    b2.delete_node(r["created"][1])
    assert all(r["created"][1] not in c["premises"] for c in b2.chains.values())
    assert b2.export(course="control")["nodes"]


def test_extract_into_brain_uses_existing_ids(cfg):
    b = Brain(cfg.brain_path)
    nid, _ = b.add_node("Osmosis is net water movement across a semipermeable membrane toward higher solute concentration.", "definition", ["osmosis"], "bio")
    llm = FakeLLM([], structured_script=[{
        "propositions": [
            {"key": "p1", "statement": "Osmotic pressure equals iMRT for dilute solutions.", "kind": "result", "concepts": ["osmotic pressure"]},
            {"key": "p2", "statement": "osmosis restated", "kind": "fact", "concepts": ["water transport"], "same_as": nid},
        ],
        "chains": [{"premises": [nid], "conclusion": "p1", "why": "quantifies the drive for osmosis"}],
    }])
    r = extract_into_brain(llm, b, "Lecture text about osmosis and osmotic pressure.", "bio", {"type": "file", "ref": "bio/l1.pdf"})
    assert len(r["created"]) == 1 and r["reused"] == [nid] and r["chains"]
    assert "water transport" in b.nodes[nid]["concepts"]
    assert nid in llm.structured_calls[0]  # existing nodes were shown to the extractor


def test_probe_flow_and_brain_context(cfg):
    b = Brain.shared(cfg.brain_path)
    b.add_node("Supply curves slope upward because higher prices make more production profitable.", "intuition", ["supply"], "economics")
    llm = FakeLLM([
        [{"type": "tool_use", "name": "begin_probe", "input": {"goal": "Elasticity", "intro": "How strongly supply reacts when the price changes, and why it matters."}}],
        [{"type": "text", "text": "Quick question: what happens to quantity supplied when price rises, and why?"}],
        [{"type": "tool_use", "name": "probe_done", "input": {
            "goal": "Understand price elasticity of supply",
            "strands": [{"concept": "supply", "level": "solid", "evidence": "explained profit motive"},
                        {"concept": "elasticity", "level": "gap", "evidence": "confused slope with elasticity"}],
            "floor": "supply curve logic", "ceiling": "percent-change reasoning", "start_from": "percent changes vs slopes"}},
         {"type": "tool_use", "name": "plan_init", "input": {"goal": "elasticity", "nodes": [{"id": "pct", "title": "percent change"}, {"id": "el", "title": "elasticity", "kind": "goal"}], "edges": [{"from": "pct", "to": "el"}]}}],
        [{"type": "text", "text": "Let's start with percent changes."}],
    ])
    a = Agent(cfg, llm)
    run(a, "/course Economics")
    run(a, "/teach elasticity of supply")
    assert a.session.phase == "probe"
    sys0 = llm.calls[0]["system"]
    assert "The probe: measuring before teaching" in sys0[0]["text"] and "PHASE: PROBE" in sys0[1]["text"]
    a.session.start_card = "q1"  # the start card and two questions are behind them
    a.session.questions = {q: {"id": q, "kind": "free", "role": r, "asked": 0, "answer": None} for q, r in (("q1", "start"), ("q2", "probe"), ("q3", "probe"))}
    evs = run(a, "It goes up, because producing more becomes profitable. Confidence 4")
    # brain context retrieved from the learner's message (the subject's own memory, found during the probe)
    assert "Supply curves slope upward" in note_of(llm.calls[2])
    card = next(e for e in evs if e["type"] == "tool_end" and e.get("card"))
    assert "Where you are" in card["card"] and "elasticity" in card["card"]
    assert a.session.phase == "teach"
    concepts = a.learner.course("economics")["concepts"]
    assert concepts["supply"]["status"] in ("learning", "shaky") and concepts["elasticity"]["mastery"] == 0
    assert "Assessment from the probe" in a.context_note()[0]  # with their next message
    # card survives reload
    parts = [p for m in a.transcript() if m["role"] == "assistant" for p in m["parts"]]
    assert any(p.get("card") for p in parts)


def test_brain_add_tool_and_session_knowledge(cfg):
    llm = FakeLLM([
        [{"type": "tool_use", "name": "brain_add", "input": {"propositions": [
            {"key": "p1", "statement": "In contract law, an offer can be revoked any time before acceptance.", "kind": "fact", "concepts": ["offer"]}]}}],
        [{"type": "text", "text": "Noted."}],
    ])
    a = Agent(cfg, llm)
    run(a, "/course Contract Law")
    evs = run(a, "ok")
    st = [e for e in evs if e["type"] == "state"][-1]["state"]
    assert st["session_knowledge"][0]["statement"].startswith("In contract law")
    assert st["brain"]["nodes"] == 1


def test_auto_and_end_session_extraction(cfg):
    cfg.brain_auto_chars = 50
    payload = {"propositions": [{"key": "p1", "statement": "Mitochondria produce most cellular ATP via oxidative phosphorylation.", "kind": "fact", "concepts": ["ATP"]}], "chains": []}
    llm = FakeLLM([[{"type": "text", "text": "Mitochondria make ATP by oxidative phosphorylation. " * 3}]], structured_script=[payload])
    a = Agent(cfg, llm)
    run(a, "explain mitochondria")
    for _ in range(50):
        if a.brain.nodes and a.session.brain_upto == len(a.session.messages):
            break
        time.sleep(0.05)
    assert len(a.brain.nodes) == 1 and a.session.brain_upto == len(a.session.messages)
    # nothing new -> no second extraction
    assert extract_session(llm, a.brain, a.session, min_chars=1) is None


def test_server_brain_endpoints(cfg):
    from fastapi.testclient import TestClient

    from uniharness.server import create_app

    payload = {"propositions": [{"key": "p1", "statement": "Entropy of an isolated system never decreases.", "kind": "result", "concepts": ["entropy"]}], "chains": []}
    llm = FakeLLM([], structured_script=[payload])
    c = TestClient(create_app(cfg, lambda: llm))
    c.post("/api/courses", data={"name": "Thermo"})
    c.post("/api/courses/thermo/upload", files=[("files", ("l1.md", b"# Second law\nEntropy never decreases in an isolated system.", "text/markdown"))])
    assert c.get("/api/brain/pending", params={"course": "thermo"}).json()["files"] == ["materials/l1.md"]
    job = c.post("/api/brain/import", data={"course": "thermo"}).json()["job"]
    for _ in range(50):
        j = next(x for x in c.get("/api/brain/jobs").json() if x["id"] == job)
        if j["status"] == "done":
            break
        time.sleep(0.05)
    assert j["status"] == "done"
    g = c.get("/api/brain", params={"course": "thermo"}).json()
    assert g["nodes"][0]["statement"].startswith("Entropy") and g["stats"]["nodes"] == 1
    nid = g["nodes"][0]["id"]
    assert c.get(f"/api/brain/node/{nid}").json()["sources"][0]["type"] == "file"
    assert c.get("/api/brain/pending", params={"course": "thermo"}).json()["files"] == []
    assert c.get("/api/brain", params={"q": "entropy"}).json()["nodes"]
    assert c.delete(f"/api/brain/node/{nid}").json()["ok"]
    _ = json


def test_auditor_merges_reworded_duplicates_only(cfg):
    b = Brain(cfg.brain_path)
    nid, _ = b.add_node("A causal LTI system is BIBO stable exactly when all poles lie in the open left half-plane.", "result", ["stability"], "ctrl")
    other, _ = b.add_node("Root locus branches start at open-loop poles.", "fact", ["root locus"], "ctrl")
    llm = FakeLLM([], structured_script=[
        {"propositions": [
            {"key": "p1", "statement": "A causal LTI system is BIBO-stable iff every pole is in the open left half-plane.", "kind": "result", "concepts": ["stability"]},
            {"key": "p2", "statement": "Root locus branches end at open-loop zeros or infinity.", "kind": "fact", "concepts": ["root locus"]}],
         "chains": []},
        {"same": [{"key": "p1", "node": nid}, {"key": "p2", "node": "n999"}]},  # p2 -> unknown node is ignored
    ])
    r = extract_into_brain(llm, b, "lecture text", "ctrl", {"type": "file", "ref": "ctrl/l1.pdf"})
    assert r["reused"] == [nid] and len(r["created"]) == 1
    assert "candidate" in llm.structured_calls[1] and nid in llm.structured_calls[1]


def test_switching_course_keeps_earlier_teaching_in_the_old_course(cfg):
    """Teaching that wasn't extracted yet is filed under the course it happened in, not the one you switched to."""
    cfg.brain_auto_chars = 10_000  # no automatic extraction during the turn
    payload = {"propositions": [{"key": "p1", "statement": "DESeq2 estimates size factors with the median-of-ratios method.", "kind": "fact", "concepts": ["size factors"]}], "chains": []}
    llm = FakeLLM([[{"type": "text", "text": "DESeq2 normalises counts with size factors from the median of ratios. " * 6}]], structured_script=[payload])
    a = Agent(cfg, llm)
    a.materials.create("Neuro Genomics")
    a.materials.create("Optics")
    a.session.course = "genomics"
    run(a, "how does DESeq2 normalise?")
    a.switch_course("optics")
    for _ in range(60):
        if a.brain.nodes:
            break
        time.sleep(0.05)
    (n,) = a.brain.nodes.values()
    assert n["courses"] == ["genomics"]
