"""Math for the solve panel: read what the learner types, track units, and check each step.

- `parse()` reads MathLive's LaTeX output or plain typing (`V_out = V_in*R_2/(R_1+R_2)`, `sqrt(2)`, `x^2`, `2πf`).
  It needs no LaTeX parser dependency.
- Units: a small SI system with prefixes (kΩ, mA, µF, m/s^2, …). `qeval()` evaluates an expression with the problem's
  givens and checks dimensions as it goes ("you're adding a voltage to a current").
- `check_steps()` marks each line: valid (follows from your earlier lines), a slip, a new relation, or true or false
  with the given numbers. `check_final()` grades the final answer symbolically and/or as a value with units.
- `explore()` sweeps one given to drive the "what if" sliders.
"""

from __future__ import annotations

import cmath
import math
import random
import re
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as _Timeout
from dataclasses import dataclass

import sympy as sp


class MathError(ValueError):
    pass


class DimError(MathError):
    pass


# =========================================================================== units
DIM_NAMES = ("m", "kg", "s", "A", "K", "mol")


def _D(m=0, kg=0, s=0, A=0, K=0, mol=0):
    return (m, kg, s, A, K, mol)


NONE = _D()
_J, _PA = _D(kg=1, m=2, s=-2), _D(kg=1, m=-1, s=-2)
UNITS: dict[str, tuple[float, tuple]] = {
    "m": (1, _D(m=1)), "g": (1e-3, _D(kg=1)), "s": (1, _D(s=1)), "A": (1, _D(A=1)), "K": (1, _D(K=1)), "mol": (1, _D(mol=1)),
    "Hz": (1, _D(s=-1)), "N": (1, _D(kg=1, m=1, s=-2)), "J": (1, _J), "W": (1, _D(kg=1, m=2, s=-3)), "C": (1, _D(A=1, s=1)),
    "V": (1, _D(kg=1, m=2, s=-3, A=-1)), "Ω": (1, _D(kg=1, m=2, s=-3, A=-2)), "S": (1, _D(kg=-1, m=-2, s=3, A=2)),
    "F": (1, _D(kg=-1, m=-2, s=4, A=2)), "H": (1, _D(kg=1, m=2, s=-2, A=-2)), "T": (1, _D(kg=1, s=-2, A=-1)),
    "Wb": (1, _D(kg=1, m=2, s=-2, A=-1)), "Pa": (1, _PA), "eV": (1.602176634e-19, _J), "L": (1e-3, _D(m=3)),
    "min": (60, _D(s=1)), "h": (3600, _D(s=1)), "rad": (1, NONE), "deg": (math.pi / 180, NONE), "°": (math.pi / 180, NONE),
    "%": (0.01, NONE), "bar": (1e5, _PA), "atm": (101325, _PA), "cal": (4.184, _J), "Wh": (3600, _J), "VA": (1, _D(kg=1, m=2, s=-3)),
}
ALIASES = {"ohm": "Ω", "ohms": "Ω", "Ohm": "Ω", "Ohms": "Ω", "Ω": "Ω", "sec": "s", "degree": "deg", "degrees": "deg", "hr": "h", "l": "L"}
PREFIX = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "μ": 1e-6, "m": 1e-3, "c": 1e-2, "k": 1e3, "M": 1e6, "G": 1e9, "T": 1e12}
SUP = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻", "0123456789-")


def _unit_atom(tok: str) -> tuple[float, tuple]:
    tok = ALIASES.get(tok, tok)
    if tok in UNITS:
        return UNITS[tok]
    for p, f in PREFIX.items():
        if tok.startswith(p) and len(tok) > len(p):
            rest = ALIASES.get(tok[len(p):], tok[len(p):])
            if rest in UNITS:
                sc, d = UNITS[rest]
                return f * sc, d
    raise MathError(f"Unknown unit '{tok}'")


def parse_unit(u: str) -> tuple[float, tuple]:
    """'kΩ' -> (1e3, dims of ohm); 'm/s^2', 'kg·m/s²', '1/s', 'N*m' all work. Empty -> dimensionless."""
    u = (u or "").strip().translate(SUP).replace("·", "*").replace("⋅", "*").replace("×", "*").replace("−", "-")
    u = re.sub(r"\\mathrm\{([^}]*)\}", r"\1", u).replace("\\Omega", "Ω").replace("\\mu", "µ").replace("\\,", "").replace("{", "").replace("}", "")
    u = re.sub(r"\s+", "*", u.strip())
    if not u:
        return 1.0, NONE
    scale, dims = 1.0, [0] * 6
    parts = u.split("/")
    for k, part in enumerate(parts):
        sign = 1 if k == 0 else -1
        for atom in filter(None, part.split("*")):
            m = re.fullmatch(r"([A-Za-zµμΩ°%]+)(?:\^?\(?(-?\d+(?:\.\d+)?)\)?)?", atom)
            if not m:
                if re.fullmatch(r"1", atom):
                    continue
                raise MathError(f"Can't read the unit '{atom}'")
            sc, d = _unit_atom(m.group(1))
            e = float(m.group(2)) if m.group(2) else 1.0
            scale *= sc ** (e * sign)
            dims = [a + b * e * sign for a, b in zip(dims, d)]
    return scale, tuple(int(x) if float(x).is_integer() else x for x in dims)


NAMED = [("V", "V"), ("A", "A"), ("Ω", "Ω"), ("W", "W"), ("F", "F"), ("H", "H"), ("Hz", "Hz"), ("s", "s"), ("m", "m"),
         ("kg", "kg"), ("N", "N"), ("J", "J"), ("C", "C"), ("T", "T"), ("Pa", "Pa"), ("S", "S"), ("Wb", "Wb")]
ENG = [(1e12, "T"), (1e9, "G"), (1e6, "M"), (1e3, "k"), (1, ""), (1e-3, "m"), (1e-6, "µ"), (1e-9, "n"), (1e-12, "p")]


