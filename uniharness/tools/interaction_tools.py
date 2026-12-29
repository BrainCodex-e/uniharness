"""Richer interactions: question cards, coding questions, interactive demos, annotated figures, flashcards."""

from __future__ import annotations

import base64
import io
import json
import re
import time

from ..levels import UNAIDED
from ..plan import QTYPES, focus
from ..store import safe_join
from . import Tool, ToolContext, ToolResult, obj

QKINDS = ("choice", "free", "number")
QROLES = ("probe", "predict", "check", "review", *UNAIDED)  # UNAIDED: the answer proves something (levels.py)
# How a new topic can start; the learner picks on the start card (begin_probe). Id -> what they see, what the tutor does.
WAYS = {
    "check": ("Quick check first", "Ask the first question now."),
    "overview": ("Short overview first, then the check", "Give a short overview first (what it is, why it matters, how the parts connect; "
                 "draw it if it has a shape). Don't give away what you're about to ask. Then ask the first question."),
}


# --------------------------------------------------------------------------- question cards
def t_ask(args, ctx: ToolContext) -> ToolResult:
    s = ctx.session
    kind = args.get("kind", "free")
    if kind not in QKINDS:
        return ToolResult(f"kind must be one of {QKINDS}", is_error=True)
    opts = [{"id": str(o.get("id") or chr(65 + i)), "text": str(o.get("text", ""))} for i, o in enumerate(args.get("options") or [])]
    if kind == "choice" and len(opts) < 2:
        return ToolResult("A choice question needs at least 2 options.", is_error=True)
    role = args.get("role", "check")
    node = args.get("node")
    if role in UNAIDED:
        if kind == "choice":
            return ToolResult(f"A '{role}' question needs a blank box: use kind free (or number). A pick from options can't show it.", is_error=True)
        if not str(args.get("model_answer") or "").strip() or not args.get("key_points"):
            return ToolResult(f"A '{role}' question needs model_answer and key_points (what a right answer must contain), so it's marked against something "
                              "fixed before they answer.", is_error=True)
    if node and s.plan and role in QTYPES:
        try:
            focus(s.plan, node, role)
        except Exception as e:
            return ToolResult(str(e), is_error=True)
    qid = f"q{len(s.questions) + 1}"
    public = {
        "id": qid, "kind": kind, "role": role, "prompt": args["prompt"], "options": opts,
        "thinking": bool(args.get("ask_thinking", True)), "confidence": bool(args.get("ask_confidence", role in ("probe", "check"))),
        "node": node, "unit": args.get("unit", ""), "about": str(args.get("about") or "").strip(),
    }
    s.questions[qid] = {**public, "correct": args.get("correct"), "tolerance": args.get("tolerance"),
                        "explain": str(args.get("explain") or "").strip(),
                        "model_answer": str(args.get("model_answer") or "").strip(), "key_points": [str(p) for p in args.get("key_points") or []], "answer": None, "asked": time.time()}
    return ToolResult(
        f"Question {qid} is shown to the learner as a card"
        + (" (with a box for their reasoning" + (" and a confidence rating)" if public["confidence"] else ")") if public["thinking"] else "")
        + ". End your turn now and wait: their answer arrives as the next message.",
        summary=qid, question=public, state_changed=bool(node),
    )


def grade_answer(q: dict, ans: dict) -> str | None:
    """Auto-check where possible: choice and number questions with a committed answer."""
    corr = q.get("correct")
    if corr in (None, ""):
        return None
    if q["kind"] == "choice":
        return "correct" if str(ans.get("choice")) == str(corr) else "incorrect"
    if q["kind"] == "number":
        try:
            x, c = float(ans.get("number")), float(corr)
        except (TypeError, ValueError):
            return "incorrect"
        tol = q.get("tolerance")
        tol = float(tol) if tol not in (None, "") else max(abs(c) * 0.02, 1e-9)
        # "41.8" is a rounded answer: 41.8103 is the same number given more precisely, whatever the tolerance says
        places = len(str(corr).split(".")[1]) if str(corr).strip().lstrip("+-").replace(".", "", 1).isdigit() and "." in str(corr) else None
        same = places is not None and abs(x - c) <= 0.5 * 10**-places + 1e-12
        return "correct" if same or abs(x - c) <= tol else "incorrect"
    return None


def right_answer(q: dict) -> str:
    if q["kind"] == "choice":
        o = next((o for o in q["options"] if o["id"] == str(q.get("correct"))), None)
        return f"{o['id']}) {o['text']}" if o else str(q.get("correct"))
    return f"{q.get('correct')} {q.get('unit') or ''}".strip()


def _start_message(q: dict, ans: dict) -> tuple[list[dict], None]:
    way = ans.get("way") if ans.get("way") in WAYS else "check"
    focus = [o["text"] for o in q["options"] if o["id"] in [str(x) for x in ans.get("focus") or []]]
    own = str(ans.get("text") or "").strip()
    lines = [f"[Answer to {q['id']}] {WAYS[way][0]}."]
    if focus:
        lines.append("What I want from this: " + "; ".join(focus))
    if own:
        lines.append(f"In my own words: {own}")
    return [{"type": "text", "text": "\n".join(lines)}, {"type": "text", "text": f"[tutor-only] {WAYS[way][1]}"}], None


