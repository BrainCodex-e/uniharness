"""Tool groups: a small core is always offered, the rest load by mode, by keywords, or when the tutor asks."""
import asyncio
import json
import queue
import time

import pytest

from uniharness.agent import Agent
from uniharness.config import Config
from uniharness.llm import FakeLLM
from uniharness.session import Session
from uniharness.tools import groups as G
from uniharness.turns import TurnRecorder

OPTICS_TEXT = "# Ray diagrams"
CORE = {"ask_question", "run_python", "record_learning", "load_skill", "more_tools", "brain_search", "show_figure"}


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("UNIHARNESS_DATA", str(tmp_path / "data"))
    for k in ("UNIHARNESS_AGENT", "UNIHARNESS_BACKEND"):
        monkeypatch.delenv(k, raising=False)
    c = Config()
    c.ensure_dirs()
    return c


def names(tool_specs) -> set[str]:
    return {t["name"] for t in tool_specs}


def menu_of(a: Agent) -> set[str]:
    """Group names listed under 'More tools' in the dynamic prompt."""
    dyn = a.system_prompt()[1]["text"]
    if "# More tools" not in dyn:
        return set()
    block = dyn.split("# More tools", 1)[1].split("\n\n", 1)[0]
    return {line[2:].split(":", 1)[0] for line in block.splitlines() if line.startswith("- ")}


# ------------------------------------------------------------------ what is offered
def test_core_always_grouped_absent_by_default(cfg):
    a = Agent(cfg, FakeLLM([]))
    offered = set(a.tools)
    assert CORE <= offered
    assert not (offered & G.GROUPED)  # fresh session, no skill: no grouped tool
    assert set(a.all_tools) - offered == G.GROUPED | {"search_this_chat"}  # everything still known
    a.session.skill = "presentation"
    assert CORE <= set(a.tools)


def test_teaching_only_loads_specialist_tools_and_anatomy_manual_on_demand(cfg):
    a = Agent(cfg, FakeLLM([]))
    a.choose_skills(["teach-me", "anatomy"])
    assert {"figure_read", "ask_solve"} <= set(a.tools)
    assert not {"ask_code", "set_exam", "glossary_add", "brain_import"} & set(a.tools)
    prompt = a.system_prompt()[1]["text"]
    assert "This mode never leads" in prompt and "How the instructions below map" not in prompt
    result = a._run_tool(a.tools["load_skill"], {"name": "load_skill", "input": {"name": "anatomy"}})
    assert "How the instructions below map" in result.content
    a.load_groups(G.triggered("Python flashcards"))
    assert {"ask_code", "add_flashcards"} <= set(a.tools)
    a.load_groups(["subjects", "connections"])
    assert {"set_exam", "brain_import"} <= set(a.tools)


def test_every_mode_is_offered_the_tools_its_instructions_name(cfg):
    import re

    missing = {}
    for name, skill in Agent(cfg, FakeLLM([])).skills().items():
        a = Agent(cfg, FakeLLM([]))
        a.session.skill = name
        for group in ("coding", "notes", "subjects", "connections"):
            for tool in G.GROUPS[group]["tools"]:
                if re.search(rf"\b{tool}\b", skill.body) and tool not in a.tools:
                    missing.setdefault(name, []).append(tool)
    assert not missing


def test_groups_reference_real_tools_and_skills(cfg):
    a = Agent(cfg, FakeLLM([]))
    assert G.GROUPED <= set(a.all_tools)
    skills = set(a.skills())
    assert {s for g in G.GROUPS.values() for s in g["skills"]} <= skills
    spec = a.all_tools["more_tools"].schema["properties"]["groups"]["items"]["enum"]
    assert spec == list(G.GROUPS)


def test_skill_offers_its_groups(cfg):
    a = Agent(cfg, FakeLLM([]))
    a.session.skill = "presentation"
    assert {"make_slides", "edit_slides", "read_slides"} <= set(a.tools)
    assert "draw_optics" not in a.tools
    a.session.skill = "homework"
    assert {"homework_setup", "ask_solve"} <= set(a.tools)
    assert "make_slides" not in a.tools  # skill groups follow the mode, they aren't persisted
    assert a.session.tool_groups == []


