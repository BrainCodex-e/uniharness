"""Flashcards with spaced repetition (an Anki-style SM-2 variant). Stored in data/flashcards.json.

Cards are made by the tutor from your memory (weak concepts, key facts) and reviewed in the 🃏 view.
Grades also feed the learner model, so flashcard reviews count as evidence about each concept.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path

from .search import similarity
from .store import read_json, write_json

DAY = 86400.0
GRADES = {"again": 0, "hard": 1, "good": 2, "easy": 3}


class Flashcards:
    _instances: dict = {}
    _cls_lock = threading.Lock()

    @classmethod
    def shared(cls, path) -> "Flashcards":
        key = Path(path).resolve()
        with cls._cls_lock:
            if key not in cls._instances:
                cls._instances[key] = cls(path)
            return cls._instances[key]

    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.RLock()
        d = read_json(self.path, {})
        self.cards: dict[str, dict] = d.get("cards", {})
        self.seq = d.get("seq", 0)

    def save(self) -> None:
        with self.lock:
            write_json(self.path, {"seq": self.seq, "cards": self.cards})

    def add(self, front: str, back: str, course: str | None = None, concept: str = "", fact: str = "", now: float | None = None) -> tuple[str, bool]:
        front, back = " ".join(front.split()), back.strip()
        if not front or not back:
            raise ValueError("a card needs a front and a back")
        with self.lock:
            for cid, c in self.cards.items():
                if similarity(c["front"], front) >= 0.85:
                    return cid, False
            self.seq += 1
            cid = f"f{self.seq}"
            self.cards[cid] = {
                "id": cid, "front": front, "back": back, "course": course, "concept": concept, "fact": fact,
                "interval": 0.0, "ease": 2.5, "reps": 0, "lapses": 0, "due": now or time.time(), "created": now or time.time(),
            }
            return cid, True

    def due(self, course: str | None = None, now: float | None = None, limit: int = 50) -> list[dict]:
        now = now or time.time()
        out = [c for c in self.cards.values() if c["due"] <= now and (not course or c["course"] == course)]
        return sorted(out, key=lambda c: c["due"])[:limit]

    def grade(self, cid: str, grade: str, now: float | None = None) -> dict:
        if grade not in GRADES:
            raise ValueError(f"grade must be one of {list(GRADES)}")
        now = now or time.time()
        with self.lock:
            c = self.cards[cid]
            g = GRADES[grade]
            if g == 0:
                c["lapses"] += 1
                c["interval"] = 0.0
                c["ease"] = max(1.3, c["ease"] - 0.2)
                c["due"] = now + 10 * 60  # see it again in 10 minutes
            else:
                iv = c["interval"]
                if iv < 1:
                    iv = {1: 1.0, 2: 1.0, 3: 3.0}[g]
                else:
                    iv = iv * {1: 1.2, 2: c["ease"], 3: c["ease"] * 1.3}[g]
                c["ease"] = max(1.3, c["ease"] + {1: -0.15, 2: 0.0, 3: 0.15}[g])
                c["interval"] = round(min(iv, 365), 2)
                c["due"] = now + c["interval"] * DAY
                c["reps"] += 1
            c["last"] = grade
            self.save()
            return c

    def stats(self, course: str | None = None) -> dict:
        cs = [c for c in self.cards.values() if not course or c["course"] == course]
        now = time.time()
        return {"total": len(cs), "due": sum(c["due"] <= now for c in cs), "new": sum(c["reps"] == 0 for c in cs)}
