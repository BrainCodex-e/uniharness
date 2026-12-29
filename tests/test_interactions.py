"""Question cards, coding questions, demos, figures, flashcards, side questions."""
import json

import pytest

from uniharness.agent import Agent
from uniharness.config import Config
from uniharness.flashcards import Flashcards
from uniharness.llm import FakeLLM
from uniharness.tools import ToolContext
from uniharness.tools.interaction_tools import run_code, t_figure


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("UNIHARNESS_DATA", str(tmp_path / "data"))
    c = Config()
    c.ensure_dirs()
    return c


def ctx(a):
    return ToolContext(a.cfg, a.session, a.learner, a.materials, a.skills(), llm=a.llm, brain=a.brain)


def test_question_card_round_trip_with_autocheck(cfg):
    llm = FakeLLM([
        [{"type": "tool_use", "name": "ask_question", "input": {
            "prompt": "Where must the poles be for BIBO stability?", "kind": "choice", "role": "probe",
            "options": [{"id": "A", "text": "Open left half-plane"}, {"id": "B", "text": "Inside the unit circle"}], "correct": "A"}}],
        [{"type": "text", "text": ""}],
        [{"type": "text", "text": "Right, and your reasoning about decay is exactly it."}],
    ])
    a = Agent(cfg, llm)
    evs = list(a.send("test me"))
    card = next(e for e in evs if e["type"] == "tool_end")["question"]
    assert card["kind"] == "choice" and "correct" not in card and card["thinking"] and card["confidence"]
    evs = list(a.send("", answer={"qid": card["id"], "choice": "A", "thinking": "e^{pt} decays when Re p < 0", "confidence": 4}))
    msg = [b for b in llm.calls[-1]["messages"][-1]["content"] if b.get("type") == "text"][1:]  # after the context note
    assert msg[0]["text"].startswith("[Answer to q1] A) Open left half-plane") and "e^{pt} decays" in msg[0]["text"] and "4/5" in msg[0]["text"]
    assert msg[1]["text"].startswith("[tutor-only] Auto-check: correct")
    t = a.transcript()
    assert "tutor-only" not in t[-2]["text"]  # the learner never sees the grading line
    q = next(p for m in t if m["role"] == "assistant" for p in m["parts"] if p.get("question"))["question"]
    assert q["answer"]["choice"] == "A" and q["verdict"] == "correct"
    assert any(e["type"] == "error" for e in list(a.send("", answer={"qid": "q1", "choice": "B"})))  # no double answers
    g = a.send("hello")  # a client that disconnects mid-stream: no crash, session still saved
    next(g)
    g.close()


def test_number_tolerance():
    from uniharness.tools.interaction_tools import grade_answer

    q = {"kind": "number", "correct": "3.14159", "tolerance": None}
    assert grade_answer(q, {"number": "3.14"}) == "correct" and grade_answer(q, {"number": "3.3"}) == "incorrect"


def test_coding_question_with_hidden_tests(cfg):
    a = Agent(cfg, FakeLLM([]))
    from uniharness.tools.interaction_tools import t_ask_code

    tests = "def test_small():\n    assert fib(10) == 55\n\ndef test_zero():\n    assert fib(0) == 0\n"
    bad = t_ask_code({"prompt": "fib", "tests": tests, "reference": "def fib(n): return n"}, ctx(a))
    assert bad.is_error and "reference" in bad.content
    ok = t_ask_code({"prompt": "Write fib(n)", "starter_code": "def fib(n):\n    ...", "tests": tests,
                     "reference": "def fib(n):\n    a, b = 0, 1\n    for _ in range(n): a, b = b, a + b\n    return a"}, ctx(a))
    assert not ok.is_error and ok.question["has_tests"] and "tests" not in ok.question
    r = run_code("def fib(n):\n    return 0", tests, cfg, a.session.id)
    assert r["total"] == 2 and r["passed"] == 1 and "test_small" in r["failures"][0]
    r = run_code("def fib(n): raise ValueError('x')", tests, cfg, a.session.id)
    assert r["passed"] == 0


