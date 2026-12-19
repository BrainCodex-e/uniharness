"""🧮 Engineering calculator: units-aware arithmetic on top of mathcheck's parser and dimension checker.

    10 kΩ * 2 mA            → 20 V
    1/(2 pi 4.7k 10n)       → 3.386 kHz          (SPICE-style suffixes: k M G u µ n p f; "m" needs a unit: mA, mV, ms)
    R1 = 4.7k ; R1 || 10k   → 3.197 kΩ           (|| is parallel: a·b/(a+b))
    (3+4j) in polar         → 5 ∠ 53.13°
    2.5 V / 1 kΩ in mA      → 2.5 mA             ("in" / "to" / "->" converts)
    20 log10(10)            → 20  ;  dB(0.5) → -6.021
Constants: c, q, k_B, eps0, mu0, h, g, N_A, V_T (kT/q at 300 K). Your own variables override them.
"""

from __future__ import annotations

import cmath
import math
import re

import sympy as sp

from .mathcheck import NONE, UNITS, Ctx, MathError, Q, dims_unit, parse, parse_unit, qeval

CONSTANTS = {
    "c": (299792458.0, "m/s", "speed of light"), "q": (1.602176634e-19, "C", "elementary charge"),
    "k_B": (1.380649e-23, "J/K", "Boltzmann"), "eps0": (8.8541878128e-12, "F/m", "vacuum permittivity"),
    "mu0": (1.25663706212e-6, "H/m", "vacuum permeability"), "h": (6.62607015e-34, "J*s", "Planck"),
    "g": (9.80665, "m/s^2", "standard gravity"), "N_A": (6.02214076e23, "1/mol", "Avogadro"),
    "V_T": (0.025852, "V", "thermal voltage at 300 K"),
}
SPICE = {"f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "μ": 1e-6, "k": 1e3, "K": 1e3, "M": 1e6, "G": 1e9, "T": 1e12}
NUM = r"(?<![\w.])(\d+\.?\d*(?:[eE][-+]?\d+)?|\.\d+(?:[eE][-+]?\d+)?)"
RESERVED = {"pi", "j", "i", "e", "in", "to", "polar", "rect", "sin", "cos", "tan", "exp", "ln", "log", "sqrt", "abs", "dB", "arg", "Re", "Im"}
UNIT_TOKEN = r"[A-Za-zΩµμ°%]+(?:\^-?\d+)?(?:\s*[/*·]\s*[A-Za-zΩµμ°]+(?:\^-?\d+)?)*"


def _q_from(value: float, unit: str) -> Q:
    sc, d = parse_unit(unit)
    return Q(value * sc, d)


def _canon_name(n: str) -> str:
    """R1 → R_1, Vout → Vout, C_2 → C_2 (so names with digits are one symbol)."""
    if n == "atan2":
        return n
    m = re.fullmatch(r"([A-Za-z]+)(\d+)", n)
    return f"{m.group(1)}_{m.group(2)}" if m else n


def _placeholder(i: int) -> str:
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(97 + r) + s
    return "Zq" + s


def prepare(expr: str, var_names: set[str]) -> tuple[str, dict[str, Q]]:
    """Turn unit literals and SPICE suffixes into placeholder symbols; canonicalise variable names."""
    lits: dict[str, Q] = {}
    s = expr.replace("−", "-").replace("×", "*").replace("·", "*").replace("÷", "/").replace("∥", "||")
    s = re.sub(r"\b([A-Za-z]+\d+)\b", lambda m: _canon_name(m.group(1)), s)

    def lit(m):
        num, rest = m.group(1), m.group(2)
        val = float(num)
        unit = rest.strip()
        if not unit:
            return m.group(0)
        word = re.match(r"[A-Za-zΩµμ°%]+", unit).group(0)
        if word in var_names or word in CONSTANTS or word in RESERVED or re.match(r"[A-Za-z]+_", unit):
            return m.group(0)  # a variable, constant or name: implicit multiplication, not a unit
        try:
            q = _q_from(val, unit)
        except MathError:
            if len(word) == 1 and word in SPICE and not re.match(r"[A-Za-z]", unit[1:2] or " "):
                name = _placeholder(len(lits))
                lits[name] = Q(val * SPICE[word], NONE)
                return f" {name} " + unit[1:]
            return m.group(0)
        name = _placeholder(len(lits))
        lits[name] = q
        return f" {name} "

    s = re.sub(NUM + r"(\s*" + UNIT_TOKEN + r")?", lambda m: lit(m) if m.group(2) else m.group(0), s)
    return s, lits


def _split_target(expr: str) -> tuple[str, str | None]:
    m = re.match(r"^(.*\S)\s+(?:in|to|->|→)\s+(\S.*)$", expr.strip())
    if m:
        return m.group(1), m.group(2).strip()
    return expr, None


def _spice(x: float) -> str:
    a = abs(x)
    if a == 0 or 1e-2 <= a < 1e4:
        return _fmt_plain(x)
    for f, p in ((1e12, "T"), (1e9, "G"), (1e6, "M"), (1e3, "k"), (1e-3, "m"), (1e-6, "u"), (1e-9, "n"), (1e-12, "p"), (1e-15, "f")):
        if a >= f * 0.9999:
            return f"{x / f:.4g}{p}"
    return f"{x:.4g}"


def _fmt_plain(x: float) -> str:
    if x == 0 or not math.isfinite(x):
        return str(x)
    return f"{x:.6g}"


FWD_TRIG = ("sin", "cos", "tan", "cot", "sec", "csc")
INV_TRIG = ("arcsin", "arccos", "arctan", "arccot", "asin", "acos", "atan2", "atan", "acot")
_TRIG = re.compile(r"(?<![A-Za-z_])(" + "|".join(INV_TRIG + FWD_TRIG) + r")\s*\(")


def degree_mode(text: str, inverse: bool = True) -> str:
    """Calculator DEG mode: sin(30) means 30°, and asin/acos/atan/atan2 answer in degrees.
    An argument that already says deg/rad/° is left alone."""
    out, i = [], 0
    while True:
        m = _TRIG.search(text, i)
        if not m:
            out.append(text[i:])
            return "".join(out)
        out.append(text[i:m.start()])
        depth, j = 1, m.end()
        while j < len(text) and depth:
            depth += {"(": 1, ")": -1}.get(text[j], 0)
            j += 1
        if depth:  # unbalanced: leave the rest as typed, the parser will explain
            out.append(text[m.start():])
            return "".join(out)
        name, arg = m.group(1), degree_mode(text[m.end():j - 1], inverse)
        if name in FWD_TRIG:
            explicit = re.search(r"\b(deg|rad)\b|°", arg)
            out.append(f"{name}({arg})" if explicit else f"{name}(({arg})*pi/180)")
        else:
            out.append(f"({name}({arg})*180/pi)" if inverse else f"{name}({arg})")
        i = j


def evaluate(expr: str, variables: dict | None = None, angle: str = "rad") -> dict:
    """variables: {name: {"v": re or [re, im], "d": dims}} as returned in a previous result's "store"."""
    variables = {_canon_name(k): v for k, v in (variables or {}).items()}
    expr = expr.strip()
    if not expr:
        return {"error": "empty"}
    assign = None
    m = re.match(r"^\s*([A-Za-z][A-Za-z0-9_]*)\s*:?=\s*(.+)$", expr)
    if m and "=" not in m.group(2):
        assign, expr = _canon_name(m.group(1)), m.group(2)
    body, target = _split_target(expr)
    if angle == "deg":  # with an explicit "in deg/rad" the user already chose the unit of an inverse-trig answer
        body = degree_mode(body, inverse=target is None)
    env: dict[str, Q] = {}
    for k, (v, u, _) in CONSTANTS.items():
        env[k] = _q_from(v, u)
    for k, v in variables.items():
        val = complex(*v["v"]) if isinstance(v.get("v"), list) else v.get("v")
        env[k] = Q(val, tuple(v.get("d") or NONE))
    names = set(env)
    text, lits = prepare(body, names)
    env.update(lits)
    ctx = Ctx(names | set(lits), imag="j")
    try:
        sides = parse(text.replace("||", " ⫽ "), ctx) if "||" in text else parse(text, ctx)
    except MathError as e:
        return {"error": str(e)}
    if len(sides) != 1:
        return {"error": "use a single expression (write a = b only to store a variable)"}
    e = sides[0]
    if e.has(sp.zoo) or e.has(sp.nan) or e.has(sp.oo):
        return {"error": "division by zero (or infinity)"}
    try:
        q = qeval(e, env)
    except MathError as ex:
        return {"error": str(ex)}
    except (ZeroDivisionError, OverflowError) as ex:
        return {"error": f"math error: {ex}"}
    v = complex(q.v)
    is_c = abs(v.imag) > 1e-12 * max(1.0, abs(v.real))
    out: dict = {"expr": expr, "latex": _latex(e, lits)}
    unit_txt = dims_unit(q.d)
    if target and target.lower() in ("polar", "rect", "rectangular"):
        target_unit = None
        polar = target.lower() == "polar"
    else:
        target_unit, polar = target, None
    if target_unit:
        try:
            sc, d = parse_unit(target_unit)
        except MathError as ex:
            return {"error": str(ex)}
        if q.d == NONE and d != NONE:  # SPICE-style numbers carry no unit: read them as that unit's SI value
            q, unit_txt = Q(q.v, d), dims_unit(d)
        elif d != q.d:
            return {"error": f"can't convert {unit_txt or 'a pure number'} to {target_unit}"}
        r = v / sc
        out["value"] = (_fmt_plain(r.real) if not is_c else f"{_fmt_plain(r.real)} {'+' if r.imag >= 0 else '−'} j{_fmt_plain(abs(r.imag))}") + f" {target_unit}"
    elif not unit_txt and not is_c:
        out["value"] = _spice(v.real)  # plain numbers in SPICE style: 10n, 3.386k
    else:
        out["value"] = q.show()
    out["si"] = (f"{_fmt_plain(v.real)}" if not is_c else f"{_fmt_plain(v.real)} {'+' if v.imag >= 0 else '−'} j{_fmt_plain(abs(v.imag))}") + (f" {unit_txt}" if unit_txt else "")
    if is_c or polar:
        out["polar"] = f"{_fmt_plain(abs(v))}{(' ' + unit_txt) if unit_txt else ''} ∠ {math.degrees(cmath.phase(v)):.4g}°"
        if polar:
            out["value"] = out["polar"]
    out["unit"] = unit_txt
    out["store"] = {"v": [v.real, v.imag] if is_c else v.real, "d": list(q.d)}
    if assign:
        out["assigned"] = assign
    return out


def _latex(e, lits: dict[str, Q]) -> str:
    try:
        subs = {sp.Symbol(k): sp.Symbol(f"\\mathbf{{{_lit_tex(q)}}}") for k, q in lits.items()}
        t = sp.latex(e.subs(subs) if subs else e)
        return t.replace("⫽", "\\parallel")
    except Exception:
        return ""


def _lit_tex(q: Q) -> str:
    s = q.show().replace("µ", "\\mu ").replace("Ω", "\\Omega")
    return s.replace(" ", "\\,")


# ------------------------------------------------------------------ parts helpers
E_SERIES = {
    "E6": [1.0, 1.5, 2.2, 3.3, 4.7, 6.8],
    "E12": [1.0, 1.2, 1.5, 1.8, 2.2, 2.7, 3.3, 3.9, 4.7, 5.6, 6.8, 8.2],
    "E24": [1.0, 1.1, 1.2, 1.3, 1.5, 1.6, 1.8, 2.0, 2.2, 2.4, 2.7, 3.0, 3.3, 3.6, 3.9, 4.3, 4.7, 5.1, 5.6, 6.2, 6.8, 7.5, 8.2, 9.1],
}
E96 = [1.00, 1.02, 1.05, 1.07, 1.10, 1.13, 1.15, 1.18, 1.21, 1.24, 1.27, 1.30, 1.33, 1.37, 1.40, 1.43, 1.47, 1.50, 1.54, 1.58, 1.62, 1.65,
       1.69, 1.74, 1.78, 1.82, 1.87, 1.91, 1.96, 2.00, 2.05, 2.10, 2.15, 2.21, 2.26, 2.32, 2.37, 2.43, 2.49, 2.55, 2.61, 2.67, 2.74, 2.80,
       2.87, 2.94, 3.01, 3.09, 3.16, 3.24, 3.32, 3.40, 3.48, 3.57, 3.65, 3.74, 3.83, 3.92, 4.02, 4.12, 4.22, 4.32, 4.42, 4.53, 4.64, 4.75,
       4.87, 4.99, 5.11, 5.23, 5.36, 5.49, 5.62, 5.76, 5.90, 6.04, 6.19, 6.34, 6.49, 6.65, 6.81, 6.98, 7.15, 7.32, 7.50, 7.68, 7.87, 8.06,
       8.25, 8.45, 8.66, 8.87, 9.09, 9.31, 9.53, 9.76]
E_SERIES["E96"] = E96
COLORS = ["black", "brown", "red", "orange", "yellow", "green", "blue", "violet", "grey", "white"]
MULT = {-2: "silver", -1: "gold", **{i: COLORS[i] for i in range(10)}}
TOL = {"E6": "±20%", "E12": "±10% (silver)", "E24": "±5% (gold)", "E96": "±1% (brown)"}


def nearest(value: float, series: str = "E24") -> dict:
    vals = E_SERIES[series]
    if value <= 0:
        raise ValueError("value must be positive")
    dec = math.floor(math.log10(value))
    cands = [m * 10 ** (dec + k) for k in (-1, 0, 1) for m in vals]
    best = min(cands, key=lambda c: abs(math.log(c / value)))
    lower = max((c for c in cands if c <= value * (1 + 1e-12)), default=best)
    upper = min((c for c in cands if c >= value * (1 - 1e-12)), default=best)
    return {"nearest": best, "below": lower, "above": upper, "error_pct": (best / value - 1) * 100, "series": series}


def color_code(ohms: float, bands: int = 4) -> list[str]:
    """Resistor colour bands for a value (4 band: 2 digits; 5 band: 3 digits), without the tolerance band."""
    digits = 2 if bands == 4 else 3
    if ohms <= 0:
        raise ValueError("value must be positive")
    exp = math.floor(math.log10(ohms)) - (digits - 1)
    sig = round(ohms / 10 ** exp)
    if sig >= 10 ** digits:
        sig //= 10
        exp += 1
    if exp < -2 or exp > 9:
        raise ValueError("out of colour-code range")
    return [COLORS[int(c)] for c in f"{sig:0{digits}d}"] + [MULT[exp]]


def from_colors(colors: list[str]) -> float:
    cs = [c.lower().replace("gray", "grey") for c in colors]
    *digs, mult = cs
    sig = int("".join(str(COLORS.index(c)) for c in digs))
    exp = next(k for k, v in MULT.items() if v == mult)
    return sig * 10.0 ** exp


__all__ = ["evaluate", "nearest", "color_code", "from_colors", "CONSTANTS", "UNITS"]
