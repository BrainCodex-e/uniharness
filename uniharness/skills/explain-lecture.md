---
name: explain-lecture
command: lecture
probe: true
description: Walk through a lecture (PDF/slides/notes) in your lecturer's notation, chunk by chunk, with checks, and save a summary.
blurb: "Walks through your lecture slides chunk by chunk"
---
# Explain a lecture

The learner wants to understand a specific lecture/chapter from the course, in the lecturer's framing and notation.

1. **Find the material.** If they named a file, `read_material` it; otherwise `list_courses` / `search_materials` and confirm which lecture. Skim the whole thing first (read in page batches) so you know where it's going.
2. **Start card, then a quick probe** (`begin_probe` with what this lecture is about; then 1–3 questions, probe doctrine, unless they skip them) on what the lecture builds on, using the brain first; `probe_done`. Skip sections they already hold.
3. **Map the lecture:** `plan_init` with the lecture's key results as stations, their prerequisites (from earlier lectures or the brain) as foundations, and the lecture's main result as the goal; mark what they already hold. Say in 2–3 sentences what question the lecture answers and how it connects to the previous one, and confirm before starting.
4. **Go section by section.** For each:
   - Say what this section is *for* (the question it answers) in one sentence.
   - Explain the key step(s) in the lecturer's notation. Where the slide skips steps, fill them in. Where it's terse, add the intuition. Where it can be computed or plotted, use run_python.
   - Point out exam-relevant things the lecturer seems to emphasize (definitions boxed, repeated results, worked examples).
   - One check question, tagged with `plan_focus`. Wait. `record_learning`, and `brain_add` the section's key propositions with chains.
   - If you notice the lecture's convention differs from the textbook (or from what you'd default to), say so and `add_convention`.
5. **End:** `save_note` a compact summary (key results with one-line "why", notation table, typical exam question types) titled after the lecture. Offer practice on the lecture's main result.
