"""Voice, without the real models: what is said, in which language, and what the app does with it."""

import time

import numpy as np
import pytest
from fastapi.testclient import TestClient

from uniharness import podcast, voice as V
from uniharness.agent import Agent
from uniharness.config import Config
from uniharness.llm import FakeLLM
from uniharness.server import create_app


class StubVoice(V.Voice):
    def __init__(self, langs=("en", "es", "he")):
        super().__init__()
        self.langs, self.said = list(langs), []

    def languages(self):
        return self.langs

    def hear(self, audio, lang):
        return f"{len(audio)} {lang}"

    def _say_piece(self, words, lang, who, slow):
        self.said.append((lang, who, words))
        return np.full(2400, 0.1, dtype="float32")


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    c = Config(data_dir=tmp_path)
    c.ensure_dirs()
    monkeypatch.setattr(V, "VOICE", StubVoice())
    return c


def text(t):
    return [{"type": "text", "text": t}]


def test_markdown_becomes_speech():
    s = V.speakable("## Result\n**Close**, but $2^2 = 4$ (lecture5.pdf p.12).\n\n- see [the page](http://x.y)\n\n```py\nx = 1\n```\n| a | b |\n|---|---|\n| 1 | 2 |\n")
    assert s == "Result. Close, but 2 squared equals 4 . see the page. The code is on the screen. The table is on the screen."
    assert V.speakable("It costs $5 and $6 today.") == "It costs $5 and $6 today."
    assert V.math_words(r"\frac{1}{2} \leq x^{n+1}", "en") == "1 over 2 is at most x to the power of n plus 1"
    assert "שווה" in V.speakable("$x = 3$", "he")


def test_each_language_gets_its_own_voice():
    assert V.pieces('You say "Quisiera un café." It means coffee.') == [("en", "You say"), ("es", '"Quisiera un café."'), ("en", "It means coffee.")]
    assert [x for x, _ in V.pieces("הפונקציה sin עולה.")] == ["he", "en", "he"]
    assert V.pieces("It is 2.5 volts.") == [("en", "It is 2.5 volts.")]
    assert V.pieces("Mesa", "es") == [("es", "Mesa")]


def test_a_missing_language_is_left_out_not_mangled():
    v = StubVoice(["en"])
    v.say("Good. עכשיו נמשיך.", "en")
    assert [x[0] for x in v.said] == ["en"]
    with pytest.raises(V.NotReady):
        StubVoice([]).say("hello", "en")


def test_endpoints(cfg):
    pytest.importorskip("soundfile")
    c = TestClient(create_app(cfg, lambda: FakeLLM([])))
    assert set(c.get("/api/voice").json()["ready"]) == {"main", "he"}
    assert c.post("/api/voice/hear?lang=he", content=b"\0\0" * 100).json() == {"text": "100 he"}
    assert c.post("/api/voice/hear?lang=xx", content=b"").status_code == 400
    assert c.post("/api/voice/hear?lang=en", content=b"\0" * (V.MAX_SECS * V.HEAR_RATE * 2 + 70000)).status_code == 413
    assert c.post("/api/voice/get/nope").status_code == 404
    r = c.post("/api/voice/say", json={"text": "Hello **there**", "lang": "en"})
    assert r.headers["content-type"] == "audio/wav" and r.content[:4] == b"RIFF" and V.VOICE.said[-1][2] == "Hello there."
    assert c.post("/api/voice/say", json={"text": "***", "lang": "en"}).status_code == 204


def test_a_damaged_download_is_thrown_away(tmp_path, monkeypatch):
    import httpx

    v = V.Voice(tmp_path)
    monkeypatch.setitem(V.PACKS, "main", [("a.bin", "https://example.test/a", 3, "0" * 64)])
    monkeypatch.setattr(httpx, "stream", lambda *a, **k: httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=b"abc"))).stream("GET", a[1]))
    v.download("main")
    assert "damaged" in v.job["error"] and not list(tmp_path.iterdir())


