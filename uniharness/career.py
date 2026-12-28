"""Career roadmap: from a job posting to the skills it asks for, then to a project that shows them.

    posting ──▶ skills (must / nice, each with a level the job needs) ──▶ learn them in order ──▶ capstone ──▶ job prep

It lives in the course's learner data (`career`), so every session of that course sees where the learner is. The
roadmap is a hypothesis, like the lesson map: the tutor re-saves it as the learner shows what they hold.
"""

from __future__ import annotations

import re
import time

SLUG = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
PRIORITY = ("must", "nice")
SKILL_STATUS = ("todo", "learning", "solid", "held")
MILESTONE_STATUS = ("todo", "doing", "done")
STAGES = ("skills", "project", "prep", "done")


class CareerError(ValueError):
    pass


def _clean(s, n: int) -> str:
    return " ".join(str(s or "").split())[:n]


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(s).lower()).strip("-")[:64]


def build_roadmap(args: dict, old: dict | None = None) -> dict:
    """Validate a roadmap from the tutor. Skills or milestones with ids already in `old` keep their status."""
    old = old or {}
    errors = []
    role = _clean(args.get("role"), 120)
    if not role:
        errors.append("role is required (the job title)")
    prev = {s["id"]: s for s in old.get("skills", [])}
    skills, ids = [], set()
    for s in args.get("skills") or []:
        sid = str(s.get("id") or _slug(s.get("name", ""))).strip()
        if not SLUG.match(sid):
            errors.append(f"bad skill id '{sid}': use lowercase a-z 0-9 - _")
            continue
        if sid in ids:
            errors.append(f"duplicate skill id '{sid}'")
            continue
        ids.add(sid)
        p = prev.get(sid, {})
        status = s.get("status") if s.get("status") in SKILL_STATUS else p.get("status", "todo")
        skills.append({
            "id": sid,
            "name": _clean(s.get("name") or sid, 80),
            "priority": s.get("priority") if s.get("priority") in PRIORITY else "must",
            "level": _clean(s.get("level"), 160),  # what the job means by it, concretely
            "evidence": _clean(s.get("evidence"), 200),  # the words in the posting that ask for it
            "concept": _clean(s.get("concept") or s.get("name") or sid, 80),
            "status": status,
        })
    if not skills:
        errors.append("give at least one skill")
    for sid in args.get("order") or []:
        if sid not in ids:
            errors.append(f"order names unknown skill '{sid}'")
    proj = args.get("project") or old.get("project")
    project = None
    if proj:
        prevm = {m["id"]: m for m in (old.get("project") or {}).get("milestones", [])}
        ms = []
        for i, m in enumerate(proj.get("milestones") or []):
            mid = str(m.get("id") or f"m{i + 1}")
            if not SLUG.match(mid):
                errors.append(f"bad milestone id '{mid}'")
                continue
            bad = [x for x in m.get("skills") or [] if x not in ids]
            if bad:
                errors.append(f"milestone '{mid}' names unknown skill(s): {', '.join(bad)}")
            st = m.get("status") if m.get("status") in MILESTONE_STATUS else prevm.get(mid, {}).get("status", "todo")
            ms.append({"id": mid, "title": _clean(m.get("title") or mid, 120), "skills": [x for x in m.get("skills") or [] if x in ids],
                       "done_when": _clean(m.get("done_when"), 200), "status": st})
        project = {"title": _clean(proj.get("title"), 120), "pitch": _clean(proj.get("pitch"), 400), "milestones": ms}
    if errors:
        raise CareerError("; ".join(errors))
    order = [x for x in (args.get("order") or [])] or [s["id"] for s in sorted(skills, key=lambda s: s["priority"] != "must")]
    order += [s["id"] for s in skills if s["id"] not in order]
    return {
        "role": role,
        "company": _clean(args.get("company") or old.get("company"), 120),
        "source": _clean(args.get("source") or old.get("source"), 300),
        "hours_per_week": args.get("hours_per_week") or old.get("hours_per_week"),
        "target_date": _clean(args.get("target_date") or old.get("target_date"), 20),
        "skills": skills,
        "order": order,
        "project": project,
        "stage": args.get("stage") if args.get("stage") in STAGES else old.get("stage", "skills"),
        "created": old.get("created") or time.time(),
        "updated": time.time(),
        "version": int(old.get("version", 0)) + 1,
    }


