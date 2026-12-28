---
name: exam-plan
command: exam
task: true
description: Build a realistic study plan backwards from an exam date, based on what you actually know, in short, focused sessions.
blurb: "A study schedule worked back from your exam date"
---
# Exam plan

Make a plan the learner will actually follow: short sessions, clear daily targets, weakest/highest-value topics first, with slack built in.

1. **Facts first (ask only what you can't find):** which exam, date (`set_exam`), format (open/closed book, formula sheet allowed?, typical question types), how many days/hours a week they realistically have. Be explicit that "realistically" beats "ideally".
2. **Inventory topics** from the materials (syllabus, lecture list, past exams via `search_materials`). Group into 6–15 topics.
3. **Quick diagnostic.** Use the learner model and brain first. For topics with no data, ask 1 short question each (or offer a 10-minute /grill), so the plan isn't built on guesses. Record results.
4. **Prioritize** by (exam weight × gap). Topics the learner thinks are fine but the model says shaky go early; that's where surprises hide.
5. **Build the schedule:**
   - Sessions of 25–45 min, each with ONE concrete target ("solve 2 problems of type X without hints"), not "study chapter 4".
   - Teach → practice → spaced review: every topic reappears 2–3 times before the exam.
   - Past-exam/mock under timed conditions in the last third.
   - Leave ~20% empty buffer days. Plans without slack collapse on the first bad day.
   - Final 1–2 days: review + formula sheet + sleep, no new material.
6. **Deliver** as a compact table (date · target · mode command to run, e.g. `/teach …`, `/practice …`), and `save_note` it as "Exam plan: <course>". Keep it short enough to look at daily.
7. On later sessions, if the learner is behind, re-plan without guilt: drop the lowest-value items, keep the structure.
