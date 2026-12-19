from types import SimpleNamespace

import pytest

from uniharness.mathcheck import Ctx, MathError, Problem, check_final, check_steps, explore, parse, parse_unit, qeval

DIV = dict(givens=[{"name": "V_{in}", "value": 5, "unit": "V"}, {"name": "R_1", "value": 10, "unit": "kΩ"}, {"name": "R_2", "value": 10, "unit": "kΩ"}],
           target={"symbol": "V_{out}", "expr": r"\frac{V_{in}R_2}{R_1+R_2}", "unit": "V", "symbols": ["I"]})


@pytest.fixture
def pb():
    return Problem(DIV["givens"], DIV["target"])


@pytest.mark.parametrize("text, expect", [
    (r"\frac{V_{\mathrm{in}}R_2}{R_1+R_2}", "R_2*V_in/(R_1 + R_2)"),
    ("V_in*R_2/(R_1+R_2)", "R_2*V_in/(R_1 + R_2)"),
    ("Vin R_2/(R_1+R_2)", "R_2*V_in/(R_1 + R_2)"),
    (r"\sin^2x+\cos^2x", "sin(x)**2 + cos(x)**2"),
    (r"\mleft(x+1\mright)^2", "(x + 1)**2"),
    (r"e^{j\omega t}", "exp(I*omega*t)"),
    (r"\sqrt[3]{8}", "2"), ("30°", "pi/6"), ("2x^2y", "2*x**2*y"), (r"\log_{10}(100)", "2"), ("|x-3|", "Abs(x - 3)"),
])
def test_parse(pb, text, expect):
    assert str(parse(text, pb.ctx)[0]) == expect


def test_parse_errors():
    with pytest.raises(MathError):
        parse(r"\frac{\placeholder{}}{2}", Ctx())
    with pytest.raises(MathError):
        parse("(x+1", Ctx())


def test_units():
    assert parse_unit("kΩ")[0] == 1e3 and parse_unit("mA") == (1e-3, (0, 0, 0, 1, 0, 0))
    assert parse_unit("kg·m/s²")[1] == parse_unit("N")[1]
    assert parse_unit("µF")[0] == pytest.approx(1e-6)


def test_dimension_errors_and_values(pb):
    rows = check_steps([r"V_{in} + R_1", r"\frac{V_{in}}{R_1+R_2}"], pb)
    assert rows[0]["status"] == "units" and "voltage" in rows[0]["msg"] and "resistance" in rows[0]["msg"]
    assert rows[1]["value"] == "250 µA"


def test_step_checker_catches_slip_and_accepts_derivation(pb):
    good = check_steps([r"I = \frac{V_{in}}{R_1+R_2}", r"V_{out} = I R_2", r"V_{out} = \frac{V_{in}R_2}{R_1+R_2}", r"=\frac{5\cdot 10}{10+10}", "= 2.5"], pb)
    assert [r["status"] for r in good] == ["new", "new", "ok", "ok", "ok"]
    bad = check_steps([r"I = \frac{V_{in}}{R_1+R_2}", r"V_{out} = I R_2", r"V_{out} = \frac{V_{in}R_1}{R_2}"], pb)
    assert bad[-1]["status"] == "slip"
    rearr = check_steps(["a = b c", "b = a/c", "b = a c"], pb)
    assert [r["status"] for r in rearr] == ["new", "ok", "slip"]


def test_final_answer_grading(pb):
    assert check_final("2.5", "V", pb)["verdict"] == "correct"
    assert check_final("2500", "mV", pb)["verdict"] == "correct"
    assert check_final(r"\frac{V_{in}R_2}{R_1+R_2}", "", pb)["verdict"] == "correct"
    r = check_final("2.5", "", pb)
    assert r["verdict"] == "incorrect" and "add the unit" in r["msg"]
    assert "should be a voltage" in check_final("2.5", "mA", pb)["msg"]
    assert "factor of 2" in check_final("5", "V", pb)["msg"]
    assert "prefix" in check_final("2500", "V", pb)["msg"]


def test_physics_units_and_angles():
    pb = Problem([{"name": "v_0", "value": 20, "unit": "m/s"}, {"name": "g", "value": 9.81, "unit": "m/s^2"}, {"name": "theta", "value": 30, "unit": "deg"}],
                 {"symbol": "R", "expr": r"\frac{v_0^2\sin(2\theta)}{g}", "unit": "m"})
    assert check_final("35.3", "m", pb)["verdict"] == "correct"
    assert check_steps([r"\sin(v_0)"], pb)[0]["status"] == "units"


def test_explore_sweeps(pb):
    d = explore(r"\frac{V_{in}R_2}{R_1+R_2}", pb, "R_2", {})
    assert d["log"] and d["unit"] == "V" and len(d["xs"]) == 60 and d["current"] == "2.5 V"
    assert explore(r"\frac{V_{in}R_2}{R_1+R_2}", pb, "V_in", {})["log"] is False


def test_solve_tool_and_answer(tmp_path):
    from uniharness.tools.interaction_tools import answer_message, t_solve

    ctx = SimpleNamespace(cfg=SimpleNamespace(sessions_dir=tmp_path), session=SimpleNamespace(id="s", questions={}, plan=None))
    r = t_solve({"prompt": "divider", **DIV, "hints": ["h1", "h2"]}, ctx)
    assert not r.is_error and r.question["kind"] == "solve" and "expr" not in str(r.question["target"])
    assert "2.5 V" in r.content
    q = ctx.session.questions[r.question["id"]]
    blocks, v = answer_message(q, {"steps": [r"V_{out}=\frac{V_{in}R_2}{R_1+R_2}"], "final": "2.5", "unit": "V"})
    assert v == "correct" and q["feedback"]["final"]["verdict"] == "correct" and "Hints used: 0/2" in blocks[1]["text"]
    assert t_solve({"prompt": "x", "givens": [{"name": "R", "value": 1, "unit": "furlongs"}]}, ctx).is_error