def test_keyword_triggers_english_and_hebrew_persist(cfg):
    a = Agent(cfg, FakeLLM([[{"type": "text", "text": "ok"}], [{"type": "text", "text": "ok"}]]))
    list(a.send("what is the cutoff of an RC circuit?"))
    assert "circuits" in a.session.tool_groups and "show_circuit" in a.tools
    assert "draw_optics" not in a.tools
    list(a.send("תסביר לי עדשה מרכזת"))
    assert "optics" in a.session.tool_groups and "draw_optics" in a.tools
    b = Agent(cfg, FakeLLM([]), session=Session.load(cfg.sessions_dir, a.session.id))
    assert {"circuits", "optics"} <= set(b.session.tool_groups)
    assert {"show_circuit", "draw_optics"} <= set(b.tools)


def test_triggered_is_quiet_on_small_talk():
    assert G.triggered("hi, how are you?") == set()
    assert G.triggered("") == set()
    assert "optics" in G.triggered("Where is the image for a converging lens?")
    assert "optics" in G.triggered("draw the rays")
    assert "web" in G.triggered("look at https://example.org/notes")


def test_load_groups_dedupes_and_rejects_unknown(cfg):
    a = Agent(cfg, FakeLLM([]))
    assert a.load_groups(["optics", "optics", "nope", "circuits"]) == ["circuits", "optics"]
    assert a.load_groups(["optics"]) == []
    assert a.session.tool_groups == ["circuits", "optics"]
    a.session.skill = "presentation"
    assert a.load_groups(["slides"]) == []  # already offered by the mode: nothing new to load
    assert "slides" not in a.session.tool_groups


def test_more_tools_agrees_with_load_groups(cfg):
    a = Agent(cfg, FakeLLM([]))
    tool = a.all_tools["more_tools"]
    r = a._run_tool(tool, {"name": "more_tools", "input": {"groups": ["optics", "optics", "bogus"]}})
    assert not r.is_error and "draw_optics" in r.content and "bogus" in r.content
    assert a.session.tool_groups == ["optics"]
    assert a._loaded_mid == ["optics"]
    r = a._run_tool(tool, {"name": "more_tools", "input": {"groups": ["optics"]}})
    assert not r.is_error and "Already available" in r.content
    assert a.session.tool_groups == ["optics"] and a._loaded_mid == ["optics"]
    r = a._run_tool(tool, {"name": "more_tools", "input": {"groups": ["bogus"]}})
    assert r.is_error and "Pick from" in r.content
    r = a._run_tool(tool, {"name": "more_tools", "input": {"groups": "circuits"}})  # a bare string, not a list
    assert not r.is_error and a.session.tool_groups == ["optics", "circuits"]


def test_plan_after_three_learner_messages(cfg):
    a = Agent(cfg, FakeLLM([[{"type": "text", "text": "ok"}]] * 3))
    list(a.send("hello"))
    list(a.send("hmm"))
    assert "plan" not in a.active_groups()
    # tool results and tutor-only notes don't count as the learner talking
    a.session.messages.append({"role": "user", "content": [{"type": "tool_result", "tool_use_id": "x", "content": "r"}]})
    a.session.messages.append({"role": "user", "content": [{"type": "text", "text": "[tutor-only] note"}]})
    assert "plan" not in a.active_groups()
    list(a.send("and then?"))
    assert "plan" in a.active_groups() and "plan_init" in a.tools
    a.session.skill = "presentation"  # a mode decides on its own
    assert "plan" not in a.active_groups()


def test_plan_when_plan_exists_or_probe(cfg):
    a = Agent(cfg, FakeLLM([]))
    a.session.plan = {"goal": "g", "nodes": [], "edges": []}
    assert "plan_focus" in a.tools
    b = Agent(cfg, FakeLLM([]))
    b.session.phase = "probe"  # the probe hands off to plan_init
    assert "plan_init" in b.tools


