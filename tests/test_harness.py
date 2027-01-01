import json
import time

import pytest

from conftest import note_of

from uniharness.agent import Agent
from uniharness.config import Config
from uniharness.llm import FakeLLM
from uniharness.session import Session
from uniharness.skills import find_by_command, load_skills
from uniharness.store import safe_join
from uniharness.tools import ToolContext
from uniharness.tools.learner import LearnerModel
from uniharness.tools.materials import Materials, parse_pages
from uniharness.tools.python_exec import run_python


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("UNIHARNESS_DATA", str(tmp_path / "data"))
    c = Config()
    c.ensure_dirs()
    return c


def ctx_for(cfg, session=None):
    s = session or Session()
    return ToolContext(cfg, s, LearnerModel(cfg.learner_path), Materials(cfg.courses_dir),
                       load_skills(cfg.builtin_skills_dir, cfg.user_skills_dir))


# ---------------------------------------------------------------- learner model
def test_spaced_repetition_and_misconceptions(cfg):
    lm = LearnerModel(cfg.learner_path)
    now = time.time()
    c = lm.record("ctrl", "Nyquist counting", "taught", now=now)
    assert c["status"] == "shaky" and c["interval_days"] == 1
    c = lm.record("ctrl", "Nyquist counting", "correct", now=now)
    c = lm.record("ctrl", "Nyquist counting", "correct", now=now)
    assert c["interval_days"] > 2 and c["mastery"] > 0.5
    c = lm.record("ctrl", "Nyquist counting", "wrong", "said Z=N+P", confidence=5, now=now)
    assert c["interval_days"] == 0.5
    assert any("confidently wrong" in m for m in c["misconceptions"])
    assert lm.due("ctrl", now=now + 86400)[0]["name"] == "Nyquist counting"
    # persisted
    assert LearnerModel(cfg.learner_path).course("ctrl")["concepts"]["nyquist-counting"]["reps"] == 2
    with pytest.raises(ValueError):
        lm.record("ctrl", "x", "great")


# ---------------------------------------------------------------- materials
def test_materials_search_and_read(cfg):
    m = Materials(cfg.courses_dir)
    slug = m.create("DSP 1", "Prof X")
    assert slug == "dsp-1" and m.resolve("dsp") == "dsp-1"
    (cfg.courses_dir / slug / "materials" / "lec3.md").write_text(
        "# Lecture 3\nThe Kaiser window trades main-lobe width against side-lobe level via beta.\n" * 3)
    (cfg.courses_dir / slug / "materials" / "lec4.md").write_text("Overlap-save convolution discards wrapped samples.")
    hits = m.search("kaiser beta sidelobe", slug)
    assert hits and hits[0]["file"] == "materials/lec3.md"
    text, imgs = m.read(slug, "materials/lec4.md")
    assert "Overlap-save" in text and not imgs
    with pytest.raises(ValueError):
        m.read(slug, "../../learner.json")
    assert parse_pages("2-4,9", 5) == [2, 3, 4]


def test_safe_join(tmp_path):
    with pytest.raises(ValueError):
        safe_join(tmp_path, "../etc/passwd")
    assert safe_join(tmp_path, "a/b.txt") == (tmp_path / "a/b.txt").resolve()


# ---------------------------------------------------------------- python tool
def test_run_python_plot_and_errors(cfg):
    ctx = ctx_for(cfg)
    r = run_python({"code": "G = ct.tf([1],[1,3,2])\nprint(sorted(np.real(ct.poles(G))))\nplt.plot([0,1],[1,0])"}, ctx)
    assert not r.is_error and r.images and "-2" in r.content[0]["text"]
    assert r.content[1]["type"] == "image"
    r = run_python({"code": "1/0"}, ctx)
    assert r.is_error and "ZeroDivisionError" in r.content
    cfg.python_timeout = 1
    r = run_python({"code": "import time; time.sleep(5)"}, ctx)
    assert r.is_error and "Timed out" in r.content


