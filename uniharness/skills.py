"""Skills: Markdown files with a small YAML header that switch the agent into a teaching mode.

Built-in skills live in uniharness/skills/. A skill is either one `<name>.md` file or a folder `<name>/SKILL.md` that
carries its own files (references, scripts) beside it; `Skill.dir` points at that folder. Your own go in data/skills/ — a file there with the
same `name` replaces the built-in one, so you can tweak any mode without touching the code.

    ---
    name: grill-me
    command: grill              # typed as /grill <topic>
    description: Rapid-fire questioning that hunts for holes in your understanding.
    ---
    Instructions for the agent...
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml


@dataclass
class Skill:
    name: str
    command: str
    description: str
    body: str
    source: str  # "builtin" or "user"
    path: Path
    probe: str = ""  # a learning mode: it starts by measuring what the learner knows, then draws a map. "always": its command starts a
    #                  new topic every time; "once": it shapes how a lesson is taught, so it joins one that already has a map
    task: bool = False  # works on a given piece of work (homework, an exam, slides…): no check, whatever else is chosen
    helper: bool = False  # helps while another mode (or a plain lesson) leads; never leads itself
    blurb: str = ""  # one short line: what this mode changes (shown under the mode button)

    def instructions(self) -> str:
        """Keep the helper's teaching cues here. load_skill returns the complete build guide."""
        intro, marker, _ = self.body.partition("<!-- on-demand -->")
        if self.helper and marker:
            return intro.rstrip() + f"\n\nBefore building, call load_skill with name {self.name} for the full instructions if you don't already have them."
        return self.body

    @property
    def dir(self) -> Path | None:
        """The skill's own folder, for a folder skill (<name>/SKILL.md); None for a single-file skill."""
        return self.path.parent if self.path.name == "SKILL.md" else None


def parse_skill(path: Path, source: str) -> Skill | None:
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---"):
        return None
    try:
        _, header, body = text.split("---", 2)
    except ValueError:
        return None
    try:
        meta = yaml.safe_load(header) or {}
    except yaml.YAMLError:
        # Forgiving fallback so a stray colon in a description doesn't silently drop the skill.
        meta = {}
        for line in header.splitlines():
            k, sep, v = line.partition(":")
            if sep and k.strip():
                meta[k.strip()] = v.strip().strip('"\'')
    name = str(meta.get("name") or (path.parent.name if path.name == "SKILL.md" else path.stem))
    return Skill(
        name=name,
        command=str(meta.get("command") or name).lstrip("/"),
        description=str(meta.get("description") or "").strip(),
        body=body.strip(),
        source=source,
        path=path,
        probe={"true": "always", "yes": "always", "1": "always", "always": "always", "once": "once"}.get(str(meta.get("probe", "")).lower(), ""),
        task=str(meta.get("task", "")).lower() in ("true", "yes", "1"),
        helper=str(meta.get("helper", "")).lower() in ("true", "yes", "1"),
        blurb=str(meta.get("blurb") or "").strip() or _first_clause(str(meta.get("description") or "")),
    )


def _first_clause(d: str) -> str:
    d = d.strip().split(". ")[0].split(":")[0]
    return d if len(d) <= 60 else d[:57].rsplit(" ", 1)[0] + "…"


def load_skills(builtin_dir: Path, user_dir: Path) -> dict[str, Skill]:
    skills: dict[str, Skill] = {}
    for d, src in ((builtin_dir, "builtin"), (user_dir, "user")):
        if not d.exists():
            continue
        for p in sorted([*d.glob("*.md"), *d.glob("*/SKILL.md")]):
            s = parse_skill(p, src)
            if s:
                skills[s.name] = s  # user skills override built-ins with the same name
    return skills


def find_by_command(skills: dict[str, Skill], command: str) -> Skill | None:
    command = command.lstrip("/").lower()
    for s in skills.values():
        if s.command.lower() == command or s.name.lower() == command:
            return s
    return None


def skills_index(skills: dict[str, Skill]) -> str:
    rows = [f"- /{s.command} ({s.name}): {s.description}" for s in skills.values()]
    return "\n".join(rows)
