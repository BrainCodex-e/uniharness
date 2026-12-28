"""The learning plan: a live dependency map from where you are to your goal.

    foundations ──▶ … stations … ──▶ goal
    (an edge A ──▶ B means "A must be understood before B")

It covers one lesson, or one unit of a course (coursemap.py holds the whole course). Nodes are structural landmarks (the unconditional truths underneath,
the major stations, your goal), not turns of teaching. One node may take one reasoning step or five.

The map is a hypothesis about you. It's first sketched from the probe, then moves as teaching reveals
more: the tutor re-draws it (plan_init again, same node ids keep their history), marks nodes you
already hold, and tags every question with the node it's about, which is what moves "you are here".
"""

from __future__ import annotations

import re
import time
from collections import defaultdict, deque

from .levels import PROOFS, UNAIDED, after, level

SLUG = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
KINDS = ("foundation", "step", "goal")
QTYPES = ("predict", "check", "review", *UNAIDED)  # UNAIDED: questions that prove something (levels.py)
OUTCOMES = ("correct", "partial", "wrong")


class PlanError(ValueError):
    pass


def in_order(ids: list[str], edges: list) -> list[str]:
    """The ids with every prerequisite before what needs it (Kahn's algorithm). A cycle is an error."""
    indeg, succ = {i: 0 for i in ids}, defaultdict(list)
    for a, b in edges:
        succ[a].append(b)
        indeg[b] += 1
    q, order = deque(i for i in ids if indeg[i] == 0), []
    while q:
        x = q.popleft()
        order.append(x)
        for y in succ[x]:
            indeg[y] -= 1
            if indeg[y] == 0:
                q.append(y)
    if len(order) != len(ids):
        raise PlanError("the map has a cycle; edges must point from prerequisite to what needs it")
    return order


def build_plan(goal: str, approach: str, nodes: list[dict], edges: list[dict], old: dict | None = None, reason: str = "") -> dict:
    errors = []
    ids, out_nodes = set(), []
    for n in nodes or []:
        nid = str(n.get("id", "")).strip()
        if not SLUG.match(nid):
            errors.append(f"bad node id '{nid}': use lowercase a-z 0-9 - _ (e.g. chain-rule)")
            continue
        if nid in ids:
            errors.append(f"duplicate node id '{nid}'")
            continue
        ids.add(nid)
        kind = n.get("kind") if n.get("kind") in KINDS else "step"
        out_nodes.append(
            {
                "id": nid,
                "title": " ".join(str(n.get("title") or nid).split())[:120],
                "kind": kind,
                "concept": (n.get("concept") or "").strip(),
                "note": (n.get("note") or "").strip()[:300],
                "held": bool(n.get("held")),
            }
        )
    out_edges = []
    seen = set()
    for e in edges or []:
        a, b = e.get("from"), e.get("to")
        if a not in ids or b not in ids:
            errors.append(f"edge {a} → {b} refers to an unknown node")
            continue
        if a == b or (a, b) in seen:
            continue
        seen.add((a, b))
        out_edges.append([a, b])
    if not out_nodes:
        errors.append("a plan needs nodes")
    if errors:
        raise PlanError("; ".join(errors))

    order = in_order([n["id"] for n in out_nodes], out_edges)
    succ = defaultdict(list)
    for a, b in out_edges:
        succ[a].append(b)

    # exactly one goal: explicit, or the single sink
    goals = [n for n in out_nodes if n["kind"] == "goal"]
    if not goals:
        sinks = [n for n in out_nodes if not succ[n["id"]]]
        if len(sinks) == 1:
            sinks[0]["kind"] = "goal"
            goals = sinks
        else:
            raise PlanError("mark the goal node (kind: goal); several nodes lead nowhere")
    if len(goals) > 1:
        raise PlanError("only one goal node")
    goal_id = goals[0]["id"]

    # everything should lead to the goal (minimal tree: nothing off the path)
    pred = defaultdict(list)
    for a, b in out_edges:
        pred[b].append(a)
    reach, stack = {goal_id}, [goal_id]
    while stack:
        for p in pred[stack.pop()]:
            if p not in reach:
                reach.add(p)
                stack.append(p)
    off_path = sorted(ids - reach)
    if off_path:
        raise PlanError(f"these nodes don't lead to the goal: {', '.join(off_path)} (connect them or drop them)")

    for n in out_nodes:  # foundations are exactly the nodes with nothing underneath them
        if not pred[n["id"]] and n["kind"] == "step":
            n["kind"] = "foundation"
        elif pred[n["id"]] and n["kind"] == "foundation":
            n["kind"] = "step"  # a root was pushed down: something simpler now sits below it

    old = old or {}
    visits = {k: v for k, v in (old.get("visits") or {}).items() if k in ids}
    held_before = {n["id"] for n in old.get("nodes", []) if n.get("held")}
    for n in out_nodes:
        n["held"] = n["held"] or n["id"] in held_before
    current = old.get("current") if old.get("current") in ids else None
    history = list(old.get("history") or [])
    if old:
        history.append({"t": time.strftime("%H:%M"), "version": old.get("version", 1), "reason": reason or "re-planned"})
    return {
        "goal": goal.strip(),
        "goal_id": goal_id,
        "approach": approach.strip(),
        "nodes": out_nodes,
        "edges": out_edges,
        "order": order,
        "current": current,
        "visits": visits,
        "confirmed": bool(old.get("confirmed")),  # rewrites mid-lesson don't need re-approval
        "completed": False,
        "version": int(old.get("version", 0)) + 1,
        "history": history[-10:],
        "updated": time.time(),
    }