def dims_unit(d: tuple) -> str:
    """A readable unit for dimensions: a named unit if one fits, else base units."""
    for sym, base in NAMED:
        if (parse_unit(base)[1] if base != "kg" else _D(kg=1)) == tuple(d):
            return sym
    if tuple(d) == NONE:
        return ""
    num = "·".join(n + (f"^{e:g}" if e != 1 else "") for n, e in zip(DIM_NAMES, d) if e > 0)
    den = "·".join(n + (f"^{-e:g}" if e != -1 else "") for n, e in zip(DIM_NAMES, d) if e < 0)
    return (num or "1") + ("/" + den if den else "")


def _fmt_num(x: float, sig=4) -> str:
    if x == 0:
        return "0"
    if abs(x) >= 1e6 or abs(x) < 1e-4:
        return f"{x:.{sig - 1}e}".replace("e+0", "e").replace("e-0", "e-").replace("e+", "e")
    return f"{x:.{sig}g}"


@dataclass
class Q:
    """A value with SI dimensions."""

    v: complex
    d: tuple = NONE

    def real(self):
        v = complex(self.v)
        return v.real if abs(v.imag) <= 1e-12 * max(1.0, abs(v.real)) else v

    def show(self, prefer: list[str] | None = None) -> str:
        v = self.real()
        for u in prefer or []:  # the problem's own units first (kΩ stays kΩ, rad/s stays rad/s)
            try:
                sc, d = parse_unit(u)
            except MathError:
                continue
            if d == self.d and u.strip():
                return _fmt_val(v / sc) + " " + u.strip()
        name = dims_unit(self.d)
        if name in ("V", "A", "Ω", "W", "F", "H", "Hz", "s", "m", "N", "J", "C", "T", "Pa", "S", "Wb") and not isinstance(v, complex):
            for f, p in ENG:
                if abs(v) < 1e-12 * 0.9999 or abs(v) >= 1e15:
                    break  # beyond the prefixes: plain scientific notation below
                if abs(v) >= f * 0.9999:
                    if name == "s" and p in ("k", "M", "G", "T"):
                        break
                    return f"{_fmt_num(v / f)} {p}{name}"
        return (_fmt_val(v) + (" " + name if name else "")).strip()


def _fmt_val(v) -> str:
    if isinstance(v, complex):
        r, phi = abs(v), math.degrees(cmath.phase(v))
        return f"{_fmt_num(v.real)} {'+' if v.imag >= 0 else '−'} j{_fmt_num(abs(v.imag))} (|·| = {_fmt_num(r)}, ∠{phi:.1f}°)"
    return _fmt_num(v)


# =========================================================================== parser
GREEK = ["alpha", "beta", "gamma", "delta", "epsilon", "varepsilon", "zeta", "eta", "theta", "vartheta", "iota", "kappa",
         "lambda", "mu", "nu", "xi", "rho", "sigma", "tau", "upsilon", "phi", "varphi", "chi", "psi", "omega",
         "Gamma", "Delta", "Theta", "Lambda", "Xi", "Pi", "Sigma", "Phi", "Psi", "Omega"]
UGREEK = dict(zip("αβγδεζηθικλμνξρστυφχψωΓΔΘΛΞΣΦΨΩ",
                  ["alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta", "iota", "kappa", "lambda", "mu", "nu",
                   "xi", "rho", "sigma", "tau", "upsilon", "phi", "chi", "psi", "omega", "Gamma", "Delta", "Theta", "Lambda",
                   "Xi", "Sigma", "Phi", "Psi", "Omega"]))
FUNCS = {
    "sin": sp.sin, "cos": sp.cos, "tan": sp.tan, "cot": sp.cot, "sec": sp.sec, "csc": sp.csc, "arcsin": sp.asin,
    "arccos": sp.acos, "arctan": sp.atan, "asin": sp.asin, "acos": sp.acos, "atan": sp.atan, "sinh": sp.sinh, "cosh": sp.cosh,
    "tanh": sp.tanh, "asinh": sp.asinh, "acosh": sp.acosh, "atanh": sp.atanh, "arcsinh": sp.asinh, "arccosh": sp.acosh,
    "arctanh": sp.atanh, "arccot": sp.acot, "acot": sp.acot, "atan2": sp.atan2, "exp": sp.exp, "ln": sp.log, "log": lambda x: sp.log(x, 10), "sqrt": sp.sqrt, "abs": sp.Abs,
    "Re": sp.re, "Im": sp.im, "arg": sp.arg, "sinc": lambda x: sp.sin(x) / x,
    "dB": lambda x: 20 * sp.log(sp.Abs(x), 10), "log10": lambda x: sp.log(x, 10), "log2": lambda x: sp.log(x, 2),
}
SKIP_CMDS = {"mleft", "mright", "prime", "differentialD", "left", "right", "displaystyle", "quad", "qquad", "big", "Big", "bigl", "bigr", "Bigl", "Bigr", "middle", "limits"}
TEXT_CMDS = {"mathrm", "text", "mathit", "operatorname", "mathbf", "textrm", "mathsf", "boldsymbol", "vec", "hat", "bar", "overline"}


@dataclass
class Tok:
    k: str  # num, id, func, op, lp, rp, lb, rb, frac, sqrt, bar, deg
    v: object = None


class Ctx:
    """Names the problem knows (givens), so 'Vin' or 'e' are read the way the learner means them."""

    def __init__(self, names=(), imag="j"):
        self.names = set(names)
        self.imag = imag


