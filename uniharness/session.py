"""A study session: the conversation plus the state the UI shows beside it."""

from __future__ import annotations

import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from .llm import Usage
from .store import read_json, write_json


@dataclass
class Session:
    id: str = field(default_factory=lambda: datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4])
    title: str = "New session"
    course: str | None = None  # course slug
    skill: str | None = None  # active skill name
    plan: dict | None = None  # {"goal": str, "steps": [{"title": str, "status": "todo|doing|done|skipped"}]}
    problems: dict = field(default_factory=dict)  # practice problems with committed answers
    parked: list = field(default_factory=list)  # tangents parked for later
    phase: str | None = None  # "probe" while measuring what the learner knows, then "teach"
    assessment: dict | None = None  # result of the probe: goal, strands, floor, ceiling, start point
    brain_upto: int = 0  # messages before this index have been extracted into the brain
    questions: dict = field(default_factory=dict)  # question cards: public part + hidden answer + learner's answer
    side: list = field(default_factory=list)  # side questions asked outside the lesson: [{q, a, t}]
    sdk_session_id: str | None = None  # Claude Code session this conversation continues (subscription backend)
    sdk_synced: int = 0  # how many of our messages that Claude Code session has seen (anything newer came from another agent)
    tool_groups: list = field(default_factory=list)  # tool groups loaded in this session (see tools/groups.py)
    agent: str | None = None  # the agent chosen for this conversation (None: the default from settings)
    agent_log: list = field(default_factory=list)  # [{"at": message index, "agent": label}] where the agent changed
    model: str | None = None  # model chosen for this conversation (None: the agent's configured/default model)
    effort: str | None = None  # effort level chosen for this conversation (None: the global setting / agent default)
    context: dict = field(default_factory=dict)  # how full the context window was after the last reply (set_context)
    messages: list = field(default_factory=list)  # Anthropic-format messages
    tool_meta: dict = field(default_factory=dict)  # tool_use_id -> {summary, images} for the UI
    # The model's reasoning, for display only: str(assistant message index) -> {"text", "secs"}. Kept out of
    # `messages` so it's never fed to another agent as conversation (the API path also keeps its signed thinking
    # blocks in `messages`, for the API alone).
    thinking: dict = field(default_factory=dict)
    started_at: float = field(default_factory=time.time)
    last_active: float = field(default_factory=time.time)
    focus_started_at: float = field(default_factory=time.time)  # for break reminders
    usage: dict = field(default_factory=lambda: Usage().to_dict())
    ended: bool = False
    wrapped_upto: int = 0  # messages before this index have been wrapped up (memory + summary)
    channel: str | None = None  # "phone" for the Telegram buddy's session
    exam: dict | None = None  # timed mock exam in progress: {started, minutes, ends, questions, submitted}

    # --- persistence -----------------------------------------------------
    def path(self, sessions_dir: Path) -> Path:
        return sessions_dir / f"{self.id}.json"

    def save(self, sessions_dir: Path) -> None:
        self.last_active = time.time()
        write_json(self.path(sessions_dir), asdict(self))
        # small index of all sessions, so listing and the memory graph never read full transcripts
        idx_path = sessions_dir / "_index.json"
        idx = read_json(idx_path, {})
        idx[self.id] = self.meta()
        write_json(idx_path, idx)

    def meta(self) -> dict:
        return {"id": self.id, "title": self.title, "course": self.course, "skill": self.skill,
                "last_active": self.last_active, "ended": self.ended}

    @classmethod
    def load(cls, sessions_dir: Path, session_id: str) -> "Session":
        data = read_json(sessions_dir / f"{session_id}.json", None)
        if data is None:
            raise FileNotFoundError(session_id)
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in data.items() if k in known})

    @staticmethod
    def list(sessions_dir: Path, limit: int = 30) -> list[dict]:
        idx = read_json(sessions_dir / "_index.json", None)
        if idx:
            return sorted(idx.values(), key=lambda d: d["id"], reverse=True)[:limit]
        out = []
        for p in sorted((p for p in sessions_dir.glob("*.json") if not p.name.startswith("_")), reverse=True)[:limit]:
            d = read_json(p, None)
            if d:
                out.append(
                    {
                        "id": d["id"],
                        "title": d.get("title", ""),
                        "course": d.get("course"),
                        "skill": d.get("skill"),
                        "last_active": d.get("last_active"),
                        "ended": d.get("ended", False),
                    }
                )
        return out

    # --- helpers ---------------------------------------------------------
    def add_usage(self, u: Usage) -> None:
        cur = Usage(**self.usage)
        cur.add(u)
        self.usage = cur.to_dict()

    def set_context(self, used: int, window: int | None, model: str, estimated: bool) -> None:
        """Record how much of the context window the last request filled (for the UI's meter)."""
        self.context = {"used": int(used), "window": int(window) if window else None, "model": str(model or ""),
                        "estimated": bool(estimated), "at": time.time()}

    def focus_minutes(self) -> int:
        return int((time.time() - self.focus_started_at) / 60)

    def ui_state(self, model: str) -> dict:
        u = Usage(**self.usage)
        return {
            "id": self.id,
            "title": self.title,
            "course": self.course,
            "skill": self.skill,
            "phase": self.phase,
            "assessment": self.assessment,
            "plan": self.plan,
            "parked": self.parked,
            "open_problems": [
                {"id": k, "summary": v.get("summary", "")}
                for k, v in self.problems.items()
                if not v.get("revealed")
            ],
            "focus_minutes": self.focus_minutes(),
            "cost_usd": round(u.cost(model), 4),
            "tokens": u.input_tokens + u.output_tokens + u.cache_read + u.cache_write,
        }
