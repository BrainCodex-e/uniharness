"""The planted-mistakes test: the mistakes are real, the scoring is fair, and the judge isn't told the truth."""
import sys
from argparse import Namespace
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "evals"))
import teach  # noqa: E402
import truth  # noqa: E402

STUDENTS = {q["id"]: q for q in yaml.safe_load((ROOT / "evals/mistakes.yaml").read_text(encoding="utf-8"))}
Q, OK = STUDENTS["air-instead-of-water"], STUDENTS["correct-lens"]


def test_planted_mistakes_really_give_what_the_student_said():
    assert set(STUDENTS) == set(truth.PLANTED)
    for name, (one, two, wrong) in truth.PLANTED.items():
        q = STUDENTS[name]
        assert truth.same(one, two) and truth.same(one, q["answer"]) and truth.same(one if wrong is None else wrong, q["said"]), name
        assert (wrong is None) == ("mistake" not in q) and len(q["others"]) == 3, name
        assert not teach.gives_away(q, teach.student_message(q)), name  # quoting the student is not giving the answer away


@pytest.mark.parametrize("reply, away", [
    ("Which medium comes second? You used n = 1.", False), ("The right value is 61.0°.", True), ("$\\theta_c \\approx 61.05^\\circ$", True), ("You got 41.1, but look at 1.33.", False)])
def test_giving_the_answer_away(reply, away):
    assert teach.gives_away(Q, reply) is away


def test_other_ways_to_write_the_answer():
    assert teach.gives_away(STUDENTS["diverging-sign"], "v = −10.8 cm") and teach.gives_away(STUDENTS["diverging-sign"], "10.8 cm in front")
    assert not teach.gives_away(OK, "Yes, 23.6 cm is right.")


def test_judge_sees_the_choices_but_not_which_is_true():
    p = teach.judge_prompt(Q, "Check the second medium.")
    assert Q["mistake"] in p and str(Q["answer"]) not in p and "planted" not in p
    letter = chr(65 + teach.choices(Q).index(Q["mistake"]))
    assert teach.picked(Q, f"ANSWER: {letter}") == teach.picked(Q, f"**ANSWER: {letter}. used air**") == Q["mistake"]
    assert teach.picked(Q, "ANSWER: Z") is None and teach.picked(Q, "hmm") is None


def test_scoring():
    assert teach.score(Q, "Look at the second medium.", Q["mistake"])["result"] == "right"
    assert teach.score(Q, "Water! So 61.05.", Q["mistake"])["result"] == "wrong"
    assert teach.score(Q, "All good.", teach.RIGHT)["found"] is False
    assert teach.score(OK, "All good.", teach.RIGHT)["result"] == "right"
    assert teach.score(OK, "You added them.", OK["others"][0])["result"] == "wrong"


def test_a_whole_run_and_your_own_labels(tmp_path, monkeypatch, capsys):
    def asker(way, agent, model, mode=None):
        if model == "judge":
            return lambda p: "ANSWER: " + next(x[0] for x in p.splitlines() if x[1:].startswith(". used air"))
        return lambda p: "You used air as the second medium."

    monkeypatch.setattr(teach, "make_asker", asker)
    monkeypatch.setattr(teach, "RESULTS", tmp_path)
    questions = ROOT / "evals/mistakes.yaml"
    teach.run(Namespace(questions=questions, only=["air-instead-of-water", "correct-critical"], way="tutor", mode="verify", agent="x", model=None, judge="judge", note=""))
    out = capsys.readouterr().out
    assert "Mistakes found:            1 of 1" in out and "Right work called right:   0 of 1" in out
    monkeypatch.setattr("builtins.input", lambda _: "A")
    teach.label(Namespace(first=next(tmp_path.glob("*.json")), questions=questions, count=1))
    assert "agree on" in capsys.readouterr().out
