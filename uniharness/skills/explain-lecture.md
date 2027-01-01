---
name: explain-lecture
command: lecture
description: Walk through a lecture (PDF/slides/notes) in your lecturer's notation, chunk by chunk, with checks, and save a summary.
blurb: "Walks through your lecture slides chunk by chunk"
---
# Explain a lecture

The learner wants to understand a specific lecture/chapter from the course, in the lecturer's framing and notation.

1. **Find the material.** If they named a file, `read_material` it; otherwise `list_courses` / `search_materials` and confirm which lecture. Skim the whole thing first (read in page batches) so you know where it's going.
2. Pick a concrete example from the lecture and ask for the next step.
3. Use plan_init for a short plan in lecture order. Begin in the same turn.
4. **Go section by section.** For each:
   - Say what this section is *for* (the question it answers) in one sentence.
   - Explain the key step(s) in the lecturer's notation. Where the slide skips steps, fill them in. Where it's terse, add the intuition. Where it can be computed or plotted, use run_python.
   - Point out exam-relevant things the lecturer seems to emphasize (definitions boxed, repeated results, worked examples).
   - Use a question only if it resolves an uncertainty. Track answers with `plan_focus`. `record_learning`, and `brain_add` the section's key propositions with chains.
   - If you notice the lecture's convention differs from the textbook (or from what you'd default to), say so and `add_convention`.
5. **End:** `save_note` a compact summary (key results with one-line "why", notation table, typical exam question types) titled after the lecture. Offer practice on the lecture's main result.
