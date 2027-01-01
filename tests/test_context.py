"""What each message costs: the part an agent can reuse stays put, notes don't pile up, and long chats are summarised."""
import re

import claude_agent_sdk as sdk
import pytest

from uniharness import older
from uniharness.agent import Agent
from uniharness.branches import make_branch
from uniharness.config import Config
from uniharness.llm import FakeLLM, cache_marks
from uniharness.subscription import SubscriptionBackend
from uniharness.tools import ToolContext
from uniharness.tools.session_tools import t_search_chat
from uniharness.turns import claude_handover, render_history


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("UNIHARNESS_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("UNIHARNESS_MODELS", str(tmp_path / "models"))
    c = Config()
    c.ensure_dirs()
    return c


def U(t): return {"role": "user", "content": [{"type": "text", "text": t}]}
def T(t): return {"role": "assistant", "content": [{"type": "text", "text": t}]}


def lesson(a, n=12, size=200):
    a.session.course = "optics"
    a.session.messages = [m for i in range(n) for m in (U(f"question {i} " + "x" * size), T(f"answer {i} " + "y" * size))]


class Backend(SubscriptionBackend):
    """Records what Claude Code is sent; replies with fixed text."""
    def __init__(self, monkeypatch, fail=False):
        super().__init__(None, "sonnet")
        self.turns, self.fail = [], False

        async def query(prompt, options):
            async for m in prompt:
                self.turns.append({"system": options.system_prompt["prompt"], "resume": options.resume, "content": m["message"]["content"]})
            yield sdk.AssistantMessage(content=[sdk.TextBlock("ok")], model="m", message_id=f"m{len(self.turns)}")
            yield sdk.ResultMessage(subtype="success", duration_ms=1, duration_api_ms=1, is_error=self.fail, num_turns=1, session_id=f"s{len(self.turns)}",
                                    usage={"input_tokens": 1, "output_tokens": 1}, result="ok")

        monkeypatch.setattr(sdk, "query", query)


def test_the_instructions_do_not_change_between_messages(cfg, monkeypatch):
    be = Backend(monkeypatch)
    a = Agent(cfg, be)
    a.materials.create("Optics")
    a.session.course = "optics"
    a.session.assessment = {"goal": "g"}  # a lesson is under way
    list(a.send("hello there"))
    a.learner.record("optics", "Snell's law", "correct")
    a.brain.add_node("Snell's law: n1 sin θ1 = n2 sin θ2.", concepts=["Snell's law"], course="optics")
    a.brain.save()
    a.session.focus_seconds = 900
    list(a.send("what does snell's law say"))
    one, two = be.turns
    assert one["system"] == two["system"] and two["resume"] == "s1"  # so everything before the new message can be reused
    note = two["content"][0]["text"]
    assert note.startswith("<app_context>") and "n1 sin θ1" in note and "Focus time this stretch: 15 min" in note
    assert two["content"][-1]["text"] == "what does snell's law say"
    assert "app_context" not in str(a.session.messages)  # never part of the chat the learner sees


def test_a_mode_chosen_later_reaches_the_tutor(cfg, monkeypatch):
    be = Backend(monkeypatch)
    a = Agent(cfg, be)
    list(a.send("hello"))
    list(a.send("/grill optics"))
    assert "ACTIVE MODE" not in be.turns[0]["system"] and "ACTIVE MODE: grill-me" in be.turns[1]["system"] and be.turns[1]["resume"] == "s1"


def test_notes_only_say_what_is_new(cfg, monkeypatch):
    be = Backend(monkeypatch)
    a = Agent(cfg, be)
    a.session.course = "optics"
    a.learner.record("optics", "Snell's law", "correct")
    a.brain.add_node("Snell's law: n1 sin θ1 = n2 sin θ2.", concepts=["Snell's law"], course="optics")
    a.session.parked = [{"text": "why is the sky blue"}]
    a.session.assessment = {"goal": "g"}  # a lesson is under way
    for t in ("snell's law please", "more on snell's law"):
        list(a.send(t))
    note = be.turns[1]["content"][0]["text"]
    assert "n1 sin θ1" in be.turns[0]["content"][0]["text"] and "n1 sin θ1" not in note and "Parking lot" not in note and len(note) < 200
    a.session.parked = []
    a.learner.record("optics", "Snell's law", "wrong")
    list(a.send("and snell's law again"))
    note = be.turns[2]["content"][0]["text"]
    assert "No longer applies\n- Parking lot" in note and "Shaky: Snell's law" in note
    be.fail = True  # Claude Code never took this turn in: the next one starts over and is told everything
    list(a.send("snell's law, failing"))
    be.fail = False
    list(a.send("snell's law, once more"))
    assert be.turns[4]["resume"] is None and "n1 sin θ1" in be.turns[4]["content"][0]["text"]


def settle(a):
    for _ in range(200):
        if not getattr(a, "_shortening", False):
            return
        __import__("time").sleep(.02)


def taught(statement):
    return {"propositions": [{"key": "p1", "statement": statement, "kind": "fact", "concepts": ["waves"]}], "chains": []}


def test_a_long_chat_goes_on_from_the_brain(cfg, monkeypatch):
    be = Backend(monkeypatch)
    reader = FakeLLM([], structured_script=[taught("In a medium the wave number is k = nω/c.")])
    a = Agent(cfg, be, brain_llm=reader)
    lesson(a)
    a.session.messages[0] = U("I want to understand waves for my exam")
    a.learner.record("optics", "Wave number", "wrong", evidence="wrote k = c/ω", session=a.session.id)
    a.learner.record("optics", "Lasers", "wrong", evidence="from another chat", session="other")
    a.session.sdk_session_id, a.session.sdk_synced = "old", 24
    a.session.context = {"used": 90_000}
    before = [dict(m) for m in a.session.messages]
    list(a.send("go on"))
    assert be.turns[0]["resume"] == "old"
    settle(a)
    assert a.session.older["upto"] == 16 and a.session.messages[:24] == before  # the chat itself is untouched
    assert len(reader.structured_calls) == 1  # reading it into the brain: nothing is spent on a summary
    list(a.send("and now?"))
    turn = be.turns[1]
    sent = " ".join(b["text"] for b in turn["content"])
    assert turn["resume"] is None and "k = nω/c" in sent and "wrote k = c/ω" in sent and "I want to understand waves for my exam" in sent
    assert "answer 9" in sent and "answer 3 " not in sent and "from another chat" not in a.session.older["text"]
    list(a.send("fine"))
    assert be.turns[2]["resume"] == "s2" and a.session.sdk_from == 16  # and then it simply continues
    assert "search_this_chat" in a.tools
    r = t_search_chat({"query": "question 3"}, ToolContext(cfg, a.session, a.learner, a.materials, {}))
    assert "question 3 " in r.content


def test_nothing_is_left_out_before_the_brain_has_it(cfg):
    class Broken(FakeLLM):
        def structured(self, *a, **k):
            raise RuntimeError("offline")

    a = Agent(cfg, FakeLLM([]), brain_llm=Broken([]))
    lesson(a)
    a.session.context = {"used": 90_000}
    a._maybe_shorten()
    settle(a)
    assert a.session.older == {} and "question 0" in render_history(a.session)
    a.brain_llm, a.session.brain_upto, a._shorten_after = object(), 24, 0
    a._maybe_shorten()
    assert a.session.older == {}  # read, but nothing was kept: there'd be nothing to look up
    a.brain.add_node("Waves add as fields.", concepts=["waves"], course="optics", source={"type": "session", "ref": a.session.id})
    a._maybe_shorten()  # no model is needed at all
    assert a.session.older["upto"] == 14


def test_a_branch_waits_for_its_lesson(cfg):
    a = Agent(cfg, FakeLLM([]))
    lesson(a)
    a.brain.add_node("Waves add as fields.", concepts=["waves"], course="optics", source={"type": "session", "ref": a.session.id})
    child = make_branch(a.session, "why?")
    a.session.save(cfg.sessions_dir)
    b = Agent(cfg, FakeLLM([]), session=child)
    child.context = {"used": 90_000}
    b._maybe_shorten()
    assert child.older == {}  # the lesson's own part isn't in the brain yet
    a.session.brain_upto = 24
    a.session.save(cfg.sessions_dir)
    b._shorten_after = 0
    b._maybe_shorten()
    assert child.older["upto"] == 14 and "Waves add as fields." in child.older["text"]


def test_when_a_chat_is_shortened(cfg):
    a = Agent(cfg, FakeLLM([]))
    lesson(a)
    s = a.session
    assert older.cut_for(s, 80_000) == 0  # short enough
    s.context = {"used": 90_000}
    assert older.cut_for(s, 80_000) == 14  # the last five exchanges stay as they are
    assert s.messages[14]["role"] == "user"
    s.older = {"text": "t", "upto": 14}
    assert older.cut_for(s, 80_000) == 0  # still big, but too little is new: every refresh costs a full reread
    s.messages += [U("a"), T("b")] * 5
    assert older.cut_for(s, 80_000) == 24
    s.older, s.messages = {}, s.messages[:8]
    assert older.cut_for(s, 80_000) == 0
    lesson(a, 12, 20_000)
    s.context = {}
    assert older.cut_for(s, 80_000) == 14  # agents that don't report their context: judged by the text


def test_every_agent_gets_the_older_part_from_the_brain(cfg):
    a = Agent(cfg, FakeLLM([]))
    lesson(a)
    a.session.older = {"text": "Goal: waves.", "upto": 14}
    a.session.messages.append(U("next"))
    h = render_history(a.session)
    assert h.startswith("Goal: waves.") and "question 7" in h and "question 6" not in h and "next" not in h
    msgs = a._trimmed_messages("<app_context>\nnow\n</app_context>")
    assert "Goal: waves." in msgs[0]["content"][0]["text"] and "question 7" in msgs[0]["content"][1]["text"]
    assert [b["text"] for b in msgs[-1]["content"]] == ["<app_context>\nnow\n</app_context>", "next"]
    child = make_branch(a.session, "why?")
    assert child.older == a.session.older and older.upto(child) == 14
    assert claude_handover(child, [])[0] is None


def test_old_tool_output_is_dropped_in_steps(cfg):
    a = Agent(cfg, FakeLLM([]))
    def chat(n):
        a.session.messages = [m for i in range(n) for m in (
            U(f"q{i}"), {"role": "assistant", "content": [{"type": "tool_use", "id": f"t{i}", "name": "run_python", "input": {}}]},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": f"t{i}", "content": f"out {i}"}]}, T("a"))]
        return str(a._trimmed_messages()).count("older tool output")
    assert [chat(n) for n in (10, 19, 20, 29, 30)] == [0, 0, 10, 10, 20]


def test_cache_marks():
    think = {"type": "thinking", "thinking": "x", "signature": "s"}
    msgs = [U("a"), {"role": "assistant", "content": [{"type": "text", "text": "b"}, think]}, U("c"),
            {"role": "assistant", "content": [{"type": "tool_use", "id": "t", "name": "n", "input": {}}]},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t", "content": "r"}]}]
    out = cache_marks(msgs)
    marked = [(i, j) for i, m in enumerate(out) for j, b in enumerate(m["content"]) if "cache_control" in b]
    assert marked == [(1, 0), (4, 0)] and "cache_control" not in str(msgs)
    assert len(cache_marks([U("only")])[0]["content"]) == 1


def test_the_note_is_short_and_about_the_current_step(cfg):
    a = Agent(cfg, FakeLLM([]))
    a.session.course = "optics"
    for i in range(30):
        a.learner.record("optics", f"unrelated topic {i}", "wrong", misconception=f"You mixed up number {i}.")
        a.brain.add_node(f"Statement number {i} concerns an unrelated topic called zeta{i}.", concepts=[f"unrelated topic {i}"], course="optics")
    a.learner.record("optics", "Plane waves", "wrong", misconception="You let ω change with the medium.")
    a.brain.link_concepts("Plane waves", "Coherence", "optics")
    a.brain.save()
    a.session.plan = {"goal": "Interferometers", "goal_id": "g", "approach": "", "confirmed": True, "completed": False, "version": 1, "visits": {},
                      "order": ["g"], "edges": [], "current": "g", "nodes": [{"id": "g", "title": "Coherence", "concept": "Coherence", "kind": "goal", "held": False}]}
    a.session.messages = [U("ok")]
    note, _ = a.context_note()
    assert "You let ω change with the medium." in note  # what the step builds on, though "ok" matches nothing
    assert len(re.findall("You mixed up number", note)) <= 2
    assert len(note) < 3500


def test_resumed_drill_omits_retired_questions_but_preserves_the_chat(cfg, monkeypatch):
    be = Backend(monkeypatch)
    a = Agent(cfg, be)
    a.choose_skills(["teach-and-grill"])
    old = "At rna (2/5 covered). Level on this step: recognises. Not shown yet: recall, explain, hard."
    a.session.messages = [
        U("Study RNA"),
        {"role": "assistant", "content": [{"type": "tool_use", "id": "p", "name": "plan_focus", "input": {}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "p", "content": old}]},
        T("Which base?"), U("I don't know"),
    ]
    for history in (render_history(a.session), str(a._trimmed_messages())):
        assert "At rna (2/5 covered)." in history and "Not shown yet" not in history
    a.session.sdk_session_id, a.session.sdk_synced = "stale", len(a.session.messages) - 1
    a.session.messages.pop()
    list(a.send("I don't know"))
    assert be.turns[0]["resume"] is None and "Not shown yet" not in str(be.turns[0]["content"])
    list(a.send("Continue"))
    assert be.turns[1]["resume"] == "s1"
    assert a.session.messages[2]["content"][0]["content"] == old
    prompt = "\n".join(part["text"] for part in a.system_prompt())
    assert "Ask exactly one question per turn" not in prompt
    assert "without another question" in prompt