def _read_group_text(s: str, i: int) -> tuple[str, int]:
    """Read {…} (or one char / one \\command) as flat text, for subscripts and \\mathrm."""
    if i < len(s) and s[i] == "{":
        depth, j = 1, i + 1
        while j < len(s) and depth:
            depth += {"{": 1, "}": -1}.get(s[j], 0)
            j += 1
        inner = s[i + 1:j - 1]
        inner = re.sub(r"\\(mathrm|text|mathit|operatorname)\s*", "", inner)
        inner = re.sub(r"\\([A-Za-z]+)", lambda m: m.group(1), inner)
        return re.sub(r"[^A-Za-z0-9]", "", inner), j
    if i < len(s) and s[i] == "\\":
        m = re.match(r"\\([A-Za-z]+)", s[i:])
        if m:
            return m.group(1), i + m.end()
    return (s[i], i + 1) if i < len(s) else ("", i)


def tokenize(s: str, ctx: Ctx) -> list[Tok]:
    s = s.replace("−", "-").replace("·", "*").replace("×", "*").replace("÷", "/").replace("⋅", "*").replace("**", "^")
    out: list[Tok] = []
    i, n = 0, len(s)
    split_names = sorted(set(FUNCS) | set(GREEK) | {"pi", "infty"} | {nm.split("_")[0] for nm in ctx.names}, key=len, reverse=True)

    def push_id(name):
        # attach a subscript: x_1, V_{in}, R_{\mathrm{load}}, and plain V_out / R_12
        nonlocal i
        if i < n and s[i] == "_":
            if i + 1 < n and s[i + 1] not in "{\\":
                run = re.match(r"[A-Za-z0-9]*", s[i + 1:]).group(0)
                default = len(re.match(r"\d+|[A-Za-z]+", run).group(0)) if run else 0
                take = len(run) if f"{name}_{run}" in ctx.names else default
                if f"{name}_{run[:take]}" not in ctx.names and run[:1].isalpha():
                    take = next((L for L in range(len(run), 0, -1) if f"{name}_{run[:L]}" in ctx.names), take)
                sub, i = run[:take], i + 1 + take
            else:
                sub, i = _read_group_text(s, i + 1)
            if sub:
                name = f"{name}_{sub}"
        out.append(Tok("id", name))

    while i < n:
        c = s[i]
        if c.isspace() or c == "&":
            i += 1
            continue
        if c == "\\":
            m = re.match(r"\\([A-Za-z]+|.)", s[i:])
            cmd = m.group(1)
            i += m.end()
            if cmd in (",", ";", "!", " ", ":") or cmd in SKIP_CMDS:
                if cmd in ("left", "right", "mleft", "mright") and i < n and s[i] == ".":
                    i += 1
                continue
            if cmd in ("frac", "dfrac", "tfrac", "cfrac"):
                out.append(Tok("frac"))
            elif cmd == "sqrt":
                out.append(Tok("sqrt"))
            elif cmd in ("cdot", "times", "ast"):
                out.append(Tok("op", "*"))
            elif cmd == "div":
                out.append(Tok("op", "/"))
            elif cmd in ("lvert", "rvert", "vert", "|"):
                out.append(Tok("bar"))
            elif cmd in ("lbrace", "{"):
                out.append(Tok("lp"))
            elif cmd in ("rbrace", "}"):
                out.append(Tok("rp"))
            elif cmd in ("lparen",):
                out.append(Tok("lp"))
            elif cmd in ("rparen",):
                out.append(Tok("rp"))
            elif cmd == "placeholder":
                raise MathError("unfinished: fill in the empty box")
            elif cmd in ("lbrack",):
                out.append(Tok("lp"))
            elif cmd in ("rbrack",):
                out.append(Tok("rp"))
            elif cmd in ("circ", "degree"):
                out.append(Tok("deg"))
            elif cmd == "exponentialE":
                out.append(Tok("id", "e"))
            elif cmd in ("imaginaryI", "imaginaryJ"):
                out.append(Tok("id", "__I__"))
            elif cmd in TEXT_CMDS:
                txt, i = _read_group_text(s, i)
                if txt in FUNCS:
                    out.append(Tok("func", txt))
                elif txt:
                    push_id(txt)
            elif cmd in FUNCS:
                out.append(Tok("func", cmd))
            elif cmd in GREEK or cmd in ("pi", "infty", "ell", "hbar"):
                push_id(cmd)
            else:
                raise MathError(f"I don't know \\{cmd} yet")
            continue
        if c.isdigit() or (c == "." and i + 1 < n and s[i + 1].isdigit()):
            m = re.match(r"\d*\.?\d+(?:[eE][-+]?\d+(?![A-Za-z]))?", s[i:])
            out.append(Tok("num", m.group(0)))
            i += m.end()
            continue
        if c.isalpha() and c.isascii():
            m = re.match(r"[A-Za-z]+", s[i:])
            run = m.group(0)
            i += m.end()
            if run.endswith("atan") and s[i:i + 2] == "2(":  # atan2(y, x)
                if run[:-4]:
                    s_pre = run[:-4]
                    out.extend(Tok("id", ch) for ch in s_pre[:-1]); push_id(s_pre[-1])
                out.append(Tok("func", "atan2"))
                i += 1
                continue
            glued = {nm.replace("_", ""): nm for nm in ctx.names if "_" in nm}
            if run in glued and not (i < n and s[i] == "_"):  # 'Vin' typed for V_in
                out.append(Tok("id", glued[run]))
                continue
            # split a letter run into known names (functions, greek, the problem's symbols), else single letters
            k = 0
            while k < len(run):
                hit = next((nm for nm in split_names if run.startswith(nm, k)), None)
                piece = hit or run[k]
                k += len(piece)
                if piece in FUNCS:
                    out.append(Tok("func", piece))
                elif k < len(run):
                    out.append(Tok("id", piece))
                else:
                    push_id(piece)
            continue
        if c in UGREEK or c == "π":
            i += 1
            push_id("pi" if c == "π" else UGREEK[c])
            continue
        if c == "√":
            out.append(Tok("sqrt"))
        elif c == "°":
            out.append(Tok("deg"))
        elif c == "⫽":
            out.append(Tok("op", "||"))
        elif c in "+-*/^=!,":
            out.append(Tok("op", c))
        elif c in "([":
            out.append(Tok("lp"))
        elif c in ")]":
            out.append(Tok("rp"))
        elif c == "{":
            out.append(Tok("lb"))
        elif c == "}":
            out.append(Tok("rb"))
        elif c == "|":
            out.append(Tok("bar"))
        elif c in "∞":
            out.append(Tok("id", "infty"))
        else:
            raise MathError(f"Unexpected character '{c}'")
        i += 1
    return out