def test_coursework_during_mock_exam(cfg):
    a = Agent(cfg, FakeLLM([]))
    assert "homework_list" not in a.tools
    a.session.exam = {"title": "Mock", "minutes": 60, "started": time.time(), "ends": time.time() + 3600, "questions": []}
    assert "coursework" in a.active_groups() and "mock_exam_start" in a.tools


# ------------------------------------------------------------------ prompts
def test_group_prompt_and_menu(cfg):
    a = Agent(cfg, FakeLLM([]))
    stable = a.system_prompt()[0]["text"]
    assert OPTICS_TEXT not in stable and "# The plan: a live dependency map" not in stable
    assert menu_of(a) == set(G.GROUPS)
    a.load_groups(["optics"])
    assert OPTICS_TEXT in a.system_prompt()[0]["text"]
    assert menu_of(a) == set(G.GROUPS) - {"optics"}
    a.session.skill = "presentation"
    assert menu_of(a) == set(G.GROUPS) - {"optics", "slides"}
    a.load_groups(list(G.GROUPS))
    assert menu_of(a) == set() and "# More tools" not in a.system_prompt()[1]["text"]


def test_base_prompt_moved_text(cfg):
    base = (cfg.prompts_dir / "base.md").read_text(encoding="utf-8")
    for gone in ("# The plan: a live dependency map", "# Researching on the web", "**Solve panel**", "**Circuit lab**",
                 "**Ray diagrams**", "**Code-training blocks**", "**Coding questions**", "**Interactive demos**"):
        assert gone not in base
        assert any(gone in g["prompt"] for g in G.GROUPS.values()), gone
    for kept in ("# Memory (one graph: the brain)", "**Question cards**", "**Figures from their material**", "**Flashcards**",
                 "`more_tools`"):
        assert kept in base


# ------------------------------------------------------------------ the API loop
def test_api_more_tools_mid_turn(cfg):
    llm = FakeLLM([
        [{"type": "tool_use", "name": "more_tools", "input": {"groups": ["optics"]}}],
        [{"type": "text", "text": "Here is the diagram."}],
    ])
    a = Agent(cfg, llm)
    list(a.send("hi"))
    assert len(llm.calls) == 2
    assert "draw_optics" not in names(llm.calls[0]["tools"]) and OPTICS_TEXT not in llm.calls[0]["system"][0]["text"]
    assert "draw_optics" in names(llm.calls[1]["tools"]) and OPTICS_TEXT in llm.calls[1]["system"][0]["text"]
    assert a.session.tool_groups == ["optics"]


def test_api_runs_a_tool_that_was_not_offered(cfg):
    llm = FakeLLM([
        [{"type": "tool_use", "name": "homework_list", "input": {}}],
        [{"type": "text", "text": "ok"}],
    ])
    a = Agent(cfg, llm)
    evs = list(a.send("hi"))
    assert "homework_list" not in names(llm.calls[0]["tools"])
    end = next(e for e in evs if e["type"] == "tool_end")
    assert end["ok"] and end["summary"] != "unknown tool"
    res = a.session.messages[2]["content"][0]
    assert res["type"] == "tool_result" and not res.get("is_error") and "Unknown tool" not in str(res["content"])
    part = a.transcript()[-1]["parts"][0]
    assert part["label"] == a.all_tools["homework_list"].label  # the UI still knows the tool


# ------------------------------------------------------------------ backends with a fixed tool list per turn
class FixedToolsBackend:
    """Stands in for Claude Code / CLI agents: the tool list is fixed when a turn starts, tools run via TurnRecorder."""

    model = "fake-sub"
    billing = "subscription"

    def __init__(self, load_each_turn: list[list[str]]):
        self.load_each_turn = list(load_each_turn)
        self.calls: list[dict] = []

    def run_turn(self, agent, content):
        self.calls.append({"content": content, "tools": set(agent.tools), "system": agent.system_prompt()[0]["text"]})
        q: queue.Queue = queue.Queue()
        rec = TurnRecorder(agent, q)
        want = self.load_each_turn.pop(0) if self.load_each_turn else []
        if want:
            asyncio.run(rec.make_handler(agent.tools["more_tools"])({"groups": want}))
        rec.add_text(f"turn {len(self.calls)}")
        rec._flush_results()
        while not q.empty():
            yield q.get()


