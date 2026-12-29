"""A study session: the conversation plus the state the UI shows beside it."""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from .llm import Usage
from .store import read_json, write_json


DELETED: set[str] = set()  # sessions deleted while the app runs: late background work must not save them again
_index_lock = threading.Lock()


FOCUS_IDLE = 5 * 60  # no sign of you for longer than this: the focus timer pauses
FOCUS_AWAY = 10 * 60  # away this long: that was a break, start from zero


@dataclass
class Session:
    id: str = field(default_factory=lambda: datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4])
    title: str = "New session"
    title_auto: bool = False  # the title is a stand-in (the first message): the wrap-up's summary title replaces it
    course: str | None = None  # course slug
    skill: str | None = None  # active skill name
    extras: list = field(default_factory=list)  # more skills the learner added to this session; `skill` leads
    plan: dict | None = None  # {"goal": str, "steps": [{"title": str, "status": "todo|doing|done|skipped"}]}
    problems: dict = field(default_factory=dict)  # practice problems with committed answers
    parked: list = field(default_factory=list)  # tangents parked for later
    phase: str | None = None  # "probe" while measuring what the learner knows, then "teach"
    start_card: str | None = None  # the start card of this probe (begin_probe); no opening questions before it
    pictures: list = field(default_factory=list)  # steps where no further picture prompt is needed
    text_questions: dict = field(default_factory=dict)  # message number -> the box made for a question asked in plain text
    direct: bool = False  # the tutor said this message isn't a lesson (not_a_lesson); asked again at the next one
    assessment: dict | None = None  # result of the probe: goal, strands, floor, ceiling, start point
    brain_upto: int = 0  # messages before this index have been extracted into the brain
    questions: dict = field(default_factory=dict)  # question cards: public part + hidden answer + learner's answer
    side: list = field(default_factory=list)  # side questions asked outside the lesson: [{q, a, t}]
    # Branches (see branches.py). On a lesson: the branches opened from it. On a branch: where it came from, and how many
    # leading messages are the lesson's, copied in as context (hidden in its transcript, never extracted again).
    branches: list = field(default_factory=list)  # [{"id", "topic", "at", "status": "open|back", "summary"?, "back_at"?}]
    parent: str | None = None
    lineage: list = field(default_factory=list)  # on a branch: the lessons its copied messages come from
    branch_topic: str = ""
    branch_quote: str = ""
    branch_from: int = 0
    uploads: list = field(default_factory=list)  # names of the files the learner attached in this chat (kept in <id>_files/)
    sdk_session_id: str | None = None  # Claude Code session this conversation continues (subscription backend)
    sdk_synced: int = 0  # how many of our messages that Claude Code session has seen (anything newer came from another agent)
    sdk_from: int = 0  # where the chat began for that Claude Code session (older["upto"]; 0: it saw the whole chat)
    sent: dict = field(default_factory=dict)  # what that session was already told in context notes (Agent.context_note)
    older: dict = field(default_factory=dict)  # the older part of a long chat, looked up in the brain (older.py)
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
    # For break reminders: only time you were really here counts (see touch_focus).
    focus_seconds: float = 0.0
    focus_seen: float = field(default_factory=time.time)
    usage: dict = field(default_factory=lambda: Usage().to_dict())
    # Who wrote each reply: str(assistant message index) -> {"agent": label, "kind": backend key, "model": name}
    by: dict = field(default_factory=dict)
    ended: bool = False
    wrapped_upto: int = 0  # messages before this index have been wrapped up (memory + summary)
    channel: str | None = None  # "phone" for the Telegram buddy's session
    talking: str = ""  # the language they're speaking in (🎧 Talk); "stopped" once they type again
    exam: dict | None = None  # timed mock exam in progress: {started, minutes, ends, questions, submitted}

    def mark_picture_shown(self) -> None:
        step = (self.plan or {}).get("current")
        if step and step not in self.pictures:
            self.pictures.append(step)

    def lead_with(self, name: str) -> None:
        """Make this skill the leading one. The one it replaces stays in the session if this one was already part of it."""
        if name in self.extras:
            self.extras = [x for x in self.extras if x != name] + ([self.skill] if self.skill else [])
        self.skill = name

    def settle_modes(self, skills: dict) -> None:
        """A helper (it draws, say) never leads: the next chosen mode does, or none."""
        lead = skills.get(self.skill)
        if lead and lead.helper:
            rest = [x for x in self.extras if x in skills and not skills[x].helper]
            helpers = [self.skill, *(x for x in self.extras if x in skills and skills[x].helper and x != self.skill)]
            self.skill, self.extras = (rest[0] if rest else None), rest[1:] + helpers

    def add_helper(self, name: str) -> None:
        if name not in self.extras:
            self.extras.append(name)

    def is_lesson(self, skills: dict) -> bool:
        """Do the chosen modes teach something new? Then it starts with a check and a map, whichever of them leads."""
        lead = skills.get(self.skill)
        return not (lead and lead.task) and any(skills[x].probe for x in (self.skill, *self.extras) if x in skills)

    def mapped(self) -> bool:
        """Is a lesson under way: measured already, or following a map that isn't finished?"""
        return bool(self.phase == "probe" or (self.assessment or {}).get("map_due") or (self.plan and not self.plan.get("completed"))
                    or (self.assessment and not self.plan))

    def check_first(self, skills: dict, new_topic: bool = False) -> None:
        """Put a lesson in the opening check, unless it already had one. Not a lesson (any more): no check."""
        if new_topic or (self.is_lesson(skills) and not self.mapped()):
            self.phase, self.assessment, self.start_card = "probe", None, None
        elif self.phase == "probe" and not self.is_lesson(skills):
            self.phase = None

    # --- persistence -----------------------------------------------------
    def path(self, sessions_dir: Path) -> Path:
        return sessions_dir / f"{self.id}.json"

    def save(self, sessions_dir: Path, touch: bool = True) -> None:
        if self.id in DELETED:
            return
        if touch:
            self.last_active = time.time()
        write_json(self.path(sessions_dir), asdict(self))
        # small index of all sessions, so listing and the memory graph never read full transcripts
        idx_path = sessions_dir / "_index.json"
        with _index_lock:
            idx = read_json(idx_path, {})
            idx[self.id] = self.meta()
            write_json(idx_path, idx)

    def attached(self) -> list[str]:
        """Files the learner attached here. Sessions from before this was noted: the PDFs, which carry their name."""
        pdfs = [b["title"] for m in self.messages[self.branch_from:] if isinstance(m["content"], list)
                for b in m["content"] if b.get("type") == "document" and b.get("title")]
        return list(dict.fromkeys([*pdfs, *self.uploads]))

    def reindex(self, sessions_dir: Path) -> dict:
        """Refresh only this session's line in the list (the session itself is left alone)."""
        with _index_lock:
            idx = read_json(sessions_dir / "_index.json", {})
            idx[self.id] = {**self.meta(), "ended": self.ended}
            write_json(sessions_dir / "_index.json", idx)
        return idx[self.id]

    @staticmethod
    def forget(sessions_dir: Path, session_id: str) -> None:
        """Drop a deleted session from the list."""
        with _index_lock:
            idx = read_json(sessions_dir / "_index.json", {})
            if idx.pop(session_id, None):
                write_json(sessions_dir / "_index.json", idx)

    def agents_used(self) -> list[dict]:
        """The distinct agent + model pairs that replied here, in order."""
        if self.by:
            return list({(x.get("agent"), x.get("model")): x for x in self.by.values()}.values())
        # older sessions didn't note this per reply: use what they did save
        from .backends import AGENTS

        kinds = {a["label"]: k for k, a in AGENTS.items()}
        names = [x for e in self.agent_log for x in (e.get("from"), e.get("agent")) if x]
        if not names and (self.agent or self.sdk_session_id):
            names = [AGENTS.get(self.agent or "claude-code", {}).get("label", self.agent)]
        out = [{"agent": n, "kind": kinds.get(n), "model": ""} for n in dict.fromkeys(names)]
        if len(out) == 1 and self.context.get("model"):  # with several agents we can't tell whose model it was
            out[0]["model"] = self.context["model"]
        return out

    def meta(self) -> dict:
        return {"id": self.id, "title": self.title, "course": self.course, "skill": self.skill,
                "last_active": self.last_active, "ended": self.ended, "started": self.started_at, "agents": self.agents_used(),
                "turns": sum(m["role"] == "user" and isinstance(m["content"], list) and any(b.get("type") == "text" and not b["text"].startswith("[tutor-only]") for b in m["content"])
                             for m in self.messages[self.branch_from:]),  # a branch doesn't count the lesson copied into it
                "parent": self.parent, "uploads": self.attached()}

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
        """Minutes of study since the last break. Zero once you've been away long enough for it to count as one."""
        return 0 if time.time() - self.focus_seen >= FOCUS_AWAY else int(self.focus_seconds / 60)

    def touch_focus(self) -> int:
        """You're here (a message, or the page saw you reading). A short gap counts as study, a longer one is a pause,
        and a long one was a break, so the count starts again."""
        now = time.time()
        gap = now - self.focus_seen
        if gap >= FOCUS_AWAY:
            self.focus_seconds = 0.0
        elif 0 < gap <= FOCUS_IDLE:
            self.focus_seconds += gap
        self.focus_seen = now
        return self.focus_minutes()

    def reset_focus(self) -> None:
        self.focus_seconds, self.focus_seen = 0.0, time.time()

    def ui_state(self, model: str) -> dict:
        u = Usage(**self.usage)
        return {
            "id": self.id,
            "title": self.title,
            "course": self.course,
            "skill": self.skill,
            "extras": self.extras,
            "phase": self.phase,
            "assessment": self.assessment,
            "plan": self.plan,
            "parked": self.parked,
            "branch": {"parent": self.parent, "topic": self.branch_topic} if self.parent else None,
            "branches": [{k: b.get(k) for k in ("id", "topic", "status", "summary")} for b in self.branches],
            "open_problems": [
                {"id": k, "summary": v.get("summary", "")}
                for k, v in self.problems.items()
                if not v.get("revealed")
            ],
            "focus_minutes": self.focus_minutes(),
            "cost_usd": round(u.cost(model), 4),
            "tokens": u.input_tokens + u.output_tokens + u.cache_read + u.cache_write,
        }
