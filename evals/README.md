# Evals: scoring the AI

Tests check that code works. Evals check that the AI's *answers* are good: a fixed set of questions with known answers, scored the same way every time.

## Steps

1. The questions are in `optics.yaml`. To add one, put how you know the answer in `why`.
2. Check the file (uses no AI): `uv run python evals/run.py check`
3. Guess the score, then run it: `uv run python evals/run.py run --guess 15 --note "first run"`
4. Read every ✗ in the saved file in `results/`. Is the model wrong, or the question, or the grading?
5. Change one thing, run again, and compare: `uv run python evals/run.py compare evals/results/A.json evals/results/B.json`

`--way model` (the default) asks the bare model. `--way tutor` asks the whole tutor, with its instructions and tools, in an empty copy: your own chats and memory aren't used or changed. Web search is off in both. `--model` and `--agent` pick who answers. Each run uses your plan.

Fixed a question or the grading? `uv run python evals/run.py regrade evals/results/A.json` grades the saved replies again, without AI.

## Where the right answers come from

Never from the AI being tested. `uv run python evals/truth.py` calculates each answer twice: with the course formula, and another way (following rays, finding the fastest path, adding up waves). Both must agree. For questions you can't calculate, use a source with solutions, such as the problem sets and exams of [MIT 2.71 Optics](https://ocw.mit.edu/courses/2-71-optics-spring-2009/pages/assignments/).

## Testing the teaching, not the physics

`teach.py` sends the tutor 15 student solutions with one planted mistake each (`mistakes.yaml`), and 3 that are right:

```bash
uv run python evals/teach.py run --model haiku                             # the bare model
uv run python evals/teach.py run --way tutor --mode verify --model haiku   # your tutor
uv run python evals/teach.py label evals/results/A.json                    # you judge 10 replies yourself
```

- **Did it give the answer away?** A program looks for the right number in the reply.
- **Did it find the mistake?** Another AI (the judge) picks from a list which mistake the reply points at. It isn't told which one was planted.
- **Is the judge any good?** That's what `label` is for: you choose without seeing the judge's choice, and it shows where you disagree. Do this before you quote any score.

`truth.py` checks that each planted mistake really gives the number the student said.

## Read the score with care

- **20 questions are few.** 15 of 20 means the true score is probably between 53% and 89%, so one or two questions more or less is not an improvement.
- **The same model can answer differently twice.** Run it again before believing a small change.
- **The grader can be wrong too.** In its first try here it marked "No, light goes from lower to higher index" as wrong, because it expected exactly "no". Always read the misses.
