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
    assert c["kind"] == "start" and c["prompt"] == INTRO and [w["id"] for w in c["ways"]] == ["check", "overview"]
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
    llm = FakeLLM([START, say(""), use("ask_question", prompt="Why?", kind="free", role="probe", about="x"), say(""),
                   say("Partly right.") + use("ask_question", **FULL), say("")])
    a = Agent(cfg, llm)
    list(a.send("/teach lenses"))
    list(a.send("", answer={"qid": "q1", "way": "overview"}))
    assert "short overview first" in str(a.session.messages)
    list(a.send("", answer={"qid": "q2", "text": "they bend"}))
    assert "right, partly right or wrong" in str(a.session.messages)


PLAN = use("plan_init", goal="Lenses", nodes=[{"id": "ray", "title": "rays"}, {"id": "img", "title": "image", "kind": "goal"}], edges=[{"from": "ray", "to": "img"}])
DONE = use("probe_done", goal="Lenses", strands=[{"concept": "image", "level": "gap"}], start_from="rays")
CHECK = use("ask_question", prompt="Why?", kind="free", role="check")


def test_no_plan_without_answers_and_no_teaching_without_a_plan(cfg):
    llm = FakeLLM([DONE, START, say(""), DONE, use("ask_question", **FULL), say(""), DONE, use("ask_question", **FULL), say(""),
                   DONE, CHECK, PLAN, say("OK?")])
    a = Agent(cfg, llm)
    assert len(refused(a.send("/teach lenses"))) == 1  # not a single question asked
    assert len(refused(a.send("", answer={"qid": "q1", "way": "teach"}))) == 1  # an old card's "skip" still means the check
    assert len(refused(a.send("", answer={"qid": "q2", "choice": "a"}))) == 1  # one isn't enough
    evs = list(a.send("I don't know, just start"))  # typed instead of using the card: it counts, so nobody gets stuck
    assert len(refused(evs)) == 1  # a teaching question before the map
    assert a.session.phase == "teach" and a.session.plan and not a.session.plan["confirmed"]
    assert a._phase_block("plan_focus", {"node": "ray"})  # and the map waits for their yes


@pytest.mark.parametrize("modes", [["anatomy", "intuition", "practice", "grill-me"], ["grill-me", "intuition"], ["code-training"], ["teach-and-grill"], ["practice"], ["grill-me"], ["feynman"]])
def test_every_learning_mode_starts_with_the_check(cfg, modes):
    a = Agent(cfg, FakeLLM([]))
    a.choose_skills(modes)
    assert a.session.phase == "probe" and "plan_init" in a.tools
    a.session.phase, a.session.assessment = "teach", {"goal": "g"}
    a.choose_skills(["intuition", "practice"])  # another way of teaching the same lesson
    assert a.session.phase == "teach" and "HOW THE MODE FITS" in a.system_prompt()[1]["text"]


def test_given_work_needs_no_check(cfg):
    a = Agent(cfg, FakeLLM([]))
    for modes in (["homework", "intuition"], ["presentation", "anatomy"], []):
        a.choose_skills(modes)
        assert a.session.phase is None


def test_a_plain_chat_is_checked_too(cfg):
    a = Agent(cfg, FakeLLM([say("Hi")] * 9))
    list(a.send("what is the speed of light?"))
    assert a.session.phase is None  # a quick question gets an answer
    assert "begin_probe" in a._phase_block("ask_question", {"role": "check"}) and a._phase_block("ask_question", {"role": "review"}) is None
    list(a.send("I want to learn optics"))
    assert a.session.phase == "probe"
    b = Agent(cfg, FakeLLM([say("שלום")]))
    list(b.send("תלמד אותי אופטיקה"))
    assert b.session.phase == "probe"


def test_a_lesson_from_before_this_rule_gets_its_check(cfg):
    a = Agent(cfg, FakeLLM([START, say("")]))
    a.session.skill, a.session.extras = "anatomy", ["intuition", "practice"]
    a.session.settle_modes(a.skills())
    assert "begin_probe" in a._phase_block("ask_question", {"role": "check"})


