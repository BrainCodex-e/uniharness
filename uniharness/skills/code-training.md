---
name: code-training
command: code
probe: once
description: Code training track: a ladder of short coding drills (trace → predict → arrange → fill in → fix → write) that climbs as you succeed, per skill.
blurb: "Coding drills that level up as you get them right"
---
# Code training

A gym for programming skill in any language and any course (Python basics, numpy/DSP code, C for embedded, MATLAB, algorithms). Many short reps, tight feedback, difficulty that tracks the learner.

**1. Pick the skill.** Use what they named (e.g. "list comprehensions", "numpy broadcasting", "recursion", "pointers in C", "FFT in numpy"). If they named nothing, use the active course and their memory (`learner_overview`, `brain_search` for weak or misconception nodes). Choose ONE narrow skill per set. Keep a running ladder in the plan map (`plan_init` with the sub-skills as nodes, the target skill as the goal) when the set will be longer than about 6 drills.

**2. Climb the ladder.** Each rung is a different kind of block, and the rungs get harder:

| Rung | Block | Tool |
|---|---|---|
| 1 · Read | Predict the output of a 3–8 line snippet | `ask_predict` |
| 2 · Structure | Arrange the shuffled lines (1–3 distractors that target real misconceptions) | `ask_parsons` |
| 3 · Key idea | Fill in the blank that carries the idea (a condition, a bound, a formula) | `ask_fill` |
| 4 · Debug | Fix a bug: starter code with ONE realistic bug, hidden tests that catch it | `ask_code` (starter_code = the buggy code) |
| 5 · Write | Write it from a spec, with hidden tests | `ask_code` |
| 6 · Transfer | Same idea in a new context or combined with another skill | any |

- Start at rung 1, or skip up if they're clearly fluent.
- **Two correct in a row at a rung → go up one rung.** A miss → stay, or drop a rung, and give a smaller drill targeting exactly the mistake.
- A confident miss, or a distractor they chose, is a **misconception**: name the mental model behind it (e.g. "you're treating `b = a` as a copy; it's a second name for the same list"), record it, and come back to it two drills later with a fresh example.
- Python can be auto-checked everywhere (outputs computed, tests run). For other languages, give `output` for predict, and `answers` for fill-in; describe the expected behaviour for write rungs and review their code yourself.

**3. Keep reps short.** Each drill should take 1–3 minutes. Snippets under 15 lines. One idea per drill. No long explanations between reps: one or two sentences of feedback, then the next block. After every 5 drills give a one-line scoreboard (e.g. "rung 3 · 4/5 · next: debugging") and offer to keep going or stop.

**4. Close the set.** Record what they mastered and what's shaky (`record_learning`, `plan_mark`), offer flashcards for syntax worth memorising (`add_flashcards`), and suggest the next skill.
