"""The learner's own mistakes: the question they missed, what they answered, and where in which lesson it happened.

Read straight from the chats (questions and answers are saved there), so nothing here is a model's opinion of the learner.
Only what the learner decides about a mistake is stored, in data/mistakes.json:
    done       they looked at it again and get it now
    not_mine   it wasn't a mistake (a grading slip, a question that didn't count)
"""

from __future__ import annotations

import re
import threading
import time

from .session import Session
from .concepts import ConceptBook
from .store import read_json, write_json

STATUSES = ("open", "done", "not_mine")
ANSWER = re.compile(r"^\[Answer to (q\d+)\]\s*")
TO_THEM = re.compile(r"\byou(r|'\w+)?\b|(?<![א-ת])(אתה|את|שלך|לך)(?![א-ת])", re.I)  # older notes talk about the learner, to the tutor
_lock = threading.Lock()
_cache: dict[str, tuple] = {}  # chat file -> (mtime, size, its answered questions): chats can be tens of MB


def _texts(m: dict) -> list[str]:
    c = m.get("content")
    if isinstance(c, str):
        return [c]
    return [b.get("text", "") for b in c or [] if b.get("type") == "text" and not b.get("text", "").startswith("[tutor-only]")]


def _replies(data: dict) -> dict[str, dict]:
    """qid -> what the learner sent, and what the tutor said and recorded before their next message."""
    out: dict[str, dict] = {}
    cur = None
    for m in (data.get("messages") or [])[data.get("branch_from") or 0:]:
        texts = [t for t in _texts(m) if t.strip()]
        if m["role"] == "user":
            if not texts:
                continue  # tool results
            hit = next((t for t in texts if ANSWER.match(t)), None)
            cur = out.setdefault(ANSWER.match(hit).group(1), {"sent": ANSWER.sub("", hit), "said": [], "noted": []}) if hit else None
        elif cur is not None:
            cur["said"] += texts
            for b in m["content"] if isinstance(m["content"], list) else []:
                if b.get("type") == "tool_use" and b.get("name") in ("record_learning", "plan_focus") and (b.get("input") or {}).get("outcome"):
                    cur["noted"].append(b["input"])
    return out


def _shown(q: dict, sent: str) -> str:
    """The learner's answer the way they'd recognise it."""
    a = q.get("answer") or {}
    if q["kind"] == "choice":
        return next((o["text"] for o in q.get("options") or [] if str(o["id"]) == str(a.get("choice"))), str(a.get("choice") or ""))
    if q["kind"] == "number":
        return f"{a.get('number', '')} {q.get('unit') or ''}".strip()
    return re.split(r"\n(?:My reasoning|Confidence): ", sent)[0].strip()


def _right(q: dict) -> str:
    c = q.get("correct")
    if c in (None, "") or not isinstance(c, (str, int, float)):
        return ""
    if q["kind"] == "choice":
        return next((o["text"] for o in q.get("options") or [] if str(o["id"]) == str(c)), str(c))
    return f"{c} {q.get('unit') or ''}".strip()


def answered(data: dict) -> list[dict]:
    """Every graded answer in one chat, right and wrong, in the order they were given."""
    from .tools.interaction_tools import grade_answer

    exam = data.get("exam")
    if exam and not exam.get("finished"):
        return []  # no answers before the exam is over
    replies = _replies(data)
    plan = {n["id"]: n for n in (data.get("plan") or {}).get("nodes") or []}
    out = []
    for qid, q in (data.get("questions") or {}).items():
        if not q.get("answer"):
            continue
        r = replies.get(qid) or {"sent": "", "said": [], "noted": []}
        noted = [n["outcome"] for n in r["noted"] if n["outcome"] in ("correct", "partial", "wrong")]
        verdict = (grade_answer(q, q["answer"]) if q["kind"] in ("choice", "number") else None) or q.get("verdict")
        if noted and set(noted) == {"correct"} and q["kind"] != "choice":
            verdict = "correct"  # the tutor read it and overruled the automatic check
        elif not verdict and noted:
            verdict = "correct" if noted[0] == "correct" else "incorrect"
        if verdict not in ("correct", "incorrect"):
            continue
        note = next((n for n in r["noted"] if n.get("concept") and n["outcome"] in ("wrong", "partial")), None) or next((n for n in r["noted"] if n.get("concept")), {})
        node, why = plan.get(q.get("node")) or {}, note.get("misconception") or ""
        out.append({
            "session": data["id"], "qid": qid, "lesson": data.get("title") or "", "course": data.get("course") or "general",
            "topic": note.get("concept") or node.get("concept") or node.get("title") or "", "node": q.get("node") or "",
            "wrong": verdict == "incorrect", "guess": q.get("role") == "predict", "asked": q.get("asked") or 0,
            "question": q.get("prompt") or "", "yours": _shown(q, r["sent"]), "reasoning": (q["answer"].get("thinking") or "").strip(),
            "right": _right(q), "why": why if TO_THEM.search(why) else "", "tutor": "\n\n".join(r["said"])[:3000],
        })
    return out