def test_a_new_topic_gets_its_own_map_to_approve(cfg):
    from uniharness.plan import build_plan
    a = Agent(cfg, FakeLLM([START, say(""), use("ask_question", **FULL), say(""), use("ask_question", **FULL), say(""), DONE, PLAN, say("OK?")]))
    a.session.plan = {**build_plan("old", "", [{"id": "x", "title": "x", "kind": "goal"}, {"id": "y", "title": "y"}], [{"from": "y", "to": "x"}]), "confirmed": True}
    list(a.send("/teach lenses")); list(a.send("", answer={"qid": "q1", "way": "check"}))
    list(a.send("", answer={"qid": "q2", "choice": "a"})); list(a.send("", answer={"qid": "q3", "choice": "b"}))
    assert a.session.plan["goal"] == "Lenses" and not a.session.plan["confirmed"]


def test_anatomy_helps_and_never_leads(cfg):
    a = Agent(cfg, FakeLLM([START, say("")]))
    a.choose_skills(["anatomy", "teach-me", "practice"])
    assert a.session.skill == "teach-me" and a.session.extras == ["practice", "anatomy"] and "figure_show" in a.tools
    a.choose_skills(["anatomy"])
    assert a.session.skill is None and a.session.extras == ["anatomy"] and "This mode never leads" in a.system_prompt()[1]["text"]
    b = Agent(cfg, FakeLLM([say("Here it is.")]))
    b.choose_skills(["teach-me"])
    b.session.phase, b.session.assessment = "teach", {"goal": "g"}
    list(b.send("/anatomy a lock"))  # a picture now; the lesson stays where it is
    assert b.session.skill == "teach-me" and b.session.phase == "teach" and "a lock" in str(b.session.messages)


def test_a_question_in_plain_text_gets_a_box(cfg):
    ask = "A gene has 5 editing sites.\n\n**How many versions can it make?**"
    a = Agent(cfg, FakeLLM([say(ask), say("Right."), say("Done.\n\nWant to go on?"), use("ask_question", prompt="Why does it double?", kind="free", role="review"), say("What do you think, why?")]))
    q = card(a.send("go on"))
    assert q["in_text"] and q["prompt"] == "**How many versions can it make?**"
    shown = [p for m in a.transcript() if m["role"] == "assistant" for p in m["parts"] if p.get("question")]
    assert [p["question"]["id"] for p in shown] == [q["id"]]  # still there after a reload
    list(a.send("", answer={"qid": q["id"], "text": "32"}))
    assert "[Answer to q1] 32" in str(a.session.messages)
    assert not [e for e in a.send("ok") if e.get("question")]  # an offer isn't a question to answer
    assert len([e for e in a.send("ok") if e.get("question")]) == 1  # one box, not two


