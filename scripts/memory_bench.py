"""Memory benchmark: does the memory note bring back the right memories, and only the right ones?

    uv run python scripts/memory_bench.py [cases.json]     (default: <data>/memory_bench.json)

Runs each case through the same retrieval the tutor gets (the short note sent with each message), on your own data, and
reports for each:

  found         how many of the texts the note should contain are in it (recall)
  off-subject   memories in the note from a subject with no known connection to the case's subject (leaks)
  tokens        the note's size (characters / 3.5; your text mixes Hebrew and English)

A case file is a JSON list:
  {"name": "...", "query": "your message", "course": "subject-slug",
   "expect": ["text the note must contain", ...],   any part of a memory's text, in its own language
   "empty": true}                                    or: this subject has nothing yet, so there should be no note

Exit code 1 if any case misses an expected text, leaks, or isn't empty when it should be: usable as a check before merging.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from uniharness.brain import Brain  # noqa: E402
from uniharness.config import Config  # noqa: E402
from uniharness.memory import memory_for  # noqa: E402
from uniharness.tools.learner import LearnerModel  # noqa: E402
from uniharness.tools.materials import Materials  # noqa: E402


def tokens(text: str) -> int:
    return round(len(text) / 3.5)


def run(cases: list[dict]) -> bool:
    cfg = Config()
    mem = memory_for(cfg, Brain.shared(cfg.brain_path), LearnerModel.shared(cfg.learner_path), Materials(cfg.courses_dir)).ensure()
    ok_all, found_all, wanted_all, leaks_all, picked_all, sizes = True, 0, 0, 0, 0, []
    for c in cases:
        course = c.get("course")
        note = mem.context_for(c["query"], course, step=[""])
        picked = [n for ids in mem.retrieve(c["query"], course, mem.BRIEF, mem.BRIEF_CUT).values() for n in ids]
        allowed = {course, *mem.bridges.get(course, set())} if course else None
        leaks = [n for n in picked if allowed and not (mem.home.get(n, set()) & allowed)]
        want = c.get("expect", [])
        found = [w for w in want if w in note]
        ok = len(found) == len(want) and not leaks and (not c.get("empty") or note == "")
        ok_all &= ok
        found_all, wanted_all, leaks_all, picked_all = found_all + len(found), wanted_all + len(want), leaks_all + len(leaks), picked_all + len(picked)
        sizes.append(tokens(note))
        print(f"{'ok  ' if ok else 'FAIL'} {c.get('name', c['query'][:40])}")
        print(f"     found {len(found)}/{len(want)} · off-subject {len(leaks)}/{len(picked)} · {tokens(note)} tokens"
              + (" · should be empty" if c.get("empty") and note else ""))
        for w in want:
            if w not in note:
                print(f"     missing: {w[:70]}")
        for n in leaks:
            print(f"     leak [{', '.join(sorted(mem.home.get(n, set()))) or 'no subject'}]: {mem.nodes[n]['label'][:60]}")
    print(f"\nrecall {found_all}/{wanted_all} · off-subject {leaks_all}/{picked_all} memories · "
          f"mean note {sum(sizes) / max(len(sizes), 1):.0f} tokens · {'all passed' if ok_all else 'some failed'}")
    return ok_all


if __name__ == "__main__":
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Config().data_dir / "memory_bench.json"
    if not path.exists():
        sys.exit(f"No cases at {path}. See the top of this script for the format.")
    sys.exit(0 if run(json.loads(path.read_text(encoding="utf-8"))) else 1)
