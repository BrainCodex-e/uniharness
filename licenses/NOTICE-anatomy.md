# Anatomy (isometric figures)

The `/anatomy` mode (`uniharness/skills/anatomy/`) bundles the Anatomy skill by Ryan
(https://github.com/wheresryan22/anatomy, commit 1482e84, October 2026), licensed under the MIT License; its licence text is in
`uniharness/skills/anatomy/LICENSE`.

Included unchanged: `kit/`, `references/`, `scripts/` and the source of every example in `examples/`.

Changes: `SKILL.md` gets a UniHarness header that maps the skill's shell workflow onto the figure workspace tools
(`uniharness/tools/figure_tools.py`); the rest of its text is the original, without the community-gallery reference. Left out:
the built example pages and printed PDFs (rebuild them with `node`), screenshots, the test suite and evals, and the gallery
publisher (`scripts/publish.mjs`, `scripts/session.mjs`, `references/publish.md`).
