import time

import pytest

from uniharness.agent import Agent
from uniharness.config import Config
from uniharness.llm import FakeLLM
from uniharness.tools.study_tools import parse_due, work_plan


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("UNIHARNESS_DATA", str(tmp_path / "data"))
    c = Config()
    c.ensure_dirs()
    return c


def chat(a, text, answer=None):
    return list(a.send(text, None, answer))


def test_work_plan_spreads_and_keeps_check_day():
    now = time.time()
    probs = [{"n": str(i), "est_min": 40} for i in range(1, 6)]
    plan = work_plan(probs, now + 5 * 86400, now)
    assert plan[-1].get("check") and sum(len(d["problems"]) for d in plan) == 5
    assert all(d["minutes"] <= 80 for d in plan if not d.get("check"))
    assert [p for d in plan for p in d["problems"]] == ["1", "2", "3", "4", "5"]
    assert parse_due("2026-12-20") and parse_due("20/12/2026 10:00")
    with pytest.raises(ValueError):
        parse_due("next friday")


def test_homework_flow_and_deadline_link(cfg):
    llm = FakeLLM([[{"type": "tool_use", "name": "homework_setup", "input": {
        "title": "HW 3: Fourier", "due": time.strftime("%Y-%m-%d", time.localtime(time.time() + 4 * 86400)),
        "problems": [{"n": "1", "title": "Series of a square wave", "est_min": 30, "concepts": ["fourier series"]},
                     {"n": "2", "title": "Parseval", "est_min": 25}]}}],
        [{"type": "text", "text": "Start with problem 1?"}],
        [{"type": "tool_use", "name": "homework_update", "input": {"homework_id": "hw-hw-3-fourier", "problem": "1", "status": "done"}},
         {"type": "tool_use", "name": "homework_update", "input": {"homework_id": "hw-hw-3-fourier", "problem": "2", "status": "verified"}}],
        [{"type": "text", "text": "All done!"}]])
    a = Agent(cfg, llm)
    chat(a, "/course Signals")
    evs = chat(a, "/homework")
    cards = [e for e in evs if e.get("type") == "tool_end" and e.get("card")]
    assert cards and "HW 3: Fourier" in cards[0]["card"] and "check everything" in cards[0]["card"]
    st = a._state_event()["state"]
    assert st["homework"][0]["total"] == 2 and st["deadlines"][0]["homework"] == "hw-hw-3-fourier"
    assert "Upcoming deadlines" in llm.calls[-1]["system"][1]["text"]
    chat(a, "done both")
    st = a._state_event()["state"]
    assert st["homework"] == [] and st["deadlines"] == []


def test_mock_exam_collects_silently_then_grades(cfg):
    llm = FakeLLM([
        [{"type": "tool_use", "name": "mock_exam_start", "input": {"minutes": 30, "title": "Midterm rehearsal", "questions": 2}},
         {"type": "tool_use", "name": "ask_question", "input": {"prompt": "**Q1 (50 pts)** Is $e^{-t}u(t)$ BIBO stable?", "kind": "choice",
                                                             "options": [{"id": "A", "text": "yes"}, {"id": "B", "text": "no"}], "correct": "A"}},
         {"type": "tool_use", "name": "ask_question", "input": {"prompt": "**Q2 (50 pts)** Pole of 1/(s+2)?", "kind": "number", "correct": -2}}],
        [{"type": "text", "text": "Good luck!"}],
        [{"type": "text", "text": "Score: 50/100."}]])
    a = Agent(cfg, llm)
    chat(a, "/course Signals")
    chat(a, "/mock")
    assert a.exam_active() and a._state_event()["state"]["exam"]["minutes"] == 30
    n_calls = len(llm.calls)
    evs = chat(a, "", {"qid": "q1", "choice": "A"})
    assert len(llm.calls) == n_calls  # no tutor turn during the exam
    assert any(e.get("type") == "answered" and e.get("exam") and e.get("verdict") is None for e in evs)
    assert "verdict" not in a._public_question({"id": "q1"})
    chat(a, "", {"qid": "q2", "number": "2"})
    chat(a, "/finish")
    last = llm.calls[-1]["messages"][-1]["content"]
    text = " ".join(b.get("text", "") for b in last) if isinstance(last, list) else last
    assert "[Exam submitted]" in text and "2/2 questions answered" in text and "Auto-check: correct" in text and "Auto-check: incorrect" in text
    assert not a.exam_active() and a._public_question({"id": "q1"})["verdict"] == "correct"
