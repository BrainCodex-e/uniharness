"""How a new topic starts: the start card, an explanation above each question, and what was right or wrong after it."""
import pytest

from uniharness.agent import Agent
from uniharness.config import Config
from uniharness.llm import FakeLLM
from uniharness.older import _asked


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("UNIHARNESS_DATA", str(tmp_path / "data"))
    c = Config()
    c.ensure_dirs()
    return c


def use(name, **kw): return [{"type": "tool_use", "name": name, "input": kw}]
def say(t): return [{"type": "text", "text": t}]


INTRO = "Lenses bend light so that rays from one point meet again. That's how cameras and eyes make pictures."
START = use("begin_probe", goal="Lenses", intro=INTRO, focus_options=["Draw the rays", "Solve exam questions"])
Q = {"prompt": "Where does the image form?", "kind": "choice", "role": "probe", "correct": "b",
     "options": [{"id": "a", "text": "At the lens"}, {"id": "b", "text": "Behind the lens"}]}
FULL = {**Q, "about": "f is the focal length.", "explain": "The rays meet there."}


def refused(evs): return [e for e in evs if e["type"] == "tool_end" and not e["ok"]]
def card(evs): return next(e["question"] for e in evs if e["type"] == "tool_end" and e.get("question"))
def told(llm): return " ".join(b.get("text", "") for b in llm.calls[-1]["messages"][-1]["content"])


def test_intro_and_menu_come_before_any_question(cfg):
    llm = FakeLLM([use("ask_question", **FULL), use("begin_probe", goal="Lenses"), START, use("ask_question", **FULL), say("Pick one."),
                   use("ask_question", **Q), use("ask_question", **{**Q, "about": "x"}), use("ask_question", **FULL), say("")])
    a = Agent(cfg, llm)
    evs = list(a.send("/teach lenses"))
    assert len(refused(evs)) == 3  # no start card yet; a card without an intro; a question before they chose
    c = card(evs)
    assert c["kind"] == "start" and c["prompt"] == INTRO and [w["id"] for w in c["ways"]] == ["check", "overview", "teach"]
    evs = list(a.send("", answer={"qid": c["id"], "way": "check", "focus": ["a"], "text": "for my exam"}))
    sent = str(a.session.messages)
    assert "Quick check first." in sent and "Draw the rays" in sent and "for my exam" in sent and a.session.phase == "probe"
    assert len(refused(evs)) == 2  # no explanation above it; no reason to show after it
    q = card(evs)
    assert q["about"] == "f is the focal length." and "explain" not in q and "correct" not in q  # nothing given away
    assert "for my exam" in " ".join(_asked(a.session, len(a.session.messages)))  # kept when a long chat is shortened


def test_the_card_says_what_was_right_and_wrong(cfg):
    done = use("probe_done", goal="Lenses", strands=[{"concept": "image", "level": "gap", "evidence": "put it at the lens"}], start_from="rays")
    llm = FakeLLM([START, say(""), use("ask_question", **FULL), say(""), use("ask_question", **{**FULL, "prompt": "And now?"}), say(""), done, say("Plan next.")])
    a = Agent(cfg, llm)
    list(a.send("/teach lenses"))
    list(a.send("", answer={"qid": "q1", "way": "check"}))
    evs = list(a.send("", answer={"qid": "q2", "choice": "a"}))
    r = next(e for e in evs if e["type"] == "answered")
    assert r["verdict"] == "incorrect" and r["feedback"] == {"right": "b) Behind the lens", "why": "The rays meet there."}
    evs = list(a.send("", answer={"qid": "q3", "choice": "b"}))
    summary = next(e["card"] for e in evs if e["type"] == "tool_end" and e.get("card"))
    assert "✗ **1.** At the lens → b) Behind the lens" in summary and "✓ **2.** Behind the lens" in summary


def test_a_free_answer_gets_a_plain_verdict_from_the_tutor(cfg):
    llm = FakeLLM([START, say(""), use("ask_question", prompt="Why?", kind="free", role="probe", about="x"), say(""), say("Partly right.")])
    a = Agent(cfg, llm)
    list(a.send("/teach lenses"))
    list(a.send("", answer={"qid": "q1", "way": "overview"}))
    assert "short overview first" in str(a.session.messages)
    list(a.send("", answer={"qid": "q2", "text": "they bend"}))
    assert "right, partly right or wrong" in told(llm)


def test_no_questions_goes_straight_to_the_plan(cfg):
    llm = FakeLLM([START, say(""), say("Here's the plan.")])
    a = Agent(cfg, llm)
    list(a.send("/teach lenses"))
    list(a.send("", answer={"qid": "q1", "way": "teach"}))
    assert a.session.phase == "teach" and "plan_init" in told(llm) and a._phase_block("plan_init", {}) is None
