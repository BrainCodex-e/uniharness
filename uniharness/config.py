"""Runtime configuration. Everything can be overridden with environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


@dataclass
class Config:
    # Where all of your stuff lives: courses, sessions, learner model, profile.
    data_dir: Path = field(
        default_factory=lambda: Path(os.environ.get("UNIHARNESS_DATA", "data")).resolve()
    )
    # "subscription" = your Claude plan via Claude Code (default, no API key)
    # "api"          = pay-as-you-go Anthropic API key
    backend: str = field(default_factory=lambda: os.environ.get("UNIHARNESS_BACKEND", "subscription"))
    # The teaching model. Empty = Claude Code's default for your plan (subscription) / Opus (api).
    model: str = field(default_factory=lambda: os.environ.get("UNIHARNESS_MODEL", ""))
    # Cheaper model for small background jobs (session titles, summaries).
    small_model: str = field(
        default_factory=lambda: os.environ.get("UNIHARNESS_SMALL_MODEL", "claude-haiku-5-5")
    )
    # Model that extracts knowledge into the brain (runs in the background).
    brain_model: str = field(
        default_factory=lambda: os.environ.get("UNIHARNESS_BRAIN_MODEL", "sonnet")
    )
    # Extract a running session into the brain once this much new tutor text has accumulated.
    brain_auto_chars: int = field(default_factory=lambda: _env_int("UNIHARNESS_BRAIN_AUTO_CHARS", 6000))
    max_tokens: int = field(default_factory=lambda: _env_int("UNIHARNESS_MAX_TOKENS", 8000))
    # Hard cap on model calls per user message, so a confused loop can't run up a bill.
    max_steps: int = field(default_factory=lambda: _env_int("UNIHARNESS_MAX_STEPS", 24))
    python_timeout: int = field(default_factory=lambda: _env_int("UNIHARNESS_PY_TIMEOUT", 60))
    # How many recent tool results keep their full text in context; older ones are trimmed.
    keep_tool_results: int = field(default_factory=lambda: _env_int("UNIHARNESS_KEEP_TOOL_RESULTS", 10))

    # A chat whose context has grown past this is continued from a summary plus its recent messages (digest.py).
    compact_tokens: int = field(default_factory=lambda: _env_int("UNIHARNESS_COMPACT_TOKENS", 60_000))

    # --- derived paths -------------------------------------------------
    @property
    def courses_dir(self) -> Path:
        return self.data_dir / "courses"

    @property
    def sessions_dir(self) -> Path:
        return self.data_dir / "sessions"

    @property
    def learner_path(self) -> Path:
        return self.data_dir / "learner.json"

    @property
    def profile_path(self) -> Path:
        return self.data_dir / "profile.yaml"

    @property
    def settings_path(self) -> Path:
        return self.data_dir / "settings.json"

    def course_locked(self) -> bool:
        """You decide which course a session is in. Default on: the tutor may suggest, never switch by itself."""
        from .store import read_json

        return bool(read_json(self.settings_path, {}).get("course_lock", True))

    def set_course_lock(self, on: bool) -> None:
        from .store import read_json, write_json

        d = read_json(self.settings_path, {})
        d["course_lock"] = bool(on)
        write_json(self.settings_path, d)

    @property
    def brain_path(self) -> Path:
        return self.data_dir / "brain" / "graph.json"

    @property
    def user_skills_dir(self) -> Path:
        return self.data_dir / "skills"

    @property
    def builtin_skills_dir(self) -> Path:
        return PACKAGE_DIR / "skills"

    @property
    def prompts_dir(self) -> Path:
        return PACKAGE_DIR / "prompts"

    def ensure_dirs(self) -> None:
        for p in (self.data_dir, self.courses_dir, self.sessions_dir, self.user_skills_dir):
            p.mkdir(parents=True, exist_ok=True)