def _all(cfg) -> list[dict]:
    out, seen = [], set()
    for s in Session.list(cfg.sessions_dir, limit=100000):
        p = cfg.sessions_dir / f"{s['id']}.json"
        try:
            st = p.stat()
        except OSError:
            continue
        key = str(p.resolve())
        seen.add(key)
        with _lock:
            have = _cache.get(key)
            if not have or have[:2] != (st.st_mtime, st.st_size):
                have = _cache[key] = (st.st_mtime, st.st_size, answered({"id": s["id"], **(read_json(p, None) or {})}))
        out += have[2]
    with _lock:
        for k in [k for k in _cache if k.startswith(str(cfg.sessions_dir.resolve())) and k not in seen]:
            del _cache[k]
    return out


def listing(cfg) -> list[dict]:
    """The mistakes, newest first, each with what the learner decided and whether they've since got that topic right."""
    marks, everything, key = read_json(cfg.data_dir / "mistakes.json", {}), _all(cfg), ConceptBook.of(cfg.data_dir).key
    out = []
    for x in everything:
        if not x["wrong"]:
            continue
        same = [y for y in everything if not y["wrong"] and y["course"] == x["course"] and y["asked"] > x["asked"]
                and ((x["topic"] and y["topic"] and key(y["topic"]) == key(x["topic"])) or (x["node"] and y["session"] == x["session"] and y["node"] == x["node"]))]
        mark = marks.get(f"{x['session']}:{x['qid']}") or {}
        out.append({**{k: v for k, v in x.items() if k not in ("wrong", "node")}, "concept": key(x["topic"]) if x["topic"] else "", "status": mark.get("status", "open"), "right_since": bool(same)})
    return sorted(out, key=lambda x: -x["asked"])


def about(cfg, concept: str) -> list[dict]:
    """The learner's graded answers on one concept (its id), right and wrong, newest first."""
    missed = {(m["session"], m["qid"]): m for m in listing(cfg)}
    out, key = [], ConceptBook.of(cfg.data_dir).key
    for x in _all(cfg):
        if key(x["topic"]) != concept:
            continue
        m = missed.get((x["session"], x["qid"]), {})
        if m.get("status") != "not_mine":
            out.append({"session": x["session"], "qid": x["qid"], "question": x["question"], "asked": x["asked"], "wrong": x["wrong"],
                        "again": bool(m) and m["status"] == "open" and not m["right_since"]})  # still worth another look
    return sorted(out, key=lambda x: -x["asked"])


def evidence_for(cfg, learner, concept, per_course):
    """Resolve saved answer pointers only when opening a concept. Keep chat text out of the graph."""
    sessions = {s["id"]: s for s in Session.list(cfg.sessions_dir, limit=100000)}
    marks = read_json(cfg.data_dir / "mistakes.json", {})
    chats = {}
    result = {}
    for slug, state in per_course.items():
        record = learner.data["courses"].get(slug, {}).get("concepts", {}).get(concept, {})
        rows = []
        result[slug] = {**state, "misconceptions": record.get("misconceptions", []), "evidence": rows}
        for e in reversed(record.get("evidence", [])):
            sid, idx = e.get("s"), e.get("a")
            row = {"date": e.get("t"), "outcome": e["outcome"], "proof": e.get("k"),
                   "note": re.sub(r"^plan node [^:]+:\s*", "", e.get("note", ""))}
            if sid in sessions:
                if sid not in chats:
                    chats[sid] = read_json(cfg.sessions_dir / f"{sid}.json", {}) or {}
                chat = chats[sid]
                if chat.get("exam") and not chat["exam"].get("finished"):
                    continue
                messages = chat.get("messages", [])
                if isinstance(idx, int) and chat.get("branch_from", 0) <= idx < len(messages) and messages[idx]["role"] == "user":
                    text = "\n".join(t for t in _texts(messages[idx]) if not t.startswith(("[tutor-only]", "[Attached file "))).strip()
                    card = ANSWER.match(text)
                    if card and marks.get(f"{sid}:{card[1]}", {}).get("status") == "not_mine":
                        continue
                    if text and e["outcome"] != "taught":
                        row.update(session=sid, index=idx, reply=ANSWER.sub("", text)[:300])
            rows.append(row)
    return result


def mark(cfg, session: str, qid: str, status: str) -> None:
    if status not in STATUSES:
        raise ValueError(f"status must be one of {STATUSES}")
    path = cfg.data_dir / "mistakes.json"
    with _lock:
        d = read_json(path, {})
        if status == "open":
            d.pop(f"{session}:{qid}", None)
        else:
            d[f"{session}:{qid}"] = {"status": status, "t": time.time()}
        write_json(path, d)
