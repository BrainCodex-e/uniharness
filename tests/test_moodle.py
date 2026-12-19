import time

import httpx
import pytest
from fastapi.testclient import TestClient

from fake_moodle import make_fake_moodle, sso_link
from uniharness.config import Config
from uniharness.moodle import MoodleSync, MoodleError, token_from_password, token_from_sso_link, upcoming_deadlines
from uniharness.tools.learner import LearnerModel
from uniharness.tools.materials import Materials


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("UNIHARNESS_DATA", str(tmp_path / "data"))
    c = Config()
    c.ensure_dirs()
    return c


@pytest.fixture
def fake():
    state = {"modified": 100}
    return TestClient(make_fake_moodle(state), base_url="https://moodle.test"), state


def test_tokens(fake):
    client, _ = fake
    assert token_from_password("moodle.test", "student", "pw", client) == "TOKEN123"
    with pytest.raises(MoodleError, match="Invalid login"):
        token_from_password("https://moodle.test/login/index.php", "student", "nope", client)
    assert token_from_sso_link(sso_link()) == "TOKEN123"
    with pytest.raises(MoodleError):
        token_from_sso_link("https://example.com")


def test_connect_sync_files_and_deadlines(cfg, fake):
    client, state = fake
    L = MoodleSync(cfg, client)
    st = L.connect("https://moodle.test", "TOKEN123")
    assert st["user"] == "Test Student" and st["sitename"] == "Moodle & co"
    mats, learner = Materials(cfg.courses_dir), LearnerModel.shared(cfg.learner_path)
    mats.create("Signals")
    L.set_mapping({"101": "signals"})
    res = L.sync(mats, learner)
    files = res["files"]["signals"]
    assert "materials/moodle/Week 1/lecture1.pdf" in files and "materials/moodle/Week 1/hw1.pdf" in files
    assert any(f.endswith("assignments/HW 2_ Convolution/hw2.pdf") for f in files)
    assert not any(f.endswith(".mp4") for f in files)  # recordings skipped
    assert (mats.root / "signals" / "materials/moodle/Week 1/lecture1.pdf").read_bytes().startswith(b"%PDF")
    dl = upcoming_deadlines(learner)
    assert [d["title"] for d in dl] == ["HW 2: Convolution", "Quiz 1 closes"]
    assert dl[0]["text"] == "Solve problems 1-4." and dl[0]["files"]
    # second sync: nothing new; a changed file comes down again
    assert L.sync(mats, learner)["files"] == {}
    state["modified"] = 200
    assert L.sync(mats, learner)["files"] == {"signals": ["materials/moodle/Week 1/lecture1.pdf"]}
    assert len(learner.course("signals")["deadlines"]) == 2  # no duplicates


def test_bad_token(cfg, fake):
    client, _ = fake
    with pytest.raises(MoodleError, match="no longer valid"):
        MoodleSync(cfg, client).connect("https://moodle.test", "WRONG")


def test_server_flow(cfg, fake, tmp_path):
    from uniharness.llm import FakeLLM
    from uniharness.server import create_app

    client, _ = fake
    payload = {"propositions": [{"key": "p1", "statement": "A Fourier series represents a periodic signal as a sum of harmonics.", "kind": "fact", "concepts": ["fourier series"]}], "chains": []}
    llm = FakeLLM([], structured_script=[payload] * 5)
    app = create_app(cfg, lambda: llm)
    app.state.moodle_client["c"] = client
    c = TestClient(app)
    assert c.post("/api/moodle/connect", json={"site": "https://moodle.test", "username": "student", "password": "nope"}).status_code == 400
    r = c.post("/api/moodle/connect", json={"site": "https://moodle.test", "username": "student", "password": "pw"})
    assert r.status_code == 200 and r.json()["connected"]
    import json as _j

    saved = _j.loads((cfg.data_dir / "moodle.json").read_text())
    assert "pw" not in _j.dumps(saved)  # the password is never stored
    cs = c.get("/api/moodle/courses").json()["courses"]
    assert [x["name"] for x in cs] == ["Signals and Systems", "Electronics 1"]
    c.put("/api/moodle/mapping", json={"mapping": {"101": "new:Signals and Systems", "102": ""}})
    jid = c.post("/api/moodle/sync").json()["job"]
    for _ in range(100):
        j = next(x for x in c.get("/api/brain/jobs").json() if x["id"] == jid)
        if j["status"] != "running":
            break
        time.sleep(0.05)
    assert j["status"] == "done" and "3 new file" in j["message"]
    assert c.get("/api/deadlines").json()[0]["title"] == "HW 2: Convolution"


def test_one_click_sso(cfg, fake, tmp_path, monkeypatch):
    import base64
    import hashlib

    from uniharness.llm import FakeLLM
    from uniharness.server import create_app

    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path / "home")
    client, _ = fake
    app = create_app(cfg, lambda: FakeLLM([]))
    app.state.moodle_client["c"] = client
    c = TestClient(app)
    d = c.post("/api/moodle/sso/start", json={"site": "https://moodle.test"}).json()
    assert "launch.php" in d["launch_url"] and "urlscheme=moodlemobile" in d["launch_url"]
    passport = dict(x.split("=") for x in d["launch_url"].split("?")[1].split("&"))["passport"]
    desktop = tmp_path / "home/.local/share/applications/uniharness-moodle.desktop"
    assert desktop.exists() and "moodle-callback %u" in desktop.read_text()
    # a link signed for another sign-in is refused
    bad = "moodlemobile://token=" + base64.b64encode(b"deadbeef:::TOKEN123").decode()
    assert c.post("/api/moodle/sso-callback", json={"url": bad}).status_code == 400
    sig = hashlib.md5(("https://moodle.test" + passport).encode()).hexdigest()
    good = "moodlemobile://token=" + base64.b64encode(f"{sig}:::TOKEN123:::priv".encode()).decode()
    r = c.post("/api/moodle/sso-callback", json={"url": good})
    assert r.status_code == 200 and r.json()["user"] == "Test Student"
    assert c.get("/api/moodle").json()["connected"]


def test_bot_wall_is_reported_not_bypassed(cfg):
    from fastapi import FastAPI
    from fastapi.responses import HTMLResponse, RedirectResponse

    from uniharness.moodle import BotBlocked

    app = FastAPI()
    calls = []

    @app.api_route("/webservice/rest/server.php", methods=["GET", "POST"])
    def ws():
        calls.append(1)
        return RedirectResponse("https://validate.perfdrive.com/x/?ssc=moodle", 302)

    c = TestClient(app, base_url="https://moodle.test", follow_redirects=False)
    with pytest.raises(BotBlocked):
        MoodleSync(cfg, c).connect("https://moodle.test", "T")
    assert len(calls) == 1  # no second attempt against the bot wall
    assert MoodleSync(cfg, c).status()["blocked"]


def test_no_site_yet_is_a_clear_message_not_a_crash(cfg):
    from uniharness.llm import FakeLLM
    from uniharness.moodle import debug_report
    from uniharness.server import create_app

    app = create_app(cfg, lambda: FakeLLM([]))
    c = TestClient(app)
    st = c.get("/api/moodle")
    assert st.status_code == 200 and st.json()["site"] == "" and st.json()["sso_url"] == ""
    for path, body in (("/api/moodle/sso/start", {"install": False}), ("/api/moodle/connect", {"token": "T"})):
        r = c.post(path, json=body)
        assert r.status_code == 400 and "Moodle site" in r.json()["detail"]
    assert "No Moodle site" in debug_report(cfg)
