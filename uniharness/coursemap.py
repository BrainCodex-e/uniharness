"""The course map: the whole subject as units, in the order they build on each other.

    course (Spanish) ─▶ units (Café and food) ─▶ steps (a unit's lesson plan, plan.py)

Kept in learner.json, courses.<slug>.course_map. Each unit keeps its own lesson plan, so "continue" opens the unit where it
stopped. Like the lesson plan, the map is a hypothesis: the tutor can redraw it with a reason, and the same ids keep
their history. It never blocks anything: the learner can start any unit.
"""

from __future__ import annotations

import time

from .levels import after
from .plan import SLUG, PlanError, in_order
from .plan import progress as plan_progress

MAX_UNITS = 60


def build_map(goal: str, units: list[dict], old: dict | None = None, reason: str = "") -> dict:
    errors, out, ids = [], [], set()
    before = {u["id"]: u for u in (old or {}).get("units", [])}
    for u in units or []:
        uid = str(u.get("id", "")).strip()
        if not SLUG.match(uid):
            errors.append(f"bad unit id '{uid}': use lowercase a-z 0-9 - _ (e.g. present-tense)")
            continue
        if uid in ids:
            errors.append(f"duplicate unit id '{uid}'")
            continue
        ids.add(uid)
        was = before.get(uid, {})
        out.append({
            "id": uid,
            "title": " ".join(str(u.get("title") or uid).split())[:120],
            "goal": " ".join(str(u.get("goal") or was.get("goal") or "").split())[:400],
            "concepts": [str(c).strip() for c in u.get("concepts") or [] if str(c).strip()][:20],
            "prereqs": list(dict.fromkeys(str(p) for p in u.get("prereqs") or [] if str(p) != uid)),
            "quick": bool(u.get("quick")),
            **{k: was[k] for k in ("plan", "started_at", "learned_at", "mastered_at", "levels", "summary", "kind", "slipped") if k in was},
        })
    for u in out:
        if not u["goal"]:
            errors.append(f"unit '{u['id']}' needs a goal: what they can do after it")
        if bad := [p for p in u["prereqs"] if p not in ids]:
            errors.append(f"unit '{u['id']}' needs unknown unit(s): {', '.join(bad)}")
    if not out:
        errors.append("a course map needs units")
    if len(out) > MAX_UNITS:
        errors.append(f"{len(out)} units is too many (at most {MAX_UNITS}): make each one bigger")
    if lost := [i for i, u in before.items() if i not in ids and (u.get("plan") or u.get("learned_at"))]:
        errors.append(f"these units have progress, so keep their ids: {', '.join(lost)}")
    if not errors:
        try:
            order = in_order([u["id"] for u in out], [(p, u["id"]) for u in out for p in u["prereqs"]])
        except PlanError as e:
            errors.append(str(e))
    if errors:
        raise PlanError("; ".join(errors))
    history = list((old or {}).get("history") or [])
    if old:
        history.append({"t": time.strftime("%Y-%m-%d"), "version": old["version"], "reason": reason or "redrawn"})
    cur = (old or {}).get("current")
    return {"version": int((old or {}).get("version", 0)) + 1, "goal": goal.strip() or (old or {}).get("goal", ""), "current": cur if cur in ids else None,
            "units": out, "order": order, "history": history[-10:], "updated": time.time()}


def unit(cmap: dict | None, uid: str | None) -> dict | None:
    return next((u for u in (cmap or {}).get("units", []) if u["id"] == uid), None)


def unit_status(cmap: dict, u: dict) -> str:
    """mastered · learned · current · started · ready (what it builds on is learned) · later"""
    if cmap.get("current") == u["id"] and not u.get("learned_at"):
        return "current"
    if u.get("learned_at"):
        return "mastered" if u.get("mastered_at") else "learned"
    if u.get("plan"):
        return "started"
    return "ready" if all((unit(cmap, p) or {}).get("learned_at") for p in u["prereqs"]) else "later"


def start(cmap: dict, uid: str) -> dict:
    u = unit(cmap, uid)
    if not u:
        raise PlanError(f"no unit '{uid}' on the course map (ids: {', '.join(x['id'] for x in cmap['units'])})")
    cmap["current"] = uid
    u.setdefault("started_at", time.time())
    return u


def finish(cmap: dict, uid: str, levels: dict[str, str], summary: str = "", kind: str | None = None) -> dict:
    """The unit check is done. Mastered only if every step is; otherwise learned. The summary is what later units remember of it."""
    u = unit(cmap, uid)
    u["learned_at"], u["levels"], u["kind"] = time.time(), levels, kind
    u.pop("slipped", None)
    if summary := " ".join(str(summary or "").split())[:900]:
        u["summary"] = summary
    elif not u.get("summary"):
        titles = {n["id"]: n["title"] for n in (u.get("plan") or {}).get("nodes", [])}
        u["summary"] = f"{u['goal']} Steps: " + ", ".join(f"{titles.get(k, k)} ({v})" for k, v in levels.items()) + "."
    if levels and all(x == "mastered" for x in levels.values()):
        u["mastered_at"] = time.time()
    else:
        u.pop("mastered_at", None)
    if cmap.get("current") == uid:
        cmap["current"] = None
    return u


