"""The agent loop.

    user message
      -> build system prompt (doctrine + your profile + active course + learner model + active mode)
      -> model streams a reply, possibly asking for tools
      -> run the tools, append results, call the model again
      -> repeat until the model answers without tools (or the step cap is hit)

`Agent.send()` is a generator of UI events, so the web UI and the CLI consume the same loop.
"""

from __future__ import annotations

import copy
import json
import re
import threading
import time
import traceback
from datetime import datetime
from typing import Any, Iterator

from .brain import Brain, extract_session, uncovered_session_text
from .memory import memory_for
from .coach import next_move, picture_due, picture_move
from .career import describe as describe_career
from .coursemap import describe as describe_course
from .coursemap import open_plan
from .coursemap import view as course_view
from .levels import UNAIDED
from .plan import describe as describe_plan
from .plan import progress as plan_progress
from .config import Config
from .llm import LLM, TurnResult
from .profile import attention_settings, load_profile, render_profile
from .session import DELETED, Session
from .skills import find_by_command, load_skills, skills_index
from .tools import Tool, ToolContext, ToolResult, all_tools
from .tools.learner import LearnerModel
from .tools.materials import Materials

Event = dict[str, Any]

HELP = """**Commands**
- `/course <name>`: switch course (`/courses` lists them)
- `/teach <topic>`, `/grill <topic>`, `/practice <topic>`, `/verify`, `/lecture <file>`, `/exam`, `/quick`, `/feynman <topic>`, `/stuck`, `/cheatsheet <topic>`, `/intuition <topic>`: switch mode (`/modes` lists all, including your own)
- `/normal`: leave the current mode
- `/park <thought>`: park a tangent for later
- `/break`: reset the focus timer
- `/done`: wrap up and save where you stopped
"""


def well_formed(msgs: list[dict]) -> list[dict]:
    """Make a history safe for API agents after other agents wrote part of it: every tool_use gets a tool_result,
    stray tool_results are dropped, roles alternate, and the history starts with the learner.
    thinking / redacted_thinking blocks are kept exactly as they are and where they are (the API needs them back
    unchanged to continue a tool loop)."""
    uses = {b["id"] for m in msgs if m["role"] == "assistant" and isinstance(m["content"], list)
            for b in m["content"] if b.get("type") == "tool_use"}
    out: list[dict] = []
    for m in msgs:
        content = m["content"] if isinstance(m["content"], list) else [{"type": "text", "text": str(m["content"])}]
        if m["role"] == "user":
            content = [b for b in content if b.get("type") != "tool_result" or b.get("tool_use_id") in uses]
        content = [b for b in content if not (b.get("type") == "text" and not str(b.get("text", "")).strip())]
        if not content:
            continue
        if out and out[-1]["role"] == m["role"]:
            out[-1] = {"role": m["role"], "content": out[-1]["content"] + content}
        else:
            out.append({"role": m["role"], "content": content})
    for i, m in enumerate(out):  # answer any tool call that has no result (e.g. a tool only the other agent had)
        if m["role"] != "assistant":
            continue
        ids = [b["id"] for b in m["content"] if b.get("type") == "tool_use"]
        if not ids:
            continue
        nxt = out[i + 1] if i + 1 < len(out) and out[i + 1]["role"] == "user" else None
        have = {b.get("tool_use_id") for b in (nxt["content"] if nxt else []) if b.get("type") == "tool_result"}
        missing = [{"type": "tool_result", "tool_use_id": t, "content": "(handled by another agent)"} for t in ids if t not in have]
        if missing:
            if nxt:
                nxt["content"] = ([b for b in nxt["content"] if b.get("type") == "tool_result"] + missing
                                  + [b for b in nxt["content"] if b.get("type") != "tool_result"])
            else:
                out.insert(i + 1, {"role": "user", "content": missing})
    while out and out[0]["role"] != "user":
        out.pop(0)
    return out


ASK_WHAT = "Start this mode: ask me what I want if it isn't clear."
# Plainly asking to be taught something: the lesson opens with the check, without waiting for the tutor to think of it.
WANTS_TO_LEARN = re.compile(r"\bteach me\b|\b(want|need|like|help me|have) to (learn|study|understand)\b|\bhelp me (learn|study|understand)\b|\bfrom scratch\b"
                            r"|למד(י)? אותי|(רוצה|צריך|צריכה|חייב|חייבת) (ללמוד|להבין)|לי ללמוד|מאפס", re.I)


# Messages that plainly aren't the start of a lesson. Everything else in a chat without a mode is one unless the tutor says otherwise
# (not_a_lesson): matching phrases that ask for a lesson missed "explain entropy" and just "Spanish".
_CHATTER = re.compile(r"^(hi|hey|hello|yo|good (morning|evening|afternoon)|thanks?( you)?|thx|ok(ay)?|yes|yep|no|nope|sure|great|cool|nice|got it|bye|go on|continue|next|why|how so|and (then|now)|hm+|show me"
                      r"|היי?|שלום|בוקר טוב|ערב טוב|תודה( רבה)?|אוקיי?|כן|לא|בסדר|סבבה|מעולה|ביי|המשך|תמשיך|תמשיכי|הבא|למה)\b[\s!.,?…]*(there|again|you|a lot|so much|tutor)?[\s!.,?…]*$", re.I)
_FACT = re.compile(r"^(what('s| is| are| was) the|what('s| is) \d|when|who|where|which|how (many|much|old|far|long|tall|big)|is|are|was|does|do|did|can you"
                   r"|מתי|מי|איפה|כמה|האם|איזה|איזו)\b[^\n]{0,90}[?？]$", re.I)
_GIVEN_WORK = re.compile(r"\b(homework|assignment|deadlines?|flash ?cards?|summar\w+|translate|proofread|check (my|this)|fix (my|this)|remind|schedule|slides?|presentation|podcast"
                         r"|cheat ?sheet|quiz me|test me|debug)\b|https?://|שיעורי[ -]?בית|מטלה|הגשה|תרגמי?|תסכמי?|סיכום|לסכם|מצגת|כרטיסיות|תבדוק|תבדקי|תזכיר", re.I)


def opens_lesson(text: str) -> bool:
    """Could this first message be the start of a lesson? When in doubt, yes: the tutor can still answer it directly."""
    t = text.strip()
    return len(t) > 2 and not re.match(r"[\d\s().]+\D{0,12}\d[^\n]{0,20}$", t) and not (_CHATTER.search(t) or _FACT.search(t) or _GIVEN_WORK.search(t))


# Offers and small talk don't need an answer box ("Want to go on?").
_OFFER = re.compile(r"^(do you |would you |if you )?(want|like|prefer|shall|should (we|i)|ready|may i|can i|ok(ay)?\b|does (that|this) (look|sound|make)|sound good|anything else)"
                    r"|^(רוצה|להמשיך|נמשיך|מוכן|מוכנה|זה בסדר|שנמשיך|יש עוד)", re.I)


def voice_name(lang: str) -> str:
    return {"en": "English", "es": "Spanish", "he": "Hebrew"}.get(lang, lang)


def asked_in_text(text: str) -> str:
    """The question a reply ends on, or '' when it doesn't end on one worth a box."""
    parts = [p.strip() for p in text.strip().split("\n\n") if p.strip()]
    last = parts[-1] if parts else ""
    plain = re.sub(r"[*_`#>]", "", last).strip().rstrip("\"'”)")
    if not plain.endswith(("?", "？")) or len(plain) < 12:
        return ""
    return "" if _OFFER.search(re.split(r"(?<=[.!?:])\s+", plain)[-1]) else last