def test_fixed_tool_backend_continues_once(cfg):
    be = FixedToolsBackend([["optics"], ["circuits"], ["web"]])  # every turn loads something: must still stop after one extra
    a = Agent(cfg, be)
    list(a.send("hi"))
    assert len(be.calls) == 2
    assert "draw_optics" not in be.calls[0]["tools"] and "draw_optics" in be.calls[1]["tools"]
    assert OPTICS_TEXT in be.calls[1]["system"]
    note = be.calls[1]["content"][0]["text"]
    assert note.startswith("[tutor-only]") and "optics" in note
    assert any(m["role"] == "user" and m["content"] == be.calls[1]["content"] for m in a.session.messages)
    shown = json.dumps(a.transcript(), ensure_ascii=False)
    assert "tutor-only" not in shown and "tools are loaded now" not in shown
    assert [m["text"] for m in a.transcript() if m["role"] == "user"] == ["hi"]
    assert a.session.tool_groups == ["optics", "circuits"]  # the continuation's own load is kept, just not continued
    # the next message starts clean: no leftover signal, no extra turn
    be.load_each_turn = []
    list(a.send("next"))
    assert len(be.calls) == 3


def test_fixed_tool_backend_no_continuation_without_new_tools(cfg):
    be = FixedToolsBackend([[], ["optics"]])
    a = Agent(cfg, be)
    a.session.skill = "presentation"
    list(a.send("hi"))
    assert len(be.calls) == 1
    be.load_each_turn = [["slides"]]  # already offered by the mode: nothing new, so no continuation
    list(a.send("again"))
    assert len(be.calls) == 2


def test_mid_turn_signal_never_saved(cfg):
    be = FixedToolsBackend([["optics"]])
    a = Agent(cfg, be)
    list(a.send("hi"))
    a._loaded_mid = ["optics"]  # even if a signal were left over, it lives on the agent, not the session
    a.session.save(cfg.sessions_dir)
    raw = (cfg.sessions_dir / f"{a.session.id}.json").read_text(encoding="utf-8")
    assert "_loaded_mid" not in raw and "loaded_mid" not in json.loads(raw)
    assert json.loads(raw)["tool_groups"] == ["optics"]
    assert not hasattr(a.session, "_loaded_mid")


def test_fixed_tool_backend_no_continuation_after_error(cfg):
    class Failing(FixedToolsBackend):
        def run_turn(self, agent, content):
            yield from super().run_turn(agent, content)
            yield {"type": "error", "message": "usage limit"}

    be = Failing([["optics"]])
    a = Agent(cfg, be)
    list(a.send("hi"))
    assert len(be.calls) == 1  # don't repeat a failing turn just because tools were loaded
    assert a.session.tool_groups == ["optics"]


def test_drawing_tools_follow_the_subject_and_the_plan(cfg):
    a = Agent(cfg, FakeLLM([]))
    a.session.course = a.materials.create("Optics")
    assert {"draw_optics", "draw_snell"} <= set(a.tools)  # without typing a keyword: they may only click cards
    assert a.session.tool_groups == [] and "optics" not in menu_of(a)
    a.session.course = a.materials.create("Physics 2")
    assert "draw_optics" not in a.tools
    a.session.plan = {"goal": "Understand light", "current": "b", "nodes": [{"id": "a", "title": "Waves"}, {"id": "b", "title": "החזרה פנימית מלאה"}]}
    assert "draw_snell" in a.tools and "show_circuit" not in a.tools
    a.session.plan["current"] = "a"
    assert "draw_snell" not in a.tools
