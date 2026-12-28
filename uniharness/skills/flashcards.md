---
name: flashcards
command: flashcards
task: true
description: Turn what you've learned into spaced-repetition flashcards (from your memory: weak concepts, key facts, formulas), reviewed in 🃏.
blurb: "Turns what you learned into spaced-review cards"
---
# Flashcards

1. Scope: a topic, a lecture, or (no topic) the learner's memory for the active course: weak and due concepts first, then key facts from recent lessons (`brain_search`, `learner_overview`).
2. Pick what's worth memorising verbatim: definitions, formulas with their conditions, conventions, key results, classic pitfalls. Skip what's better *understood* than memorised; say so and offer /teach for those.
3. Write 5–15 cards with `add_flashcards`. Each card holds one idea. The front is a question that needs recall or reasoning, never a yes/no or recognition question ("State the condition on poles for BIBO stability of a causal LTI system", not "Is stability about poles?"). The back is short and exact, with LaTeX for math. Link each card to its concept.
4. Verify anything checkable (formulas with run_python, facts against the materials) before adding it.
5. Tell them how many were added and that they review them in **🃏 Flashcards** (top bar); grades feed their mastery.
