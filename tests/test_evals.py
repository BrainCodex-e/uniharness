"""The scoring program must grade correctly, or every score it gives is worthless."""
import importlib.util
from argparse import Namespace
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
spec = importlib.util.spec_from_file_location("evals_run", ROOT / "evals/run.py")
ev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ev)
ANGLE = {"id": "a", "ask": "?", "answer": 62.46, "unit": "degrees"}


@pytest.mark.parametrize("reply, result", [
    ("sin = 0.887\nANSWER: 62.5", "right"), ("**ANSWER:** $62.46^\\circ$", "right"), ("ANSWER: 41.8", "wrong"), ("ANSWER: -62.46", "wrong"),
    ("ANSWER: 41.8\nWait, that's air.\nANSWER: 62.5°", "right"), ("It is 62.46 degrees.", "unreadable"), ("ANSWER: none", "unreadable")])
def test_numbers(reply, result):
    assert ev.grade(ANGLE, reply)[0] == result


@pytest.mark.parametrize("text, number", [("1,500 nm", 1500), ("-1.2 × 10^-3 m", -0.0012), ("5e-7", 5e-7), ("$2 \\times 10^{8}$", 2e8), (".5", 0.5), ("−15 cm", -15)])
def test_ways_to_write_a_number(text, number):
    assert ev.to_number(text) == pytest.approx(number)


def test_words_must_match_not_just_appear():
    q = {"id": "b", "ask": "?", "answer": "no", "accept": ["it can't"]}
    assert [ev.grade(q, "ANSWER: " + x)[0] for x in ("No.", "It can't", "No, n₁ < n₂ (air to glass)", "not sure, yes", "Yes, no doubt")] == ["right", "right", "right", "wrong", "wrong"]
    v = {"id": "v", "ask": "?", "answer": "virtual"}
    assert [ev.grade(v, "ANSWER: " + x)[0] for x in ("Virtual (v = -10 cm, upright)", "Real (not virtual)", "real, virtual")] == ["right", "wrong", "wrong"]
    assert ev.grade({"id": "h", "ask": "?", "answer": "לא"}, "ANSWER: לא.")[0] == "right"


def test_question_file_is_complete_and_mistakes_are_explained(tmp_path):
    assert ev.load(ROOT / "evals/optics.yaml")
    f = tmp_path / "q.yaml"
    f.write_text("- {id: a, ask: x, answer: 3}\n- {id: a, ask: y, answer: no}\n- {id: c, answer: z}\n")
    with pytest.raises(SystemExit) as e:
        ev.load(f)
    assert all(x in str(e.value) for x in ("which unit", "used twice", "put quotes", "'ask' is missing"))


def test_run_saves_and_does_not_count_failures(tmp_path, monkeypatch, capsys):
    replies = iter(["ANSWER: 62.5", "ANSWER: 99", RuntimeError("no plan left")])

    def ask(prompt):
        r = next(replies)
        if isinstance(r, Exception):
            raise r
        return r

    monkeypatch.setattr(ev, "make_asker", lambda *a: ask)
    monkeypatch.setattr(ev, "RESULTS", tmp_path / "r")
    ev.run(Namespace(questions=ROOT / "evals/optics.yaml", only=["critical-glass-water", "lens-image", "no-tir-into-denser"], way="model", agent="x", model=None, guess=3, note=""))
    out = capsys.readouterr().out
    assert "1 of 2 right" in out and "You guessed 3" in out and "not counted" in out
    saved = str(next((tmp_path / "r").glob("*.json")))
    ev.compare(Namespace(first=saved, second=saved))
    assert "2 questions in both runs: 1 right -> 1 right" in capsys.readouterr().out
    ev.regrade(Namespace(first=saved, questions=ROOT / "evals/optics.yaml"))
    assert "1 of 2 right" in capsys.readouterr().out


def test_few_questions_give_a_wide_range():
    assert ev.likely_range(15, 20)[1] - ev.likely_range(15, 20)[0] > 30
    assert ev.likely_range(20, 20)[1] == 100


def test_every_right_answer_is_calculated_two_ways():
    import sys

    sys.path.insert(0, str(ROOT / "evals"))
    import truth

    questions = {q["id"]: q["answer"] for q in ev.load(ROOT / "evals/optics.yaml")}
    for name, (one, two) in truth.TRUTH.items():
        assert truth.same(one, two) and truth.same(one, questions[name]), name