class _Parser:
    def __init__(self, toks, ctx: Ctx):
        self.t, self.i, self.ctx, self.abs_depth = toks, 0, ctx, 0

    def peek(self, k=0):
        j = self.i + k
        return self.t[j] if j < len(self.t) else None

    def take(self):
        tok = self.peek()
        self.i += 1
        return tok

    def expect(self, kind, what):
        tok = self.take()
        if not tok or tok.k != kind:
            raise MathError(f"Expected {what}")
        return tok

    def relation(self):
        sides = [self.expr()]
        while self.peek() and self.peek().k == "op" and self.peek().v == "=":
            self.take()
            sides.append(self.expr())
        if self.peek():
            raise MathError("Couldn't read everything: check brackets and operators")
        return sides

    def expr(self):
        e = self.term()
        while self.peek() and self.peek().k == "op" and self.peek().v in "+-":
            op = self.take().v
            r = self.term()
            e = e + r if op == "+" else e - r
        return e

    def _starts_primary(self, tok):
        if tok is None:
            return False
        if tok.k == "bar":
            return self.abs_depth == 0
        return tok.k in ("num", "id", "func", "lp", "lb", "frac", "sqrt")

    def term(self):
        e = self.unary()
        while True:
            tok = self.peek()
            if tok and tok.k == "op" and tok.v == "||":  # parallel combination, binds like multiplication
                self.take()
                r = self.unary()
                e = e * r / (e + r)
            elif tok and tok.k == "op" and tok.v in "*/":
                self.take()
                r = self.unary()
                e = e * r if tok.v == "*" else e / r
            elif self._starts_primary(tok):
                e = e * self.power()
            else:
                return e

    def unary(self):
        tok = self.peek()
        if tok and tok.k == "op" and tok.v in "+-":
            self.take()
            u = self.unary()
            return -u if tok.v == "-" else u
        return self.power()

    def power(self):
        base = self.postfix()
        tok = self.peek()
        if tok and tok.k == "op" and tok.v == "^":
            self.take()
            nxt = self.peek()
            if nxt and nxt.k == "deg":
                self.take()
                return base * sp.pi / 180
            if nxt and nxt.k == "lb" and self.peek(1) and self.peek(1).k == "deg":
                self.i += 2
                self.expect("rb", "}")
                return base * sp.pi / 180
            return base ** self.unary_noimplicit()
        return base

    def unary_noimplicit(self):
        tok = self.peek()
        if tok and tok.k == "op" and tok.v in "+-":
            self.take()
            u = self.unary_noimplicit()
            return -u if tok.v == "-" else u
        return self.power()

    def postfix(self):
        e = self.primary()
        while True:
            tok = self.peek()
            if tok and tok.k == "op" and tok.v == "!":
                self.take()
                e = sp.factorial(e)
            elif tok and tok.k == "deg":
                self.take()
                e = e * sp.pi / 180
            else:
                return e

    def group(self):
        tok = self.peek()
        if tok and tok.k == "lb":
            self.take()
            e = self.expr()
            self.expect("rb", "}")
            return e
        return self.postfix()

    def primary(self):
        tok = self.take()
        if tok is None:
            raise MathError("The expression ends too early")
        if tok.k == "num":
            return sp.Rational(tok.v) if "e" not in tok.v.lower() else sp.Float(tok.v)
        if tok.k == "id":
            return self.symbol(tok.v)
        if tok.k == "lp":
            e = self.expr()
            self.expect("rp", "a closing bracket")
            return e
        if tok.k == "lb":
            e = self.expr()
            self.expect("rb", "}")
            return e
        if tok.k == "frac":
            a = self.group()
            b = self.group()
            return a / b
        if tok.k == "sqrt":
            nth = None
            if self.peek() and self.peek().k == "lp":  # \sqrt[3]{x}
                self.take()
                nth = self.expr()
                self.expect("rp", "]")
            a = self.group() if self.peek() and self.peek().k == "lb" else self.power()
            return sp.root(a, nth) if nth is not None else sp.sqrt(a)
        if tok.k == "bar":
            self.abs_depth += 1
            e = self.expr()
            self.abs_depth -= 1
            self.expect("bar", "a closing |")
            return sp.Abs(e)
        if tok.k == "func":
            f = FUNCS[tok.v]
            power = None
            if tok.v == "log" and self.peek() and self.peek().k == "id" and self.peek().v.startswith("_"):
                pass
            if self.peek() and self.peek().k == "op" and self.peek().v == "^":  # \sin^2 x
                self.take()
                power = self.unary_noimplicit()
            nxt = self.peek()
            if tok.v == "atan2":
                self.expect("lp", "atan2(y, x)")
                y = self.expr()
                if not (self.peek() and self.peek().k == "op" and self.peek().v == ","):
                    raise MathError("atan2 takes two numbers: atan2(y, x)")
                self.take()
                x = self.expr()
                self.expect("rp", "a closing bracket")
                return sp.atan2(y, x)
            if nxt and nxt.k in ("lp", "lb"):
                self.take()
                arg = self.expr()
                self.expect("rp" if nxt.k == "lp" else "rb", "a closing bracket")
            else:
                arg = self.power()
            out = f(arg)
            return out ** power if power is not None else out
        raise MathError("Something's missing before " + (tok.v if isinstance(tok.v, str) else tok.k))

    def symbol(self, name):
        c = self.ctx
        if name in c.names:
            return sp.Symbol(name)
        if name == "pi":
            return sp.pi
        if name == "infty":
            return sp.oo
        if name == "__I__" or (name == c.imag and name not in c.names):
            return sp.I
        if name == "e":
            return sp.E
        return sp.Symbol(name)


