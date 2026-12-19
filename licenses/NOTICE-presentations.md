# Presentation method

UniHarness's presentation feature (`uniharness/deck.py`, `uniharness/skills/presentation.md`, `uniharness/tools/deck_tools.py`)
adapts the slide-design and talk-structure guidance from Anthropic's `pptx` skill: one message per slide,
content-specific palettes, a visual on every slide, safe fonts and type-size floors, no accent bars, about 1.5–2 minutes per
slide, and checking every slide for overflow before handing a deck over.

That guidance is licensed under the Apache License 2.0; a copy is in `anthropic-skills-pptx-LICENSE.txt`. Changes: the
guidance was condensed and rewritten for a tutoring app, and turned into automatic checks. The layout engine, PowerPoint
writer (python-pptx), in-app viewer and rehearsal flow are UniHarness's own code. No code from that skill is included.