def unit_concepts(u: dict, key=lambda c: c) -> set[str]:
    """The concepts a unit is about: the ones listed on the map, and those its lesson plan came to use."""
    return {key(c) for c in [*u.get("concepts", []), *(n.get("concept") for n in (u.get("plan") or {}).get("nodes", []))] if c}


def reviewed(cmap: dict | None, concept: str, outcome: str, proof: str | None, key=lambda c: c) -> None:
    """An answer on something from a finished unit. A wrong one takes "mastered" back, and showing it again brings it back."""
    if outcome not in ("correct", "wrong"):
        return
    for u in (cmap or {}).get("units", []):
        if not u.get("learned_at") or concept not in unit_concepts(u, key):
            continue
        plan, slipped = u.get("plan") or {}, set(u.get("slipped") or [])
        steps = [n["id"] for n in plan.get("nodes", []) if n.get("concept") and not n["held"] and key(n["concept"]) == concept and n["id"] in plan.get("visits", {})]
        for nid in steps:
            v = plan["visits"][nid]
            v["proofs"] = after(v.get("proofs"), outcome, proof)
        if steps:
            u["levels"] = {k: v or "introduced" for k, v in plan_progress(plan, u.get("kind"))["levels"].items()}
        elif outcome == "wrong":  # on the unit's list, but no step of its plan carries it
            slipped.add(concept)
        elif proof and proof != "choice":
            slipped.discard(concept)
        u["slipped"] = sorted(slipped)
        if u.get("levels") and not slipped and all(x == "mastered" for x in u["levels"].values()):
            u.setdefault("mastered_at", time.time())
        else:
            u.pop("mastered_at", None)


def next_units(cmap: dict) -> list[dict]:
    """What to do next: the unit under way, then started ones, then those whose prerequisites are learned."""
    rank = {"current": 0, "started": 1, "ready": 2}
    by = {u["id"]: u for u in cmap["units"]}
    todo = [(rank[s], i, by[uid]) for i, uid in enumerate(cmap["order"]) if (s := unit_status(cmap, by[uid])) in rank]
    return [u for *_, u in sorted(todo, key=lambda x: x[:2])]


# ---- a course's lesson plan: its unit's, or one that belongs to no unit
def open_plan(course: dict) -> dict | None:
    """The unfinished lesson plan to continue: the current unit's, else the one off the map."""
    cmap = course.get("course_map")
    p = (unit(cmap, cmap.get("current")) or {}).get("plan") if cmap else None
    for x in (p, course.get("active_plan")):
        if x and not x.get("completed"):
            return x
    return None


def store_plan(course: dict, plan: dict) -> None:
    u = unit(course.get("course_map"), plan.get("unit"))
    if u:
        u["plan"] = plan  # kept after it's finished too: its levels show on the course map
    elif plan.get("completed"):
        course.pop("active_plan", None)
    else:
        course["active_plan"] = plan


def view(cmap: dict, kind: str | None = None, concepts: dict | None = None, key=lambda c: c) -> dict:
    """The map for the screen: statuses, how far each unit is, and when something in it is due."""
    out = []
    for u in cmap["units"]:
        pp = plan_progress(u["plan"], kind) if u.get("plan") else None
        due = [d for c in u["concepts"] if (d := ((concepts or {}).get(key(c)) or {}).get("next_review"))]
        out.append({**{k: u.get(k) for k in ("id", "title", "goal", "concepts", "prereqs", "quick", "learned_at", "mastered_at")},
                    "status": unit_status(cmap, u), "next_review": min(due) if due else None,
                    "done": pp["done"] if pp else 0, "total": pp["total"] if pp else 0,
                    "steps": [{"title": n["title"], "held": n["held"], "level": pp["levels"].get(n["id"])} for n in u["plan"]["nodes"]] if pp else []})
    st = [x["status"] for x in out]
    nxt = next_units(cmap)
    return {"goal": cmap["goal"], "version": cmap["version"], "current": cmap.get("current"), "kind": kind, "order": cmap["order"], "units": out,
            "learned": sum(s in ("learned", "mastered") for s in st), "mastered": st.count("mastered"), "total": len(st),
            "next": nxt[0]["id"] if nxt else None, "history": cmap.get("history", [])}


def describe(cmap: dict, kind: str | None = None) -> str:
    """For the tutor's context: short, since a language has dozens of units."""
    by = {u["id"]: u for u in cmap["units"]}
    lines = [f"Course goal: {cmap['goal']} · version {cmap['version']} · kind: {kind or 'not set'}"]
    for uid in cmap["order"]:
        u = by[uid]
        s = unit_status(cmap, u)
        extra = ""
        if u.get("plan") and s in ("current", "started"):
            p = plan_progress(u["plan"], kind)
            extra = f" · {p['done']}/{p['total']} steps, {p['mastered']} mastered"
        lines.append(f"- [{s}] {uid}: {u['title']}" + (f" · needs {', '.join(u['prereqs'])}" if u["prereqs"] else "") + (" · quick pass" if u["quick"] else "") + extra)
    if cur := unit(cmap, cmap.get("current")):
        lines.append(f"Current unit's goal: {cur['goal']}")
    return "\n".join(lines)