def test_a_missed_step_asks_for_its_picture_once(cfg):
    from uniharness.coach import picture_move
    from uniharness.plan import build_plan
    s = Agent(cfg, FakeLLM([])).session
    s.plan = {**build_plan("g", "", [{"id": "a", "title": "switches"}, {"id": "g", "title": "goal", "kind": "goal"}], [{"from": "a", "to": "g"}]), "confirmed": True, "current": "a"}
    s.questions["q1"] = {"id": "q1", "role": "check", "verdict": "incorrect"}
    s.messages.append({"role": "user", "content": [{"type": "text", "text": "[Answer to q1] 3"}]})
    assert picture_move(s) == ""  # anatomy isn't on
    s.extras = ["anatomy"]
    assert "build one now" in picture_move(s)
    a = Agent(cfg, FakeLLM([]), s)
    s.messages += [{"role": "assistant", "content": [{"type": "tool_use", "id": "t", "name": "plan_focus", "input": {}}]},
                   {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t", "content": "ok"}]}]  # in the middle of its reply
    assert "anatomy machine" in a._phase_block("ask_question", {"role": "check"}) and a._phase_block("ask_question", {"role": "check"}) is None
    s.pictures.clear()
    demo = a.all_tools["show_demo"]
    assert a._run_tool(demo, {"input": {"html": "x" * 300_001}}).is_error
    assert not s.pictures
    assert a._run_tool(demo, {"input": {"html": "<input type=range>"}}).demo
    assert a._phase_block("ask_question", {"role": "check"}) is None
    assert picture_move(s) == ""


@pytest.mark.parametrize("text", ["Spanish", "explain entropy", "help me with thermodynamics", "I'm studying linear algebra", "let's do calculus", "I have an exam on optics next week",
                                  "why is the sky blue and how does scattering work", "תסביר לי אנטרופיה", "אני לומד אלגברה", "בוא נעבור על נגזרות"])
def test_no_mode_still_gets_a_plan(cfg, text):
    a = Agent(cfg, FakeLLM([START, say("")]))
    evs = list(a.send(text))
    assert card(evs)["kind"] == "start" and a.session.phase == "probe" and "plan_init" in a.tools


@pytest.mark.parametrize("text", ["hi", "thanks!", "ok", "hmm", "6 times 7?", "6*7", "when was Newton born?", "how many bones are there in a hand?", "check my homework", "summarize this text", "and now?",
                                  "שלום", "תודה רבה", "מתי נולד ניוטון?", "תעזור לי עם שיעורי בית"])
def test_what_plainly_is_no_lesson_gets_an_answer(cfg, text):
    a = Agent(cfg, FakeLLM([say("Sure.")]))
    list(a.send(text))
    assert a.session.phase is None and len(a.llm.calls) == 1


def test_the_tutor_can_answer_directly_and_the_next_topic_is_a_lesson(cfg):
    a = Agent(cfg, FakeLLM([use("not_a_lesson", why="personal"), say("I'm sorry to hear that."), START, say("")]))
    list(a.send("my dog died this morning"))
    assert a.session.phase is None and len(a.llm.calls) == 2  # no reminder afterwards
    list(a.send("photosynthesis"))
    assert a.session.phase == "probe" and a.session.start_card
    b = Agent(cfg, FakeLLM([use("not_a_lesson", why="x"), START, say("")]))
    assert len(refused(b.send("/teach optics"))) == 1  # not in a lesson mode they chose


LESSON = say("Entropy counts the ways a state can come about. " * 20)


def test_teaching_in_plain_text_is_sent_back_to_the_plan(cfg):
    a = Agent(cfg, FakeLLM([LESSON, START, say("")]))
    evs = list(a.send("/teach entropy"))
    assert card(evs)["kind"] == "start" and "has no plan yet" in str(a.session.messages)
    assert "has no plan yet" not in str(a.transcript())  # the learner never sees the note
    b = Agent(cfg, FakeLLM([LESSON, LESSON, LESSON]))
    list(b.send("/teach entropy"))
    assert len(b.llm.calls) == 2  # reminded once per message, never in circles
    c = Agent(cfg, FakeLLM([LESSON, START, say("")]))
    assert card(c.send("what is the entropy of a gas?"))["kind"] == "start"  # looked like a quick question, got a lecture


def test_after_the_check_the_map_is_drawn(cfg):
    a = Agent(cfg, FakeLLM([START, say(""), use("ask_question", **FULL), say(""), use("ask_question", **FULL), say(""), DONE, LESSON, PLAN, say("OK?")]))
    list(a.send("lenses"))
    list(a.send("", answer={"qid": "q1", "way": "check"}))
    list(a.send("", answer={"qid": "q2", "choice": "a"}))
    list(a.send("", answer={"qid": "q3", "choice": "b"}))
    assert a.session.plan["goal"] == "Lenses" and "there is no map yet" in str(a.session.messages)


def test_a_mode_without_a_topic_may_ask_for_one(cfg):
    a = Agent(cfg, FakeLLM([say("What would you like to learn?")]))
    list(a.send("/teach"))
    assert len(a.llm.calls) == 1