# ---------------------------------------------------------------- skills
def test_skills_load_and_user_override(cfg):
    sk = load_skills(cfg.builtin_skills_dir, cfg.user_skills_dir)
    assert {"teach-me", "grill-me", "practice", "verify", "exam-plan", "quick", "feynman"} <= set(sk)
    assert all(s.body and s.description for s in sk.values())
    (cfg.user_skills_dir / "mine.md").write_text("---\nname: grill-me\ncommand: grill\ndescription: harsher\n---\nBe brutal.")
    sk = load_skills(cfg.builtin_skills_dir, cfg.user_skills_dir)
    assert sk["grill-me"].body == "Be brutal." and sk["grill-me"].source == "user"


# ---------------------------------------------------------------- agent loop
def run(agent, text, attachments=None):
    return list(agent.send(text, attachments))


def test_commands_do_not_call_model(cfg):
    llm = FakeLLM([])
    a = Agent(cfg, llm)
    evs = run(a, "/course Control Systems")
    assert a.session.course == "control-systems" and not llm.calls
    run(a, "/park ask about Padé approximation")
    assert a.session.parked[0]["text"].startswith("ask about")
    run(a, "/help")
    assert not llm.calls
    assert evs[-1]["type"] == "done"


def test_skill_command_activates_mode_and_prompt(cfg):
    llm = FakeLLM([[{"type": "text", "text": "What do you already know about poles?"}]])
    a = Agent(cfg, llm)
    run(a, "/course Control Systems")
    evs = run(a, "/teach root locus")
    assert a.session.skill == "teach-me"
    sys = llm.calls[0]["system"]
    assert "ACTIVE MODE: teach-me" in sys[1]["text"]
    assert "Attention-friendly teaching" in sys[0]["text"]  # on by default
    assert "".join(e["text"] for e in evs if e["type"] == "text").startswith("What do you")
    assert a.session.title.startswith("Teach me: root locus")


def test_tool_loop_practice_flow(cfg):
    llm = FakeLLM([
        [{"type": "tool_use", "name": "run_python", "input": {"code": "print(2+2)"}},
         {"type": "tool_use", "name": "commit_answer", "input": {"problem_id": "p1", "summary": "sum", "answer": "4"}}],
        [{"type": "text", "text": "What is 2+2?"}],
        [{"type": "tool_use", "name": "reveal_answer", "input": {"problem_id": "p1"}},
         {"type": "tool_use", "name": "record_learning", "input": {"concept": "addition", "outcome": "correct", "course": "math"}}],
        [{"type": "text", "text": "Correct!"}],
    ])
    a = Agent(cfg, llm)
    evs = run(a, "quiz me with a problem")
    starts = [e for e in evs if e["type"] == "tool_start"]
    assert [s["name"] for s in starts] == ["run_python", "commit_answer"]
    assert starts[1]["secret"] and starts[1]["input"] is None  # answer hidden from the UI
    # second model call saw the tool results
    tr = llm.calls[1]["messages"][-1]["content"]
    assert tr[0]["type"] == "tool_result" and "4" in str(tr[0]["content"])
    run(a, "4")
    assert "Open problems" in note_of(llm.calls[2]) and "answer: 4" in note_of(llm.calls[2])
    assert a.session.problems["p1"]["revealed"]
    assert a.learner.course("math")["concepts"]["addition"]["status"] in ("shaky", "learning")
    # transcript hides the secret but keeps chips
    t = a.transcript()
    chips = [p for m in t if m["role"] == "assistant" for p in m["parts"] if p["kind"] == "tool"]
    assert any(c["secret"] and c["input"] is None for c in chips)
    # session persisted & reloadable
    s2 = Session.load(cfg.sessions_dir, a.session.id)
    assert len(s2.messages) == len(a.session.messages)


def test_step_cap_and_unknown_tool(cfg):
    cfg.max_steps = 3
    llm = FakeLLM([[{"type": "tool_use", "name": "nope", "input": {}}]] * 5)
    a = Agent(cfg, llm)
    evs = run(a, "loop forever")
    assert len(llm.calls) == 3
    assert "step limit" in "".join(e.get("text", "") for e in evs)
    assert any(e["type"] == "tool_end" and not e["ok"] for e in evs)


