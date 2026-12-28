"""Tool registry. Each tool = JSON schema the model sees + a Python function that runs it."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Callable

if TYPE_CHECKING:
    from ..config import Config
    from ..session import Session
    from ..skills import Skill
    from .learner import LearnerModel
    from .materials import Materials


@dataclass
class ToolResult:
    content: Any  # str, or a list of Anthropic content blocks (text/image)
    is_error: bool = False
    summary: str = ""  # one line for the UI chip
    images: list[str] = field(default_factory=list)  # URLs the UI can show
    card: str = ""  # optional markdown card shown prominently in the chat (e.g. probe assessment)
    question: dict | None = None  # an interactive question card (public part only)
    demo: dict | None = None  # an interactive demo to embed
    circuit: dict | None = None  # a circuit-lab card: {url, title, height}
    audio: dict | None = None  # something to hear: {kind: words|podcast, …}
    state_changed: bool = False  # plan/course/parking lot changed -> UI refresh


@dataclass
class ToolContext:
    cfg: "Config"
    session: "Session"
    learner: "LearnerModel"
    materials: "Materials"
    skills: dict[str, "Skill"]
    llm: Any = None
    brain: Any = None
    card: list = field(default_factory=list)  # markdown cards a tool wants shown in the chat
    load_groups: Callable[[list[str]], list[str]] | None = None  # load tool groups (Agent.load_groups); returns the new ones


@dataclass
class Tool:
    name: str
    description: str
    schema: dict
    fn: Callable[[dict, ToolContext], ToolResult]
    label: str = ""  # short UI label, e.g. "Checking with Python"
    secret: bool = False  # hide inputs in the UI (e.g. committed practice answers)

    def spec(self) -> dict:
        return {"name": self.name, "description": self.description, "input_schema": self.schema}


def obj(properties: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": properties, "required": required or []}


def all_tools() -> list[Tool]:
    from . import brain_tools, career_tools, deck_tools, figure_tools, interaction_tools, learner, materials, optics_tools, plan_tools, python_exec, session_tools, study_tools, voice_tools, web_tools

    return [
        *interaction_tools.TOOLS,
        *optics_tools.TOOLS,
        *study_tools.TOOLS,
        *deck_tools.TOOLS,
        *figure_tools.TOOLS,
        *voice_tools.TOOLS,
        *career_tools.TOOLS,
        *plan_tools.TOOLS,
        *brain_tools.TOOLS,
        *web_tools.TOOLS,
        *python_exec.TOOLS,
        *materials.TOOLS,
        *learner.TOOLS,
        *session_tools.TOOLS,
    ]