class Agent:
    def __init__(self, cfg: Config, llm: LLM, session: Session | None = None, brain_llm=None):
        self.cfg = cfg
        cfg.ensure_dirs()
        self.llm = llm
        self.brain_llm = brain_llm or llm  # background knowledge extraction (can be a different agent)
        self.session = session or Session()
        self._codex = None  # live only, never copied into a branch or saved with the lesson
        self.learner = LearnerModel.shared(cfg.learner_path)
        self.brain = Brain.shared(cfg.brain_path)
        self.materials = Materials(cfg.courses_dir)
        self.memory = memory_for(cfg, self.brain, self.learner, self.materials)
        self.all_tools: dict[str, Tool] = {t.name: t for t in all_tools()}
        self._turn_began = 0.0
        self._loaded_mid: list[str] = []  # groups loaded by a tool during the current turn (never saved)

    # ------------------------------------------------------------------ prompt
    def skills(self):
        return load_skills(self.cfg.builtin_skills_dir, self.cfg.user_skills_dir)

    def active_groups(self) -> set[str]:
        """Tool groups for this moment: what the mode needs, what the session loaded, plus the lesson map once a lesson runs."""
        from .tools import groups as G

        s = self.session
        act = set(s.tool_groups) | G.for_skill(s.skill)
        act = act.union(*(G.for_skill(x) for x in s.extras))
        if s.plan or s.phase or s.assessment or (not s.skill and self._learner_turns() >= 3):
            act.add("plan")  # the probe hands off to plan_init, so a probe (or its result) needs the map too
        if s.exam or self.exam_active():
            act.add("coursework")
        if s.course and self.learner.course(s.course).get("career"):
            act.add("career")  # a job's course: every lesson can move its roadmap
        plan = s.plan or {}
        step = next((n for n in plan.get("nodes", []) if n["id"] == plan.get("current")), {})
        subject = self.materials.meta(s.course).get("name") if s.course else ""
        act |= G.for_topic(" \n ".join(filter(None, [subject, plan.get("goal"), step.get("title"), step.get("concept")])))
        return act & set(G.GROUPS)

    @property
    def tools(self) -> dict[str, Tool]:
        """What the model is offered this turn: the core plus the active groups (every tool still runs if called)."""
        from .tools import groups as G

        act = self.active_groups()
        allowed = {t for k in act for t in G.GROUPS[k]["tools"]}
        short = bool(self.session.older)  # part of the chat is left to the brain
        return {n: t for n, t in self.all_tools.items() if (n not in G.GROUPED or n in allowed) and (n != "search_this_chat" or short)}

    def _learner_turns(self) -> int:
        """Messages the learner wrote (tool results and tutor-only notes don't count)."""
        n = 0
        for m in self.session.messages:
            if m["role"] != "user":
                continue
            blocks = m["content"] if isinstance(m["content"], list) else [{"type": "text", "text": str(m["content"])}]
            n += any(b.get("type") == "text" and not str(b.get("text", "")).startswith("[tutor-only]") for b in blocks)
        return n

    def load_groups(self, names) -> list[str]:
        """Load tool groups for the rest of the session. Unknown names and groups already offered are skipped;
        returns the newly loaded ones in GROUPS order."""
        from .tools import groups as G

        wanted, act = set(names), self.active_groups()
        new = [g for g in G.GROUPS if g in wanted and g not in act]
        self.session.tool_groups.extend(new)
        return new

    def _load_mid_turn(self, names) -> list[str]:
        """load_groups for tools (more_tools): also remember them, so backends with a fixed tool list can continue once."""
        new = self.load_groups(names)
        self._loaded_mid.extend(new)
        return new

    def system_prompt(self) -> list[dict]:
        """Instructions that hold for a while: the teaching approach, then the subject, mode and phase. An agent can only reuse
        what it read before up to the first thing that changed, so nothing here may change from message to message: that goes
        in context_note(), beside the newest message."""
        base = (self.cfg.prompts_dir / "base.md").read_text(encoding="utf-8")
        base += "\n\n" + (self.cfg.prompts_dir / "probe.md").read_text(encoding="utf-8")
        profile = render_profile(load_profile(self.cfg.profile_path))
        skills = self.skills()
        s = self.session

        from .tools import groups as G

        act = self.active_groups()
        gp = G.prompts(act)
        stable = base + ("\n\n" + gp if gp else "") + "\n\n" + profile + "\n\n# Modes (skills) you can load\n" + skills_index(skills)

        dyn = []
        more = G.menu(act)
        if more:
            dyn.append(more)
        courses = self.materials.courses()
        if courses:
            dyn.append("Their subjects: " + ", ".join(f"{c['name']} ({c['slug']}, {c['files']} files)" for c in courses if c["slug"] != self.GENERAL) + ".")
        dyn.append("Subjects are optional folders (tools and files call them courses). Studying without one is normal: never ask the "
                   "learner to pick or create one.")
        if s.channel == "phone":
            dyn.append("# On their phone (Telegram)\nReply in short plain text (≤120 words), math in Unicode (ω, ², √, ≤), not LaTeX. "
                       "Cards, panels, demos and figures can't be shown there: don't use ask_* or show_* tools. For anything big, "
                       "suggest continuing on the computer.")
        if self.exam_active():
            dyn.append(f"# MOCK EXAM IN PROGRESS ({s.exam['title']})\nExam rules: if the learner writes, reply in one line "
                       "without teaching or hints (clarify wording only). Grading happens when they submit (/finish).")
        if s.course:
            meta = self.materials.meta(s.course)
            dyn.append("\n# Open session (no subject)" if s.course == self.GENERAL else f"\n# Subject: {meta.get('name', s.course)}" + (f" — lecturer: {meta['lecturer']}" if meta.get("lecturer") else ""))
            if self.cfg.course_locked():
                dyn.append("The learner controls which subject this session is in (lock on): never call set_course or create a subject on your own."
                           + ("" if s.course == self.GENERAL else " If the topic clearly belongs elsewhere, mention it in one line and let them move it."))
            elif s.course == self.GENERAL:
                dyn.append("If the topic clearly belongs to one of their existing "
                           "subjects, you may call set_course (in the `subjects` tools): the session's progress moves with it.")
            conv = self.materials.conventions(s.course).strip()
            if conv:
                dyn.append("## Lecturer's conventions (these override textbook defaults)\n" + conv)
            gl = self.materials.glossary(s.course)
            if gl:
                dyn.append("## Course glossary (Hebrew ↔ English; use these terms)\n" + "; ".join(
                    f"{t['he']} = {t['en']}" + (f" ({t['note']})" if t.get("note") else "") for t in gl[:80]))
            files = self.materials.files(s.course)
            if files:
                dyn.append("## Files\n" + "\n".join(f"- {f}" for f in files[:80]))
            chat = self.materials.chat_files(s.course, s)
            if chat:
                dyn.append("## Files attached in chats (search_materials finds them, read_material opens them)\n"
                           + "\n".join(f"- {f['file']}" for f in chat[:60]))
        if s.phase == "probe":
            dyn.append(
                "# PHASE: PROBE\nYou are measuring, not teaching the topic yet. Follow the probe doctrine: start card first (begin_probe), then one question at a "
                "time, each with a short explanation above it and clear feedback after it. "
                "Finish with probe_done when you know where to start (after at least two questions), then draw the map. This comes first in every "
                "lesson, whatever the mode: a mode below decides how you teach, and waits until they've approved the map. If they'd rather skip it, "
                "say in one line that it's how the plan gets made, and keep it to two questions."
                + ("" if s.skill else " No mode is chosen, and a lesson starts this way all the same. Only if their message isn't about learning something (a quick "
                   "factual question, small talk, a given piece of work), call not_a_lesson first and simply answer.")
                + (f" This subject was measured before: to go on with it, no new check is needed, use {way}. Check first only for a topic outside it." if (way := self._started()) else "")
            )
        elif s.phase == "teach" and s.is_lesson(skills) and skills.get(s.skill) and skills[s.skill].probe != "always":
            dyn.append("# HOW THE MODE FITS THE LESSON\nThe map leads: follow it node by node. The mode below decides how you teach each step.")
        from .branches import branch_prompt

        if s.parent:
            dyn.append(branch_prompt(s, self.parent_title()))
        from .turns import handover_note

        if note := handover_note(s):
            dyn.append(note)
        if s.skill and s.skill in skills:
            dyn.append(f"# ACTIVE MODE: {s.skill}\nFollow these instructions for this mode:\n\n{skills[s.skill].body}")
        if also := [x for x in s.extras if x in skills]:
            dyn.append("# ALSO CHOSEN FOR THIS SESSION\nThe learner added these modes. Bring each one in by yourself when its moment comes; they don't have to "
                       "ask. The active mode leads when instructions differ.\n\n"
                       + "\n\n".join(f"## MODE: {x}\n{skills[x].instructions()}" for x in also))

        return [
            {"type": "text", "text": stable, "cache_control": {"type": "ephemeral"}},
            {"type": "text", "text": "\n\n".join(dyn), "cache_control": {"type": "ephemeral"}},
        ]

    def _sections(self) -> dict[str, str]:
        """What changes from message to message, by name."""
        s, out = self.session, {}
        now = f"{datetime.now().strftime('%A %Y-%m-%d %H:%M')}. Focus time this stretch: {s.focus_minutes()} min."
        if self.exam_active():
            now += f" Mock exam: {int((s.exam['ends'] - time.time()) // 60)} min left."
        out["Right now"] = now
        from .moodle import upcoming_deadlines

        dl = upcoming_deadlines(self.learner, 14)
        if dl:
            out["Deadlines in the next 14 days"] = "; ".join(
                f"{d['title']} [{d['course']}] due {datetime.fromtimestamp(d['due']).strftime('%a %d %b %H:%M')}"
                + (f" (homework {d['homework']})" if d.get("homework") else "") for d in dl[:8]) + ". Mention one only if it's relevant or close; never nag."
        if s.course:
            out["How they're doing in this subject"] = self.learner.brief(s.course)
        elif due := self.learner.due():
            out["How they're doing"] = f"{len(due)} concept(s) due for review across courses."
        if s.course and (road := self.learner.course(s.course).get("career")):
            out["Career roadmap for this course"] = describe_career(road)
        if s.course and s.course != self.GENERAL and not s.parent:
            course = self.learner.course(s.course)
            if cmap := course.get("course_map"):
                out["The course map"] = describe_course(cmap, self.materials.kind(s.course))
            elif not course.get("career") and s.phase != "probe" and (s.plan or s.assessment or course.get("active_plan")):
                out["The course map"] = ("None yet. If they're learning this subject, not just one question in it, draw it with course_map_init (after the opening "
                                         "check, before a new lesson plan); if a lesson is under way, finish its step first, then offer it.")
        if s.assessment and s.phase != "probe":
            a = s.assessment
            strands = "; ".join(f"{x.get('concept')}={x.get('level')}" for x in a.get("strands") or [])
            out["Assessment from the probe"] = (f"Goal: {a.get('goal')}\nStrands: {strands}\nFloor: {a.get('floor')}\n"
                                                f"Ceiling: {a.get('ceiling')}\nStart from: {a.get('start_from')}")
        if s.plan:
            out["The plan map (the learner sees it live)"] = describe_plan(s.plan, self.materials.kind(s.course))
        elif s.course and not s.parent:  # a branch never picks the lesson's plan back up
            ap = open_plan(self.learner.course(s.course))
            if ap:
                p = plan_progress(ap)
                out["Unfinished plan from an earlier session"] = (
                    f"Goal: {ap['goal']} ({p['done']}/{p['total']} covered, last at {p['current_title'] or 'the start'}). If the learner wants "
                    "to keep going on it, call plan_continue; if they want something else, leave it.")
        if s.parked:
            out["Parking lot"] = "\n".join(f"{i + 1}. {p['text']}" for i, p in enumerate(s.parked))
        open_p = {k: v for k, v in s.problems.items() if not v.get("revealed")}
        if open_p:
            out["Open problems (committed answers — never reveal before the learner has tried)"] = "\n".join(
                f"- {k}: {v['summary']} → answer: {v['answer']}" for k, v in open_p.items())
        from .branches import returned_prompt

        if note := returned_prompt(s):
            out["Branches"] = note
        # Graph-RAG: what the brain already holds about what's being discussed.
        plan = s.plan or {}
        cur = next((n for n in plan.get("nodes", []) if n["id"] == plan.get("current")), {})
        query = " ".join(filter(None, [self._last_user_text(), plan.get("goal", ""), cur.get("title"), (s.assessment or {}).get("goal", "")]))
        if query.strip() and (ctx := self.memory.context_for(query, s.course, step=[cur.get("concept") or ""])):
            out[self.MEMORY] = ctx
        if s.talking == "stopped":
            out["Talking out loud"] = "They're back to typing: write as usual."
        elif s.talking:
            out["Talking out loud"] = (
                "They are speaking to you, and your reply is read out loud. Talk: short sentences, at most about 80 words, one idea, then one question. No "
                "headings, lists, tables or symbols; formulas in words, with the written form on a card or picture if it matters. Cards and pictures still show, "
                "and question cards are read out for them. Their words come from speech recognition, so read past odd spellings and near-miss words; if it "
                f"makes no sense, ask them to say it again. They're speaking {voice_name(s.talking)}.")
        if pic := picture_move(s):
            out["Suggested next move for the picture"] = pic
        if move := next_move(s, self.learner, self.materials.kind(self.session.course), s.is_lesson(self.skills())):
            out["Suggested next move (worked out from their answers; what they ask for comes first)"] = move
        return out

    MEMORY = "Memory: what they already hold on this, from all their subjects"

    def context_note(self, told: dict | None = None) -> tuple[str, dict]:
        """The note that goes with the newest message, and what the agent has been told once it has read it.
        told: what an agent that keeps the chat itself (Claude Code) was told before. It still has those notes, so only what's new
        or changed is sent; otherwise every message would leave another copy of the same memories in the chat."""
        import hashlib

        told = told or {}
        digest = lambda t: hashlib.sha1(t.encode()).hexdigest()[:12]  # noqa: E731
        sections, before = self._sections(), told.get("sections") or {}
        lines = set(told.get("lines") or [])
        parts, now = [], {}
        for name, text in sections.items():
            now[name] = digest(text)
            if name == self.MEMORY:
                fresh = []
                for block in text.split("\n\n"):
                    head, *rows = block.split("\n")
                    rows = [x for x in rows if digest(x) not in lines]
                    if rows:
                        fresh.append("\n".join([head, *rows]))
                        lines |= {digest(x) for x in rows}
                text = "\n\n".join(fresh)
            elif before.get(name) == now[name]:
                continue
            if text:
                parts.append(f"# {name}\n{text}")
        # The next move is advice for one message; nothing to take back when there's none.
        gone = [n for n in before if n not in sections and n != self.MEMORY and not n.startswith("Suggested next move")]
        if gone:
            parts.append("# No longer applies\n" + "\n".join(f"- {n}" for n in gone))
        return "<app_context>\n" + "\n\n".join(parts) + "\n</app_context>", {"sections": now, "lines": sorted(lines)}

    # --------------------------------------------------------------- messages
    def _trimmed_messages(self, note: str = "") -> list[dict]:
        """Old tool outputs and images are the bulk of context; keep only recent ones in full. A long chat starts with what the brain
        holds of its older part (older.py), and the context note goes with the learner's newest message.
        Things are dropped several at a time: dropping one per message would change the old part, and so its cache, every time."""
        from . import older

        msgs = copy.deepcopy(self.session.messages[older.upto(self.session):])
        tool_results = [
            (i, j) for i, m in enumerate(msgs) if m["role"] == "user" and isinstance(m["content"], list)
            for j, b in enumerate(m["content"]) if b.get("type") == "tool_result"
        ]
        keep = max(1, self.cfg.keep_tool_results)
        for i, j in tool_results[: max(0, (len(tool_results) - keep) // keep * keep)]:
            msgs[i]["content"][j]["content"] = "[older tool output trimmed]"
        # Drop images from user messages older than the last 4 (up to 7) user turns.
        user_idx = [i for i, m in enumerate(msgs) if m["role"] == "user"]
        for i in user_idx[: max(0, (len(user_idx) - 4) // 4 * 4)]:
            if isinstance(msgs[i]["content"], list):
                msgs[i]["content"] = [
                    {"type": "text", "text": "[image/document shown earlier]"} if b.get("type") in ("image", "document") else b
                    for b in msgs[i]["content"]
                ]
        # Signed thinking is only needed in the current tool-use loop (after the learner's last own message); older
        # turns' thinking is dropped, so a model switch never sends another model's signatures.
        last_user = max((i for i, m in enumerate(msgs) if m["role"] == "user" and isinstance(m["content"], list)
                         and any(b.get("type") != "tool_result" for b in m["content"])), default=-1)
        for i, m in enumerate(msgs):
            if i < last_user and m["role"] == "assistant" and isinstance(m["content"], list):
                m["content"] = [b for b in m["content"] if b.get("type") not in ("thinking", "redacted_thinking")]
        if note and last_user >= 0:
            msgs[last_user]["content"].insert(0, {"type": "text", "text": note})
        if earlier := older.lead(self.session):
            msgs.insert(0, {"role": "user", "content": [{"type": "text", "text": earlier}]})
        return well_formed(msgs)

    # ----------------------------------------------------------- slash commands
    def _command(self, text: str) -> tuple[str | None, list[Event]]:
        """Handle /commands. Returns (text to send to the model or None, local events)."""
        cmd, _, rest = text[1:].partition(" ")
        cmd, rest = cmd.lower().strip(), rest.strip()
        s = self.session
        skills = self.skills()

        def say(msg: str) -> list[Event]:
            return [{"type": "text", "text": msg}, self._state_event()]

        if cmd in ("help", "?"):
            return None, say(HELP)
        if cmd == "modes":
            return None, say("**Modes**\n" + skills_index(skills))
        if cmd in ("courses", "subjects"):
            cs = self.materials.courses()
            return None, say("\n".join(f"- **{c['name']}** (`{c['slug']}`, {c['files']} files)" for c in cs) or "No subjects yet, and you don't need one. `/subject <name>` creates one.")
        if cmd in ("course", "subject"):
            if not rest:
                return None, say("This session has no subject." if s.course in (None, self.GENERAL) else f"Subject: `{s.course}`")
            slug = self.materials.resolve(rest)
            if not slug:
                slug = self.materials.create(rest)
                self.switch_course(slug)
                return None, say(
                    f"Created the subject **{rest}** and filed this session under it.\n\nAdd files with the upload button or drop them into "
                    f"`data/courses/{slug}/materials/`. If your source uses its own notation, note it in "
                    f"`conventions.md`."
                )
            moved = self.switch_course(slug)
            return None, say(f"Switched to **{self.materials.meta(slug).get('name', slug)}**." + (f" This session's progress moved along ({moved} concepts)." if moved else ""))
        if cmd == "normal":
            s.skill, s.extras = None, []
            s.phase = None
            return None, say("Back to normal mode.")
        if cmd == "park":
            if rest:
                s.parked.append({"text": rest, "t": datetime.now().strftime("%H:%M"), "done": False})
            return None, say("Parked 🅿️" if rest else "Usage: `/park <thought>`")
        if cmd == "break":
            s.reset_focus()
            return None, say("Timer reset. Enjoy the break. Water, stretch, look at something far away. Type anything when you're back.")
        if cmd in ("finish", "submit"):
            if not self.exam_active():
                return None, say("No mock exam is running. `/mock` starts one.")
            from .tools.study_tools import exam_report_message

            s.exam["finished"] = True
            s.exam["submitted"] = time.time()
            return exam_report_message(s), []
        if cmd in ("done", "end", "bye"):
            return "I'm done for now. Please wrap up: save where we stopped (end_session) and tell me in two lines what we did and what's next.", []
        sk = find_by_command(skills, cmd)
        if sk and sk.helper:
            s.add_helper(sk.name)
            if not rest:
                return None, say(f"**{sk.name}** is on: it helps while you learn. `/{sk.command} <idea>` uses it right away.")
            return f"[Use {sk.name} for this now, then carry on where we were] {rest}", [self._state_event()]
        if sk:
            s.lead_with(sk.name)
            s.check_first(skills, new_topic=sk.probe == "always")
            if s.title == "New session":
                label = rest
                if rest.startswith(("moodle-", "hw-")):  # a deadline / homework id: title it by its name
                    for c in self.learner.data.get("courses", {}).values():
                        for d in list(c.get("deadlines", [])) + list(c.get("homework", {}).values()):
                            if d.get("id") == rest:
                                label = d.get("title", rest)
                s.title = f"{sk.name.replace('-', ' ').capitalize()}" + (f": {label[:50]}" if label else "")
            msg = f"[Switched to {sk.name} mode]" + (f" {rest}" if rest else " " + ASK_WHAT)
            return msg, [self._state_event()]
        return None, say(f"Unknown command `/{cmd}`. Type `/help`.")

    # -------------------------------------------------------------------- loop
    def send(self, text: str, attachments: list[dict] | None = None, answer: dict | None = None, voice: str = "") -> Iterator[Event]:
        """Process one user message (voice: the language it was spoken in, when they're talking instead of typing). Yields events:
        text {text} · tool_start {id,name,label,secret} · tool_end {id,ok,summary,images,secret}
        thinking {text: delta} · thinking_done {secs} (only with the show_thinking setting on)
        state {...} · error {message} · done {}
        """
        closed = False
        self._turn_began = time.time()
        self.session.direct = False
        self.session.settle_modes(self.skills())  # chats from before helpers existed
        self.session.touch_focus()
        self.session.talking = voice or ("stopped" if self.session.talking not in ("", "stopped") else "")
        try:
            yield from self._send(text, attachments or [], answer)
        except GeneratorExit:  # the browser went away mid-reply: still save, just don't talk to it
            closed = True
            raise
        except Exception as e:  # surface errors in the UI instead of hanging
            traceback.print_exc()
            yield {"type": "error", "message": f"{type(e).__name__}: {e}"}
        finally:
            self.session.save(self.cfg.sessions_dir)
            self._maybe_extract()
            self._maybe_shorten()
            if not closed:
                yield self._state_event()
                yield {"type": "done"}

    def _maybe_extract(self) -> None:
        """Ongoing knowledge: once enough new teaching has piled up, extract it into the brain in the background."""
        text, _ = uncovered_session_text(self.session)
        if len(text) < self.cfg.brain_auto_chars or not hasattr(self.brain_llm, "structured"):
            return

        course = self.session.course  # the course this teaching happened under, even if you switch before the background job runs

        def work():
            try:
                meta = self.materials.meta(course) if course else {}
                extract_session(self.brain_llm, self.brain, self.session, min_chars=self.cfg.brain_auto_chars,
                                subject_hint=meta.get("name", ""), course=course)
                self.session.save(self.cfg.sessions_dir)
            except Exception:
                traceback.print_exc()

        threading.Thread(target=work, daemon=True).start()

    def _maybe_shorten(self) -> None:
        """A chat that has grown long: leave its older part to the brain from the next message on (older.py). Whatever the brain
        hasn't read yet is read first, in the background; until that has worked, the whole chat stays."""
        from . import older

        s = self.session
        if getattr(self, "_shortening", False) or len(s.messages) < getattr(self, "_shorten_after", 0):
            return
        if not (cut := older.cut_for(s, self.cfg.compact_tokens)):
            return
        if not self._lesson_in_brain(s):
            self._shorten_after = len(s.messages) + 4  # the lesson itself is read when it goes on or is wrapped up
            return
        if older.in_brain(s, cut):
            if older.look_up(s, self.brain, self.learner, cut):
                s.save(self.cfg.sessions_dir, touch=False)
            return
        if not hasattr(self.brain_llm, "structured"):
            return
        self._shortening, course = True, s.course

        def work():
            try:
                meta = self.materials.meta(course) if course else {}
                extract_session(self.brain_llm, self.brain, s, min_chars=1, subject_hint=meta.get("name", ""), course=course)
                if older.in_brain(s, cut):  # not when another reading of this chat was already running: next message, then
                    older.look_up(s, self.brain, self.learner, cut)
                s.save(self.cfg.sessions_dir, touch=False)
            except Exception:
                self._shorten_after = len(s.messages) + 10  # don't pay for a failing job after every message
                traceback.print_exc()
            finally:
                self._shortening = False

        threading.Thread(target=work, daemon=True).start()

    MAX_SKILLS = 4  # each one's instructions travel with every message

    def choose_skills(self, names: list[str]) -> None:
        """Set this session's modes without a message: the first one leads, the others are brought in when they fit."""
        s, known = self.session, self.skills()
        names = list(dict.fromkeys(names))
        if unknown := [n for n in names if n not in known]:
            raise ValueError(f"No such mode: {', '.join(unknown)}")
        if len(names) > self.MAX_SKILLS:
            raise ValueError(f"At most {self.MAX_SKILLS} modes at a time.")
        s.skill, s.extras = (names[0] if names else None), names[1:]
        s.settle_modes(known)
        s.check_first(known)

    def _lesson_in_brain(self, s: Session) -> bool:
        """A branch counts its lesson's messages as read, but it's the lesson that reads them. Has it?"""
        from . import older

        while s.parent:
            try:
                parent = Session.load(self.cfg.sessions_dir, s.parent)
            except FileNotFoundError:  # deleted: nothing more will come from it
                return True
            if not older.in_brain(parent, s.branch_from, spare=200):  # wrap_up leaves less than this unread
                return False
            s = parent
        return True

    def exam_active(self) -> bool:
        e = self.session.exam
        return bool(e) and not e.get("finished")

    GENERAL = "general"

    def ensure_general(self) -> str:
        if not self.materials.exists(self.GENERAL):
            self.materials.create("General")  # shown as "No subject" (Materials.meta)
        return self.GENERAL

    def switch_course(self, slug: str) -> int:
        """Change this session's course; progress made under General moves along."""
        s = self.session
        old = s.course
        if old and old not in (self.GENERAL, slug):
            self._flush_brain(old)  # what was taught under the old course stays in the old course
        s.course = slug
        moved = 0
        if old == self.GENERAL and slug != self.GENERAL:
            moved = self.learner.move_session(s.id, old, slug)
            self.brain.retag_session(s.id, old, slug)
        return moved

    def _flush_brain(self, course: str) -> None:
        text, _ = uncovered_session_text(self.session)
        if len(text) < 200 or not hasattr(self.brain_llm, "structured"):
            return

        def work():
            try:
                meta = self.materials.meta(course) or {}
                extract_session(self.brain_llm, self.brain, self.session, min_chars=200, subject_hint=meta.get("name", ""), course=course)
                self.session.save(self.cfg.sessions_dir)
            except Exception:
                traceback.print_exc()

        t = threading.Thread(target=work, daemon=True)
        t.start()
        t.join(timeout=0.05)

    WRAP_SCHEMA = {"type": "object", "properties": {"title": {"type": "string", "description": "4-8 word title of what was studied"},
                   "summary": {"type": "string", "description": "two sentences: what was covered and how it went"},
                   "next_steps": {"type": "string", "description": "one sentence: where to pick up next time"}},
                   "required": ["summary"]}

    def wrap_up(self) -> dict | None:
        """Quiet /done: pull the session's remaining teaching into memory and save a summary. Safe to repeat."""
        s = self.session
        if s.wrapped_upto >= len(s.messages) or not any(m["role"] == "user" for m in s.messages):
            return None
        out: dict = {}
        upto = len(s.messages)  # snapshot: the learner may keep chatting while this runs
        meta = self.materials.meta(s.course) if s.course else {}
        try:
            r = extract_session(self.brain_llm, self.brain, s, min_chars=200, subject_hint=meta.get("name", "")) if hasattr(self.brain_llm, "structured") else None
            if r:
                out["brain"] = len(r.get("created", []))
        except Exception:
            traceback.print_exc()
        # memory takes only what's new, but the summary is of the whole chat: it replaces this chat's earlier summary,
        # so a chat wrapped twice (you came back after 20 quiet minutes) still keeps its start in your records
        text = self._transcript_text(s.messages[:upto])
        if len(text) > 300 and self._transcript_text(s.messages[s.wrapped_upto:upto]).strip() and hasattr(self.brain_llm, "structured"):
            try:
                w = self.brain_llm.structured("Summarise a tutoring session for the learner's own records, briefly and concretely.",
                                              text[-24000:], self.WRAP_SCHEMA)
                out.update(w)
                # a deleted chat still leaves its summary with its subject: memory belongs to the subject
                if s.course and (s.id not in DELETED or (s.course != self.GENERAL and self.materials.exists(s.course))):
                    c = self.learner.course(s.course)
                    entry = {"date": datetime.now().strftime("%Y-%m-%d"), "session": s.id, "summary": w.get("summary", ""),
                             "next_steps": w.get("next_steps", "")}
                    c["sessions"] = ([x for x in c["sessions"] if x.get("session") != s.id] + [entry])[-20:]
                    self.learner.save()
                if (s.title in ("New session", "") or s.title_auto) and w.get("title"):
                    s.title, s.title_auto = " ".join(w["title"].split())[:80], False
            except Exception:
                traceback.print_exc()
        s.wrapped_upto = max(s.wrapped_upto, upto)
        s.save(self.cfg.sessions_dir)
        return out

    @staticmethod
    def _transcript_text(msgs: list) -> str:
        parts = []
        for m in msgs:
            c = m["content"]
            if isinstance(c, str):
                parts.append(f"{m['role']}: {c}")
                continue
            for b in c:
                if b.get("type") == "text" and not b.get("text", "").startswith("[tutor-only]"):
                    parts.append(f"{m['role']}: {b['text']}")
        return "\n".join(parts)

    def _last_user_text(self) -> str:
        for m in reversed(self.session.messages):
            if m["role"] == "user" and isinstance(m["content"], list):
                t = " ".join(b.get("text", "") for b in m["content"] if b.get("type") == "text")
                if t.strip() and not t.startswith("[tutor-only]"):  # a note from the app isn't what they said
                    return t[:2000]
        return ""

    def _send(self, text: str, attachments: list[dict], answer: dict | None = None) -> Iterator[Event]:
        s = self.session
        text = text.strip()
        if answer:
            from .tools.interaction_tools import answer_message

            q = s.questions.get(answer.get("qid", ""))
            if not q:
                yield {"type": "error", "message": "That question no longer exists."}
                return
            if q.get("answer") is not None:
                yield {"type": "error", "message": "You already answered that one."}
                return
            from .tools.interaction_tools import run_code

            if self.exam_active() and time.time() > s.exam["ends"] + 90:
                yield {"type": "error", "message": "Time's up: this answer came after the exam ended."}
                return
            blocks, verdict = answer_message(q, answer, runner=lambda code, tests: run_code(code, tests, self.cfg, s.id))
            q["answer"] = {k: v for k, v in answer.items() if k != "qid"}
            q["verdict"] = verdict
            if self.exam_active():  # exam rules: collect silently, no feedback, no tutor turn
                q["answered_at"] = time.time()
                yield {"type": "answered", "qid": q["id"], "verdict": None, "feedback": None, "exam": True}
                yield {"type": "state", "state": self._state_event()["state"]}
                return
            s.messages.append({"role": "user", "content": [*attachments, *blocks]})
            yield {"type": "answered", "qid": q["id"], "verdict": verdict, "feedback": q.get("feedback")}
            yield {"type": "state", "state": self._state_event()["state"]}
            yield from self._respond()
            return
        if text.startswith("/"):
            text, events = self._command(text)
            yield from events
            if text is None:
                return
        if not text and not attachments:
            return

        if not s.course:  # no subject: progress is still kept, under "general"
            s.course = self.ensure_general()
        content: list[dict] = [*attachments]
        if text:
            content.append({"type": "text", "text": text})
            from .tools import groups as G

            self.load_groups(G.triggered(text))
            fresh = not s.plan and not s.assessment and not attachments and s.channel != "phone"  # nothing was taught here yet
            if not s.skill and not s.parent and not s.mapped() and not self.exam_active() and (WANTS_TO_LEARN.search(text) or (fresh and opens_lesson(text))):
                s.check_first(self.skills(), new_topic=True)
        s.messages.append({"role": "user", "content": content})
        if s.title == "New session" and text:
            s.title = text[:60] + ("…" if len(text) > 60 else "")
            s.title_auto = True  # often pasted text or "help me with this": the wrap-up names it from what was studied
        yield from self._respond()

    def _respond(self) -> Iterator[Event]:
        """One reply, plus a note of which agent and model wrote it."""
        from . import backends as B

        s, n, t0 = self.session, len(self.session.messages), time.time()
        before = s.usage.copy()
        kind = B.backend_kind(self.llm)
        who = {"agent": getattr(self.llm, "agent_label", None) or (B.AGENTS.get(kind) or {}).get("label") or type(self.llm).__name__, "kind": kind}
        try:
            yield from self._reply()
            if note := self._step_skipped(n):  # once per message: the tutor gets to put it right, in the same reply
                s.messages.append({"role": "user", "content": [{"type": "text", "text": "[tutor-only] " + note}]})
                yield {"type": "text", "text": "\n\n"}
                yield from self._reply()
        finally:
            seen = s.context.get("model") if s.context.get("at", 0) >= t0 else None  # what the agent reported for this reply
            if s.context.get("at", 0) >= t0 and s.usage != before:
                s.context["usage"] = {k: v - before.get(k, 0) for k, v in s.usage.items()}
            model = seen or s.model or B.configured_model(self.llm) or ""
            who["model"] = "" if model == kind else model  # an agent that doesn't say which model it ran: don't pass its name off as one
            for i in range(n, len(s.messages)):
                if s.messages[i]["role"] == "assistant":
                    s.by[str(i)] = who
        yield from self._box_for_question(n)
        if len(s.messages) > n:
            yield {"type": "by", **who}

    LONG_REPLY = 700  # characters: more than a quick answer

    def _step_skipped(self, since: int) -> str:
        """The reply is over, but the step that leads to a plan was left out: what to tell the tutor. '' when all is well.
        Tools of the wrong phase are refused (_phase_block), but teaching in plain text calls no tool, so it's caught here."""
        s = self.session
        if s.parent or s.direct or s.channel == "phone" or self.exam_active() or len(s.messages) <= since or s.messages[-1]["role"] != "assistant":
            return ""
        c = s.messages[-1]["content"]
        text = c if isinstance(c, str) else "\n\n".join(b["text"] for b in c if b.get("type") == "text")
        asked = any(q.get("asked", 0) >= self._turn_began for q in s.questions.values()) or bool(asked_in_text(text))
        end = " Don't repeat what you just wrote, and don't mention this note."
        if s.phase == "probe" and not s.start_card:
            if self._last_user_text().endswith(ASK_WHAT):  # a mode without a topic: asking which one is right
                return ""
            way = self._started()
            return ("This chat has no plan yet, and your reply didn't start one. " + (f"To go on with what they've started here, use {way}. For a new topic, call" if way else "Call")
                    + " begin_probe now (short intro, then their choice), so the lesson gets its check "
                    "and its map. Only if their message isn't about learning something: call not_a_lesson, and add nothing if you've already answered it." + end)
        if s.phase == "probe" and not asked:
            return "The opening check isn't finished: ask the next question with ask_question (role probe), or call probe_done if you know where to start, then plan_init." + end
        a, cmap = s.assessment or {}, (self.learner.course(s.course).get("course_map") if s.course else None)
        if a.get("map_due") and not (cmap and not a.get("unit")):  # with a course map, they may still be choosing the unit
            return "They've been measured, but there is no map yet. Draw it now with plan_init and ask them to approve it. Teaching starts after that." + end
        if not s.skill and not s.plan and not s.assessment and s.phase is None and len(text) > self.LONG_REPLY and not _GIVEN_WORK.search(self._last_user_text()) \
                and not any(b.get("type") != "text" for m in s.messages[:since] if m["role"] == "user" and isinstance(m["content"], list) for b in m["content"] if b.get("type") != "tool_result"):
            return ("That was a lesson-sized explanation in a chat with no plan. If they're learning this topic, call begin_probe now so it gets a check and a map. "
                    "If it was only a question to answer, call not_a_lesson and add nothing." + end)
        return ""

    def _box_for_question(self, since: int) -> Iterator[Event]:
        """The tutor ended on a question in plain text: give it an answer box, like every other question."""
        s, last = self.session, self.session.messages[-1]
        if s.skill == "conversation":  # playing a scene in another language: the questions are part of it
            return
        if s.channel == "phone" or self.exam_active() or len(s.messages) <= since or last["role"] != "assistant":
            return
        if s.plan and not s.plan.get("confirmed"):  # it's asking whether the map is right
            return
        if any(q.get("asked", 0) >= self._turn_began for q in s.questions.values()):
            return
        text = last["content"] if isinstance(last["content"], str) else "\n\n".join(b["text"] for b in last["content"] if b.get("type") == "text")
        ask = asked_in_text(text)
        if not ask:
            return
        qid = f"q{len(s.questions) + 1}"
        q = {"id": qid, "kind": "free", "role": "probe" if s.phase == "probe" and s.start_card else "check", "prompt": ask, "options": [], "unit": "",
             "node": None, "thinking": False, "confidence": False, "in_text": True}
        s.questions[qid] = {**q, "answer": None, "asked": time.time()}
        s.text_questions[str(len(s.messages) - 1)] = qid
        head = {"id": f"text-{qid}", "name": "ask_question", "label": "Question", "secret": False}
        yield {"type": "tool_start", **head, "input": None}
        yield {"type": "tool_end", **head, "ok": True, "summary": "", "images": [], "card": "", "question": q, "demo": None, "circuit": None}

    def _reply(self) -> Iterator[Event]:
        s = self.session
        content = s.messages[-1]["content"]
        self._loaded_mid = []
        if hasattr(self.llm, "run_turn"):
            # Subscription backend: Claude Code runs the tool loop; we just relay its events.
            failed = False
            for ev in self.llm.run_turn(self, content):
                failed = failed or ev.get("type") == "error"
                yield ev
            if self._loaded_mid and not failed:  # those agents fix their tool list per turn: continue once (never more) with the new tools
                names = ", ".join(self._loaded_mid)
                self._loaded_mid = []
                note = f"[tutor-only] The {names} tools are loaded now. Continue where you left off; don't mention this note."
                s.messages.append({"role": "user", "content": [{"type": "text", "text": note}]})
                yield from self.llm.run_turn(self, s.messages[-1]["content"])
                self._loaded_mid = []
            return

        from . import backends as B

        model, effort = B.turn_choice(self, B.backend_kind(self.llm))  # this conversation's choice, read per turn
        which = model or B.configured_model(self.llm) or ""
        no_effort = self.__dict__.setdefault("_no_effort", set())  # models that refused an effort level (asked once, not every turn)
        if (which, effort) in no_effort:
            effort = None
        extra = {k: v for k, v in (("model", model), ("effort", effort)) if v}
        from .turns import Thinking, record_thinking, show_thinking

        note = self.context_note()[0]  # once per message: the steps of one reply build on the same note
        show = show_thinking(self)
        if show and _takes_kwarg(self.llm.stream, "thinking"):
            extra["thinking"] = True  # ask for reasoning summaries (backends that can't, just stream what they have)
        for step in range(self.cfg.max_steps):
            tool_specs = [t.spec() for t in self.tools.values()]  # tools loaded mid-turn (more_tools) appear on the next step
            result: TurnResult | None = None
            system, msgs = self.system_prompt(), self._trimmed_messages(note)
            th = Thinking(show)
            for kind, payload in self.llm.stream(system, msgs, tool_specs, self.cfg.max_tokens, **extra):
                if kind == "thinking":
                    yield from th.add(payload)
                elif kind == "text":
                    yield from th.close()
                    yield {"type": "text", "text": payload}
                elif kind == "notice":  # the model refused the effort setting and answered without it: say so once
                    no_effort.add((which, extra.pop("effort", None)))
                    yield {"type": "error", "message": payload}
                elif kind == "final":
                    result = payload
            assert result is not None
            # The signed blocks are the authoritative text; streamed deltas cover backends without blocks.
            blocks_text = "\n\n".join(b["thinking"] for b in result.content if b.get("type") == "thinking" and b.get("thinking"))
            if show and blocks_text and not th.text:  # nothing streamed: show it as one chunk
                yield from th.add(blocks_text)
            yield from th.close()
            s.add_usage(result.usage)
            self._record_context(result.usage, system, msgs, tool_specs, model)
            s.messages.append({"role": "assistant", "content": result.content or [{"type": "text", "text": "…"}]})
            if show:
                streamed, secs = th.take()
                record_thinking(s, len(s.messages) - 1, blocks_text or streamed, secs)

            uses = [b for b in result.content if b.get("type") == "tool_use"]
            if result.stop_reason == "max_tokens" and not uses:
                yield {"type": "text", "text": "\n\n*(cut off: say “continue”)*"}
            if not uses:
                return

            results = []
            for u in uses:
                tool = self.all_tools.get(u["name"])
                yield {
                    "type": "tool_start",
                    "id": u["id"],
                    "name": u["name"],
                    "label": tool.label if tool else u["name"],
                    "secret": bool(tool and tool.secret),
                    "input": None if (tool and tool.secret) else _preview(u["input"]),
                }
                r = self._run_tool(tool, u)
                s.tool_meta[u["id"]] = {"summary": r.summary, "images": r.images, "card": r.card, "question": r.question, "demo": r.demo, "circuit": r.circuit, "audio": r.audio}
                results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": u["id"],
                        "content": r.content,
                        **({"is_error": True} if r.is_error else {}),
                    }
                )
                yield {
                    "type": "tool_end",
                    "id": u["id"],
                    "ok": not r.is_error,
                    "summary": r.summary,
                    "images": r.images,
                    "card": r.card,
                    "question": r.question,
                    "demo": r.demo,
                    "circuit": r.circuit,
                    "audio": r.audio,
                    "secret": bool(tool and tool.secret),
                }
                if r.state_changed:
                    yield self._state_event()
            s.messages.append({"role": "user", "content": results})
            s.save(self.cfg.sessions_dir)

        yield {"type": "text", "text": "\n\n*(I hit my step limit for one message. Say “continue” to keep going.)*"}

    def _record_context(self, usage, system: list, msgs: list, tools: list, model: str | None) -> None:
        """API path: the last request's prompt size is the current context (input + cache read + cache write).
        Endpoints that report no usage get an estimate of what was sent."""
        from .llm import estimate_tokens

        name = model or getattr(self.llm, "model", "") or ""
        used, estimated = usage.input_tokens + usage.cache_read + usage.cache_write, False
        if not used:
            used, estimated = estimate_tokens(_payload_text(system), _payload_text(tools), _payload_text(msgs)), True
        win = getattr(self.llm, "context_window", None)
        self.session.set_context(used, win(name) if callable(win) else None, name, estimated)

    def _run_tool(self, tool: Tool | None, use: dict) -> ToolResult:
        if tool is None:
            return ToolResult(f"Unknown tool {use['name']}", is_error=True, summary="unknown tool")
        blocked = self._phase_block(tool.name, use.get("input") or {})
        if blocked:
            return ToolResult(blocked, is_error=True, summary="not yet")
        ctx = ToolContext(self.cfg, self.session, self.learner, self.materials, self.skills(), llm=self.brain_llm, brain=self.brain,
                          load_groups=self._load_mid_turn)
        try:
            return tool.fn(use.get("input") or {}, ctx)
        except KeyError as e:
            return ToolResult(f"Missing required argument {e}", is_error=True, summary="bad arguments")
        except Exception as e:
            traceback.print_exc()
            return ToolResult(f"Tool failed: {type(e).__name__}: {e}", is_error=True, summary="failed")

    # Each phase has its own job; tools that belong to another phase are refused with a reason (all agents).
    PROBE_BLOCKED = {"plan_init", "course_map_init", "plan_focus", "plan_confirm", "plan_mark", "brain_add", "commit_answer", "ask_code", "show_demo", "add_flashcards"}

    TEACHING = {"ask_parsons", "ask_fill", "ask_predict", "show_demo"}

    def _started(self) -> str:
        """How to go on in a subject that was measured before: its plan or course map. '' for a new one."""
        c = self.learner.course(self.session.course) if self.session.course and self.session.course != self.GENERAL else {}
        ways = (["plan_continue (their unfinished plan)"] if open_plan(c) else []) + (["unit_start (a unit of the course map)"] if c.get("course_map") else [])
        return " or ".join(ways)

    def _checks_left(self) -> int:
        """How many more opening questions they must have seen before a plan can be made (two in all)."""
        s, ids = self.session, list(self.session.questions)
        if s.start_card not in ids:
            return 2
        seen = [q for q in (s.questions[i] for i in ids[ids.index(s.start_card) + 1:])
                if q.get("role") == "probe" and (q.get("answer") is not None or q["asked"] < self._turn_began)]
        return max(0, 2 - len(seen))

    def _phase_block(self, name: str, args: dict) -> str | None:
        s = self.session
        if s.phase == "probe":
            if name in self.PROBE_BLOCKED and not (name == "course_map_init" and self._started()):
                return ("You're in the probe: measuring, not teaching. Finish with probe_done (goal, strands, floor, ceiling, "
                        "start_from) before planning or teaching.")
            if name == "ask_question" and args.get("role") not in (None, "probe"):
                return "During the probe, questions have role 'probe'."
            if name == "ask_question":
                card = s.questions.get(s.start_card or "")
                if not s.start_card:
                    return "Call begin_probe first: they get a short intro to the topic and choose how to start before any question."
                if card and card["asked"] >= self._turn_began:
                    return "The start card is waiting for their choice. End your turn; no question yet."
                if not str(args.get("about") or "").strip():
                    return "Add 'about': 2-3 plain sentences above the question on what it's about and any term they need. Never the answer or a hint."
                if args.get("correct") not in (None, "") and not str(args.get("explain") or "").strip():
                    return "Add 'explain': why the right answer is right, in 1-3 plain sentences. The card shows it once they've answered."
            if name == "probe_done" and s.channel != "phone" and (left := self._checks_left()):
                return (f"Not yet: ask {left} more opening question{'s' if left > 1 else ''} first (begin_probe, then ask_question with role 'probe', one per "
                        "turn). The plan is built from their answers.")
        teaching = name in self.TEACHING or (name == "ask_question" and args.get("role") in (None, "predict", "check", *UNAIDED))
        if teaching and (s.assessment or {}).get("map_due"):
            return "Draw the map first (a new subject: course_map_init, then unit_start): plan_init from start_from to the goal, then ask them to approve it. Teaching starts after that."
        # A job's course: its roadmap is built from what they can already do. Once it's saved, later sessions go on from it.
        if s.skill == "career-path" and (teaching or name in ("career_roadmap", "plan_init")) and s.phase != "probe" and not s.assessment \
                and not (s.course and self.learner.course(s.course).get("career")):
            return ("Measure first: nothing shows yet what they can already do. Read the posting, then call begin_probe and ask a few opening questions on "
                    "its most important skills. The roadmap is built from their answers.")
        # A map made without their answers, or a demo in a lesson mode, would get round the check. In a plain chat a demo is just a picture.
        teaching = (teaching and (name != "show_demo" or s.skill)) or name == "plan_init"
        if name == "course_map_init" and s.course:  # a first course map is drawn from their answers too
            c = self.learner.course(s.course)
            teaching = not (c.get("course_map") or c.get("active_plan"))
        if teaching and not s.mapped() and not s.plan and not s.parent and not self.exam_active() and (not s.skill or s.is_lesson(self.skills())):
            return ("This lesson has no check and no map yet, so there's nothing to teach from. Call begin_probe now: they get a short intro, a few "
                    "questions, and then a map to approve. Only if they asked for a quick quiz on something they already know: use role 'review', or load the practice mode.")
        if name.startswith("ask_") and (step := picture_due(s)):
            if s.plan["visits"].get(step, {}).get("last") != "correct":  # a free answer the tutor judged right needs no picture
                s.pictures.append(step)  # once per step: a pure definition can go on without one
                return ("They missed this step and they learn from pictures. Before the next question, show it as a quick-size anatomy machine: figure_read "
                        "examples/dial-indicator/build.mjs, figure_write your own small one, run_node to build it, figure_show. Its control should show exactly "
                        "what they got wrong (a counting idea can be switches, a rate a flow, a definition a sorting tray). It takes about a minute. Then ask.")
        if s.plan and not s.plan.get("confirmed") and not s.plan.get("completed"):
            if name in ("plan_focus", "ask_code", "show_demo") or (name in ("ask_question", "ask_parsons", "ask_fill", "ask_predict", "ask_solve") and args.get("node")):
                return "The learner hasn't approved the plan yet. Present the approach, ask them to confirm, and wait (plan_confirm when they agree)."
        return None

    def _state_event(self) -> Event:
        from . import backends as B

        sess = self.session
        st = sess.ui_state(sess.model or self.llm.model)
        st["learner"] = self.learner.overview()
        st["session_knowledge"] = [
            {"id": n["id"], "statement": n["statement"], "kind": n["kind"]} for n in self.brain.session_nodes(self.session.id)
        ][-40:]
        st["brain"] = self.brain.stats()
        st["side"] = self.session.side[-20:]
        e = self.session.exam
        st["exam"] = {k: e.get(k) for k in ("title", "minutes", "started", "ends", "finished")} if e else None
        from .moodle import upcoming_deadlines

        hws = []
        for slug, c in self.learner.data.get("courses", {}).items():
            for hw in c.get("homework", {}).values():
                done = sum(p["status"] in ("done", "verified") for p in hw["problems"])
                if done < len(hw["problems"]):
                    hws.append({"id": hw["id"], "course": slug, "title": hw["title"], "due": hw.get("due"), "done": done, "total": len(hw["problems"])})
        st["homework"] = sorted(hws, key=lambda h: h.get("due") or 9e12)[:8]
        st["deadlines"] = [{k: d.get(k) for k in ("id", "title", "due", "course", "kind", "homework", "url")} for d in upcoming_deadlines(self.learner, 21)][:10]
        from .flashcards import Flashcards

        st["flashcards"] = Flashcards.shared(self.cfg.data_dir / "flashcards.json").stats()
        if self.session.plan:
            mm = self.learner.mastery_map(self.session.course)
            from .store import slugify as _sl

            st["plan_progress"] = plan_progress(self.session.plan, self.materials.kind(self.session.course))
            st["plan_mastery"] = {n["id"]: mm.get(_sl(n["concept"])) for n in self.session.plan["nodes"] if n.get("concept")}
        elif self.session.course:
            ap = open_plan(self.learner.course(self.session.course))
            st["resumable_plan"] = {"goal": ap["goal"], **{k: v for k, v in plan_progress(ap).items() if k not in ("statuses", "levels")}} if ap else None
        if self.session.course and (cmap := self.learner.course(self.session.course).get("course_map")):
            st["course_map"] = course_view(cmap, self.materials.kind(self.session.course), self.learner.course(self.session.course)["concepts"], self.learner.book.key)
        if self.memory.fired:
            st["recall"] = self.memory.fired
        st["billing"] = getattr(self.llm, "billing", "api")
        if st["billing"] != "api":
            st["cost_usd"] = 0  # covered by your plan (or local): nothing to meter
        st["agent"] = getattr(self.llm, "agent_label", None) or type(self.llm).__name__
        st["agent_key"] = self.session.agent
        st["agent_own"] = bool(self.session.agent)
        # Effective model and effort for this conversation (None: the agent's default) and whether it picked them.
        st["model"] = sess.model or B.configured_model(self.llm)
        st["model_own"] = bool(sess.model)
        st["effort"] = B.map_effort(B.backend_kind(self.llm), sess.effort or B.load_settings(self.cfg).get("effort") or None)
        st["effort_own"] = bool(sess.effort)
        st["context"] = sess.context or None
        st["courses"] = self.materials.courses()
        a = attention_settings(load_profile(self.cfg.profile_path))
        st["break_every"] = a.get("break_every_minutes") if a.get("enabled") else None
        return {"type": "state", "state": st}

    def parent_title(self) -> str:
        """Title of the lesson this branch came from (from the session index, so the lesson isn't loaded)."""
        from .store import read_json

        meta = read_json(self.cfg.sessions_dir / "_index.json", {}).get(self.session.parent or "", {})
        return meta.get("title") or "the lesson"

    BRANCH_SCHEMA = {"type": "object", "properties": {
        "summary": {"type": "string", "description": "one or two sentences: what the branch explored and what the learner now "
                                                     "understands (or still doesn't), concrete enough for the tutor to build on"}},
        "required": ["summary"]}

    def branch_summary(self) -> str:
        """What this branch covered, for the lesson it came from. Falls back to the end of the tutor's last reply."""
        s = self.session
        text = self._transcript_text(s.messages[s.branch_from:])
        if len(text) > 40 and hasattr(self.brain_llm, "structured"):
            try:
                w = self.brain_llm.structured(
                    "Summarise a side branch of a tutoring session, for the tutor of the main lesson. Be brief and concrete.",
                    f"Branch topic: {s.branch_topic}\n\n{text[-16000:]}", self.BRANCH_SCHEMA)
                if (w or {}).get("summary"):
                    return w["summary"]
            except Exception:
                traceback.print_exc()
        last = next((b["text"] for m in reversed(s.messages[s.branch_from:]) if m["role"] == "assistant"
                     for b in m["content"] if b.get("type") == "text" and b.get("text", "").strip()), "")
        return f"Explored {s.branch_topic}." + (f" Last point: {' '.join(last.split())[:300]}" if last else "")

    def side_answer(self, question: str) -> str:
        """Answer a side question without touching the lesson: own context, no tools, kept in session.side."""
        from .turns import render_history

        hist = render_history(self.session, max_chars=6000) if self.session.messages else ""
        mem = self.memory.context_for(question, self.session.course)
        prompt = (
            "You are the learner's tutor answering a quick SIDE QUESTION asked in a side panel during a lesson. Answer it "
            "directly and briefly (under ~150 words, LaTeX for math), connect it to the lesson if useful, and don't continue "
            "or change the lesson itself. If it needs a long answer, give the gist and suggest exploring it after the lesson.\n\n"
            + (f"<lesson_so_far>\n{hist}\n</lesson_so_far>\n\n" if hist else "")
            + (f"<their_memory>\n{mem}\n</their_memory>\n\n" if mem else "")
            + f"Side question: {question}"
        )
        ans = self.llm.complete(prompt, max_tokens=700)
        self.session.side.append({"q": question, "a": ans, "t": datetime.now().strftime("%H:%M")})
        self.session.save(self.cfg.sessions_dir)
        return ans

    def _public_question(self, q: dict | None) -> dict | None:
        if not q:
            return None
        full = self.session.questions.get(q["id"], {})
        out = dict(q)
        if full.get("answer") is not None:
            out["answer"] = full["answer"]
            if self.exam_active():
                return out  # no verdicts or feedback until the exam is submitted
            out["verdict"] = full.get("verdict")
            if full.get("feedback") is not None:
                out["feedback"] = full["feedback"]
        return out

    # ----------------------------------------------------------------- history
    def transcript(self) -> list[dict]:
        """Messages reshaped for the UI (text + tool chips + images), hiding raw tool payloads.
        With show_thinking on, an assistant message's stored reasoning comes first: {"kind": "thinking", "text", "secs"}."""
        from .turns import show_thinking

        thinking = self.session.thinking if show_thinking(self) else {}
        out: list[dict] = []
        results: dict[str, dict] = {}
        for m in self.session.messages:
            if m["role"] == "user" and isinstance(m["content"], list):
                for b in m["content"]:
                    if b.get("type") == "tool_result":
                        results[b["tool_use_id"]] = b
        switches = {}
        for x in self.session.agent_log:
            switches.setdefault(x["at"], x["agent"])
        s = self.session
        forks: dict[int, list[dict]] = {}  # branches opened (and come back from) at each point of this lesson
        for b in s.branches:
            forks.setdefault(b["at"], []).append({"role": "note", "kind": "branch", "sid": b["id"], "topic": b["topic"],
                                                  "status": b.get("status"), "summary": b.get("summary", "")})
        if s.parent:
            out.append({"role": "note", "kind": "branch_of", "sid": s.parent, "topic": s.branch_topic, "parent_title": self.parent_title()})
        for idx, m in enumerate(s.messages):
            out.extend(forks.get(idx, []))
            if idx < s.branch_from:
                continue  # the lesson, copied in as context: not part of this branch's chat
            if idx in switches:
                out.append({"role": "note", "text": f"Switched to {switches[idx]}"})
            if m["role"] == "user":
                blocks = m["content"] if isinstance(m["content"], list) else [{"type": "text", "text": m["content"]}]
                if all(b.get("type") == "tool_result" for b in blocks):
                    continue
                text = "\n".join(b["text"] for b in blocks if b.get("type") == "text" and not b["text"].startswith(("[tutor-only]", "[Attached file ")))
                n_att = sum(b.get("type") in ("image", "document") or b.get("text", "").startswith("[Attached file ") for b in blocks)
                if not text.strip() and not n_att:
                    continue  # a note only the tutor sees
                out.append({"role": "user", "text": text, "attachments": n_att})
            else:
                item = {"role": "assistant", "parts": [], "by": self.session.by.get(str(idx))}
                th = thinking.get(str(idx))
                if th and th.get("text"):
                    item["parts"].append({"kind": "thinking", "text": th["text"], "secs": th.get("secs") or 0})
                for b in m["content"]:  # raw thinking / redacted_thinking blocks are never shown: the stored copy is
                    if b["type"] == "text":
                        item["parts"].append({"kind": "text", "text": b["text"]})
                    elif b["type"] == "tool_use":
                        tool = self.all_tools.get(b["name"])
                        r = results.get(b["id"], {})
                        meta = self.session.tool_meta.get(b["id"], {})
                        item["parts"].append(
                            {
                                "kind": "tool",
                                "label": tool.label if tool else b["name"],
                                "name": b["name"],
                                "ok": not r.get("is_error"),
                                "secret": bool(tool and tool.secret),
                                "input": None if (tool and tool.secret) else _preview(b["input"]),
                                "summary": meta.get("summary", ""),
                                "card": meta.get("card", ""),
                                "demo": meta.get("demo"),
                                "circuit": meta.get("circuit"),
                                "audio": meta.get("audio"),
                                "question": self._public_question(meta.get("question")),
                                "images": meta.get("images", []),
                            }
                        )
                if (q := s.questions.get(s.text_questions.get(str(idx), ""))) and q.get("in_text"):
                    item["parts"].append({"kind": "tool", "label": "Question", "name": "ask_question", "ok": True, "secret": False, "input": None,
                                          "summary": "", "card": "", "demo": None, "circuit": None, "images": [],
                                          "question": self._public_question({k: v for k, v in q.items() if k not in ("answer", "asked", "verdict")})})
                # merge consecutive assistant messages (tool loops) into one bubble
                if out and out[-1]["role"] == "assistant":
                    out[-1]["parts"] += item["parts"]
                    out[-1]["by"] = item["by"] or out[-1]["by"]
                else:
                    out.append(item)
        out.extend(forks.get(len(s.messages), []))
        return out


def _takes_kwarg(fn, name: str) -> bool:
    """Does this callable accept keyword `name` (by name or **kwargs)? Older/fake backends don't take `thinking`."""
    import inspect

    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False
    return name in params or any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values())


def _payload_text(obj) -> str:
    """JSON of a request part for token estimates, with base64 image/PDF data left out (it isn't billed as text)."""

    def strip(x):
        if isinstance(x, dict):
            if x.get("type") == "base64":
                return {k: v for k, v in x.items() if k != "data"}
            return {k: strip(v) for k, v in x.items()}
        if isinstance(x, list):
            return [strip(v) for v in x]
        return x

    return json.dumps(strip(obj), ensure_ascii=False)


def _preview(inp: dict) -> str:
    if "code" in inp:
        return inp["code"]
    s = json.dumps(inp, ensure_ascii=False, indent=1)
    return s if len(s) < 1500 else s[:1500] + "…"
