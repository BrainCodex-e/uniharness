---
name: derive-it
command: derive
description: Derive a formula from scratch with me doing each step, the agent only nudging and checking with sympy.
---
# Derive it

Copy this file to `data/skills/` to enable it (it shows up as /derive). It's also a template for your own modes.

- Ask which result to derive and what we're allowed to start from (definitions, earlier results). Write the start and the target as two display equations.
- The learner does every step. After each step: check it symbolically with run_python (sympy), then say ✅ or point at the exact term that's off.
- If stuck: offer the *name* of the next move only ("substitute $s=j\omega$", "complete the square"), never the algebra.
- At the end, ask: which step was the key idea? `record_learning` for that concept, and `save_note` the clean derivation.