def test_the_tutor_knows_when_you_talk_and_when_you_stop(cfg):
    llm = FakeLLM([text("Hi."), text("Hi."), text("Hi.")])
    a = Agent(cfg, llm)
    note = lambda: "".join(b.get("text", "") for m in llm.calls[-1]["messages"] for b in m["content"])  # noqa: E731
    list(a.send("hello", voice="he"))
    assert "They're speaking Hebrew" in note()
    list(a.send("hello"))
    assert "back to typing" in note()
    list(a.send("hello"))
    assert "Talking out loud" not in note()


def test_words_and_podcast(cfg):
    pytest.importorskip("soundfile")
    lines = [{"who": w, "text": t} for w, t in [("A", "How many patterns?"), ("B", "Three?"), ("A", "Try one switch."), ("B", "Eight!")]]
    a = Agent(cfg, FakeLLM([[{"type": "tool_use", "name": "say_words", "input": {"lang": "es", "words": [{"text": "la cuenta", "meaning": "the bill"}, {"text": ""}]}}],
                            [{"type": "tool_use", "name": "make_podcast", "input": {"title": "Switches", "lang": "en", "lines": lines}}], text("Enjoy.")]))
    ends = [e for e in a.send("make a podcast and let me hear the words") if e["type"] == "tool_end"]
    assert [e["audio"]["kind"] for e in ends] == ["words", "podcast"] and len(ends[0]["audio"]["words"]) == 1
    folder = cfg.sessions_dir / f"{a.session.id}_files"
    for _ in range(100):
        if podcast.status(folder, 1)["ready"]:
            break
        time.sleep(0.05)
    assert (folder / "podcast_1.mp3").stat().st_size > 500 and [x[1] for x in V.VOICE.said] == ["A", "B", "A", "B"]
    c = TestClient(create_app(cfg, lambda: FakeLLM([])))
    st = c.get(f"/api/sessions/{a.session.id}/podcast/1").json()
    assert st["ready"] and st["title"] == "Switches" and c.get(f"/api/sessions/{a.session.id}/podcast/9").status_code == 404
    assert [p["audio"]["kind"] for m in c.get(f"/api/sessions/{a.session.id}").json()["transcript"] for p in m.get("parts", []) if p.get("audio")] == ["words", "podcast"]


def test_a_recording_that_was_cut_off_can_be_made_again(cfg):
    pytest.importorskip("soundfile")
    d = cfg.sessions_dir / "s_files"
    n = podcast.create(d, "T", "en", [{"who": "A", "text": "Hi."}])
    assert podcast.status(d, n)["error"]
    podcast.record(V.VOICE, d, n)
    assert podcast.status(d, n)["ready"]


def test_without_voice_the_tutor_is_told_how_to_get_it(cfg, monkeypatch):
    monkeypatch.setattr(V, "VOICE", StubVoice([]))
    a = Agent(cfg, FakeLLM([[{"type": "tool_use", "name": "say_words", "input": {"lang": "es", "words": [{"text": "hola"}]}}], text("ok")]))
    end = next(e for e in a.send("spanish vocabulary please") if e["type"] == "tool_end")
    assert not end["ok"] and end["audio"] is None


def test_every_agent_path_passes_on_cards_with_sound_and_circuits():
    """Claude Code's own path used to drop the circuit simulator."""
    from pathlib import Path

    src = (Path(V.__file__).parent / "turns.py").read_text(encoding="utf-8")
    assert src.count("r.circuit") == 2 and src.count("r.audio") == 2


def test_a_scene_has_no_answer_boxes(cfg):
    a = Agent(cfg, FakeLLM([text("¡Buenas tardes! ¿Qué desea tomar?")]))
    a.session.skill = "conversation"
    assert not any(e["type"] == "tool_end" for e in a.send("hola"))
