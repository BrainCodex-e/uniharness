"""Score an AI on questions with known answers.

    uv run python evals/run.py check                      is the question file OK? (uses no AI)
    uv run python evals/run.py run --guess 15             ask the bare model, and compare with your guess
    uv run python evals/run.py run --way tutor            ask the whole tutor: instructions, tools and all
    uv run python evals/run.py compare A.json B.json      which questions changed between two runs
    uv run python evals/run.py regrade A.json             grade saved replies again (uses no AI), after fixing a question or the grading

It works in four steps: load the questions, ask each one, grade the answer, save everything.
"""

from __future__ import annotations

import argparse
import atexit
import json
import math
import re
import shutil
import tempfile
import time
from datetime import datetime
from pathlib import Path

import yaml

HERE = Path(__file__).parent
RESULTS = HERE / "results"


# ---------------------------------------------------------------- 1. load the questions

def load(path: Path) -> list[dict]:
    """Read the question file, and stop with a clear message if something is missing."""
    questions, problems, seen = yaml.safe_load(path.read_text(encoding="utf-8")) or [], [], set()
    for n, q in enumerate(questions, 1):
        name = q.get("id") or f"question {n}"
        for field in ("id", "ask", "answer"):
            if q.get(field) in (None, ""):
                problems.append(f"{name}: '{field}' is missing")
        if isinstance(q.get("answer"), bool):  # YAML turns a bare yes / no into true / false
            problems.append(f'{name}: put quotes around the answer: "yes" or "no"')
        elif isinstance(q.get("answer"), (int, float)) and "unit" not in q:
            problems.append(f"{name}: say which unit the number is in (unit: none if it has none)")
        if name in seen:
            problems.append(f"{name}: this id is used twice")
        seen.add(name)
    if problems or not questions:
        raise SystemExit("Fix these first:\n  " + "\n  ".join(problems or ["there are no questions in the file"]))
    return questions


# ---------------------------------------------------------------- 2. ask

def prompt_for(q: dict) -> str:
    """Every model gets the same words. A fixed last line lets a program read the answer."""
    unit = q.get("unit")
    if isinstance(q["answer"], str):
        form = "only the answer in a few words, no explanation"
    else:
        form = "only a number" + (f", in {unit}" if unit and unit != "none" else "")
    return f"{q['ask']}\n\nSolve it now, without asking me anything. End with one line: ANSWER: <{form}>"


def make_asker(way: str, agent: str, model: str | None, mode: str | None = None):
    """Return a function: prompt -> reply. Nothing here reads or changes your own chats and memory."""
    from uniharness import backends
    from uniharness.config import Config

    folder = Path(tempfile.mkdtemp(prefix="uniharness-eval-"))  # deleted at the end
    atexit.register(shutil.rmtree, folder, ignore_errors=True)

    def empty_copy():
        cfg = Config(data_dir=Path(tempfile.mkdtemp(dir=folder)))
        cfg.ensure_dirs()
        return cfg

    cfg = empty_copy()
    settings = {**backends.load_settings(cfg), "web": {"enabled": False}}  # otherwise it could look the answer up
    llm = backends.make_backend(cfg, settings, kind=agent, model=model)

    if way == "model":
        if hasattr(llm, "brain_model"):
            llm.brain_model = model  # one-off questions use this one
        return lambda prompt: llm.complete(prompt, max_tokens=4000)

    from uniharness.agent import Agent

    def ask_tutor(prompt: str) -> str:
        tutor = Agent(empty_copy(), llm)  # a new chat with an empty memory each time, so one question can't help the next
        tutor._maybe_extract = lambda: None  # don't spend your plan on saving test chats to a brain
        if mode:
            tutor.choose_skills([mode])
        seen = []
        for event in tutor.send(prompt):
            if event["type"] == "error":
                raise RuntimeError(event.get("message") or "the tutor stopped with an error")
            if event["type"] == "text":
                seen.append(event["text"])
            if event["type"] == "tool_end" and event.get("question"):  # a question card is part of what the student sees
                seen.append("\n[card] " + " ".join(str(event["question"][k]) for k in ("about", "prompt", "question", "title") if event["question"].get(k)) + "\n")
        return "".join(seen)

    return ask_tutor


# ---------------------------------------------------------------- 3. grade

def final_answer(reply: str) -> str | None:
    """The text after the last 'ANSWER:'."""
    found = re.findall(r"ANSWER\s*:\**\s*(.+)", reply, re.I)
    return found[-1].strip(" *$`.") if found else None


def to_number(text: str) -> float | None:
    """'62.5°', '-1.2 x 10^-3 m' and '1,500' as numbers."""
    text = text.replace("−", "-").replace("\\times", "x").replace("×", "x").replace("\\cdot", "x").replace("{", "").replace("}", "")
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)
    m = re.search(r"([-+]?\d*\.?\d+(?:e[-+]?\d+)?)(?:\s*x\s*10\s*\^?\s*([-+]?\d+))?", text, re.I)
    return float(m[1]) * 10 ** int(m[2] or 0) if m else None


YES_NO = {"yes", "no", "כן", "לא"}


def plain(text) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", str(text).lower()).split())


def grade(q: dict, reply: str) -> tuple[str, str | None]:
    """'right', 'wrong', or 'unreadable' (it answered, but not in the form we asked for)."""
    given = final_answer(reply)
    if given is None:
        return "unreadable", None
    if isinstance(q["answer"], str):
        # "Virtual (upright, magnified)" is still "virtual"
        said, good = plain(re.sub(r"\(.*", "", given)) or plain(given), {plain(a) for a in [q["answer"], *(q.get("accept") or [])]}
        if good & YES_NO:  # "No, because..." is still a no
            said = said if said in good else said.split(" ")[0]
        ok = said in good
    else:
        number = to_number(given)
        if number is None:
            return "unreadable", given
        ok = math.isclose(number, q["answer"], rel_tol=q.get("within", 0.01), abs_tol=1e-12)
    return ("right" if ok else "wrong"), given