def test_demo_and_figure(cfg, tmp_path):
    from fastapi.testclient import TestClient

    from uniharness.server import create_app

    llm = FakeLLM([[{"type": "tool_use", "name": "show_demo", "input": {"title": "Damping", "html": "<input type=range><script>1</script>"}}], [{"type": "text", "text": "Play with it."}]])
    a = Agent(cfg, llm)
    evs = list(a.send("show me"))
    demo = next(e for e in evs if e["type"] == "tool_end")["demo"]
    c = TestClient(create_app(cfg, lambda: llm))
    r = c.get(demo["url"])
    assert r.status_code == 200 and "sandbox allow-scripts" in r.headers["content-security-policy"] and "<!DOCTYPE html>" in r.text
    # figure from a PDF page, cropped and annotated
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    slug = a.materials.create("Control")
    pdf = cfg.courses_dir / slug / "materials" / "lec.pdf"
    plt.figure(); plt.plot([0, 1], [0, 1]); plt.title("Bode"); plt.savefig(pdf); plt.close()
    a.session.course = slug
    r = t_figure({"source": "materials/lec.pdf", "page": 1, "crop": [0, 0, 1, .5],
                  "annotations": [{"type": "arrow", "x": .2, "y": .8, "x2": .5, "y2": .4, "text": "phase", "color": "blue"},
                                  {"type": "box", "x": .1, "y": .1, "x2": .9, "y2": .9}]}, ctx(a))
    assert not r.is_error and r.images and r.content[1]["type"] == "image"
    assert t_figure({"source": "../../learner.json"}, ctx(a)).is_error


def test_flashcards_spaced_repetition(cfg):
    fc = Flashcards(cfg.data_dir / "fc.json")
    cid, new = fc.add("What does the Nyquist criterion count?", "Encirclements of −1 by L(jω)", "ctrl", "Nyquist criterion", now=1000)
    assert new and not fc.add("What does the Nyquist criterion count?", "dup", now=1000)[1]
    assert fc.due(now=1000)
    c = fc.grade(cid, "good", now=1000)
    assert c["interval"] == 1.0 and not fc.due(now=1000 + 3600)
    c = fc.grade(cid, "good", now=1000 + 86400)
    assert c["interval"] == 2.5
    c = fc.grade(cid, "again", now=1000 + 4 * 86400)
    assert c["interval"] == 0 and c["lapses"] == 1 and c["ease"] < 2.5


def test_flashcard_api_feeds_learner_model(cfg):
    from fastapi.testclient import TestClient

    from uniharness.server import create_app

    llm = FakeLLM([[{"type": "tool_use", "name": "add_flashcards", "input": {"cards": [{"front": "Q?", "back": "A", "concept": "poles"}]}}], [{"type": "text", "text": "done"}]])
    c = TestClient(create_app(cfg, lambda: llm))
    sid = c.post("/api/sessions").json()["state"]["id"]
    c.post(f"/api/sessions/{sid}/chat", data={"text": "/course Control"})
    c.post(f"/api/sessions/{sid}/chat", data={"text": "make flashcards"})
    d = c.get("/api/flashcards").json()
    assert d["stats"]["due"] == 1
    cid = d["cards"][0]["id"]
    assert c.post(f"/api/flashcards/{cid}/grade", json={"grade": "good"}).json()["card"]["reps"] == 1
    from uniharness.tools.learner import LearnerModel
    assert LearnerModel.shared(cfg.learner_path).course("control")["concepts"]["poles"]["reps"] == 1


def test_side_questions_stay_out_of_the_lesson(cfg):
    from fastapi.testclient import TestClient

    from uniharness.server import create_app

    llm = FakeLLM([[{"type": "text", "text": "lesson reply"}]])
    c = TestClient(create_app(cfg, lambda: llm))
    sid = c.post("/api/sessions").json()["state"]["id"]
    c.post(f"/api/sessions/{sid}/chat", data={"text": "teach me"})
    r = c.post(f"/api/sessions/{sid}/side", json={"question": "what's a pole again?"}).json()
    assert r["answer"] == "Fake summary" and r["side"][0]["q"] == "what's a pole again?"
    t = c.get(f"/api/sessions/{sid}").json()
    assert len(t["transcript"]) == 2 and t["state"]["side"][0]["a"] == "Fake summary"


def test_code_run_endpoint(cfg):
    from fastapi.testclient import TestClient

    from uniharness.server import create_app

    llm = FakeLLM([[{"type": "tool_use", "name": "ask_code", "input": {"prompt": "square", "tests": "def test_a():\n    assert sq(3) == 9\n"}}], [{"type": "text", "text": ""}]])
    c = TestClient(create_app(cfg, lambda: llm))
    sid = c.post("/api/sessions").json()["state"]["id"]
    c.post(f"/api/sessions/{sid}/chat", data={"text": "test me with code"})
    r = c.post(f"/api/sessions/{sid}/code/q1/run", json={"code": "def sq(x): return x*x"}).json()
    assert r["passed"] == 1 and r["total"] == 1
    llm.script = [[{"type": "text", "text": "Nice."}]]
    out = c.post(f"/api/sessions/{sid}/chat", data={"answer": json.dumps({"qid": "q1", "code": "def sq(x): return x*x", "run": r})}).text
    assert "Nice." in out
