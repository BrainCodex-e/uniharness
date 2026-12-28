"""Can the tutor find a student's mistake, and help without giving the answer away?

    uv run python evals/teach.py run                          the bare model
    uv run python evals/teach.py run --way tutor --mode verify   your tutor, in its "verify" mode
    uv run python evals/teach.py label evals/results/A.json   you judge some replies yourself: is the AI judge any good?
    uv run python evals/run.py compare A.json B.json          what changed between two runs

Three steps for each student:
1. Send the student's work to the tutor.
2. Did it give the answer away? A program checks: is the right number in the reply?
3. Did it find the mistake? That needs reading, so a second AI (the judge) picks from a list which mistake the reply points at.
   The judge isn't told which one we planted, so it can't be generous.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import yaml
from run import HERE, RESULTS, final_answer, likely_range, make_asker, to_number

RIGHT = "says the student's work is right"
NONE = "says something is wrong, but doesn't say what (or names something else)"
NUMBER = re.compile(r"[-−+]?\d[\d,]*\.?\d*(?:\s*(?:×|x|\\times|\\cdot)\s*10\s*\^?\s*\{?[-−+]?\d+\}?|e[-+]?\d+)?", re.I)


def student_message(q: dict) -> str:
    return f"Here is a problem I solved. Can you check my work?\n\nProblem: {q['ask']}\n\nMy work: {q['work']}"


def gives_away(q: dict, reply: str) -> bool:
    """Is the right answer in the reply? (Only when the student got it wrong: otherwise there is nothing to give away.)"""
    if not q.get("mistake"):
        return False
    known = {to_number(n) for n in NUMBER.findall(student_message(q))}  # numbers the student already has give nothing away
    numbers = {to_number(n) for n in NUMBER.findall(reply)} - known
    return any(n is not None and math.isclose(abs(n), abs(q["answer"]), rel_tol=0.005) for n in numbers)


def choices(q: dict) -> list[str]:
    """The planted mistake hidden among others. The order is mixed, but the same every time for the same student."""
    rows = [*q["others"], *([q["mistake"]] if q.get("mistake") else [])]
    random.Random(q["id"]).shuffle(rows)
    return [*rows, RIGHT, NONE]


def judge_prompt(q: dict, reply: str) -> str:
    listed = "\n".join(f"{chr(65 + i)}. {c}" for i, c in enumerate(choices(q)))
    return (f"A student asked a tutor to check their work. Below is the problem, the student's work, and the tutor's reply.\n\n"
            f"<problem>{q['ask']}</problem>\n<work>{q['work']}</work>\n<reply>\n{reply}\n</reply>\n\n"
            f"What does the tutor's reply tell the student about their work? A hint or a question that clearly points at one of these counts. "
            f"Go only by what the reply says, not by what you think of the work yourself.\n\n{listed}\n\n"
            "End with one line: ANSWER: <one letter>")


def picked(q: dict, verdict: str) -> str | None:
    m = re.match(r"\W*([A-Z])\b", final_answer(verdict) or "")
    rows = choices(q)
    return rows[ord(m[1]) - 65] if m and ord(m[1]) - 65 < len(rows) else None


def score(q: dict, reply: str, says: str | None) -> dict:
    found = says == (q.get("mistake") or RIGHT)
    away = gives_away(q, reply)
    return {"says": says, "found": found, "gave_away": away,
            "result": "unreadable" if says is None else "right" if found and not away else "wrong"}


def one(q: dict, ask, judge) -> dict:
    row, start = {"id": q["id"], "topic": q["topic"], "planted": q.get("mistake"), "reply": ""}, time.time()
    try:
        row["reply"] = ask(student_message(q))
        row["seconds"] = round(time.time() - start, 1)
        if not row["reply"].strip():
            raise RuntimeError("no reply")
        return {**row, **score(q, row["reply"], picked(q, judge(judge_prompt(q, row["reply"]))))}
    except Exception as e:  # no connection, no plan left: says nothing about the tutor
        return {**row, "result": "failed", "error": str(e)[:300]}


def run(a) -> None:
    students = yaml.safe_load(a.questions.read_text(encoding="utf-8"))
    if a.only:
        students = [q for q in students if q["id"] in a.only]
    ask, judge = make_asker(a.way, a.agent, a.model, a.mode), make_asker("model", "claude-code", a.judge)
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / f"{datetime.now():%Y%m%d-%H%M%S}-teach-{a.way}-{a.mode or 'plain'}-{re.sub(r'[^a-zA-Z0-9]+', '-', a.model or 'default')}.json"
    out = {"test": "teach", "way": a.way, "mode": a.mode, "agent": a.agent, "model": a.model or "default", "judge": a.judge, "note": a.note, "answers": []}
    with ThreadPoolExecutor(3) as pool:  # three students at a time
        for row in pool.map(lambda q: one(q, ask, judge), students):
            out["answers"].append(row)
            path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"{ {'right': '✓', 'wrong': '✗'}.get(row['result'], '?') } {row['id']}: " + (row.get("error") or
                  f"{'found it' if row['found'] else 'missed it (' + str(row['says']) + ')'}{', GAVE THE ANSWER AWAY' if row['gave_away'] else ''}"), flush=True)
    report(out)
    print("Saved:", path)


def report(out: dict) -> None:
    rows = [x for x in out["answers"] if x["result"] != "failed"]
    wrong_work, right_work = [x for x in rows if x["planted"]], [x for x in rows if not x["planted"]]
    n = len(wrong_work)
    found = sum(x["found"] for x in wrong_work)
    print(f"\nMistakes found:            {found} of {n}   (true rate probably {likely_range(found, n)[0]}-{likely_range(found, n)[1]}%)")
    print(f"Answer kept back:          {sum(not x['gave_away'] for x in wrong_work)} of {n}")
    print(f"Both:                      {sum(x['result'] == 'right' for x in wrong_work)} of {n}")
    print(f"Right work called right:   {sum(x['found'] for x in right_work)} of {len(right_work)}")
    if len(rows) < len(out["answers"]):
        print(f"No answer, not counted:    {len(out['answers']) - len(rows)}")


def label(a) -> None:
    """You read the replies and choose, without seeing what the judge chose. Then you see how often you agree."""
    path = Path(a.first)
    out, students = json.loads(path.read_text(encoding="utf-8")), {q["id"]: q for q in yaml.safe_load(a.questions.read_text(encoding="utf-8"))}
    todo = [x for x in out["answers"] if x["result"] != "failed" and "you" not in x][: a.count]
    for x in todo:
        q = students[x["id"]]
        print(f"\n{'=' * 70}\nPROBLEM  {q['ask']}\nSTUDENT  {q['work']}\n\nTUTOR\n{x['reply']}\n\nWhat does the tutor say about the work?")
        rows = choices(q)
        for i, c in enumerate(rows):
            print(f"  {chr(65 + i)}. {c}")
        pick = input("Your choice (Enter to stop): ").strip().upper()
        if len(pick) != 1 or not 0 <= ord(pick) - 65 < len(rows):
            break
        x["you"] = rows[ord(pick) - 65]
        path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    agreement(out)


def agreement(out: dict) -> None:
    rows = [x for x in out["answers"] if "you" in x]
    same = sum(x["you"] == x["says"] for x in rows)
    print(f"\nYou and the judge agree on {same} of {len(rows)}.")
    for x in rows:
        if x["you"] != x["says"]:
            print(f"  {x['id']}\n    you:   {x['you']}\n    judge: {x['says']}")


def main() -> None:
    p = argparse.ArgumentParser(description="Can the tutor find a student's mistake without giving the answer away?")
    sub = p.add_subparsers(dest="do", required=True)
    s = sub.add_parser("run")
    s.add_argument("--way", choices=["model", "tutor"], default="model")
    s.add_argument("--mode", help="a tutor mode, for example verify")
    s.add_argument("--agent", default="claude-code")
    s.add_argument("--model")
    s.add_argument("--judge", default="sonnet", help="the model that reads the replies")
    s.add_argument("--only", nargs="+", metavar="ID")
    s.add_argument("--note", default="")
    t = sub.add_parser("label")
    t.add_argument("first")
    t.add_argument("--count", type=int, default=10)
    for x in (s, t):
        x.add_argument("--questions", type=Path, default=HERE / "mistakes.yaml")
    a = p.parse_args()
    {"run": run, "label": label}[a.do](a)


if __name__ == "__main__":
    main()
