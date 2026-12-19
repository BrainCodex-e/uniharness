from types import SimpleNamespace

import pytest

from uniharness.tools.interaction_tools import answer_message, run_code, t_fill, t_parsons, t_predict


@pytest.fixture
def ctx(tmp_path):
    sess = SimpleNamespace(id="s1", questions={}, plan=None)
    return SimpleNamespace(cfg=SimpleNamespace(sessions_dir=tmp_path, python_timeout=30), session=sess)


def runner(ctx):
    return lambda code, tests: run_code(code, tests, ctx.cfg, ctx.session.id)


SOL = "def f(xs):\n    t = 0\n    for x in xs:\n        t += x\n    return t"


def test_parsons_exact_order_and_line_feedback(ctx):
    r = t_parsons({"prompt": "sum", "solution": SOL, "distractors": ["    t = 1"]}, ctx)
    q = ctx.session.questions[r.question["id"]]
    assert len(r.question["blocks"]) == 6 and "solution" not in r.question
    ids = [f"b{i}" for i in range(5)]
    _, v = answer_message(q, {"order": ids, "indents": [0, 1, 1, 2, 1]})
    assert v == "correct" and q["feedback"]["lines"] == ["ok"] * 5
    _, v = answer_message(q, {"order": ["b0", "d0", "b2", "b3", "b4"], "indents": [0, 1, 1, 1, 1]})
    assert v == "incorrect"
    assert q["feedback"]["lines"] == ["ok", "distractor", "ok", "indent", "ok"] and q["feedback"]["missing"] == 1


def test_parsons_tests_accept_any_working_order(ctx):
    sol = "a = 1\nb = 2\nc = a + b"
    r = t_parsons({"prompt": "p", "solution": sol, "tests": "def test_c():\n    assert c == 3"}, ctx)
    q = ctx.session.questions[r.question["id"]]
    blocks, v = answer_message(q, {"order": ["b1", "b0", "b2"], "indents": [0, 0, 0]}, runner(ctx))
    assert v == "correct"  # swapped independent lines still pass
    assert t_parsons({"prompt": "p", "solution": sol, "tests": "def test_c():\n    assert c == 4"}, ctx).is_error


def test_fill_answers_and_tests(ctx):
    r = t_fill({"prompt": "p", "template": "def sq(x):\n    return ___", "answers": [["x**2", "x*x"]]}, ctx)
    q = ctx.session.questions[r.question["id"]]
    assert r.question["segments"] == ["def sq(x):\n    return ", ""]
    _, v = answer_message(q, {"blanks": [" x * x "]})
    assert v == "correct" and q["feedback"]["blanks"] == [True]
    r = t_fill({"prompt": "p", "template": "def sq(x):\n    return ___", "tests": "def test_sq():\n    assert sq(3) == 9"}, ctx)
    q = ctx.session.questions[r.question["id"]]
    _, v = answer_message(q, {"blanks": ["pow(x, 2)"]}, runner(ctx))
    assert v == "correct"
    _, v = answer_message(dict(q, answer=None), {"blanks": ["x + x"]}, runner(ctx))
    assert v == "incorrect"
    assert t_fill({"prompt": "p", "template": "no blanks"}, ctx).is_error
    assert t_fill({"prompt": "p", "template": "a = ___"}, ctx).is_error  # no answers and no tests


def test_failed_assert_reports_the_line(ctx):
    r = run_code("x = 1", "def test_x():\n    assert x == 2", ctx.cfg, "s1")
    assert r["failures"] == ["test_x: assert x == 2"]


def test_predict_computes_output_and_grades(ctx):
    r = t_predict({"code": "a=[1]\nb=a\nb.append(2)\nprint(a)"}, ctx)
    q = ctx.session.questions[r.question["id"]]
    assert q["expected"].strip() == "[1, 2]" and "expected" not in r.question
    _, v = answer_message(q, {"text": "[1,2]\n"})
    assert v == "correct"  # spacing-insensitive
    _, v = answer_message(q, {"text": "[1]"})
    assert v == "incorrect" and q["feedback"]["expected"].strip() == "[1, 2]"
    r = t_predict({"code": "print(1)\nprint([][0])"}, ctx)
    assert ctx.session.questions[r.question["id"]]["expected"].endswith("IndexError: list index out of range")
    assert t_predict({"code": "int main(){}", "language": "c"}, ctx).is_error
