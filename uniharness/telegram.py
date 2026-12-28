"""📱 Phone buddy: a private Telegram bot backed by your own UniHarness.

- /review: flashcards that are due, with Show / Again / Hard / Good / Easy buttons (same deck and spaced repetition)
- /due: what's due soon (Moodle deadlines, homework, review count)
- any other message: ask the tutor, with the same memory, in a dedicated "📱 Phone" session
- a daily nudge at the time you choose, only when something is actually due

Privacy: the bot answers exactly one Telegram chat, the one paired with a one-time code shown in the app. It runs
from your computer (long polling); nothing is hosted anywhere else.
"""

from __future__ import annotations

import html
import re
import secrets
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path

import httpx

from .store import read_json, write_json

API = "https://api.telegram.org"
GRADES = [("again", "Again"), ("hard", "Hard"), ("good", "Good"), ("easy", "Easy")]

SYMBOLS = {"alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε", "theta": "θ", "lambda": "λ", "mu": "μ", "pi": "π",
           "rho": "ρ", "sigma": "σ", "tau": "τ", "phi": "φ", "omega": "ω", "Omega": "Ω", "Delta": "Δ", "Sigma": "Σ", "infty": "∞",
           "cdot": "·", "times": "×", "pm": "±", "le": "≤", "leq": "≤", "ge": "≥", "geq": "≥", "ne": "≠", "neq": "≠", "approx": "≈",
           "to": "→", "rightarrow": "→", "Rightarrow": "⇒", "partial": "∂", "int": "∫", "sum": "Σ", "angle": "∠", "circ": "°", "nabla": "∇"}
