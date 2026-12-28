"""A two-host audio lesson: the tutor writes the script (make_podcast), this turns it into one MP3 with the local voices.

The script is kept beside the recording (podcast_<n>.json), so a recording that was cut off can be made again.
"""

from __future__ import annotations

import os
import threading
from pathlib import Path

from .store import read_json, write_json
from .voice import RATE, as_file

MAX_LINES, MAX_CHARS = 160, 14_000  # about 15 minutes
_jobs: dict[str, dict] = {}  # script path -> {done, total, error}
_lock = threading.Lock()


def script_path(folder: Path, n: int) -> Path:
    return folder / f"podcast_{int(n)}.json"


def create(folder: Path, title: str, lang: str, lines: list[dict]) -> int:
    folder.mkdir(parents=True, exist_ok=True)
    n = 1 + max([int(p.stem.split("_")[1]) for p in folder.glob("podcast_*.json")], default=0)
    write_json(script_path(folder, n), {"title": title, "lang": lang, "lines": lines})
    return n


def status(folder: Path, n: int) -> dict:
    p = script_path(folder, n)
    job, d = _jobs.get(str(p)), read_json(p, {})
    out = {"title": d.get("title", ""), "lines": d.get("lines", []), "ready": p.with_suffix(".mp3").is_file(), "done": 0, "total": len(d.get("lines", [])), "error": ""}
    if not out["ready"]:
        out.update(job or {"error": "stopped"})
    return out


def start(voice, folder: Path, n: int) -> None:
    key = str(script_path(folder, n))
    with _lock:
        if key in _jobs and not _jobs[key]["error"]:
            return
        _jobs[key] = {"done": 0, "total": 0, "error": ""}
    threading.Thread(target=record, args=(voice, folder, n), daemon=True).start()


def record(voice, folder: Path, n: int) -> None:
    import numpy as np

    from .voice import speakable

    p = script_path(folder, n)
    job, d = _jobs.setdefault(str(p), {"done": 0, "total": 0, "error": ""}), read_json(p, {})
    try:
        job["total"], out, last = len(d["lines"]), [], None
        for x in d["lines"]:
            if last is not None:
                out.append(np.zeros(int(RATE * (0.35 if x["who"] != last else 0.15)), dtype="float32"))
            out.append(voice.say(speakable(x["text"], d["lang"]), d["lang"], x["who"]))
            last = x["who"]
            job["done"] += 1
        audio = np.concatenate(out) if out else np.zeros(0, dtype="float32")
        if not len(audio):
            raise RuntimeError("Nothing to say in a language that's installed.")
        tmp = p.with_suffix(".part")
        tmp.write_bytes(as_file(audio, "MP3"))
        os.replace(tmp, p.with_suffix(".mp3"))
        _jobs.pop(str(p), None)
    except Exception as e:
        job["error"] = str(e) or type(e).__name__