def parse(text: str, ctx: Ctx | None = None) -> list:
    """Parse an expression or a (chain of) equation(s). Returns the list of sides."""
    text = (text or "").strip()
    if not text:
        raise MathError("Empty")
    if re.search(r"\\(log|ln)_", text) or re.search(r"\blog_", text):
        text = re.sub(r"\\?log_\{?(\d+)\}?\s*\\left\(|\\?log_\{?(\d+)\}?\s*\(", lambda m: f"__LOG{m.group(1) or m.group(2)}__(", text)
    ctx = ctx or Ctx()
    toks = []
    for piece in re.split(r"(__LOG\d+__)", text):
        if piece.startswith("__LOG"):
            toks.append(Tok("func", "log" + piece[5:-2]))
        elif piece:
            toks.extend(tokenize(piece, ctx))
    for t in toks:
        if t.k == "func" and t.v not in FUNCS and t.v.startswith("log"):
            b = int(t.v[3:])
            FUNCS[t.v] = (lambda b: (lambda x: sp.log(x, b)))(b)
    return _Parser(toks, ctx).relation()


def name_of(text: str) -> str:
    """Normalise a given's name ('R_{1}', 'R_1', '\\omega_0') to the symbol name the parser produces."""
    sides = parse(text, Ctx(imag=""))
    e = sides[0]
    if isinstance(e, sp.Symbol):
        return e.name
    raise MathError(f"'{text}' isn't a single symbol name")


def to_latex(e) -> str:
    def nm(s: sp.Symbol):
        base, _, sub = s.name.partition("_")
        b = "\\" + base if base in GREEK else base
        return b + (f"_{{{sub if len(sub) == 1 or sub.isdigit() else chr(92) + 'mathrm{' + sub + '}'}}}" if sub else "")

    return sp.latex(e, symbol_names={s: nm(s) for s in e.free_symbols}, ln_notation=True)


# =========================================================================== evaluation with units
def qeval(e, env: dict[str, Q]) -> Q:
    """Evaluate a sympy expression with each symbol's value (with units), checking dimensions as it goes."""
    if e.is_Number:
        return Q(complex(e), NONE)
    if e is sp.pi:
        return Q(math.pi)
    if e is sp.E:
        return Q(math.e)
    if e is sp.I:
        return Q(1j)
    if e.is_Symbol:
        if e.name in env:
            return env[e.name]
        raise MathError(f"{e.name} has no value yet")
    if e.is_Add:
        qs = [qeval(a, env) for a in e.args]
        d = qs[0].d
        for q in qs[1:]:
            if q.d != d and abs(q.v) > 0 and abs(qs[0].v) > 0:
                raise DimError(f"you're adding {_dname(d)} to {_dname(q.d)}")
        return Q(sum(q.v for q in qs), d)
    if e.is_Mul:
        v, d = 1 + 0j, [0] * 6
        for a in e.args:
            q = qeval(a, env)
            v *= q.v
            d = [x + y for x, y in zip(d, q.d)]
        return Q(v, tuple(d))
    if e.is_Pow:
        b, x = qeval(e.args[0], env), qeval(e.args[1], env)
        if x.d != NONE:
            raise DimError(f"an exponent can't have units ({_dname(x.d)})")
        if b.d != NONE:
            xr = complex(x.v)
            if abs(xr.imag) > 1e-12:
                raise DimError("a complex power of a quantity with units")
            d = tuple(round(k * xr.real, 9) for k in b.d)
            if any(abs(k - round(k)) > 1e-9 for k in d):
                raise DimError(f"that power leaves fractional units ({_dname(b.d)}^{xr.real:g})")
            return Q(_pow(b.v, xr.real), tuple(int(round(k)) for k in d))
        return Q(_pow(b.v, x.v), NONE)
    if isinstance(e, sp.Abs):
        q = qeval(e.args[0], env)
        return Q(abs(q.v), q.d)
    if isinstance(e, (sp.re, sp.im)):
        q = qeval(e.args[0], env)
        return Q(complex(q.v).real if isinstance(e, sp.re) else complex(q.v).imag, q.d)
    if isinstance(e, sp.arg):
        return Q(cmath.phase(qeval(e.args[0], env).v))
    if isinstance(e, sp.atan2):  # atan2(y, x): y and x just need the same units
        y, x = qeval(e.args[0], env), qeval(e.args[1], env)
        if y.d != x.d:
            raise DimError(f"atan2(y, x) needs y and x in the same units ({_dname(y.d)} vs {_dname(x.d)})")
        return Q(math.atan2(complex(y.v).real, complex(x.v).real), NONE)
    if isinstance(e, sp.Function) or isinstance(e, sp.factorial):
        qs = [qeval(a, env) for a in e.args]
        for q in qs:
            if q.d != NONE:
                raise DimError(f"{type(e).__name__}() of a quantity with units ({_dname(q.d)}): its argument must be a pure number")
        val = complex(e.func(*[sp.Float(q.v.real) + sp.I * sp.Float(q.v.imag) if isinstance(q.v, complex) else q.v for q in qs]).evalf())
        return Q(val, NONE)
    val = e.evalf()
    if val.is_Number:
        return Q(complex(val))
    raise MathError("I can't evaluate that")


def _pow(b, x):
    b, x = complex(b), complex(x)
    if b.imag == 0 and x.imag == 0 and (b.real >= 0 or float(x.real).is_integer()):
        return complex(b.real ** x.real)
    return b ** x


