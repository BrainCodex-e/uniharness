import pytest

from uniharness.calc import color_code, evaluate, from_colors, nearest


def run(seq):
    vars_, out = {}, []
    for ex in seq:
        r = evaluate(ex, vars_)
        if r.get("assigned"):
            vars_[r["assigned"]] = r["store"]
        out.append(r.get("value") or "ERR " + r.get("error", ""))
    return out


def test_units_and_conversions():
    assert run(["10 kΩ * 2 mA", "2.5 V / 1 kΩ in mA", "12 V * 12 V / 8 Ω in W", "10 uF * 4.7 kohm", "c / 2.4 GHz in cm"]) == \
        ["20 V", "2.5 mA", "18 W", "47 ms", "12.4914 cm"]


def test_variables_parallel_spice_and_complex():
    out = run(["R1 = 4.7k", "C1 = 10n", "fc = 1/(2 pi R1 C1)", "fc in kHz", "R1 || 10k", "R1 + 1k || 1k", "(3+4j) in polar", "(1 + 2j) * (3 - j)"])
    assert out[:2] == ["4700", "10n"] and out[2] == "3386.28" and out[3] == "3.38628 kHz"
    assert out[4] == "3197.28" and out[5] == "5200" and out[6] == "5 ∠ 53.13°" and out[7].startswith("5 + j5")


def test_errors_are_helpful():
    assert "voltage to a current" in run(["5 V + 2 A"])[0]
    assert "no value" in run(["x + 1"])[0]
    assert "division by zero" in run(["1/0"])[0]
    assert "pure number" not in run(["3 V in mA"])[0] and "can't convert" in run(["3 V in mA"])[0]


def test_functions_and_constants():
    out = run(["dB(0.5)", "20 log10(10)", "sin(30 deg)", "q * V_T", "sqrt(2) * 230 V"])
    assert out == ["-6.0206", "20", "0.5", "4.142e-21 J", "325.3 V"]


def test_parts():
    assert nearest(5000, "E12")["nearest"] == 4700 and nearest(5000, "E24")["nearest"] == pytest.approx(5100)
    assert nearest(4321, "E96")["nearest"] == pytest.approx(4320)
    assert color_code(4700) == ["yellow", "violet", "red"] and color_code(10) == ["brown", "black", "black"]
    assert color_code(1.5e6, 5) == ["brown", "green", "black", "yellow"]
    assert from_colors(["yellow", "violet", "red"]) == 4700 and from_colors(["brown", "black", "gold"]) == 1.0


def test_inverse_and_hyperbolic_trig():
    from uniharness.calc import evaluate
    v = lambda e: evaluate(e, {}).get("value", evaluate(e, {}).get("error"))
    assert v("asin(0.5) in deg") == "30 deg" and v("arcsin(0.5) in deg") == "30 deg"
    assert v("acos(0.5) in deg") == "60 deg" and v("atan(1) in deg") == "45 deg"
    assert v("atan2(1, -1) in deg") == "135 deg" and v("atan2(3 V, 4 V) in deg") == "36.8699 deg"
    assert "same units" in v("atan2(1 V, 2 A)")
    assert v("asinh(1)") == "0.881374"  # not asin·h (Planck)
    assert v("log10(1000)") == "3"


def test_degree_mode():
    from uniharness.calc import evaluate
    v = lambda e, a="deg": (lambda r: r.get("value", r.get("error")))(evaluate(e, {}, a))
    assert v("sin(30)") == "0.5" and v("tan(45)") == "1" and v("asin(0.5)") == "30" and v("atan2(1, -1)") == "135"
    assert v("sin(asin(0.5))") == "0.5" and v("sin(pi/6 rad)") == "0.5" and v("sin(30 deg)") == "0.5"
    assert v("asin(0.5) in rad") == "0.523599 rad" and v("sinh(1)") == "1.1752"
    assert v("sin(30)", "rad") == "-0.988032"