SUP = str.maketrans("0123456789+-=()n", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿ")
SUB = str.maketrans("0123456789+-=()", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎")


def latex_to_text(s: str) -> str:
    """Telegram can't render LaTeX: turn $…$ into readable Unicode (ω, ², √, fractions as a/b)."""

    def conv(m):
        t = m.group(1) or m.group(2) or ""
        for _ in range(4):
            t = re.sub(r"\\[dt]?frac\{([^{}]*)\}\{([^{}]*)\}", lambda x: f"({x.group(1)})/({x.group(2)})" if len(x.group(1) + x.group(2)) > 2 else f"{x.group(1)}/{x.group(2)}", t)
            t = re.sub(r"\\sqrt\{([^{}]*)\}", r"√(\1)", t)
        t = re.sub(r"\\(left|right|mleft|mright|,|;|!|displaystyle|quad)", " ", t)
        t = re.sub(r"\\(mathrm|text|mathbf|operatorname)\{([^{}]*)\}", r"\2", t)
        t = re.sub(r"\\([A-Za-z]+)", lambda x: SYMBOLS.get(x.group(1), x.group(1)), t)
        t = re.sub(r"\^\{([0-9+\-=()n]+)\}|\^([0-9n])", lambda x: (x.group(1) or x.group(2)).translate(SUP), t)
        t = re.sub(r"_\{([0-9+\-=()]+)\}|_([0-9])", lambda x: (x.group(1) or x.group(2)).translate(SUB), t)
        t = t.replace("{", "").replace("}", "")
        return re.sub(r"\s{2,}", " ", t).strip()

    return re.sub(r"\$\$([^$]+)\$\$|\$([^$\n]+)\$", conv, s)


def md_to_tg(s: str) -> str:
    """Our markdown → Telegram HTML (bold, italics, code), math as Unicode."""
    s = html.escape(latex_to_text(s), quote=False)
    s = re.sub(r"```[a-z]*\n?(.*?)```", lambda m: f"<pre>{m.group(1)}</pre>", s, flags=re.S)
    s = re.sub(r"`([^`\n]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\*\*([^*\n]+)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"(?<![\w*])\*([^*\n]+)\*(?![\w*])", r"<i>\1</i>", s)
    s = re.sub(r"^#{1,6}\s*(.+)$", r"<b>\1</b>", s, flags=re.M)
    return s


class PhoneBuddy:
    def __init__(self, cfg, ask_tutor=None, client: httpx.Client | None = None, api: str = API):
        """ask_tutor(text) -> reply text (runs the agent on the phone session)."""
        self.cfg = cfg
        self.path = Path(cfg.data_dir) / "telegram.json"
        self.state = read_json(self.path, {})
        self.ask_tutor = ask_tutor
        self.c = client or httpx.Client(timeout=70)
        self.api = api
        self.stop = threading.Event()
        self.thread: threading.Thread | None = None

    # ------------------------------------------------------------------ setup
    def save(self):
        write_json(self.path, self.state)

    @property
    def configured(self) -> bool:
        return bool(self.state.get("token"))

    def status(self) -> dict:
        s = self.state
        return {"configured": self.configured, "paired": bool(s.get("chat_id")), "bot": s.get("bot", ""), "pair_code": s.get("pair_code", ""),
                "daily_time": s.get("daily_time", "19:00"), "running": bool(self.thread and self.thread.is_alive()),
                "link": f"https://t.me/{s['bot']}?start={s.get('pair_code', '')}" if s.get("bot") else ""}

    def configure(self, token: str, daily_time: str = "19:00") -> dict:
        token = token.strip()
        me = self._call("getMe", token=token)
        self.state = {"token": token, "bot": me.get("username", ""), "pair_code": f"{secrets.randbelow(900000) + 100000}",
                      "daily_time": daily_time or "19:00", "chat_id": None, "offset": 0}
        self.save()
        return self.status()

    def set_daily(self, daily_time: str):
        if not re.fullmatch(r"\d{1,2}:\d{2}", daily_time or ""):
            raise ValueError("Use HH:MM, e.g. 19:00")
        self.state["daily_time"] = daily_time
        self.save()

    def forget(self):
        self.stop.set()
        self.state = {}
        self.save()

    # ------------------------------------------------------------------ Telegram API
    def _call(self, method: str, token: str | None = None, **params):
        r = self.c.post(f"{self.api}/bot{token or self.state['token']}/{method}", json=params)
        try:
            d = r.json()
        except ValueError:
            raise RuntimeError(f"Telegram {method}: HTTP {r.status_code}")
        if not d.get("ok"):
            raise RuntimeError(f"Telegram: {d.get('description', 'error')}")
        return d.get("result")

    def send(self, text: str, buttons: list[list[tuple[str, str]]] | None = None, edit: int | None = None):
        params = {"chat_id": self.state["chat_id"], "text": text[:4000], "parse_mode": "HTML", "disable_web_page_preview": True}
        if buttons:
            params["reply_markup"] = {"inline_keyboard": [[{"text": t, "callback_data": d} for t, d in row] for row in buttons]}
        if edit:
            params["message_id"] = edit
            return self._call("editMessageText", **params)
        return self._call("sendMessage", **params)

    # ------------------------------------------------------------------ the loop
    def start(self):
        if not self.configured or (self.thread and self.thread.is_alive()):
            return
        self.stop.clear()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        backoff = 2
        while not self.stop.is_set():
            try:
                ups = self._call("getUpdates", offset=self.state.get("offset", 0), timeout=50, allowed_updates=["message", "callback_query"])
                for u in ups or []:
                    self.state["offset"] = u["update_id"] + 1
                    self.handle(u)
                self.save()
                self.nudge()
                backoff = 2
            except Exception:
                traceback.print_exc()
                self.stop.wait(backoff)
                backoff = min(backoff * 2, 300)

    # ------------------------------------------------------------------ handling
    def handle(self, u: dict):
        if "callback_query" in u:
            cq = u["callback_query"]
            if (cq.get("message") or {}).get("chat", {}).get("id") != self.state.get("chat_id"):
                return
            try:
                self._call("answerCallbackQuery", callback_query_id=cq["id"])
            except Exception:
                pass
            self.on_button(cq.get("data", ""), cq["message"]["message_id"])
            return
        msg = u.get("message") or {}
        chat, text = (msg.get("chat") or {}).get("id"), (msg.get("text") or "").strip()
        if not chat or not text:
            return
        if not self.state.get("chat_id"):
            if text.startswith("/start") and text.split()[-1] == self.state.get("pair_code"):
                self.state["chat_id"] = chat
                self.state["pair_code"] = ""  # one-time
                self.save()
                self.send("👋 Paired with your UniHarness.\n\n/review: flashcards that are due\n/due: deadlines and homework\n"
                          "or just ask me anything: same memory as the app.")
            return
        if chat != self.state["chat_id"]:
            return  # a private bot: ignore everyone else
        cmd = text.split()[0].lower()
        if cmd in ("/start", "/help"):
            self.send("/review: flashcards that are due\n/due: deadlines and homework\n/nudge HH:MM: daily reminder time\n"
                      "Anything else goes to your tutor.")
        elif cmd == "/review":
            self.next_card()
        elif cmd == "/due":
            self.send(self.due_text() or "Nothing due. 🌿")
        elif cmd == "/nudge":
            try:
                self.set_daily(text.split()[1])
                self.send(f"⏰ Daily nudge at {self.state['daily_time']}.")
            except (IndexError, ValueError):
                self.send("Usage: /nudge 19:00")
        else:
            if not self.ask_tutor:
                self.send("The tutor isn't available right now.")
                return
            try:
                self._call("sendChatAction", chat_id=chat, action="typing")
            except Exception:
                pass
            try:
                reply = self.ask_tutor(text)
            except Exception as e:
                reply = f"⚠ {e}"
            for i in range(0, len(reply), 3800):
                self.send(md_to_tg(reply[i:i + 3800]))

    # ------------------------------------------------------------------ flashcards
    def _deck(self):
        from .flashcards import Flashcards

        return Flashcards.shared(self.cfg.data_dir / "flashcards.json")

    def next_card(self, edit: int | None = None):
        due = self._deck().due()
        if not due:
            self.send("✨ No cards due. Nice.", edit=edit)
            return
        c = due[0]
        self.send(f"🃏 <i>{len(due)} due</i>\n\n{md_to_tg(c['front'])}", [[("Show answer", f"show:{c['id']}")]], edit=edit)

    def on_button(self, data: str, message_id: int):
        deck = self._deck()
        if data.startswith("show:"):
            c = deck.cards.get(data[5:])
            if not c:
                return self.next_card(edit=message_id)
            self.send(f"🃏 {md_to_tg(c['front'])}\n\n— — —\n{md_to_tg(c['back'])}",
                      [[(label, f"g:{g}:{c['id']}") for g, label in GRADES]], edit=message_id)
        elif data.startswith("g:"):
            _, grade, cid = data.split(":", 2)
            if cid not in deck.cards:
                return self.next_card(edit=message_id)
            c = deck.grade(cid, grade)
            if c and c.get("concept") and c.get("course"):
                try:
                    from .tools.learner import LearnerModel

                    LearnerModel.shared(self.cfg.learner_path).record(c["course"], c["concept"], {"again": "wrong", "hard": "partial"}.get(grade, "correct"),
                                                                      f"flashcard (phone): {c['front'][:80]}", proof="recall")
                except Exception:
                    pass
            self.next_card(edit=message_id)

    # ------------------------------------------------------------------ due & nudges
    def due_text(self) -> str:
        from .moodle import upcoming_deadlines
        from .tools.learner import LearnerModel

        lm = LearnerModel.shared(self.cfg.learner_path)
        lines = []
        for d in upcoming_deadlines(lm, 10):
            h = (d["due"] - time.time()) / 3600
            when = f"{int(h)} h" if h < 48 else f"{int(h // 24)} d"
            lines.append(f"• <b>{html.escape(d['title'])}</b> ({html.escape(d['course'])}): in {when}")
        n = len(self._deck().due())
        if n:
            lines.append(f"• 🃏 {n} flashcard{'s' if n > 1 else ''} to review: /review")
        return ("📅 <b>Coming up</b>\n" + "\n".join(lines)) if lines else ""

    def nudge(self, now: datetime | None = None):
        if not self.state.get("chat_id"):
            return
        now = now or datetime.now()
        hh, mm = map(int, self.state.get("daily_time", "19:00").split(":"))
        today = now.strftime("%Y-%m-%d")
        if self.state.get("last_nudge") == today or (now.hour, now.minute) < (hh, mm):
            return
        self.state["last_nudge"] = today
        self.save()
        txt = self.due_text()
        if txt:  # only when something is actually due: no empty pings
            self.send("🌙 Quick check-in\n\n" + txt + "\n\nFive minutes counts. /review")