def answer_message(q: dict, ans: dict, runner=None) -> tuple[list[dict], str | None]:
    """Turn a card answer into the learner's message (+ a tutor-only line with the auto-check).

    runner(code, tests) -> run_code result, used for code-training kinds with hidden tests. Sets q["feedback"] for the UI.
    """
    if q["kind"] in CODE_KINDS:
        return _code_kind_message(q, ans, runner)
    if q["kind"] == "solve":
        return _solve_message(q, ans)
    if q["kind"] == "start":
        return _start_message(q, ans)
    if q["kind"] == "code":
        run = ans.get("run") or {}
        lines = [f"[Answer to {q['id']}] My code:", f"```python\n{ans.get('code', '')}\n```"]
        if run:
            lines.append(f"Tests when I ran it: {run.get('passed', 0)}/{run.get('total', 0)} passed.")
        verdict = ("correct" if run.get("total") and run.get("passed") == run.get("total") else "incorrect") if run else None
    else:
        if q["kind"] == "choice":
            opt = next((o for o in q["options"] if o["id"] == str(ans.get("choice"))), {"id": ans.get("choice"), "text": ""})
            main = f"{opt['id']}) {opt['text']}"
        elif q["kind"] == "number":
            main = f"{ans.get('number')} {q.get('unit') or ''}".strip()
        else:
            main = ans.get("text", "").strip() or "(no answer)"
        lines = [f"[Answer to {q['id']}] {main}"]
        if ans.get("thinking"):
            lines.append(f"My reasoning: {ans['thinking'].strip()}")
        if ans.get("confidence"):
            lines.append(f"Confidence: {ans['confidence']}/5")
        verdict = grade_answer(q, ans)
    blocks = [{"type": "text", "text": "\n".join(lines)}]
    probe = q["role"] == "probe"
    if verdict and q["kind"] != "code" and (probe or q.get("explain")):
        q["feedback"] = {"right": right_answer(q), "why": q.get("explain") or ""}
        blocks.append({"type": "text", "text": f"[tutor-only] Auto-check: {verdict} (expected {q.get('correct')}). The card now shows them this, the right "
                       "answer and your explanation, so don't repeat those. Start your message with one or two sentences about their own "
                       "reasoning: what holds in it, and where exactly it went wrong if it did. Record it (plan_focus outcome / record_learning)."})
    elif probe and not verdict and q["kind"] == "free":
        blocks.append({"type": "text", "text": "[tutor-only] The app can't check this one, so they've seen no result yet. Start your message by saying "
                       "plainly whether it's right, partly right or wrong, and why, in one or two sentences. Record it (record_learning)."})
    elif verdict:
        exp = q.get("correct") if q["kind"] != "code" else None
        blocks.append({"type": "text", "text": f"[tutor-only] Auto-check: {verdict}" + (f" (expected {exp})" if exp not in (None, "") else "")
                       + ". Give feedback on their reasoning, record it (plan_focus outcome / record_learning)."})
    if q.get("model_answer"):
        blocks.append({"type": "text", "text": f"[tutor-only] Mark this '{q['role']}' answer against the key points: " + "; ".join(q.get("key_points") or [])
                       + f". Model answer: {q['model_answer']}\nEvery point there, in their own way = correct; some = partial; the idea missing or wrong = wrong. "
                       f"Say which point is missing. Then plan_focus with the outcome and proof '{q['role']}'."})
    return blocks, verdict


# --------------------------------------------------------------------------- coding questions
RUNNER = '''
import json, sys, traceback, io, contextlib
__learner_code = {code!r}
__tests = {tests!r}
ns = {{}}
out = io.StringIO()
result = {{"passed": 0, "total": 0, "failures": [], "error": None}}
try:
    with contextlib.redirect_stdout(out):
        exec(compile(__learner_code, "your_code.py", "exec"), ns)
except Exception:
    result["error"] = traceback.format_exc(limit=3)
if result["error"] is None:
    tns = dict(ns)
    try:
        exec(compile(__tests, "tests.py", "exec"), tns)
    except Exception:
        result["error"] = "Test setup failed: " + traceback.format_exc(limit=2)
    tests = [(k, v) for k, v in tns.items() if k.startswith("test_") and callable(v)]
    result["total"] = len(tests)
    for name, fn in tests:
        try:
            with contextlib.redirect_stdout(out):
                fn()
            result["passed"] += 1
        except AssertionError as e:
            msg = str(e)
            if not msg:
                tb = [f for f in traceback.extract_tb(e.__traceback__) if f.filename == "tests.py"]
                src = __tests.splitlines()
                msg = src[tb[-1].lineno - 1].strip() if tb and 0 < tb[-1].lineno <= len(src) else "assertion failed"
            result["failures"].append(f"{{name}}: {{msg}}")
        except Exception as e:
            result["failures"].append(f"{{name}}: {{type(e).__name__}}: {{e}}")
result["stdout"] = out.getvalue()[-3000:]
print("__RESULT__" + json.dumps(result))
'''


def run_code(code: str, tests: str, cfg, session_id: str) -> dict:
    import subprocess
    import sys

    work = cfg.sessions_dir / f"{session_id}_files"
    work.mkdir(parents=True, exist_ok=True)
    script = work / "code_run.py"
    script.write_text(RUNNER.format(code=code, tests=tests or ""), encoding="utf-8")
    try:
        p = subprocess.run([sys.executable, script.name], cwd=work, capture_output=True, text=True, timeout=cfg.python_timeout)
    except subprocess.TimeoutExpired:
        return {"passed": 0, "total": 0, "failures": [], "error": f"Timed out after {cfg.python_timeout}s (infinite loop?)", "stdout": ""}
    if "__RESULT__" not in p.stdout:
        return {"passed": 0, "total": 0, "failures": [], "error": (p.stderr or "no result")[-2000:], "stdout": ""}
    return json.loads(p.stdout.split("__RESULT__", 1)[1].strip())


def t_ask_code(args, ctx: ToolContext) -> ToolResult:
    s = ctx.session
    tests = args.get("tests", "")
    if tests and "def test_" not in tests:
        return ToolResult("tests must define functions named test_… that assert on the learner's code.", is_error=True)
    if tests:  # the tests must at least load; check them against the reference solution if one was given
        if args.get("reference"):
            r = run_code(args["reference"], tests, ctx.cfg, s.id)
            if r["error"] or r["passed"] != r["total"]:
                return ToolResult(f"Your reference solution fails your tests: {r['error'] or r['failures']}. Fix them first.", is_error=True)
    qid = f"q{len(s.questions) + 1}"
    public = {"id": qid, "kind": "code", "role": args.get("role", "check"), "prompt": args["prompt"], "language": "python",
              "starter": args.get("starter_code", ""), "has_tests": bool(tests), "node": args.get("node")}
    if public["node"] and s.plan:
        try:
            focus(s.plan, public["node"], "check")
        except Exception:
            pass
    s.questions[qid] = {**public, "tests": tests, "answer": None, "asked": time.time()}
    return ToolResult(
        f"Coding question {qid} is shown with an editor and a Run button (hidden tests: {'yes' if tests else 'no'}). End your turn and wait.",
        summary=qid, question=public,
    )


