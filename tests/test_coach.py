"""The next teaching move is worked out from the learner's answers, the same way every time."""
import pytest

from uniharness.coach import next_move
from uniharness.plan import build_plan, focus
from uniharness.session import Session
from uniharness.tools.learner import LearnerModel


@pytest.fixture
def L(tmp_path):
    return LearnerModel(tmp_path / "learner.json")


def lesson():
    s = Session(course="optics")
    s.plan = build_plan("Lenses", "", [{"id": "wave", "title": "Waves", "concept": "Waves"}, {"id": "snell", "title": "Snell's law", "concept": "Snell"},
                                       {"id": "lens", "title": "Lenses", "concept": "Lens", "kind": "goal"}],
                        [{"from": "wave", "to": "snell"}, {"from": "snell", "to": "lens"}])
    s.plan["confirmed"] = True
    return s


def master(s, node):
    for proof in ("recall", "explain", "hard"):
        focus(s.plan, node, proof, outcome="correct")


def answer(s, verdict=None, node="snell", role="check"):
    s.questions["q1"] = {"id": "q1", "node": node, "role": role, "verdict": verdict}
    s.messages = [{"role": "user", "content": [{"type": "text", "text": "[Answer to q1] 42"}]}]


def test_a_miss_goes_to_its_likeliest_cause(L):
    s = lesson()
    focus(s.plan, "wave", outcome="correct"), focus(s.plan, "snell", outcome="wrong")
    assert "exact point" in next_move(s, L)
    focus(s.plan, "snell", outcome="wrong")
    assert "another route" in next_move(s, L)
    L.record("optics", "Snell", "wrong", misconception="You swapped n1 and n2.")
    assert "You swapped n1 and n2." in next_move(s, L)
    L.record("optics", "Waves", "wrong")
    assert "go back there" in next_move(s, L) and "“Waves”" in next_move(s, L)


def test_a_landed_step_leads_on(L):
    s = lesson()
    focus(s.plan, "wave", outcome="correct")
    assert "blank box" in next_move(s, L)  # one right answer isn't mastery: what's missing comes first
    focus(s.plan, "wave", "recall", outcome="correct")
    assert "own words" in next_move(s, L)
    focus(s.plan, "wave", "explain", outcome="correct")
    assert "role hard" in next_move(s, L, "engineering") and "role say" in next_move(s, L, "language") and "tell them honestly" in next_move(s, L)
    master(s, "wave")
    assert "go on to “Snell's law”" in next_move(s, L)
    for _ in range(6):
        L.record("optics", "Snell", "correct")
    assert "no re-teaching" in next_move(s, L)
    master(s, "snell"), master(s, "lens")
    s.plan["completed"] = False
    assert "haven't seen" in next_move(s, L)
    s.plan["unit"] = "optics-1"
    assert "unit check" in next_move(s, L)
    s.plan["completed"] = True
    assert "reached the goal" in next_move(s, L)


def test_the_answer_that_just_came_in_counts(L):
    s = lesson()
    focus(s.plan, "wave", outcome="correct"), focus(s.plan, "snell")
    answer(s, "incorrect")
    assert next_move(s, L).startswith("Don't move on")
    answer(s, "correct")
    assert "Stay on “Snell's law”" in next_move(s, L)
    master(s, "snell")
    s.plan["visits"]["snell"]["proofs"].remove("explain")
    answer(s, "correct", role="explain")  # the proof they just gave counts before the tutor records it
    assert "go on to “Lenses”" in next_move(s, L)
    answer(s)  # nobody has judged it yet
    assert "If it's right" in next_move(s, L) and "If not" in next_move(s, L)
    answer(s, "incorrect", role="predict")
    assert "isn't a mistake" in next_move(s, L)


def test_it_stays_out_of_the_way(L):
    s = lesson()
    focus(s.plan, "wave", outcome="wrong")
    for k, v in (("phase", "probe"), ("exam", {"finished": False}), ("parent", "x")):
        s2 = lesson()
        focus(s2.plan, "wave", outcome="wrong")
        setattr(s2, k, v)
        assert next_move(s2, L) == ""
    assert next_move(Session(course="optics"), L) == ""


def test_due_reviews_open_a_new_chat(L):
    L.record("optics", "Snell", "correct", now=1_700_000_000)
    s = Session(course="optics")
    s.messages = [{"role": "user", "content": [{"type": "text", "text": "hi"}]}]
    assert "“Snell” is due for review" in next_move(s, L)
    s.messages *= 3
    assert next_move(s, L) == ""
