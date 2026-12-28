"""The learner's list of mistakes: taken from their own answers, and never from a model's notes alone."""
import pytest
from fastapi.testclient import TestClient

from uniharness.config import Config
from uniharness.llm import FakeLLM
from uniharness.mistakes import listing
from uniharness.server import create_app
from uniharness.session import Session
from uniharness.tools.interaction_tools import grade_answer


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("UNIHARNESS_DATA", str(tmp_path / "data"))
    c = Config()
    c.ensure_dirs()
    return c


def q(qid, asked, **kw):
    return {"id": qid, "kind": "choice", "role": "check", "prompt": f"Question {qid}?", "node": None, "unit": "", "tolerance": None, "asked": asked,
            "options": [{"id": "a", "text": "2I"}, {"id": "b", "text": "4I"}], "correct": "b", **kw}


def turn(qid, sent, said, **noted):
    use = [{"type": "tool_use", "id": "t" + qid, "name": "record_learning", "input": noted}] if noted else []
    return [{"role": "user", "content": [{"type": "text", "text": f"[Answer to {qid}] {sent}"}, {"type": "text", "text": "[tutor-only] Auto-check: secret"}]},
            {"role": "assistant", "content": [*use, {"type": "text", "text": said}]}]


def lesson(cfg, questions, messages, **kw):
    s = Session(title="Waves", course="optics", questions={x["id"]: x for x in questions}, messages=messages, **kw)
    s.save(cfg.sessions_dir)
    return s


def test_a_mistake_shows_the_question_the_answer_and_where_it_happened(cfg):
    s = lesson(cfg, [q("q1", 1, answer={"choice": "a", "thinking": "they add"}), q("q2", 2, answer={"choice": "b"}), q("q3", 3, answer=None)],
               [*turn("q1", "a) 2I", "Fields add.", concept="Coherence", outcome="wrong", misconception="You added intensities."),
                {"role": "user", "content": [{"type": "text", "text": "ok, next"}]}, {"role": "assistant", "content": [{"type": "text", "text": "unrelated"}]},
                *turn("q2", "b) 4I", "Yes.", concept="Coherence", outcome="correct")])
    [m] = listing(cfg)
    assert (m["session"], m["qid"], m["course"], m["topic"]) == (s.id, "q1", "optics", "Coherence")
    assert (m["yours"], m["right"], m["reasoning"], m["why"]) == ("2I", "4I", "they add", "You added intensities.")
    assert m["tutor"] == "Fields add." and "secret" not in str(m)
    assert m["right_since"] and m["status"] == "open"


def test_free_answers_count_when_the_tutor_judged_them(cfg):
    free = {"kind": "free", "options": [], "correct": None}
    lesson(cfg, [q("q1", 1, **free, answer={"text": "because"}), q("q2", 2, **free, answer={"text": "hm"}),
                 q("q3", 3, kind="number", options=[], correct="17", answer={"number": "17,0"})],
           [*turn("q1", "because\nConfidence: 4/5", "No.", concept="X", outcome="partial"), *turn("q2", "hm", "Interesting."),
            *turn("q3", "17,0", "Right, a comma.", concept="X", outcome="correct")])
    assert [(m["qid"], m["yours"]) for m in listing(cfg)] == [("q1", "because")]  # q2 wasn't judged; the tutor accepted q3


def test_nothing_is_revealed_during_an_exam_and_new_answers_show_up(cfg):
    s = lesson(cfg, [q("q1", 1, answer={"choice": "a"})], turn("q1", "a) 2I", "x"), exam={"title": "Mock", "ends": 9e9})
    assert listing(cfg) == []
    s.exam["finished"] = True
    s.save(cfg.sessions_dir)
    assert len(listing(cfg)) == 1


def test_a_branch_does_not_mix_up_the_lesson_it_was_copied_from(cfg):
    copied = turn("q1", "a) 2I", "from the lesson", concept="Old", outcome="wrong")
    lesson(cfg, [q("q1", 1, answer={"choice": "a"})], [*copied, *turn("q1", "a) 2I", "from the branch", concept="New", outcome="wrong")], branch_from=2)
    [m] = listing(cfg)
    assert m["topic"] == "New" and m["tutor"] == "from the branch"


def test_the_learner_decides_what_is_sorted_out(cfg):
    s = lesson(cfg, [q("q1", 1, answer={"choice": "a"})], turn("q1", "a) 2I", "x"))
    api = TestClient(create_app(cfg, lambda: FakeLLM([])))
    url = f"/api/mistakes/{s.id}/q1"
    assert api.post(url, json={"status": "done"}).status_code == 200 and api.get("/api/mistakes").json()[0]["status"] == "done"
    assert api.post(url, json={"status": "open"}).status_code == 200 and api.get("/api/mistakes").json()[0]["status"] == "open"
    assert api.post(url, json={"status": "whatever"}).status_code == 400


def test_more_digits_than_the_rounded_answer_is_still_right():
    num = {"kind": "number", "correct": "41.8", "tolerance": 0.01}
    assert grade_answer(num, {"number": "41.8103"}) == "correct" and grade_answer(num, {"number": "41.9"}) == "incorrect"
    assert grade_answer({"kind": "number", "correct": "4", "tolerance": 0.01}, {"number": "3.6"}) == "incorrect"  # a whole number may be exact


def test_notes_the_tutor_wrote_for_itself_stay_out(cfg):
    lesson(cfg, [q("q1", 1, answer={"choice": "a"})], turn("q1", "a) 2I", "Fields add.", concept="C", outcome="wrong", misconception="Believes intensities add."))
    [m] = listing(cfg)
    assert m["why"] == "" and m["tutor"] == "Fields add."


def test_a_concept_shows_the_answers_behind_it(cfg):
    from uniharness.tools.learner import LearnerModel

    s = lesson(cfg, [q("q1", 1, answer={"choice": "a"}), q("q2", 2, answer={"choice": "b"}), q("q3", 3, answer={"choice": "a"})],
               [*turn("q1", "a) 2I", "x", concept="Wave Sum", outcome="wrong"), *turn("q2", "b) 4I", "x", concept="Wave Sum", outcome="correct"),
                *turn("q3", "a) 2I", "x", concept="Wave Sum", outcome="wrong")])
    LearnerModel.shared(cfg.learner_path).record("optics", "Wave Sum", "wrong")
    api = TestClient(create_app(cfg, lambda: FakeLLM([])))
    get = lambda: [(a["qid"], a["wrong"], a["again"]) for a in api.get("/api/memory/node/concept:wave-sum").json()["answers"]]
    assert get() == [("q3", True, True), ("q2", False, False), ("q1", True, False)]  # q1 was put right by q2
    api.post(f"/api/mistakes/{s.id}/q3", json={"status": "not_mine"})
    assert get() == [("q2", False, False), ("q1", True, False)]
