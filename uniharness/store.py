"""Tiny file-based storage. Everything is plain JSON/YAML/Markdown you can open and edit."""

from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any


def read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default
    except json.JSONDecodeError:
        # Never destroy a file we can't parse; keep a copy and start fresh.
        backup = path.with_suffix(path.suffix + ".corrupt")
        path.replace(backup)
        return default


def write_json(path: Path, data: Any) -> None:
    """Atomic write: a crash mid-save never leaves a half-written file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def slugify(text: str) -> str:
    """'Digital Signal Processing 1' -> 'digital-signal-processing-1'. Keeps Hebrew letters."""
    text = text.strip().lower()
    text = re.sub(r"[^\w\s-]", "", text, flags=re.UNICODE)
    text = re.sub(r"[\s_]+", "-", text)
    return text.strip("-") or "untitled"


def safe_join(root: Path, rel: str) -> Path:
    """Join a user/model-supplied relative path under root, refusing anything that escapes it."""
    root = root.resolve()
    p = (root / rel).resolve()
    if p != root and root not in p.parents:
        raise ValueError(f"path escapes {root.name}/: {rel}")
    return p
