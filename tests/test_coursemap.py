"""The course map: units, their lesson plans, the unit check, and what the learner sees."""
import pytest
from conftest import note_of
from fastapi.testclient import TestClient

from uniharness import coursemap as CM
from uniharness.agent import Agent
from uniharness.config import Config
from uniharness.llm import FakeLLM
from uniharness.plan import PlanError

UNITS = [
    {"id": "sounds", "title": "Sounds", "goal": "Read any word aloud", "concepts": ["pronunciation"]},
    {"id": "cafe", "title": "Café and food", "goal": "Order in a café", "concepts": ["ordering"], "prereqs": ["sounds"]},
    {"id": "past", "title": "Past tense", "goal": "Tell a story", "concepts": ["preterite"], "prereqs": ["cafe"], "quick": True},
]
STEPS = [{"id": "vowels", "title": "Vowels", "concept": "pronunciation"}, {"id": "words", "title": "Whole words", "kind": "goal", "concept": "stress"}]
SAY = [{"type": "text", "text": "ok"}]


def use(name, **kw):
    return [{"type": "tool_use", "name": name, "input": kw}]


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("UNIHARNESS_DATA", str(tmp_path / "data"))
    c = Config()
    c.ensure_dirs()
    return c


def results(a):
    return "\n".join(str(b["content"]) for m in a.session.messages if isinstance(m["content"], list) for b in m["content"] if b.get("type") == "tool_result")


def agent(cfg, *turns, measured=True):
    a = Agent(cfg, FakeLLM(list(turns)))
    list(a.send("/course Spanish"))
    if measured:
        a.session.assessment = {"goal": "Spanish"}
    return a


def test_validation():
    for units, why in (([], "needs units"), ([{"id": "a", "title": "A"}], "needs a goal"), ([{"id": "a", "goal": "g", "prereqs": ["z"]}], "unknown unit"),
                       ([{"id": "a", "goal": "g", "prereqs": ["b"]}, {"id": "b", "goal": "g", "prereqs": ["a"]}], "cycle")):
        with pytest.raises(PlanError, match=why):
            CM.build_map("g", units)


def test_statuses_and_redrawing_keeps_progress():
    m = CM.build_map("Spanish", UNITS)
    st = lambda: [CM.unit_status(m, u) for u in m["units"]]
    assert st() == ["ready", "later", "later"]
    CM.start(m, "sounds")
    assert st()[0] == "current"
    CM.finish(m, "sounds", {"vowels": "mastered", "words": "recalls"})
    assert st() == ["learned", "ready", "later"] and CM.next_units(m)[0]["id"] == "cafe"
    CM.finish(m, "sounds", {"vowels": "mastered"})
    assert st()[0] == "mastered"
    m2 = CM.build_map("", UNITS + [{"id": "ser", "title": "Ser/estar", "goal": "Pick the right one"}], m, "missed one")
    assert m2["version"] == 2 and m2["goal"] == "Spanish" and CM.unit_status(m2, m2["units"][0]) == "mastered"
    with pytest.raises(PlanError, match="keep their ids: sounds"):
        CM.build_map("", UNITS[1:2] and [{**UNITS[2], "prereqs": []}], m)


def test_from_map_to_unit_check(cfg):
    tag = lambda n, p: {"type": "tool_use", "name": "plan_focus", "input": {"node": n, "type": p, "outcome": "correct", "proof": p}}
    a = agent(cfg,
              use("course_map_init", goal="Hold conversations", kind="language", units=UNITS), SAY,
              use("unit_start", unit="sounds"), use("ask_question", prompt="?", kind="free"),
              use("plan_init", goal="Read aloud", nodes=STEPS, edges=[{"from": "vowels", "to": "words"}]), SAY,
              use("plan_confirm"), use("unit_check_done"),
              [tag("vowels", "recall"), tag("vowels", "explain"), tag("vowels", "say"), tag("words", "recall")], use("unit_check_done"), SAY)
    list(a.send("I want to learn Spanish"))
    assert a.materials.kind("spanish") == "language"
    list(a.send("yes, sounds first"))
    assert "Draw the map first" in results(a)  # a unit is planned before it's taught
    assert a.session.plan["unit"] == "sounds" and "active_plan" not in a.learner.course("spanish")
    evs = list(a.send("looks good"))
    assert "Nothing to record" in results(a)  # a check with no answers can't be recorded
    c = a.learner.course("spanish")
    u = c["course_map"]["units"][0]
    assert u["levels"] == {"vowels": "mastered", "words": "recalls"} and "mastered_at" not in u and u["learned_at"]
    assert c["concepts"]["stress"]["next_review"] - u["learned_at"] <= 86400 + 5
    st = [e for e in evs if e["type"] == "state"][-1]["state"]
    assert st["course_map"]["units"][0]["status"] == "learned" and st["course_map"]["next"] == "cafe"
    assert any("Unit check" in str(e.get("card") or "") for e in evs)


