from datetime import datetime

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from uniharness.config import Config
from uniharness.flashcards import Flashcards
from uniharness.telegram import PhoneBuddy, latex_to_text, md_to_tg


def fake_telegram(log):
    app = FastAPI()

    @app.post("/bot{token}/{method}")
    async def call(token: str, method: str, request: Request):
        body = await request.json()
        if token != "123:ABC":
            return {"ok": False, "description": "Unauthorized"}
        log.append((method, body))
        if method == "getMe":
            return {"ok": True, "result": {"username": "my_uh_bot"}}
        if method in ("sendMessage", "editMessageText"):
            return {"ok": True, "result": {"message_id": 77}}
        return {"ok": True, "result": True}

    return TestClient(app, base_url="https://tg.test")


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("UNIHARNESS_DATA", str(tmp_path / "data"))
    c = Config()
    c.ensure_dirs()
    return c


def msg(chat, text, uid=1):
    return {"update_id": uid, "message": {"chat": {"id": chat}, "text": text}}


def test_latex_to_text():
    assert latex_to_text(r"$f_c = \frac{1}{2\pi RC}$") == "f_c = (1)/(2π RC)"
    assert latex_to_text(r"$x^{2} + \omega_0$") == "x² + ω₀"
    assert "<b>bold</b>" in md_to_tg("**bold** & <tag>") and "&amp;" in md_to_tg("a & b")


def test_pairing_privacy_review_and_tutor(cfg):
    log = []
    asked = []
    bot = PhoneBuddy(cfg, ask_tutor=lambda t: (asked.append(t), r"Because $Z_C = \frac{1}{j\omega C}$ shrinks.")[1],
                     client=fake_telegram(log), api="https://tg.test")
    with pytest.raises(RuntimeError):
        bot.configure("bad")
    st = bot.configure("123:ABC")
    assert st["bot"] == "my_uh_bot" and len(st["pair_code"]) == 6 and st["link"].endswith(st["pair_code"])
    bot.handle(msg(5, "hello"))  # not paired yet: silence
    bot.handle(msg(5, "/start 000000"))
    assert not bot.state["chat_id"]
    bot.handle(msg(5, f"/start {st['pair_code']}"))
    assert bot.state["chat_id"] == 5 and bot.state["pair_code"] == ""
    n = len(log)
    bot.handle(msg(9, "/review"))  # a stranger
    assert len(log) == n
    deck = Flashcards.shared(cfg.data_dir / "flashcards.json")
    cid, _ = deck.add("Cutoff of an RC low-pass?", r"$f_c = 1/(2\pi RC)$")
    bot.handle(msg(5, "/review"))
    sent = log[-1][1]
    assert "Cutoff" in sent["text"] and sent["reply_markup"]["inline_keyboard"][0][0]["callback_data"] == f"show:{cid}"
    bot.handle({"update_id": 3, "callback_query": {"id": "q", "data": f"show:{cid}", "message": {"message_id": 77, "chat": {"id": 5}}}})
    assert log[-1][0] == "editMessageText" and "π" in log[-1][1]["text"]
    bot.handle({"update_id": 4, "callback_query": {"id": "q", "data": f"g:good:{cid}", "message": {"message_id": 77, "chat": {"id": 5}}}})
    assert deck.cards[cid]["reps"] == 1 and "No cards due" in log[-1][1]["text"]
    bot.handle(msg(5, "why does an RC filter cut highs?"))
    assert asked == ["why does an RC filter cut highs?"] and "ω" in log[-1][1]["text"] and "$" not in log[-1][1]["text"]


def test_nudge_only_when_due_and_once_a_day(cfg):
    log = []
    bot = PhoneBuddy(cfg, client=fake_telegram(log), api="https://tg.test")
    bot.configure("123:ABC", "19:00")
    bot.state["chat_id"] = 5
    bot.nudge(datetime(2026, 12, 10, 20, 0))
    assert not [m for m in log if m[0] == "sendMessage"]  # nothing due -> no ping
    Flashcards.shared(cfg.data_dir / "flashcards.json").add("Q?", "A")
    bot.state.pop("last_nudge")
    bot.nudge(datetime(2026, 12, 11, 18, 0))
    assert not [m for m in log if m[0] == "sendMessage"]  # before 19:00
    bot.nudge(datetime(2026, 12, 11, 19, 5))
    bot.nudge(datetime(2026, 12, 11, 21, 0))
    sends = [m for m in log if m[0] == "sendMessage"]
    assert len(sends) == 1 and "flashcard" in sends[0][1]["text"]


def test_server_phone_session(cfg):
    from uniharness.llm import FakeLLM
    from uniharness.server import create_app

    log = []
    llm = FakeLLM([[{"type": "text", "text": "Short answer: yes."}]])
    app = create_app(cfg, lambda: llm)
    P = app.state.phone["bot"]
    P.c, P.api = fake_telegram(log), "https://tg.test"
    c = TestClient(app)
    st = c.post("/api/phone", json={"token": "123:ABC"}).json()
    assert st["bot"] == "my_uh_bot"
    P = app.state.phone["bot"]
    P.state["chat_id"] = 5
    P.handle(msg(5, "is a capacitor an open circuit at DC?"))
    assert log[-1][1]["text"] == "Short answer: yes."
    sys = llm.calls[-1]["system"][1]["text"]
    assert "On their phone" in sys
    titles = [s["title"] for s in c.get("/api/sessions").json()]
    assert "📱 Phone" in titles
