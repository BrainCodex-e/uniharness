"""Units in memory, and reviews across units: what opens a session, what a unit check mixes in, and a slip taking "mastered" back."""
import time

import pytest

from uniharness import coursemap as CM
from uniharness import reviews as R
from uniharness.agent import Agent
from uniharness.coach import next_move
from uniharness.config import Config
from uniharness.llm import FakeLLM
from uniharness.plan import build_plan, focus
from uniharness.session import Session

DAY = 86400
SAY = [{"type": "text", "text": "ok"}]
UNITS = [
    {"id": "sounds", "title": "Sounds", "goal": "Read any word aloud", "concepts": ["pronunciation", "stress"]},
    {"id": "greet", "title": "Greetings", "goal": "Greet people", "concepts": ["greetings"], "prereqs": ["sounds"]},
    {"id": "cafe", "title": "Café and food", "goal": "Order in a café", "concepts": ["ordering"], "prereqs": ["greet"]},
    {"id": "past", "title": "Past tense", "goal": "Tell a story", "concepts": ["preterite"], "prereqs": ["cafe"]},
]


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("UNIHARNESS_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("UNIHARNESS_MODELS", str(tmp_path / "models"))
    c = Config()
    c.ensure_dirs()
    return c


def master(plan, node):
    for p in ("recall", "explain", "say"):
        focus(plan, node, p, outcome="correct", proof=p, kind="language")


@pytest.fixture
def world(cfg):
    """Spanish: sounds and greetings mastered and overdue, café under way (and also overdue), past tense only planned."""
    a = Agent(cfg, FakeLLM([]))
    a.materials.create("Spanish")
    a.materials.set_kind("spanish", "language")
    c, old = a.learner.course("spanish"), time.time() - 40 * DAY
    m = c["course_map"] = CM.build_map("Talk", UNITS)
    for uid, concepts in (("sounds", ["pronunciation", "stress"]), ("greet", ["greetings"])):
        u = CM.start(m, uid)
        u["plan"] = build_plan(u["goal"], "", [{"id": x, "title": x.title(), "concept": x} for x in concepts],
                               [{"from": a_, "to": b} for a_, b in zip(concepts, concepts[1:])])
        for x in concepts:
            master(u["plan"], x)
            a.learner.record("spanish", x, "correct", now=old, proof="recall")
        CM.finish(m, uid, {x: "mastered" for x in concepts}, f"Learned {uid} through songs.", "language")
    CM.start(m, "cafe")
    a.learner.record("spanish", "ordering", "wrong", now=old)
    a.learner.save()
    return a


def said(s, *texts):
    s.messages += [{"role": "user", "content": [{"type": "text", "text": t}]} for t in texts]
    return s


def status(a, uid):
    m = a.learner.course("spanish")["course_map"]
    return CM.unit_status(m, CM.unit(m, uid))


# ---------------------------------------------------------------- reviews
def test_a_session_opens_with_earlier_units_mixed(world):
    a, s = world, said(Session(course="spanish"), "hi")
    names = R.opening(s, a.learner)
    assert names[-1] == "ordering"  # the unit under way comes last, though it's the weakest
    assert "greetings" in names[:2] and len(names) == 4  # a different unit each time, not all of Sounds first
    move = next_move(s, a.learner, "language")
    assert "open with 2-4 of them" in move and "blank box" in move and "go straight on" in move
    # answered ones drop off, right or wrong, and it ends
    s.questions["q1"] = {"id": "q1", "role": "review", "node": None}
    a.learner.record("spanish", names[0], "wrong", session=s.id)
    said(s, "[Answer to q1] x")
    left = R.opening(s, a.learner)
    assert names[0] not in left and len(left) == 3 and "Due for review" in next_move(s, a.learner, "language")
    said(s, *"abcde")
    assert R.opening(s, a.learner) == []


def test_it_is_not_repeated_or_forced(world):
    a, s = world, said(Session(course="spanish"), "hi", "just explain this")
    assert next_move(s, a.learner) == ""  # they passed it over
    for k, v in (("phase", "probe"), ("parent", "x"), ("assessment", {"goal": "g"}), ("skill", "homework")):
        s = said(Session(course="spanish"), "hi")
        setattr(s, k, v)
        assert next_move(s, a.learner) == "", k
    s = said(Session(course="spanish", skill="teach-me"), "hi")
    assert "Due for review" in next_move(s, a.learner, lesson=True)


def test_an_answer_on_the_current_step_is_not_interrupted(world):
    a, s = world, said(Session(course="spanish"), "[Answer to q1] y")
    s.plan = build_plan("g", "", [{"id": "x", "title": "X", "concept": "ordering"}], [])
    s.plan["confirmed"], s.plan["current"] = True, "x"
    s.questions["q1"] = {"id": "q1", "role": "check", "node": "x", "verdict": "incorrect"}
    assert next_move(s, a.learner).startswith("Don't move on")


def test_the_reviews_come_first_when_a_unit_is_opened(world, cfg):
    a = Agent(cfg, FakeLLM([[{"type": "tool_use", "name": "unit_start", "input": {"unit": "cafe"}}], SAY]))
    CM.unit(a.learner.course("spanish")["course_map"], "cafe")["plan"] = {**build_plan("g", "", [{"id": "x", "title": "X", "concept": "ordering"}], []), "unit": "cafe"}
    list(a.send("/course Spanish"))
    list(a.send("continue"))
    out = str(a.session.messages)
    assert "Due for review" in out and "where you stopped" in out


def test_the_unit_check_names_a_question_from_before(world):
    a = world
    a.learner.course("spanish")["concepts"]["greetings"]["next_review"] = 1
    text = R.check_text(a.learner.course("spanish"), a.learner)
    assert "“greetings” from the earlier unit “Greetings”" in text
    assert "earlier unit" not in R.check_text({"concepts": {}, "course_map": CM.build_map("g", UNITS)}, a.learner)


def test_a_wrong_review_takes_mastered_back_and_showing_it_again_returns_it(world):
    a = world
    assert status(a, "sounds") == "mastered"
    a.learner.record("spanish", "stress", "wrong", proof="recall")
    assert status(a, "sounds") == "learned" and status(a, "greet") == "mastered"
    assert CM.unit(a.learner.course("spanish")["course_map"], "sounds")["levels"]["stress"] == "explains"
    a.learner.record("spanish", "stress", "partial", proof="recall")
    a.learner.record("spanish", "stress", "correct", proof="recall")
    assert status(a, "sounds") == "learned"  # brought back, but not used again yet
    a.learner.record("spanish", "stress", "correct", proof="say")
    assert status(a, "sounds") == "mastered"


def test_a_concept_no_step_carries_counts_too(world):
    a = world
    u = CM.unit(a.learner.course("spanish")["course_map"], "greet")
    u["concepts"].append("formal address")
    a.learner.record("spanish", "formal address", "wrong")
    assert status(a, "greet") == "learned"
    a.learner.record("spanish", "formal address", "correct", proof="choice")
    assert status(a, "greet") == "learned"  # a pick proves nothing
    a.learner.record("spanish", "formal address", "correct", proof="recall")
    assert status(a, "greet") == "mastered"


# ---------------------------------------------------------------- memory
def test_started_units_are_memories_and_planned_ones_are_not(world):
    m = world.memory.ensure()
    units = {n for n in m.nodes if n.startswith("unit:")}
    assert units == {"unit:spanish:sounds", "unit:spanish:greet", "unit:spanish:cafe"}
    e = set(m.edges)
    assert ("unit:spanish:sounds", "concept:stress", "contains") in e and ("unit:spanish:sounds", "unit:spanish:greet", "before") in e
    assert m.home["unit:spanish:cafe"] == {"spanish"}
    assert "concept:preterite" not in m.nodes


def test_a_finished_unit_is_remembered_by_its_summary(world):
    note = world.memory.context_for("greetings: how do I greet people", "spanish", step=[""])
    assert "Greetings (mastered): Learned greet through songs." in note
    assert "Order in a café" not in world.memory.context_for("order in a café", "spanish", step=[""])  # not finished: the course map has it
    m = world.learner.course("spanish")["course_map"]
    CM.finish(m, "cafe", {"x": "recalls"})
    assert "x (recalls)" in CM.unit(m, "cafe")["summary"]  # the tutor gave none
    again = CM.build_map("", UNITS, m, "why")
    assert CM.unit(again, "greet")["summary"] == "Learned greet through songs."


def test_the_current_unit_leans_the_search_without_deciding_it(world):
    a = world
    a.brain.merge({"propositions": [
        {"key": "a", "statement": "Polite requests in a shop use quisiera.", "kind": "fact", "concepts": ["greetings"]},
        {"key": "b", "statement": "Polite requests in a café use quisiera.", "kind": "fact", "concepts": ["ordering"]}]}, "spanish", {"type": "session", "ref": "x"})
    a.brain.save()
    m = a.memory.ensure()

    def facts(q):
        s = m.seeds(q, "spanish")
        return [m.nodes[n]["label"] for n in sorted(s, key=s.get, reverse=True) if n.startswith("fact:")]

    assert "café" in facts("polite requests quisiera")[0] and len(facts("polite requests quisiera")) == 2
    assert max(m.seeds("polite requests", "spanish").values()) == 1


def test_no_note_when_a_connected_subject_only_matches_weakly(cfg):
    a = Agent(cfg, FakeLLM([]))
    for n in ("Guitar", "Optics"):
        a.materials.create(n)
    a.brain.merge({"propositions": [{"key": "a", "statement": "A standing wave has nodes where the string stays still.", "kind": "fact", "concepts": ["standing waves"]}]},
                  "optics", {"type": "session", "ref": "x"})
    a.brain.link_courses("guitar", "optics", "strings are waves")
    a.brain.save()
    assert a.memory.context_for("how do I string a chord", "guitar", step=[""]) == ""
    assert "standing wave" in a.memory.context_for("where are the nodes of a standing wave", "guitar", step=[""])
    assert a.memory.context_for("how do I string a chord", "guitar") != ""  # brain_search still looks