def likely_range(right: int, total: int) -> tuple[int, int]:
    """The true score is probably (95%) between these percentages. Few questions give a wide range (Wilson interval)."""
    if not total:
        return 0, 100
    z, p = 1.96, right / total
    mid, spread = p + z * z / (2 * total), z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total))
    return round(100 * (mid - spread) / (1 + z * z / total)), round(100 * (mid + spread) / (1 + z * z / total))


# ---------------------------------------------------------------- 4. run, save, compare

def run(a) -> None:
    questions = load(a.questions)
    if a.only:
        questions = [q for q in questions if q["id"] in a.only]
    ask = make_asker(a.way, a.agent, a.model)
    RESULTS.mkdir(exist_ok=True)
    name = "-".join([datetime.now().strftime("%Y%m%d-%H%M%S"), a.way, a.agent, re.sub(r"\W+", "-", a.model or "default")])
    path = RESULTS / f"{name}.json"
    out = {"way": a.way, "agent": a.agent, "model": a.model or "default", "guess": a.guess, "note": a.note, "answers": []}
    failed_in_a_row = 0
    for q in questions:
        start = time.time()
        try:
            reply = ask(prompt_for(q))
            result, given = grade(q, reply) if reply.strip() else ("failed", None)
        except Exception as e:  # no connection or no plan left says nothing about how clever the model is
            reply, result, given = str(e), "failed", None
        seconds = round(time.time() - start, 1)
        out["answers"].append({"id": q["id"], "topic": q.get("topic", ""), "result": result, "given": given,
                               "expected": q["answer"], "seconds": seconds, "reply": reply})
        path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")  # after each one: Ctrl+C loses nothing
        print(f"{ {'right': '✓', 'wrong': '✗'}.get(result, '?') } {q['id']}: {result}, said {given!r}, expected {q['answer']!r} ({seconds}s)", flush=True)
        failed_in_a_row = failed_in_a_row + 1 if result == "failed" else 0
        if failed_in_a_row == 3:
            print("Stopped: three questions in a row got no answer. Last message:", reply[:300])
            break
    report(out)
    print("Saved:", path)


def regrade(a) -> None:
    questions, path = {q["id"]: q for q in load(a.questions)}, Path(a.first)
    out = json.loads(path.read_text(encoding="utf-8"))
    for x in out["answers"]:
        q = questions.get(x["id"])
        if q and x["result"] != "failed":
            before, (x["result"], x["given"]), x["expected"] = x["result"], grade(q, x["reply"]), q["answer"]
            if before != x["result"]:
                print(f"{x['id']}: {before} -> {x['result']} (said {x['given']!r})")
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    report(out)


def report(out: dict) -> None:
    answers = [x for x in out["answers"] if x["result"] != "failed"]
    right = sum(x["result"] == "right" for x in answers)
    low, high = likely_range(right, len(answers))
    print(f"\n{right} of {len(answers)} right. The true score is probably between {low}% and {high}%.")
    if out.get("guess") is not None:
        print(f"You guessed {out['guess']}.")
    for topic in sorted({x["topic"] for x in answers if x["topic"]}):
        rows = [x for x in answers if x["topic"] == topic]
        print(f"  {topic}: {sum(x['result'] == 'right' for x in rows)} of {len(rows)}")
    for result, meaning in (("unreadable", "didn't end with a readable answer"), ("failed", "got no answer at all, not counted")):
        n = sum(x["result"] == result for x in out["answers"])
        if n:
            print(f"  {n} {meaning}")


def compare(a) -> None:
    one, two = (json.loads(Path(p).read_text(encoding="utf-8")) for p in (a.first, a.second))
    old, new = ({x["id"]: x for x in r["answers"] if x["result"] != "failed"} for r in (one, two))
    both = [i for i in old if i in new]
    score = lambda r: sum(r[i]["result"] == "right" for i in both)  # noqa: E731
    print(f"{len(both)} questions in both runs: {score(old)} right -> {score(new)} right")
    for title, was, now in (("Got better", False, True), ("Got worse", True, False)):
        rows = [i for i in both if (old[i]["result"] == "right") == was and (new[i]["result"] == "right") == now]
        print(f"{title}: {', '.join(rows) or 'none'}")


def main() -> None:
    p = argparse.ArgumentParser(description="Score an AI on questions with known answers.")
    sub = p.add_subparsers(dest="do", required=True)
    for name in ("check", "run"):
        s = sub.add_parser(name)
        s.add_argument("--questions", type=Path, default=HERE / "optics.yaml")
        if name == "run":
            s.add_argument("--way", choices=["model", "tutor"], default="model", help="the bare model, or the whole tutor")
            s.add_argument("--agent", default="claude-code", help="claude-code, codex, or openai-compatible (a local model)")
            s.add_argument("--model", help="for example opus, sonnet, haiku or qwen3.5:4b")
            s.add_argument("--only", nargs="+", metavar="ID", help="just these questions")
            s.add_argument("--guess", type=int, help="how many you think it gets right")
            s.add_argument("--note", default="", help="what you changed since the last run")
    s = sub.add_parser("regrade")
    s.add_argument("first")
    s.add_argument("--questions", type=Path, default=HERE / "optics.yaml")
    s = sub.add_parser("compare")
    s.add_argument("first")
    s.add_argument("second")
    a = p.parse_args()
    if a.do == "check":
        print(f"{len(load(a.questions))} questions, all complete.")
    else:
        {"run": run, "compare": compare, "regrade": regrade}[a.do](a)


if __name__ == "__main__":
    main()