def _dname(d) -> str:
    names = {"V": "a voltage", "A": "a current", "Ω": "a resistance", "W": "a power", "F": "a capacitance", "H": "an inductance",
             "Hz": "a frequency", "s": "a time", "m": "a length", "kg": "a mass", "N": "a force", "J": "an energy", "C": "a charge"}
    u = dims_unit(d)
    return names.get(u, f"something in {u}" if u else "a pure number")


# =========================================================================== problems & checking
@dataclass
class Given:
    name: str
    q: Q
    unit: str
    value: float
    latex: str


class Problem:
    def __init__(self, givens: list[dict] | None = None, target: dict | None = None, imag: str = "j"):
        self.givens: dict[str, Given] = {}
        for g in givens or []:
            nm = name_of(str(g["name"]))
            sc, d = parse_unit(g.get("unit", ""))
            val = complex(g["value"]) if isinstance(g["value"], str) and "j" in g["value"] else float(g["value"])
            shown = _fmt_val(val) if isinstance(val, complex) else _fmt_num(val)
            unit_tex = f"\\,\\mathrm{{{_tex_unit(g['unit'])}}}" if g.get("unit") else ""
            self.givens[nm] = Given(nm, Q(val * sc, d), g.get("unit", ""), val, to_latex(sp.Symbol(nm)) + " = " + shown + unit_tex)
        t = target or {}
        self.target_name = name_of(t["symbol"]) if t.get("symbol") else None
        self.ctx = Ctx(set(self.givens) | ({self.target_name} if self.target_name else set()) | {name_of(x) for x in t.get("symbols", [])}, imag)
        self.target_unit = t.get("unit", "")
        self.ref = parse(t["expr"], self.ctx)[-1] if t.get("expr") else None
        self.ref_q: Q | None = None
        if t.get("value") is not None:
            sc, d = parse_unit(self.target_unit)
            self.ref_q = Q(float(t["value"]) * sc, d)
        elif self.ref is not None and self.ref.free_symbols <= {sp.Symbol(n) for n in self.givens}:
            try:
                self.ref_q = qeval(self.ref, self.env())
            except MathError:
                pass
        self.tol = float(t.get("tolerance", 0.01))

    def env(self, override: dict[str, float] | None = None) -> dict[str, Q]:
        env = {n: g.q for n, g in self.givens.items()}
        for n, v in (override or {}).items():
            if n in self.givens:
                g = self.givens[n]
                sc, d = parse_unit(g.unit)
                env[n] = Q(float(v) * sc, d)
        return env

    def prefer(self) -> list[str]:
        return [u for u in [self.target_unit] + [g.unit for g in self.givens.values()] if u]

    def parse(self, text: str):
        return parse(text, self.ctx)


def _tex_unit(u: str) -> str:
    return u.replace("Ω", "\\Omega ").replace("µ", "\\mu ").replace("μ", "\\mu ").replace("°", "^\\circ")


# ---------------------------------------------------------------- equivalence tests
_POOL = ThreadPoolExecutor(max_workers=2)


def _timed(fn, timeout=2.5):
    fut = _POOL.submit(fn)
    try:
        return fut.result(timeout=timeout)
    except _Timeout:
        return None
    except Exception:
        return None


def _num(e, vals: dict) -> complex | None:
    try:
        z = complex(e.subs(vals).evalf())
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    if not all(map(math.isfinite, (z.real, z.imag))):
        return None
    return z


def _samples(syms, n=6, seed=7):
    rng = random.Random(seed)
    return [{s: sp.Float(rng.uniform(0.4, 2.6)) for s in syms} for _ in range(n)]


def _close(a, b, rel=1e-7):
    return abs(a - b) <= rel * max(1.0, abs(a), abs(b))


def same_expr(a, b) -> bool | None:
    """Are two expressions identical as functions (random numeric test)? None if it can't tell."""
    syms = sorted(a.free_symbols | b.free_symbols, key=str)
    ok = bad = 0
    for vals in _samples(syms):
        x, y = _num(a, vals), _num(b, vals)
        if x is None or y is None:
            continue
        if _close(x, y):
            ok += 1
        else:
            bad += 1
    if ok + bad < 3:
        return None
    return bad == 0


def _follows_single(e, r) -> bool:
    """Does equation r = 0 hold whenever e = 0 does?"""
    if same_expr(r, sp.Integer(0)):
        return True  # r is an identity
    syms = sorted(e.free_symbols | r.free_symbols, key=str)
    # proportional residuals: the same equation rearranged / scaled
    ratios = []
    for vals in _samples(syms, 5, 11):
        x, y = _num(e, vals), _num(r, vals)
        if x is None or y is None or abs(x) < 1e-12:
            continue
        ratios.append(y / x)
    if len(ratios) >= 3 and all(_close(q, ratios[0], 1e-6) for q in ratios) and abs(ratios[0]) > 1e-12:
        return True
    common = [s for s in e.free_symbols if s in r.free_symbols] or list(e.free_symbols)
    common.sort(key=lambda s: (sp.degree(e, s) if e.is_polynomial(s) else 9, str(s)))
    for v in common[:3]:
        sols = _timed(lambda v=v: sp.solve(e, v), 2.5)
        if not sols:
            continue
        others = sorted((e.free_symbols | r.free_symbols) - {v}, key=str)
        good = tried = 0
        for vals in _samples(others, 5, 3):
            outs = [_num(sol, vals) for sol in sols]
            hits = [_num(r, {**vals, v: sp.Float(o.real) + sp.I * sp.Float(o.imag)}) for o in outs if o is not None]
            hits = [h for h in hits if h is not None]
            if not hits:
                continue
            tried += 1
            scale = max([1.0] + [abs(complex(x)) for x in vals.values()])
            good += any(abs(h) <= 1e-6 * scale for h in hits)
        if tried >= 3:
            return good == tried
    return False