def update(road: dict, skill: str | None = None, status: str | None = None, milestone: str | None = None, stage: str | None = None) -> str:
    """Move one thing on the roadmap. Returns what changed (raises CareerError on a bad id or value)."""
    done = []
    if skill:
        s = next((x for x in road["skills"] if x["id"] == skill), None)
        if not s:
            raise CareerError(f"no skill '{skill}'; skills are: {', '.join(x['id'] for x in road['skills'])}")
        if status not in SKILL_STATUS:
            raise CareerError(f"skill status must be one of {', '.join(SKILL_STATUS)}")
        s["status"] = status
        done.append(f"{s['name']} → {status}")
    if milestone:
        ms = (road.get("project") or {}).get("milestones", [])
        m = next((x for x in ms if x["id"] == milestone), None)
        if not m:
            raise CareerError(f"no milestone '{milestone}'" + (f"; milestones are: {', '.join(x['id'] for x in ms)}" if ms else "; no project yet"))
        if status not in MILESTONE_STATUS:
            raise CareerError(f"milestone status must be one of {', '.join(MILESTONE_STATUS)}")
        m["status"] = status
        done.append(f"{m['title']} → {status}")
    if stage:
        if stage not in STAGES:
            raise CareerError(f"stage must be one of {', '.join(STAGES)}")
        road["stage"] = stage
        done.append(f"stage → {stage}")
    if not done:
        raise CareerError("nothing to update: give a skill, a milestone or a stage")
    road["updated"] = time.time()
    return "; ".join(done)


def next_step(road: dict) -> str:
    by = {s["id"]: s for s in road["skills"]}
    if road.get("stage") == "skills":
        for sid in road["order"]:
            s = by[sid]
            if s["status"] in ("todo", "learning"):
                return f"skill '{s['name']}' ({s['status']})"
        return "every skill is solid or held: design the capstone project (stage project)"
    if road.get("stage") == "project":
        ms = (road.get("project") or {}).get("milestones", [])
        if not ms:
            return "no capstone yet: design it with the learner and save it with career_roadmap"
        for m in ms:
            if m["status"] != "done":
                return f"milestone '{m['title']}' ({m['status']})"
        return "every milestone is done: move to job prep (stage prep)"
    if road.get("stage") == "prep":
        return "job prep: CV bullets, project pitch, mock interviews (/jobprep)"
    return "finished"


def progress(road: dict) -> dict:
    sk = road["skills"]
    ms = (road.get("project") or {}).get("milestones", [])
    return {"skills_done": sum(s["status"] in ("solid", "held") for s in sk), "skills": len(sk),
            "milestones_done": sum(m["status"] == "done" for m in ms), "milestones": len(ms)}


def describe(road: dict) -> str:
    """The roadmap as the tutor sees it, compact."""
    p = progress(road)
    by = {s["id"]: s for s in road["skills"]}
    head = f"Target: {road['role']}" + (f" at {road['company']}" if road.get("company") else "")
    extra = ", ".join(x for x in (f"{road['hours_per_week']} h/week" if road.get("hours_per_week") else "",
                                  f"by {road['target_date']}" if road.get("target_date") else "") if x)
    lines = [head + (f" ({extra})" if extra else ""),
             f"Stage: {road['stage']}. Skills {p['skills_done']}/{p['skills']}" + (f", milestones {p['milestones_done']}/{p['milestones']}" if p["milestones"] else ""),
             "Skills in order: " + "; ".join(f"{by[i]['name']} [{by[i]['priority']}, {by[i]['status']}]" for i in road["order"])]
    pr = road.get("project")
    if pr:
        lines.append(f"Capstone: {pr['title']}: {pr['pitch']}")
        lines += [f"  - {m['title']} [{m['status']}] uses {', '.join(m['skills']) or '-'}" + (f"; done when {m['done_when']}" if m["done_when"] else "")
                  for m in pr["milestones"]]
    lines.append(f"Next: {next_step(road)}")
    return "\n".join(lines)


def markdown(road: dict) -> str:
    """The roadmap as a note the learner keeps in the course."""
    by = {s["id"]: s for s in road["skills"]}
    out = [f"**Target:** {road['role']}" + (f" at {road['company']}" if road.get("company") else "")]
    if road.get("source"):
        out.append(f"**Posting:** {road['source']}")
    out += ["", "| # | Skill | Need | What the job means | Status |", "|---|---|---|---|---|"]
    for i, sid in enumerate(road["order"], 1):
        s = by[sid]
        out.append(f"| {i} | {s['name']} | {s['priority']} | {s['level'] or '-'} | {s['status']} |")
    pr = road.get("project")
    if pr:
        out += ["", f"## Capstone: {pr['title']}", "", pr["pitch"], ""]
        out += [f"{i}. **{m['title']}** ({m['status']})" + (f": done when {m['done_when']}" if m["done_when"] else "") for i, m in enumerate(pr["milestones"], 1)]
    return "\n".join(out)