# --------------------------------------------------------------------------- code training: parsons, fill-in, predict
CODE_KINDS = ("parsons", "fill", "predict")
BLANK = re.compile(r"_{3,}")


def _lines_with_levels(code: str) -> list[tuple[str, int]]:
    out = []
    for raw in code.replace("\t", "    ").splitlines():
        if not raw.strip():
            continue
        lead = len(raw) - len(raw.lstrip(" "))
        out.append((raw.strip(), lead // 4 if lead % 4 == 0 else round(lead / 4)))
    return out


def _norm_out(t: str) -> str:
    return "\n".join(line.rstrip() for line in (t or "").replace("\r\n", "\n").strip("\n").split("\n")).strip()


def _norm_blank(t: str) -> str:
    return re.sub(r"\s+", "", (t or "")).replace('"', "'")  # spacing and quote style don't matter


def _new_qid(s) -> str:
    return f"q{len(s.questions) + 1}"


def _maybe_focus(ctx, node, role="check"):
    if node and ctx.session.plan and role in QTYPES:
        try:
            focus(ctx.session.plan, node, role)
        except Exception:
            pass


def t_parsons(args, ctx: ToolContext) -> ToolResult:
    import random

    s = ctx.session
    sol = _lines_with_levels(args.get("solution", ""))
    if len(sol) < 2:
        return ToolResult("solution needs at least 2 non-empty lines.", is_error=True)
    if len(sol) > 25:
        return ToolResult("Keep Parsons puzzles to at most 25 lines.", is_error=True)
    lang = args.get("language", "python")
    indent = bool(args.get("indentation", lang == "python"))
    tests = args.get("tests", "")
    if tests:
        if lang != "python":
            return ToolResult("tests only work for python.", is_error=True)
        code = "\n".join("    " * lv + t for t, lv in sol)
        r = run_code(code, tests, ctx.cfg, s.id)
        if r["error"] or r["passed"] != r["total"]:
            return ToolResult(f"Your solution fails your tests: {r['error'] or r['failures']}.", is_error=True)
    distract = [d.strip() for d in (args.get("distractors") or []) if d and d.strip()]
    blocks = [{"id": f"b{i}", "text": t} for i, (t, _) in enumerate(sol)] + [{"id": f"d{i}", "text": d} for i, d in enumerate(distract)]
    rng = random.Random(f"{s.id}-{len(s.questions)}")
    for _ in range(10):  # make sure the shuffle isn't already the answer
        rng.shuffle(blocks)
        if [b["id"] for b in blocks if b["id"][0] == "b"] != [f"b{i}" for i in range(len(sol))]:
            break
    qid = _new_qid(s)
    public = {"id": qid, "kind": "parsons", "role": args.get("role", "check"), "prompt": args["prompt"], "language": lang,
              "blocks": blocks, "indentation": indent, "n_distractors": len(distract), "node": args.get("node"),
              "thinking": False, "confidence": bool(args.get("ask_confidence", False))}
    _maybe_focus(ctx, public["node"], public["role"])
    s.questions[qid] = {**public, "solution": sol, "tests": tests, "answer": None, "asked": time.time()}
    return ToolResult(f"Parsons puzzle {qid} shown: {len(sol)} lines to order" + (f" (+{len(distract)} distractors)" if distract else "")
                      + (", indentation counts" if indent else "") + ". End your turn and wait.", summary=qid, question=public)


def _grade_parsons(q, ans, runner):
    by_id = {b["id"]: b["text"] for b in q["blocks"]}
    order = [i for i in (ans.get("order") or []) if i in by_id]
    levels = list(ans.get("indents") or [0] * len(order)) + [0] * len(order)
    chosen = [(by_id[i], int(levels[k]) if q["indentation"] else 0) for k, i in enumerate(order)]
    sol = [(t, lv if q["indentation"] else 0) for t, lv in q["solution"]]
    lines = []
    for k, (t, lv) in enumerate(chosen):
        st = "ok"
        if order[k].startswith("d"):
            st = "distractor"
        elif k >= len(sol) or sol[k][0] != t:
            st = "misplaced"
        elif sol[k][1] != lv:
            st = "indent"
        lines.append(st)
    code = "\n".join("    " * lv + t for t, lv in chosen)
    run = None
    if q.get("tests") and runner:
        run = runner(code, q["tests"])
        verdict = "correct" if (not run.get("error") and run.get("total") and run["passed"] == run["total"]) else "incorrect"
        if verdict == "correct":  # a different order that works is right too
            lines = ["distractor" if i.startswith("d") else "ok" for i in order]
    else:
        verdict = "correct" if chosen == sol else "incorrect"
    fb = {"lines": lines, "missing": max(0, len(sol) - sum(1 for i in order if i.startswith("b"))), "run": run}
    return code, verdict, fb


def t_fill(args, ctx: ToolContext) -> ToolResult:
    s = ctx.session
    tpl = args.get("template", "")
    n = len(BLANK.findall(tpl))
    if n == 0:
        return ToolResult("The template needs blanks written as ___ (three or more underscores).", is_error=True)
    if n > 12:
        return ToolResult("At most 12 blanks.", is_error=True)
    answers = args.get("answers") or []
    answers = [[a] if isinstance(a, str) else list(a) for a in answers]
    tests = args.get("tests", "")
    lang = args.get("language", "python")
    if not tests and len(answers) != n:
        return ToolResult(f"Give either python tests or accepted answers for each of the {n} blanks (answers: list of lists).", is_error=True)
    if tests:
        if lang != "python":
            return ToolResult("tests only work for python.", is_error=True)
        if answers and len(answers) == n:
            code = _fill_in(tpl, [a[0] for a in answers])
            r = run_code(code, tests, ctx.cfg, s.id)
            if r["error"] or r["passed"] != r["total"]:
                return ToolResult(f"Your first accepted answers fail your tests: {r['error'] or r['failures']}.", is_error=True)
    qid = _new_qid(s)
    public = {"id": qid, "kind": "fill", "role": args.get("role", "check"), "prompt": args["prompt"], "language": lang,
              "segments": BLANK.split(tpl), "node": args.get("node"), "thinking": False, "confidence": False,
              "hints": [str(h) for h in (args.get("hints") or [])][:n]}
    _maybe_focus(ctx, public["node"], public["role"])
    s.questions[qid] = {**public, "answers": answers, "tests": tests, "answer": None, "asked": time.time()}
    return ToolResult(f"Fill-in-the-blanks {qid} shown ({n} blank{'s' if n > 1 else ''}"
                      + (", checked by tests" if tests else "") + "). End your turn and wait.", summary=qid, question=public)


def _fill_in(tpl: str, vals: list[str]) -> str:
    it = iter(vals)
    return BLANK.sub(lambda m: next(it, ""), tpl)


def _grade_fill(q, ans, runner):
    vals = [str(v) for v in (ans.get("blanks") or [])]
    n = len(q["segments"]) - 1
    vals = (vals + [""] * n)[:n]
    code = "".join(seg + (vals[k] if k < n else "") for k, seg in enumerate(q["segments"]))
    per = []
    if q.get("answers"):
        per = [any(_norm_blank(v) == _norm_blank(a) for a in acc) for v, acc in zip(vals, q["answers"])]
    run = None
    if q.get("tests") and runner:
        run = runner(code, q["tests"])
        verdict = "correct" if (not run.get("error") and run.get("total") and run["passed"] == run["total"]) else "incorrect"
    else:
        verdict = "correct" if per and all(per) else "incorrect"
    return code, verdict, {"blanks": per, "run": run}


def t_predict(args, ctx: ToolContext) -> ToolResult:
    s = ctx.session
    code, lang = args.get("code", ""), args.get("language", "python")
    if not code.strip():
        return ToolResult("code is empty.", is_error=True)
    expected = args.get("output")
    if expected is None:
        if lang != "python":
            return ToolResult("For non-python code, give the exact expected output.", is_error=True)
        r = run_code(code, "", ctx.cfg, s.id)
        if r.get("error") and "Timed out" in r["error"]:
            return ToolResult(r["error"], is_error=True)
        expected = r.get("stdout", "")
        if r.get("error"):  # an exception is part of the answer: show its last line
            last = [ln for ln in r["error"].strip().splitlines() if ln.strip()][-1]
            expected = (expected + ("\n" if expected and not expected.endswith("\n") else "") + last)
    qid = _new_qid(s)
    public = {"id": qid, "kind": "predict", "role": args.get("role", "predict"), "prompt": args.get("prompt") or "What does this print?",
              "language": lang, "code": code, "node": args.get("node"), "thinking": bool(args.get("ask_thinking", True)),
              "confidence": bool(args.get("ask_confidence", True))}
    _maybe_focus(ctx, public["node"], public["role"])
    s.questions[qid] = {**public, "expected": expected, "answer": None, "asked": time.time()}
    return ToolResult(f"Predict-the-output {qid} shown. Actual output (hidden from the learner):\n```\n{expected}\n```\nEnd your turn and wait.",
                      summary=qid, question=public)


def _grade_predict(q, ans):
    got, exp = _norm_out(ans.get("text", "")), _norm_out(q.get("expected", ""))
    if got == exp:
        v = "correct"
    elif re.sub(r"\s+", "", got) == re.sub(r"\s+", "", exp):
        v = "correct"  # right values, different spacing
    else:
        v = "incorrect"
    return v, {"expected": q.get("expected", "")}


def _code_kind_message(q, ans, runner):
    k = q["kind"]
    lines = [f"[Answer to {q['id']}]"]
    if k == "parsons":
        code, verdict, fb = _grade_parsons(q, ans, runner)
        lines[0] += " My ordering:"
        lines.append(f"```{q['language']}\n{code}\n```")
        tutor = (f"line checks: {fb['lines'].count('ok')} ok, {fb['lines'].count('misplaced')} misplaced, {fb['lines'].count('indent')} wrong indent, "
                 f"{fb['lines'].count('distractor')} distractor(s) used, {fb['missing']} solution line(s) missing")
    elif k == "fill":
        code, verdict, fb = _grade_fill(q, ans, runner)
        lines[0] += " My blanks: " + " | ".join(repr(v) for v in (ans.get("blanks") or []))
        tutor = "blanks: " + (", ".join("✓" if x else "✗" for x in fb["blanks"]) if fb["blanks"] else "(test-checked)")
    else:
        verdict, fb = _grade_predict(q, ans)
        lines[0] += " I predict it prints:"
        lines.append(f"```\n{ans.get('text', '')}\n```")
        tutor = "actual output:\n```\n" + fb["expected"] + "\n```"
    run = fb.get("run")
    if run:
        tutor += f"; tests {run.get('passed', 0)}/{run.get('total', 0)}" + (f", error: {run['error'][-300:]}" if run.get("error") else "")
        if run.get("failures"):
            tutor += "; failures: " + "; ".join(run["failures"][:4])
    if ans.get("thinking"):
        lines.append(f"My reasoning: {ans['thinking'].strip()}")
    if ans.get("confidence"):
        lines.append(f"Confidence: {ans['confidence']}/5")
    q["feedback"] = fb
    blocks = [{"type": "text", "text": "\n".join(lines)},
              {"type": "text", "text": f"[tutor-only] Auto-check: {verdict}; {tutor}. They see which parts were right. Explain the "
                                       "*mental model* behind any mistake (not just the fix), record it, then step the drill up or down."}]
    return blocks, verdict


# --------------------------------------------------------------------------- solve panel (math / physics)
def solve_problem(q: dict):
    from ..mathcheck import Problem

    sp_ = q["spec"]
    return Problem(sp_.get("givens"), sp_.get("target"), sp_.get("imag", "j"))


def t_solve(args, ctx: ToolContext) -> ToolResult:
    import sympy as sp

    from ..mathcheck import MathError, sweep_range, to_latex

    s = ctx.session
    tgt = dict(args.get("target") or {})
    spec = {"givens": args.get("givens") or [], "target": tgt, "imag": args.get("imaginary_unit", "j")}
    try:
        pb = solve_problem({"spec": spec})
    except (MathError, KeyError, ValueError, TypeError) as e:
        return ToolResult(f"Can't set up that problem: {e}. Givens need name, value, unit (e.g. 'kΩ', 'm/s^2'); "
                          "target needs symbol and expr and/or value+unit.", is_error=True)
    qid = _new_qid(s)
    public = {
        "id": qid, "kind": "solve", "role": args.get("role", "check"), "prompt": args["prompt"], "node": args.get("node"),
        "givens": [{"name": n, "latex": g.latex, "value": g.value if not isinstance(g.value, complex) else None, "unit": g.unit,
                    "sym": to_latex(sp.Symbol(n)), "range": list(sweep_range(g))} for n, g in pb.givens.items()],
        "target": {"latex": to_latex(sp.Symbol(pb.target_name)) if pb.target_name else "", "unit": pb.target_unit,
                   "symbolic": pb.ref is not None and not pb.givens},
        "n_hints": len(args.get("hints") or []), "explore": bool(args.get("explore", True)) and bool(pb.givens),
        "thinking": False, "confidence": bool(args.get("ask_confidence", True)),
    }
    _maybe_focus(ctx, public["node"], public["role"])
    s.questions[qid] = {**public, "spec": spec, "hints": [str(h) for h in args.get("hints") or []], "hints_used": 0,
                        "answer": None, "asked": time.time()}
    ref = f"; reference answer: {pb.ref_q.show(pb.prefer())}" if pb.ref_q else ""
    return ToolResult(f"Solve panel {qid} shown ({len(pb.givens)} givens, {public['n_hints']} hints{ref}). The learner works it "
                      "line by line; each line is checked as they go. If they press 'stuck here' you'll get a message about one "
                      "line: help with that line only. Their full working arrives when they submit. End your turn now.",
                      summary=qid, question=public)


def _solve_message(q, ans):
    from ..mathcheck import check_final, check_steps

    pb = solve_problem(q)
    steps = [str(x) for x in (ans.get("steps") or [])][:40]
    rows = check_steps(steps, pb)
    fin = check_final(str(ans.get("final") or ""), str(ans.get("unit") or ""), pb)
    verdict = fin.get("verdict")
    marks = {"ok": "✓", "slip": "✗ slip", "new": "◐ new", "units": "⚠ units", "false": "✗ false", "error": "? unreadable", "empty": ""}
    lines = [f"[Answer to {q['id']}] My working:"]
    for r, raw in zip(rows, steps):
        if r["status"] == "empty":
            continue
        lines.append(f"{r['i'] + 1}. ${raw}$" + (f"  (= {r['value']})" if r.get("value") else ""))
    if ans.get("final"):
        lines.append(f"Final answer: ${ans['final']}$ {ans.get('unit') or ''}".rstrip())
    if ans.get("confidence"):
        lines.append(f"Confidence: {ans['confidence']}/5")
    checks = "; ".join(f"line {r['i'] + 1}: {marks.get(r['status'], r['status'])}" + (f" ({r['msg']})" if r.get("msg") and r["status"] != "ok" else "")
                       for r in rows if r["status"] != "empty")
    q["feedback"] = {"steps": rows, "final": fin}
    tutor = (f"[tutor-only] Auto-check: final answer {verdict or 'not auto-gradable'} ({fin.get('msg', '')}"
             + (f", their value {fin['value']}" if fin.get("value") else "") + f"). Line checks: {checks or 'none'}. "
             f"Hints used: {q.get('hints_used', 0)}/{len(q.get('hints') or [])}. Lines marked 'new' are relations they brought in: "
             "check those yourself. Point at the FIRST problem line, explain the idea behind it, record it. They can now use the "
             "what-if sliders to explore; suggest one thing to try.")
    return [{"type": "text", "text": "\n".join(lines)}, {"type": "text", "text": tutor}], verdict


# --------------------------------------------------------------------------- circuit lab
def t_circuit(args, ctx: ToolContext) -> ToolResult:
    from ..circuit import normalise

    try:
        c, problems = normalise(args)
    except (ValueError, TypeError) as e:
        return ToolResult(f"Can't build that circuit: {e}", is_error=True)
    nodes = c.pop("_nodes")
    work = ctx.cfg.sessions_dir / f"{ctx.session.id}_files"
    work.mkdir(parents=True, exist_ok=True)
    n = len(list(work.glob("circuit_*.json"))) + 1
    (work / f"circuit_{n}.json").write_text(json.dumps(c), encoding="utf-8")
    card = {"url": f"/circuit/?embed=1&src=/files/{ctx.session.id}/circuit_{n}.json", "title": c["title"], "height": int(args.get("height", 470)),
            "src": f"/files/{ctx.session.id}/circuit_{n}.json"}
    msg = (f"Circuit '{c['title']}' is in the learner's circuit lab (live simulator: they can run it, probe, edit, sweep). "
           f"Connectivity: {nodes}."
           + (" PROBLEMS: " + "; ".join(problems) + " (fix with another show_circuit call)." if problems else " Wiring checks out.")
           + " Their measurements come back only if they press 'Ask the tutor', so compute what you need with run_python.")
    return ToolResult(msg, summary=c["title"][:60], circuit=card)


# --------------------------------------------------------------------------- interactive demos
DEMO_SHELL = """<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<style>body{{font:15px system-ui,sans-serif;margin:12px;color:#1f2328;background:#fff}}input[type=range]{{width:220px}}label{{display:block;margin:6px 0}}</style>
</head><body>{body}</body></html>"""


def t_demo(args, ctx: ToolContext) -> ToolResult:
    html = args["html"]
    if len(html) > 300_000:
        return ToolResult("Demo too large (max 300 KB).", is_error=True)
    if "<html" not in html.lower():
        html = DEMO_SHELL.format(body=html)
    work = ctx.cfg.sessions_dir / f"{ctx.session.id}_files"
    work.mkdir(parents=True, exist_ok=True)
    n = len(list(work.glob("demo_*.html"))) + 1
    (work / f"demo_{n}.html").write_text(html, encoding="utf-8")
    demo = {"url": f"/files/{ctx.session.id}/demo_{n}.html", "title": args.get("title", "Interactive demo"), "height": int(args.get("height", 420))}
    ctx.session.mark_picture_shown()
    return ToolResult(f"Demo '{demo['title']}' is shown to the learner (sandboxed, runs in their browser). Ask them to play with it and report what they notice.",
                      summary=demo["title"], demo=demo)


# --------------------------------------------------------------------------- figures (PDF crops, images, annotations)
def _load_image(args, ctx: ToolContext):
    from PIL import Image

    src = args["source"]
    if src.startswith("session:"):
        p = safe_join(ctx.cfg.sessions_dir / f"{ctx.session.id}_files", src[8:])
    else:
        course = ctx.session.course or ""
        if "/" in src and ctx.materials.exists(src.split("/", 1)[0]) and not src.startswith(("materials/", "notes/")):
            course, src = src.split("/", 1)
        if not course:
            raise ValueError("no active course; pass 'session:<file>' or '<course>/<file>'")
        p = safe_join(ctx.materials.root / course, src)
    if not p.exists():
        raise FileNotFoundError(src)
    if p.suffix.lower() == ".pdf":
        import pypdfium2 as pdfium

        pdf = pdfium.PdfDocument(str(p))
        page_no = int(args.get("page", 1))
        if not 1 <= page_no <= len(pdf):
            raise ValueError(f"page must be 1..{len(pdf)}")
        img = pdf[page_no - 1].render(scale=2.2).to_pil()
    else:
        img = Image.open(p)
    return img.convert("RGB")


def annotate(img, annotations: list[dict]):
    from PIL import ImageDraw, ImageFont

    d = ImageDraw.Draw(img, "RGBA")
    W, H = img.size
    lw = max(3, W // 250)
    try:
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", max(16, W // 45))
    except OSError:
        font = ImageFont.load_default()
    colors = {"red": (220, 38, 38), "blue": (37, 99, 235), "green": (22, 163, 74), "orange": (234, 88, 12), "purple": (147, 51, 234), "teal": (13, 148, 136)}
    for a in annotations or []:
        c = colors.get(a.get("color", "red"), (220, 38, 38))
        X = lambda v: float(v) * W  # noqa: E731
        Y = lambda v: float(v) * H  # noqa: E731
        t = a.get("type", "box")
        if t in ("box", "highlight"):
            box = [X(a["x"]), Y(a["y"]), X(a["x2"]), Y(a["y2"])]
            if t == "highlight":
                d.rectangle(box, fill=c + (60,))
            else:
                d.rectangle(box, outline=c + (255,), width=lw)
        elif t == "circle":
            d.ellipse([X(a["x"]), Y(a["y"]), X(a["x2"]), Y(a["y2"])], outline=c + (255,), width=lw)
        elif t == "arrow":
            import math

            x1, y1, x2, y2 = X(a["x"]), Y(a["y"]), X(a["x2"]), Y(a["y2"])
            d.line([x1, y1, x2, y2], fill=c + (255,), width=lw)
            ang, L = math.atan2(y2 - y1, x2 - x1), lw * 5
            d.polygon([(x2, y2), (x2 - L * math.cos(ang - 0.45), y2 - L * math.sin(ang - 0.45)), (x2 - L * math.cos(ang + 0.45), y2 - L * math.sin(ang + 0.45))], fill=c + (255,))
        if a.get("text"):
            tx, ty = X(a.get("tx", a.get("x2", a["x"]))), Y(a.get("ty", a.get("y2", a["y"])))
            tb = d.textbbox((tx, ty), a["text"], font=font)
            d.rectangle([tb[0] - 6, tb[1] - 4, tb[2] + 6, tb[3] + 4], fill=(255, 255, 255, 230), outline=c + (255,), width=2)
            d.text((tx, ty), a["text"], fill=c + (255,), font=font)
    return img


def t_figure(args, ctx: ToolContext) -> ToolResult:
    try:
        img = _load_image(args, ctx)
    except Exception as e:
        return ToolResult(f"Can't open figure: {e}", is_error=True)
    crop = args.get("crop")
    if crop and len(crop) == 4:
        W, H = img.size
        x0, y0, x1, y1 = [max(0.0, min(1.0, float(v))) for v in crop]
        if x1 > x0 and y1 > y0:
            img = img.crop((int(x0 * W), int(y0 * H), int(x1 * W), int(y1 * H)))
    img = annotate(img, args.get("annotations") or [])
    img.thumbnail((1600, 1600))
    work = ctx.cfg.sessions_dir / f"{ctx.session.id}_files"
    work.mkdir(parents=True, exist_ok=True)
    name = f"figure_{int(time.time() * 1000) % 10**9}.png"
    img.save(work / name)
    buf = io.BytesIO()
    small = img.copy()
    small.thumbnail((1100, 1100))
    small.save(buf, "PNG")
    blocks = [{"type": "text", "text": f"Figure shown to the learner{': ' + args['caption'] if args.get('caption') else ''}. Here's what they see:"},
              {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": base64.b64encode(buf.getvalue()).decode()}}]
    return ToolResult(blocks, summary=args.get("caption", "figure")[:60], images=[f"/files/{ctx.session.id}/{name}"])


# --------------------------------------------------------------------------- flashcards
def t_cards(args, ctx: ToolContext) -> ToolResult:
    from ..flashcards import Flashcards

    fc = Flashcards.shared(ctx.cfg.data_dir / "flashcards.json")
    made, dup = 0, 0
    for c in args.get("cards") or []:
        try:
            _, new = fc.add(c.get("front", ""), c.get("back", ""), ctx.session.course, c.get("concept", ""), c.get("fact", ""))
        except ValueError:
            continue
        made += new
        dup += not new
    fc.save()
    st = fc.stats()
    return ToolResult(f"Added {made} card(s) ({dup} already existed). {st['due']} due now; the learner reviews them in 🃏 Flashcards.",
                      summary=f"+{made} flashcards", state_changed=True)


TOOLS = [
    Tool(
        "ask_question",
        "Ask the learner a question as an interactive CARD (preferred over asking in prose for probes and checks): "
        "kind choice (options), number (with unit), or free text. By default it includes a box for their reasoning "
        "(the best evidence of how they think) and, for probes/checks, a 1–5 confidence rating. For choice/number questions, "
        "give the correct answer (hidden from them) and the card is auto-checked. Roles recall (bring it back), explain (own words), hard "
        "(multi-step, new context), say (build and say it from their own language) and apply (a new case) prove understanding: a blank box, no hints. Pass the plan node and role so the map moves. "
        "After calling it, END YOUR TURN: the answer arrives as their next message.",
        obj(
            {
                "prompt": {"type": "string", "description": "the question (markdown + LaTeX)"},
                "kind": {"type": "string", "enum": list(QKINDS)},
                "options": {"type": "array", "items": {"type": "object", "properties": {"id": {"type": "string"}, "text": {"type": "string"}}, "required": ["text"]}},
                "correct": {"type": "string", "description": "option id or number; hidden from the learner"},
                "tolerance": {"type": "number", "description": "for number questions (default 2%)"},
                "unit": {"type": "string"},
                "role": {"type": "string", "enum": list(QROLES)},
                "node": {"type": "string", "description": "plan node this question is about"},
                "ask_thinking": {"type": "boolean", "default": True},
                "ask_confidence": {"type": "boolean"},
                "about": {"type": "string", "description": "2-3 plain sentences shown above the question: what it's about, any term or symbol "
                          "they need to read it, and why it matters for the goal. Never the answer or a hint to it. Required in the probe."},
                "explain": {"type": "string", "description": "why the right answer is right, in 1-3 plain sentences. Hidden until they answer, then "
                            "shown on the card with the right answer. Required in the probe when 'correct' is given."},
                "model_answer": {"type": "string", "description": "for roles recall/explain/hard/say/apply: the answer you'd accept. Hidden; you get it back when they answer"},
                "key_points": {"type": "array", "items": {"type": "string"}, "description": "for those roles: 1-5 points a right answer must contain"},
            },
            ["prompt", "kind"],
        ),
        t_ask,
        label="Question",
    ),
    Tool(
        "ask_code",
        "Give the learner a CODING question (Python) with an in-app editor and a Run button. Write hidden tests as functions "
        "named test_… that assert on what their code defines; pass a reference solution so the tests are checked first. "
        "They can run it against the tests as often as they like, then submit. End your turn after calling it.",
        obj(
            {
                "prompt": {"type": "string"},
                "starter_code": {"type": "string"},
                "tests": {"type": "string", "description": "python defining test_* functions; hidden from the learner"},
                "reference": {"type": "string", "description": "your solution, used to validate the tests (never shown)"},
                "node": {"type": "string"},
                "role": {"type": "string", "enum": list(QROLES)},
            },
            ["prompt"],
        ),
        t_ask_code,
        label="Coding question",
    ),
    Tool(
        "ask_parsons",
        "Code-training block: a PARSONS PUZZLE. The learner drags shuffled lines into order (and sets indentation), so they "
        "practise program structure without syntax friction. Give the correct solution (one line per block; for python its "
        "indentation counts), plus 1–3 distractors: plausible WRONG lines that target a misconception (off-by-one range, = vs ==, "
        "missing return, wrong loop variable). Optional python tests make any order that passes them correct. Auto-checked; "
        "they see per-line feedback. End your turn after calling it.",
        obj(
            {
                "prompt": {"type": "string"},
                "solution": {"type": "string", "description": "the correct code, one statement per line"},
                "distractors": {"type": "array", "items": {"type": "string"}},
                "language": {"type": "string", "default": "python"},
                "indentation": {"type": "boolean", "description": "learner must also indent (default: true for python)"},
                "tests": {"type": "string", "description": "optional python test_* functions"},
                "node": {"type": "string"},
                "role": {"type": "string", "enum": list(QROLES)},
            },
            ["prompt", "solution"],
        ),
        t_parsons,
        label="Code blocks",
    ),
    Tool(
        "ask_fill",
        "Code-training block: FILL IN THE BLANKS. Write the code with gaps marked ___ (a condition, a formula, a loop bound, "
        "a whole line); the learner types into each gap. Check with accepted answers per blank (list of lists of strings; "
        "whitespace-insensitive) and/or python tests (then any working answer counts). Blank the part that carries the idea, "
        "not boilerplate. hints: optional placeholder per blank. End your turn after calling it.",
        obj(
            {
                "prompt": {"type": "string"},
                "template": {"type": "string"},
                "answers": {"type": "array", "items": {"type": "array", "items": {"type": "string"}}},
                "tests": {"type": "string"},
                "hints": {"type": "array", "items": {"type": "string"}},
                "language": {"type": "string", "default": "python"},
                "node": {"type": "string"},
                "role": {"type": "string", "enum": list(QROLES)},
            },
            ["prompt", "template"],
        ),
        t_fill,
        label="Fill in the code",
    ),
    Tool(
        "ask_predict",
        "Code-training block: PREDICT THE OUTPUT (code tracing). Show a short snippet; the learner predicts exactly what it "
        "prints before running it. For python the real output is computed for you (an exception counts as output: its last "
        "line); for other languages give `output`. Great for aliasing, scope, mutability, integer division, off-by-one, "
        "recursion, numpy broadcasting. After they answer they see the real output and can run it. End your turn after calling it.",
        obj(
            {
                "code": {"type": "string"},
                "prompt": {"type": "string"},
                "language": {"type": "string", "default": "python"},
                "output": {"type": "string"},
                "node": {"type": "string"},
                "role": {"type": "string", "enum": list(QROLES)},
            },
            ["code"],
        ),
        t_predict,
        label="Predict the output",
    ),
    Tool(
        "ask_solve",
        "Open the interactive SOLVE PANEL for a math / physics / circuits problem with a numeric or symbolic answer. The "
        "learner writes their solution one line at a time in a visual equation editor (fractions, roots, Greek: no LaTeX "
        "needed), and every line is checked as they go: follows from earlier lines ✓, algebra slip ✗, new relation ◐, "
        "units mismatch ⚠. Givens appear as clickable chips and any line made of givens shows its value with units. The "
        "final answer is graded symbolically (vs target.expr) and/or as a value with units (unit conversions handled, "
        "prefix and 2π slips detected). Hints are revealed one at a time (nudge → method → first step). After they submit, "
        "what-if sliders sweep each given. givens: [{name: 'R_1' (LaTeX-style subscripts), value, unit: 'kΩ'}]; target: "
        "{symbol: 'V_{out}', expr: 'V_{in} R_2/(R_1+R_2)' (in terms of the givens' names; optional), value + unit (optional "
        "if expr is given), tolerance (relative, default 0.01), symbols: other names they may use, e.g. ['I']}. Use it "
        "instead of a plain number/free question whenever there's working to show. End your turn after calling it.",
        obj(
            {
                "prompt": {"type": "string"},
                "givens": {"type": "array", "items": {"type": "object", "properties": {"name": {"type": "string"}, "value": {"type": "number"}, "unit": {"type": "string"}}, "required": ["name", "value"]}},
                "target": {"type": "object", "properties": {"symbol": {"type": "string"}, "expr": {"type": "string"}, "value": {"type": "number"},
                                                             "unit": {"type": "string"}, "tolerance": {"type": "number"}, "symbols": {"type": "array", "items": {"type": "string"}}}},
                "hints": {"type": "array", "items": {"type": "string"}, "description": "graded: nudge, then method, then first step"},
                "imaginary_unit": {"type": "string", "enum": ["j", "i"], "default": "j"},
                "explore": {"type": "boolean", "default": True},
                "node": {"type": "string"},
                "role": {"type": "string", "enum": list(QROLES)},
            },
            ["prompt"],
        ),
        t_solve,
        label="Solve panel",
    ),
    Tool(
        "show_circuit",
        "Put a circuit in the learner's CIRCUIT LAB: a real-time simulator like Falstad/CircuitJS (moving current dots, voltage "
        "colours, oscilloscope, DC operating point, AC sweep/Bode plot, sliders). They can run it, probe it and edit it. "
        "LAYOUT on an integer grid (x right, y DOWN), one unit ≈ one grid square; keep parts 4–8 units long, the circuit about "
        "20×14. Two-terminal parts go from (x1,y1) to (x2,y2): resistor{r}, capacitor{c}, inductor{l}, vsource{v} (x1,y1 is −, "
        "x2,y2 is +), acsource{amp,freq,offset,wave:sine|square|triangle} (same polarity), isource{i} (pushes current from "
        "terminal 1 to terminal 2), switch{closed}, diode/led (anode at x1,y1), probe (a voltmeter), wire. ground{x1,y1}. "
        "Three-terminal parts sit at (x1,y1) with rot 0..3 (90° steps clockwise) and flip: npn/pnp{beta}: base (x1,y1), "
        "collector (x1+2,y1−2), emitter (x1+2,y1+2); nmos/pmos{vt,k}: gate, drain, source at the same offsets; opamp: in− "
        "(x1,y1−1), in+ (x1,y1+1), out (x1+4,y1). Parts connect where endpoints meet; an endpoint on a wire's middle joins it. "
        "Values accept prefixes ('4.7k', '10u', '1meg'). scope: [{node:[x,y]} or {element: index, what: 'v'|'i'}]; "
        "analysis: 'tran' (run), 'op' (show DC node voltages), 'ac' with ac: {probe:[x,y], fstart, fstop}; start: 'zero' "
        "(caps discharged) or 'op'; dt: timestep. You get the node connectivity back: check it.",
        obj(
            {
                "title": {"type": "string"},
                "elements": {"type": "array", "items": {"type": "object"}},
                "scope": {"type": "array", "items": {"type": "object"}},
                "analysis": {"type": "string", "enum": ["tran", "op", "ac"]},
                "ac": {"type": "object"},
                "start": {"type": "string", "enum": ["zero", "op"]},
                "dt": {"type": "string"},
                "speed": {"type": "integer"},
            },
            ["title", "elements"],
        ),
        t_circuit,
        label="Circuit lab",
    ),
    Tool(
        "show_demo",
        "Show an INTERACTIVE demonstration in the chat: a small self-contained HTML/JS page (sliders, buttons, canvas or "
        "SVG animation) that runs sandboxed in the learner's browser, e.g. a slider for damping that redraws a step response, "
        "or a draggable pole on the s-plane. No network or external scripts: write plain JS. Keep it focused on one idea, label "
        "the controls, and ask them to predict before they play.",
        obj({"title": {"type": "string"}, "html": {"type": "string"}, "height": {"type": "integer", "default": 420}}, ["title", "html"]),
        t_demo,
        label="Interactive demo",
    ),
    Tool(
        "show_figure",
        "Show a figure from the learner's own material, optionally cropped and annotated: a PDF page (lecture slide, "
        "textbook figure) or an image (their homework photo, a board photo, a plot you made). source: a course file "
        "('materials/lec3.pdf', or '<course>/materials/x.pdf') or 'session:<file>' for attachments/plots in this session. "
        "crop and annotation coordinates are fractions 0–1 (of the page, then of the crop). Annotations: arrow (x,y→x2,y2), "
        "box, circle, highlight (x,y,x2,y2), each with optional text label and color (red, blue, green, orange, purple, teal). "
        "You see the result too: check the marks land where you meant.",
        obj(
            {
                "source": {"type": "string"},
                "page": {"type": "integer"},
                "crop": {"type": "array", "items": {"type": "number"}, "description": "[x0, y0, x1, y1] fractions"},
                "annotations": {"type": "array", "items": {"type": "object"}},
                "caption": {"type": "string"},
            },
            ["source"],
        ),
        t_figure,
        label="Figure",
    ),
    Tool(
        "add_flashcards",
        "Add spaced-repetition flashcards for the learner (reviewed in the 🃏 view). One idea per card; the front is a "
        "question that requires recall or reasoning (not recognition); the back is short and exact. Link each to its concept.",
        obj(
            {
                "cards": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {"front": {"type": "string"}, "back": {"type": "string"}, "concept": {"type": "string"}, "fact": {"type": "string"}},
                        "required": ["front", "back"],
                    },
                }
            },
            ["cards"],
        ),
        t_cards,
        label="Making flashcards",
    ),
]
