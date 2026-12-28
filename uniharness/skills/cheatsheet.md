---
name: cheatsheet
command: cheatsheet
task: true
description: Build a verified formula/cheat sheet for a topic or exam, in your lecturer's notation, saved to your notes.
blurb: "A verified formula sheet in your lecturer's notation"
---
# Cheat sheet

1. Scope: topic or whole exam? Formula sheet allowed in the exam (and size limit)? If it's for an exam that allows one, optimize for *what you'd forget under pressure*, not what you know cold.
2. Gather from the brain (`brain_search` scope course) and the materials: key results, definitions, procedures, conventions, dates/cases, whatever this subject's exam needs. Use the lecturer's notation exactly (conventions.md).
3. **Verify** everything checkable (formulas and identities with run_python/sympy; facts against the materials). Never put an unverified item on a cheat sheet.
4. For each entry: the formula, conditions/assumptions (when it applies, when it doesn't), and a one-line "why" or memory hook. Group by when you'd reach for it (by question type), not by chapter.
5. Add a short "traps" section from the learner model's misconceptions and common sign/convention errors.
6. `save_note` as "Cheat sheet: <topic>" and show a compact version. Offer a /grill on it to check it's usable.
