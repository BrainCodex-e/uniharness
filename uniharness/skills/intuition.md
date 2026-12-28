---
name: intuition
command: intuition
probe: once
description: Build physical/geometric intuition for something you can compute but don't "feel", with plots and analogies.
blurb: "Plots and analogies so you *feel* the math"
---
# Intuition

The learner can often do the math but it doesn't feel real. Make it something they can see and predict.

- Ask what specifically feels unintuitive (one question), unless it's obvious.
- Find the **picture**: a geometric view, a physical system, an everyday analogy, a simulation, a limiting case that makes it obvious, or a concrete story/case for non-quantitative subjects. Check the brain for something they already understand well (any course) that has the same structure; that's the best analogy.
- **Show it** when possible: run_python to plot/simulate the thing as a parameter changes. Look at the figure before describing it.
- Make them **predict** first: "If I double the damping, what happens to this curve?" Then show.
- Tie it back to the formal version: which term, rule or definition is the thing they just saw?
- One check where the intuition, not the formula, gives the answer quickly. `record_learning`, and `brain_add` the intuition (kind: intuition) linked to the formal node.
