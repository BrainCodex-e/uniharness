"""Career path: a job posting becomes a course with a skill roadmap and a capstone that the tutor sees every session."""

import pytest

from conftest import note_of
from uniharness.agent import Agent
from uniharness.career import CareerError, build_roadmap, describe, next_step, update
from uniharness.config import Config
from uniharness.llm import FakeLLM
from uniharness.skills import find_by_command, load_skills

SKILLS = [
    {"id": "sql", "name": "SQL joins and aggregation", "priority": "must", "level": "answer a business question from 3 tables"},
    {"id": "python", "name": "Python with pandas", "priority": "must", "status": "held"},
    {"id": "dashboards", "name": "Dashboards", "priority": "nice"},
]
PROJECT = {"title": "Churn dashboard", "pitch": "Find why customers leave.",
           "milestones": [{"id": "data", "title": "Clean the data", "skills": ["sql"], "done_when": "one query per question"},
                          {"id": "viz", "title": "Dashboard", "skills": ["dashboards"]}]}


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("UNIHARNESS_DATA", str(tmp_path / "data"))
    c = Config()
    c.ensure_dirs()
    return c


def test_roadmap_validates_and_orders():
    with pytest.raises(CareerError) as e:
        build_roadmap({"role": "", "skills": [{"id": "Bad Id"}], "order": ["nope"]})
    assert "role" in str(e.value) and "bad skill id" in str(e.value) and "unknown skill 'nope'" in str(e.value)
    with pytest.raises(CareerError, match="unknown skill"):
        build_roadmap({"role": "Analyst", "skills": SKILLS, "project": {"milestones": [{"title": "x", "skills": ["rust"]}]}})
    r = build_roadmap({"role": "Junior Data Analyst", "skills": SKILLS})
    assert r["order"] == ["sql", "python", "dashboards"]  # musts first when no order is given
    assert r["stage"] == "skills" and r["version"] == 1
    assert next_step(r) == "skill 'SQL joins and aggregation' (todo)"  # held skills are skipped


def test_resave_keeps_status_and_stages_move():
    r = build_roadmap({"role": "Analyst", "skills": SKILLS})
    update(r, skill="sql", status="solid")
    update(r, skill="dashboards", status="solid")
    assert "design the capstone" in next_step(r)
    r2 = build_roadmap({"role": "Analyst", "skills": SKILLS + [{"id": "stats", "name": "A/B tests"}], "project": PROJECT, "stage": "project"}, r)
    assert {s["id"]: s["status"] for s in r2["skills"]} == {"sql": "solid", "python": "held", "dashboards": "solid", "stats": "todo"}
    assert r2["version"] == 2 and next_step(r2) == "milestone 'Clean the data' (todo)"
    update(r2, milestone="data", status="done")
    r3 = build_roadmap({"role": "Analyst", "skills": SKILLS}, r2)  # the project carries over when not re-sent
    assert r3["project"]["milestones"][0]["status"] == "done"
    with pytest.raises(CareerError, match="no milestone"):
        update(r3, milestone="ghost", status="done")
    with pytest.raises(CareerError, match="status must be"):
        update(r3, skill="sql", status="great")
    assert "Capstone: Churn dashboard" in describe(r3)


def test_modes_load_with_their_tools(cfg):
    from uniharness.tools import all_tools
    from uniharness.tools import groups as G

    sk = load_skills(cfg.builtin_skills_dir, cfg.user_skills_dir)
    assert find_by_command(sk, "/career") is sk["career-path"] and find_by_command(sk, "/jobprep") is sk["career-skills"]
    assert "career" in G.for_skill("career-path") and "career" in G.for_skill("career-skills")
    assert "career" in G.triggered("here's a LinkedIn job posting for a data analyst")
    names = {t.name for t in all_tools()}
    assert set(G.GROUPS["career"]["tools"]) <= names


def test_roadmap_flow_reaches_the_next_session(cfg):
    road = {"role": "Junior Data Analyst", "company": "Acme", "posting": "We need SQL and pandas.", "skills": SKILLS}
    a = Agent(cfg, FakeLLM([
        [{"type": "tool_use", "name": "career_roadmap", "input": road}],
        [{"type": "text", "text": "Here's the order. OK?"}],
        [{"type": "tool_use", "name": "career_update", "input": {"skill": "sql", "status": "solid"}}],
        [{"type": "text", "text": "SQL is solid."}],
    ]))
    list(a.send("/course Junior Data Analyst"))
    a.session.assessment = {"goal": "the job"}  # measured already
    list(a.send("/career here's the posting"))
    slug = a.session.course
    root = cfg.courses_dir / slug
    assert "We need SQL" in (root / "materials" / "job-posting.md").read_text()
    assert "| 1 | SQL joins" in (root / "notes" / "career-roadmap.md").read_text()
    list(a.send("I can do joins now"))
    assert a.learner.course(slug)["career"]["skills"][0]["status"] == "solid"
    assert "solid" in (root / "notes" / "career-roadmap.md").read_text()

    b = Agent(cfg, FakeLLM([[{"type": "text", "text": "Welcome back."}]]))
    list(b.send("/course Junior Data Analyst"))
    list(b.send("what's next?"))
    note = note_of(b.llm.calls[0])
    assert "Career roadmap for this course" in note and "Next: skill 'Dashboards' (todo)" in note
    assert "career" in b.active_groups()  # the job's course keeps its roadmap tools on


def test_roadmap_needs_a_course(cfg):
    a = Agent(cfg, FakeLLM([[{"type": "tool_use", "name": "career_roadmap", "input": {"role": "x", "skills": SKILLS}}], [{"type": "text", "text": "ok"}]]))
    evs = list(a.send("plan my career"))
    end = next(e for e in evs if e["type"] == "tool_end")
    assert not end["ok"] and "career" not in a.learner.course("general")  # "No subject" never holds a job's roadmap


def test_the_roadmap_is_built_from_a_check(cfg):
    """No job roadmap and no teaching before they've been measured; once it's saved, later sessions go on from it."""
    a = Agent(cfg, FakeLLM([]))
    a.session.course = a.materials.create("Junior Data Analyst")
    a.session.skill = "career-path"
    for name in ("career_roadmap", "plan_init", "ask_predict"):
        assert "Measure first" in a._phase_block(name, {})
    a.session.assessment = {"goal": "the job"}
    assert a._phase_block("career_roadmap", {}) is None
    a.session.assessment = None
    a.learner.course(a.session.course)["career"] = build_roadmap({"role": "Analyst", "skills": SKILLS})
    assert a._phase_block("ask_predict", {}) is None


def test_in_a_chat_without_a_subject_the_learner_is_asked_to_pick_it(cfg):
    from uniharness.tools import ToolContext
    from uniharness.tools.career_tools import t_roadmap

    a = Agent(cfg, FakeLLM([]))
    a.session.course = a.ensure_general()
    r = t_roadmap({"role": "Analyst", "skills": SKILLS}, ToolContext(cfg, a.session, a.learner, a.materials, a.skills()))
    assert r.is_error and "Subject menu" in r.content
