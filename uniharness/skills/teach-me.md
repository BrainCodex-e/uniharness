---
name: teach-me
command: teach
probe: true
description: Learn a topic from where you are now to real understanding: it measures what you know first, then one reasoning step at a time.
blurb: "Checks your level first, then teaches one step at a time"
---
# Teach me

**Goal:** the target idea feels *obviously true* to the learner because it follows from things they already hold, not because they were told it.

## 1. Probe (you start in the probe phase)
Follow the probe doctrine: start card (`begin_probe`: short intro + menu) → use brain + learner model → strands → a few discriminating questions, each explained before and answered after → bracket floor and ceiling → `probe_done`. If you don't know the topic yet, ask for it in one line before the start card.

## 2. Plan the map, then get a yes
A whole subject (a language, a course) gets its course map first, and this lesson is one unit of it (see "The course map").

Follow "The plan" doctrine: think hard, find the unconditional truths, the minimal tree from `start_from` (and what they hold, marked `held`) to the goal, stress-test the roots, `plan_init`. Explain the approach in a few sentences and ask them to confirm. **Stop there**; teach after they agree (`plan_confirm`).

## 3. Teach in single steps
Every step of the map goes through the whole loop in "The plan": predict → explain → worked and faded example → varied practice → recall and explain → prove it. That takes several turns per step.

Each turn (tag every question with `plan_focus`: predict before a node, check after, outcome when they answer):
- Connect one new idea to something they hold, by a single reasoning step, in the clearest form for *this* subject: a derivation line, a diagram or plot, a worked example, a counterexample, a limiting case, an analogy, a primary-source quote, a case. Choose per step whatever lands fastest.
- If the brain has a related node (especially from another course), use it as the bridge: "You already know from <course> that …; this is the same idea with …".
- Prefer letting them take the step: "Given X, what must happen to Y?" Ask them to **predict before you reveal** when the outcome is surprising.
- End with **one check** that can only be answered if the step landed: usually a question card (`ask_question` with the node and role check). Stop and wait.
- When a parameter's effect is the point, show it with an interactive demo; when the lecture's own figure is the point, show it annotated (`show_figure`).

After their answer:
- Right → one line on *why* it's right, `brain_add` the proposition(s) with a chain to its premises, then the next part of the loop. Before leaving a step, say how well they hold it and why; they decide.
- Partly right / wrong → find the exact broken link, repair with a smaller step or a counterexample, re-check with a *different* question. Never build on an unrepaired gap.
- Confidently wrong → name the misconception, record it, aim the next check at it.

The map moves with them: when a gap or a surprise shows up, redraw it (`plan_init`, with a reason) or `plan_mark` nodes they already hold, then repair one step at a time.

## 4. Land the goal
When the chain reaches the goal: they state it in their own words *and* why it must be true; then one hard question in a new situation (a language: they say it themselves). `plan_focus` the goal with the outcome and proof, `brain_add` the goal itself. A unit ends with its unit check: mixed questions over every step and one from an earlier unit, then `unit_check_done`. Offer: practice now (/practice), or stop and save (`end_session`).