def node(plan: dict, nid: str) -> dict | None:
    return next((n for n in plan["nodes"] if n["id"] == nid), None)


def prereqs(plan: dict, nid: str) -> list[str]:
    return [a for a, b in plan["edges"] if b == nid]


def _covered(v: dict) -> bool:
    """Answered right at least once, after it was taught. (Plans from before proofs were kept: their counted answers.)"""
    if "proofs" in v:
        return bool(v["proofs"])
    return bool(v.get("correct") and v.get("check", 0) + v.get("review", 0))


def focus(plan: dict, nid: str, qtype: str = "check", outcome: str | None = None, proof: str | None = None, kind: str | None = None) -> dict:
    """Move "you are here", and note an answer. `proof` is what the answer showed (levels.py), `kind` the course's kind."""
    n = node(plan, nid)
    if not n:
        raise PlanError(f"no node '{nid}' in the plan (ids: {', '.join(x['id'] for x in plan['nodes'])})")
    if qtype not in QTYPES:
        raise PlanError(f"type must be one of {QTYPES}")
    if outcome and outcome not in OUTCOMES:
        raise PlanError(f"outcome must be one of {OUTCOMES}")
    if proof and proof not in PROOFS:
        raise PlanError(f"proof must be one of {PROOFS}")
    plan["current"] = nid
    v = plan["visits"].setdefault(nid, {})
    if outcome:
        had = v.get("proofs", ["choice"] if _covered(v) else [])
        proof = proof or (qtype if qtype in UNAIDED else None)
        # a prediction comes before the teaching, so it proves nothing yet; a right answer of unknown kind counts as the weakest
        v["proofs"] = had if qtype == "predict" else after(had, outcome, proof or ("choice" if outcome == "correct" else None))
        v[outcome] = v.get(outcome, 0) + 1
        v["last"] = outcome
    v[qtype] = v.get(qtype, 0) + 1
    # A unit ends with its unit check (unit_check_done). A lesson on its own ends when its goal is mastered.
    if not plan.get("unit") and nid == plan["goal_id"] and step_level(plan, nid, kind) == "mastered":
        plan["completed"] = True
    plan["updated"] = time.time()
    return n


def step_level(plan: dict, nid: str, kind: str | None = None) -> str | None:
    """introduced … mastered, from the answers on this step. None: not reached yet."""
    v = plan["visits"].get(nid)
    if not v:
        return None
    return level(v.get("proofs", ["choice"] if _covered(v) else []), kind)


def status(plan: dict, nid: str) -> str:
    """held · current · visited (answered right) · ready (all prerequisites covered) · later"""
    n = node(plan, nid)
    if n and n["held"]:
        return "held"
    if plan.get("current") == nid:
        return "current"
    if _covered(plan["visits"].get(nid, {})):
        return "visited"
    covered = {x["id"] for x in plan["nodes"] if x["held"]} | {k for k, v in plan["visits"].items() if _covered(v)}
    return "ready" if all(p in covered for p in prereqs(plan, nid)) else "later"


def progress(plan: dict, kind: str | None = None) -> dict:
    st = {n["id"]: status(plan, n["id"]) for n in plan["nodes"]}
    total = len(st)
    done = sum(n["held"] or _covered(plan["visits"].get(n["id"], {})) for n in plan["nodes"])  # the step they're on counts too
    levels = {n["id"]: step_level(plan, n["id"], kind) for n in plan["nodes"] if not n["held"]}
    cur = node(plan, plan["current"]) if plan.get("current") else None
    return {"statuses": st, "levels": levels, "mastered": sum(x == "mastered" for x in levels.values()),
            "done": done, "total": total, "current_title": cur["title"] if cur else None}


def describe(plan: dict, kind: str | None = None) -> str:
    """Compact text of the map for the tutor's context."""
    p = progress(plan, kind)
    st = p["statuses"]
    lines = [f"Goal: {plan['goal']} (goal node: {plan['goal_id']}) · version {plan['version']} · "
             + ("confirmed by learner" if plan["confirmed"] else "NOT YET CONFIRMED by learner")]
    if plan.get("approach"):
        lines.append(f"Approach: {plan['approach']}")
    for nid in plan["order"]:
        n = node(plan, nid)
        v = plan["visits"].get(nid, {})
        ev = ", ".join(f"{k} {v[k]}" for k in ("correct", "partial", "wrong") if v.get(k))
        pre = prereqs(plan, nid)
        lines.append(
            f"- [{st[nid]}] {nid} ({n['kind']}): {n['title']}"
            + (f" · needs {', '.join(pre)}" if pre else "")
            + (f" · concept: {n['concept']}" if n["concept"] else "")
            + (f" · answers: {ev}" if ev else "")
            + (f" · level: {p['levels'][nid]}" if p["levels"].get(nid) else "")
        )
    if plan.get("current"):
        lines.append(f"You are at: {plan['current']}")
    return "\n".join(lines)