def _follows_system(eqs: list, r, keep: set) -> bool:
    """Does r = 0 follow from the system eqs = 0 (e.g. you substituted one equation into another)?"""
    if len(eqs) < 2:
        return False
    allsyms = set().union(*(q.free_symbols for q in eqs))
    elim = [s for s in sorted(allsyms - r.free_symbols - keep, key=str)]
    rest = sorted((allsyms & r.free_symbols) - keep, key=lambda s: -sum(q.has(s) for q in eqs))
    unknowns = (elim + rest)[: len(eqs)]
    if not unknowns:
        return False
    sols = _timed(lambda: sp.solve(eqs, unknowns, dict=True), 3.0)
    if not sols:
        return False
    others = sorted((allsyms | r.free_symbols) - set(unknowns), key=str)
    good = tried = 0
    for vals in _samples(others, 5, 5):
        hits = []
        for sol in sols:
            rv = _num(r.subs(sol), vals)
            if rv is not None:
                hits.append(abs(rv))
        if hits:
            tried += 1
            good += min(hits) <= 1e-6 * max([1.0] + [abs(complex(x)) for x in vals.values()])
    return tried >= 3 and good == tried


def _equal_with_values(a, b, pb: Problem) -> bool | None:
    """Compare two sides using the given values (SI) or, if the learner typed numbers in the problem's units, those."""
    try:
        qa, qb = qeval(a, pb.env()), qeval(b, pb.env())
    except MathError:
        return None
    if qa.d == qb.d and _close(qa.v, qb.v, 1e-3):
        return True
    # numbers typed in the problem's units (e.g. 10 for 10 kΩ): compare against values in those units, units ignored
    raw = {n: Q(complex(g.value)) for n, g in pb.givens.items()}
    try:
        ra, rb = qeval(a, raw), qeval(b, raw)
    except MathError:
        ra = rb = None
    if ra is not None and _close(ra.v, rb.v, 1e-3):
        return True
    for side, q in ((a, qa), (b, qb)):  # a plain number vs. a quantity: match it in the quantity's display unit
        other = qb if side is a else qa
        if not side.free_symbols and q.d == NONE and other.d != NONE:
            for u in pb.prefer():
                sc, d = parse_unit(u)
                if d == other.d and _close(q.v * sc, other.v, 1e-3):
                    return True
    return False


def _sides_equal(a, b, pb: Problem) -> bool | None:
    s = same_expr(a, b)
    if s:
        return True
    v = _equal_with_values(a, b, pb)
    if v is not None:
        return v
    return s


def _determined(eqs: list, unknowns: set, gsyms: set) -> bool:
    """Do the earlier equations have as many equations as unknowns (so a new line about them must follow)?"""
    allu = set().union(*(q.free_symbols for q in eqs)) - gsyms
    return bool(unknowns) and unknowns <= allu and len(eqs) >= len(allu)


def check_steps(steps: list[str], pb: Problem) -> list[dict]:
    """Mark each line of the learner's working.

    status: ok (follows from earlier lines / true with the givens), slip (doesn't follow: likely an algebra error),
    new (a relation you introduced: the tutor checks it), units (dimension problem), false (wrong with the given values),
    error (can't read it), empty.
    """
    out: list[dict] = []
    eqs: list = []  # residuals of earlier equation lines
    seen: set = set()
    prev = None  # previous parsed line (list of sides)
    gsyms = {sp.Symbol(n) for n in pb.givens}
    for k, raw in enumerate(steps):
        row: dict = {"i": k}
        if not (raw or "").strip():
            out.append({**row, "status": "empty"})
            continue
        cont = raw.strip().startswith("=")  # "= 5·10/20" continues the previous line
        try:
            sides = pb.parse(raw.strip()[1:] if cont else raw)
        except MathError as e:
            out.append({**row, "status": "error", "msg": str(e)})
            continue
        except Exception:
            out.append({**row, "status": "error", "msg": "I couldn't read that line"})
            continue
        row["latex"] = " = ".join(to_latex(s) for s in sides)
        # numeric value of the last side, with the givens
        try:
            last = sides[-1]
            if last.free_symbols and last.free_symbols <= gsyms or (not last.free_symbols and len(sides) == 1):
                row["value"] = qeval(last, pb.env()).show(pb.prefer())
        except DimError as e:
            out.append({**row, "status": "units", "msg": "Units don't match: " + str(e)})
            prev = sides
            continue
        except MathError:
            pass
        status, msg = None, ""
        # a chain a = b = c: every link must hold
        for a, b in zip(sides[1:], sides[2:]):
            if _sides_equal(a, b, pb) is False:
                status, msg = "slip", f"${to_latex(a)}$ isn't equal to ${to_latex(b)}$"
                break
        if status is None and len(sides) == 1:
            if prev is None:
                status, msg = "new", "an expression to work on"
            else:
                eq = _sides_equal(prev[-1], sides[0], pb)
                status, msg = ("ok", "equal to the line above") if eq else ("slip", "not equal to the line above") if eq is False else ("new", "can't compare it with the line above")
        elif status is None:
            r = sp.expand(sides[0] - sides[1]) if len(sides) > 1 else None
            syms = r.free_symbols
            if prev is not None and len(prev) == 1 and _sides_equal(prev[0], sides[0], pb):
                status, msg = "ok", "continues the line above"
            elif eqs and (any(_follows_single(e, r) for e in reversed(eqs[-4:])) or _follows_system(eqs[-4:], r, gsyms)):
                status, msg = "ok", "follows from your lines above"
            elif syms and syms <= gsyms or not syms:
                v = _equal_with_values(sides[0], sides[1], pb)
                status, msg = ("ok", "true with the given values") if v else ("false", "not true with the given values") if v is False else ("new", "")
            elif syms - gsyms - seen:
                status, msg = "new", "a relation you brought in (new quantities); the tutor checks it"
            elif eqs and (syms - gsyms == eqs[-1].free_symbols - gsyms or _determined(eqs, syms - gsyms, gsyms)):
                # same unknowns as the line above (a rearrangement), or your earlier lines already pin these
                # quantities down: a line that doesn't follow from them is an error
                status, msg = "slip", "doesn't follow from your lines above: an algebra slip?"
            else:
                status, msg = "new", "a relation you brought in; the tutor checks it"
            eqs.append(r)
        seen |= set().union(*(s.free_symbols for s in sides))
        prev = sides
        out.append({**row, "status": status, "msg": msg})
    return out


