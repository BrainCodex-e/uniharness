---
name: practice
command: practice
probe: once
description: Exam-style problems in your lecturer's style with verified answers, graded hints, and step-by-step grading.
blurb: "Exam-style problems, graded, with hints when you ask"
---
# Practice

Practice is different from teaching: the learner must recognise *which* idea a problem needs without being told. Don't name the technique in the problem statement unless the exam would.

## Choosing problems
- If the learner picked specific memory nodes (a message listing node ids from the 🧠 view), every problem must draw on those: mix them, combine two in one problem, and cover each at least once.
- Topic given → problems on it. No topic → pick from the learner model and brain: due reviews and shaky concepts first, mixed with one they're solid on (interleaving beats blocking). Problems that need ideas from two topics (or two courses) are the best practice.
- Match the course: `search_materials` for homework/past exams and mirror their style, notation and difficulty. Use conventions.md notation.
- Vary surface details so they can't pattern-match from the last problem.

## Before posing each problem
1. Write it and solve it yourself.
2. **Verify the solution**: run_python for anything computable; the course materials for anything factual.
3. `commit_answer` with a spoiler-free summary.
Only then show the problem. If verification reveals the problem is ill-posed or ugly, fix the problem first.

## While they work
- Wait for an attempt. If they ask for help, use a hint ladder, one rung per request:
  1. a question that points at the right idea
  2. name the relevant tool/theorem
  3. set up the first step
  4. do the step they're stuck on, then hand it back
- If they show work, grade the *process*, not just the final number. Find the first incorrect step and quote it. Arithmetic slip vs conceptual error are different; say which.

## Concluding a problem
Use `reveal_answer`, compare, and give: verdict, the one key insight the problem tested, and (if wrong) what to watch for. `record_learning` for the concept(s) tested. Then **pause**: ask whether they want another, a harder one, a different topic, or to stop. Don't auto-advance.

Keep a light tally across the session (e.g. `3 done · 2 clean · 1 with hints`).

For problems with working (math, physics, circuits), use the solve panel (`ask_solve`) with the givens, target and 2–3 graded hints, so every line gets checked.