def test_old_tool_results_trimmed(cfg):
    cfg.keep_tool_results = 2
    script = [[{"type": "tool_use", "name": "run_python", "input": {"code": f"print('out{i}')"}}] for i in range(4)]
    llm = FakeLLM(script + [[{"type": "text", "text": "ok"}]])
    a = Agent(cfg, llm)
    run(a, "go")
    msgs = llm.calls[-1]["messages"]
    results = [b for m in msgs if m["role"] == "user" and isinstance(m["content"], list) for b in m["content"] if b.get("type") == "tool_result"]
    assert results[0]["content"] == "[older tool output trimmed]"
    assert "out3" in str(results[-1]["content"])


def test_end_session_saved_for_next_time(cfg):
    llm = FakeLLM([[{"type": "tool_use", "name": "end_session", "input": {"summary": "Did Nyquist.", "next_steps": "RHP poles"}}],
                   [{"type": "text", "text": "Bye"}]])
    a = Agent(cfg, llm)
    run(a, "/course Control")
    run(a, "/done")
    assert a.session.ended
    b = Agent(cfg, FakeLLM([[{"type": "text", "text": "hi"}]]))
    b.session.course = "control"
    run(b, "hi")
    assert "Did Nyquist." in note_of(b.llm.calls[0])


# ---------------------------------------------------------------- web server
def test_server_roundtrip(cfg):
    from fastapi.testclient import TestClient

    from uniharness.server import create_app

    llm = FakeLLM([[{"type": "text", "text": "Hello $x^2$"}]])
    app = create_app(cfg, lambda: llm)
    c = TestClient(app)
    assert "UniHarness" in c.get("/").text
    sid = c.post("/api/sessions").json()["state"]["id"]
    r = c.post(f"/api/sessions/{sid}/chat", data={"text": "hi"}, files=[("files", ("hw.png", b"\x89PNG\r\n", "image/png"))])
    events = [json.loads(l[6:]) for l in r.text.split("\n\n") if l.startswith("data: ")]
    assert "".join(e.get("text", "") for e in events if e["type"] == "text") == "Hello $x^2$"
    assert events[-1]["type"] == "done"
    assert llm.calls[0]["messages"][0]["content"][1]["type"] == "image"
    got = c.get(f"/api/sessions/{sid}").json()
    assert got["transcript"][0]["attachments"] == 1
    assert c.post("/api/courses", data={"name": "Electronics 2"}).json()["slug"] == "electronics-2"
    up = c.post("/api/courses/electronics-2/upload", files=[("files", ("lec1.md", b"BJT small signal", "text/markdown"))])
    assert up.json()["saved"] == ["lec1.md"]
    assert c.put("/api/profile", data={"text": "a: [unclosed"}).status_code == 400
    assert c.get("/files/x/../../learner.json").status_code in (400, 404)
    assert len(c.get("/api/skills").json()) >= 10


def test_default_profile_is_generic_and_old_attention_key_still_works():
    import yaml

    from uniharness.profile import DEFAULT_PROFILE, render_profile

    out = render_profile(yaml.safe_load(DEFAULT_PROFILE))
    assert "Name: the student. Studying: university courses." in out and "Attention-friendly" in out
    assert "Attention-friendly" in render_profile({"adhd": {"enabled": True}})
    assert "Attention-friendly" not in render_profile({"attention": {"enabled": False}})


def test_teach_and_grill_mode(cfg):
    """/drill: one mode that teaches and grills, with the lesson map and the practice panels loaded."""
    from uniharness.tools import groups as G

    sk = load_skills(cfg.builtin_skills_dir, cfg.user_skills_dir)
    s = sk["teach-and-grill"]
    assert s.command == "drill" and not s.probe
    assert "reasoning" in s.body and "Revisit" in s.body and "begin_probe" not in s.body
    assert find_by_command(sk, "/drill") is s
    assert {"plan", "practice"} <= G.for_skill("teach-and-grill")


def test_drill_guides_ordinary_study_once_and_respects_other_tasks(cfg):
    a = Agent(cfg, FakeLLM([]))
    drill = find_by_command(a.skills(), "/drill")
    assert drill and drill.source == "builtin"
    for modes in ([], ["teach-me"], ["teach-and-grill"], ["teach-me", "teach-and-grill"]):
        a.choose_skills(modes)
        prompt = "\n".join(part["text"] for part in a.system_prompt())
        assert prompt.count(drill.body) == 1
    a.choose_skills(["mock-exam"])
    assert drill.body not in str(a.system_prompt())