def check_final(answer: str, unit: str, pb: Problem) -> dict:
    """Grade the final answer: symbolic match with the reference expression and/or value with units."""
    if not (answer or "").strip():
        return {"verdict": None, "msg": "no final answer"}
    try:
        e = pb.parse(answer)[-1]
    except MathError as ex:
        return {"verdict": "incorrect", "msg": f"can't read the answer: {ex}"}
    gsyms = {sp.Symbol(n) for n in pb.givens}
    res: dict = {"latex": to_latex(e)}
    if pb.ref is not None and e.free_symbols - gsyms == set() and e.free_symbols and same_expr(e, pb.ref):
        res.update(verdict="correct", msg="your formula matches")
    elif pb.ref is not None and e.free_symbols and not e.free_symbols <= gsyms:
        s = same_expr(e, pb.ref)
        res.update(verdict="correct" if s else "incorrect", msg="your formula matches" if s else "your formula doesn't match the expected one")
        return res
    try:
        q = qeval(e, pb.env())
    except DimError as ex:
        return {**res, "verdict": "incorrect", "msg": "units don't work out: " + str(ex)}
    except MathError as ex:
        return {**res, "verdict": res.get("verdict") or "incorrect", "msg": res.get("msg") or str(ex)}
    if unit.strip():
        try:
            sc, d = parse_unit(unit)
        except MathError as ex:
            return {**res, "verdict": "incorrect", "msg": str(ex)}
        if q.d == NONE:
            q = Q(q.v * sc, d)
        elif d != q.d:
            return {**res, "verdict": "incorrect", "msg": f"you wrote {unit}, but your expression gives {_dname(q.d)}"}
    res["value"] = q.show(pb.prefer())
    if res.get("verdict") == "correct" or pb.ref_q is None:
        res.setdefault("verdict", None)
        return res
    ref = pb.ref_q
    if q.d != ref.d:
        if q.d == NONE and not unit.strip():
            for u in pb.prefer():
                sc, d = parse_unit(u)
                if d == ref.d and _close(q.v * sc, ref.v, pb.tol):
                    return {**res, "verdict": "incorrect", "msg": f"the number is right, but add the unit ({u})", "close": True}
            return {**res, "verdict": "incorrect", "msg": f"missing units: the answer is {_dname(ref.d)}"}
        return {**res, "verdict": "incorrect", "msg": f"wrong kind of quantity: you have {_dname(q.d)}, it should be {_dname(ref.d)}"}
    if abs(q.v - ref.v) <= pb.tol * max(abs(ref.v), 1e-300):
        return {**res, "verdict": "correct", "msg": "the value is right"}
    ratio = abs(q.v / ref.v) if ref.v else 0
    hint = ""
    for f, w in ((1e3, "off by 1000: check a prefix (k, m, µ)"), (1e-3, "off by 1000: check a prefix (k, m, µ)"),
                 (2 * math.pi, "off by 2π: ω vs f?"), (1 / (2 * math.pi), "off by 2π: ω vs f?"), (2, "off by a factor of 2"), (0.5, "off by a factor of 2")):
        if _close(ratio, f, 1e-3):
            hint = f" ({w})"
    if _close(complex(q.v).real, -complex(ref.v).real, 1e-3):
        hint = " (sign error)"
    return {**res, "verdict": "incorrect", "msg": "the value isn't right" + hint}


LOG_DIMS = {UNITS[u][1] for u in ("Ω", "F", "H", "Hz", "S")}


def sweep_range(g: "Given") -> tuple[float, float, bool]:
    """Slider range for a given, in its own units: log for R, C, L, f; linear from 0 to 3x otherwise."""
    v = float(g.value) if not isinstance(g.value, complex) else 0.0
    if v > 0 and g.q.d in LOG_DIMS:
        return v / 10, v * 10, True
    if v > 0:
        return 0.0, 3 * v, False
    if v < 0:
        return 3 * v, 0.0, False
    return -1.0, 1.0, False


def explore(expr_text: str, pb: Problem, vary: str, values: dict[str, float], n: int = 60) -> dict:
    """Sweep one given (in its own units) and evaluate the expression: data for the what-if sliders and plot."""
    e = pb.parse(expr_text)[-1]
    g = pb.givens.get(vary)
    if g is None:
        raise MathError(f"{vary} isn't a given")
    v0 = float(values.get(vary, g.value))
    lo, hi, log = sweep_range(g)
    xs = [lo * (hi / lo) ** (k / (n - 1)) for k in range(n)] if log else [lo + (hi - lo) * k / (n - 1) for k in range(n)]
    prefer = pb.prefer()
    cur = qeval(e, pb.env(values))
    unit = next((u for u in prefer if parse_unit(u)[1] == cur.d), dims_unit(cur.d))
    sc = parse_unit(unit)[0] if unit else 1.0
    ys = []
    for x in xs:
        try:
            q = qeval(e, pb.env({**values, vary: x}))
            v = complex(q.v)
            ys.append((abs(v) if abs(v.imag) > 1e-12 * max(1, abs(v.real)) else v.real) / sc)
        except (MathError, ZeroDivisionError, OverflowError):
            ys.append(None)
    return {"xs": xs, "ys": ys, "x": v0, "current": cur.show(prefer), "unit": unit, "x_unit": g.unit, "log": log,
            "complex": isinstance(cur.real(), complex)}