def test_next_session_goes_on_in_the_unit(cfg):
    a = agent(cfg, use("course_map_init", goal="g", kind="language", units=UNITS), SAY, use("unit_start", unit="sounds"),
              use("plan_init", goal="Read aloud", nodes=STEPS, edges=[{"from": "vowels", "to": "words"}]), SAY)
    list(a.send("learn"))
    list(a.send("yes"))
    b = agent(cfg, use("plan_continue"), SAY, measured=False)
    list(b.send("let's continue"))
    note = note_of(b.llm.calls[0])
    assert "[current] sounds" in note and "Unfinished plan" in note
    assert b.session.plan["unit"] == "sounds" and b.session.plan["goal"] == "Read aloud" and b.session.phase == "teach"
    e = agent(cfg, SAY, use("plan_continue"), SAY, measured=False)  # it forgot, and is told how to go on
    list(e.send("more Spanish"))
    assert "plan_continue (their unfinished plan)" in str(e.session.messages) and e.session.plan["unit"] == "sounds"
    # any unit can be opened, with a word of warning, also from the opening check
    d = agent(cfg, use("unit_start", unit="past"), SAY, measured=False)
    d.session.phase = "probe"
    list(d.send("past tense please"))
    assert "haven't finished (Café and food)" in results(d) and "quick" not in d.session.phase and "short recap" in results(d)
    assert CM.unit(d.learner.course("spanish")["course_map"], "sounds")["plan"]["goal"] == "Read aloud"


def test_a_first_map_needs_a_check_and_an_older_plan_moves_into_it(cfg):
    a = agent(cfg, use("course_map_init", goal="g", units=UNITS), SAY, measured=False)
    list(a.send("draw it"))
    assert "You're in the probe" in results(a) and "course_map" not in a.learner.course("spanish")
    from uniharness.plan import build_plan

    a.learner.course("spanish")["active_plan"] = build_plan("Old", "", STEPS, [{"from": "vowels", "to": "words"}])
    b = agent(cfg, use("course_map_init", goal="g", units=UNITS, current_plan_unit="sounds"), SAY, measured=False)
    list(b.send("Draw the course map for this subject."))
    assert b.session.phase == "teach" and len(b.llm.calls) == 2  # measured before: no new check, no reminder
    c = b.learner.course("spanish")
    assert "active_plan" not in c and CM.open_plan(c)["goal"] == "Old" and c["course_map"]["current"] == "sounds"


def test_no_subject_no_course_map(cfg):
    a = Agent(cfg, FakeLLM([use("course_map_init", goal="g", units=UNITS), SAY]))
    a.session.assessment = {"goal": "g"}
    list(a.send("learn"))
    assert "belongs to a subject" in results(a)


def test_the_screen_and_the_kind(cfg):
    from uniharness.server import create_app

    a = agent(cfg, use("course_map_init", goal="g", kind="language", units=UNITS), SAY)
    list(a.send("learn"))
    web = TestClient(create_app(cfg, lambda: FakeLLM([])))
    d = web.get("/api/courses/spanish/map").json()
    assert d["name"] == "Spanish" and [u["status"] for u in d["map"]["units"]] == ["ready", "later", "later"] and d["map"]["kind"] == "language"
    assert web.post("/api/courses/spanish/kind", json={"kind": "other"}).json()["kind"] == "other"
    assert web.post("/api/courses/spanish/kind", json={"kind": "nope"}).status_code == 400
    assert web.get("/api/courses/nope/map").status_code == 404
    assert a.materials.meta("spanish")["name"] == "Spanish"  # the rest of course.yaml is kept
