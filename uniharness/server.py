"""Local web app: FastAPI + server-sent events. Run with `uniharness` and open http://localhost:8765."""

from __future__ import annotations

import json
import mimetypes
import re
import threading
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from .agent import Agent
from .config import PACKAGE_DIR, Config
from .profile import load_profile, preferences
from .session import Session
from .store import safe_join, slugify

WEB = PACKAGE_DIR / "web"
MAX_UPLOAD = 30 * 1024 * 1024
IMAGE_TYPES = {"image/png", "image/jpeg", "image/webp", "image/gif"}


def create_app(cfg: Config, make_llm, make_brain=None, managed: bool = False) -> FastAPI:
    """make_llm/make_brain build the backends; managed=True lets the UI switch agents (settings.yaml)."""
    cfg.ensure_dirs()
    load_profile(cfg.profile_path)  # writes the default profile on first run
    if managed:
        from .setup import init_setup

        init_setup(cfg)
    app = FastAPI(title="UniHarness")
    app.mount("/vendor", StaticFiles(directory=WEB / "vendor"), name="vendor")
    app.mount("/circuit", StaticFiles(directory=WEB / "circuit", html=True), name="circuit")
    agents: dict[str, Agent] = {}
    locks: dict[str, threading.Lock] = {}
    llm_holder: dict = {}

    def llm():
        if "llm" not in llm_holder:
            llm_holder["llm"] = make_llm()
            llm_holder["brain"] = (make_brain() if make_brain else None) or llm_holder["llm"]
        return llm_holder["llm"]

    def brain_llm():
        llm()
        return llm_holder["brain"]

    backend_cache: dict = {}

    def backend_for(kind: str | None):
        """The default agent, or one picked for a single conversation (built once, then shared)."""
        if not kind or not managed:
            return llm()
        from . import backends as B

        if kind not in backend_cache:
            s = B.load_settings(cfg)
            b = B.make_backend(cfg, s, kind=kind, model=(s.get("model") or None) if kind == s["agent"] else "")
            b.agent_label = B.AGENTS[kind]["label"]
            backend_cache[kind] = b
        return backend_cache[kind]

    def get_agent(sid: str) -> Agent:
        if sid not in agents:
            try:
                sess = Session.load(cfg.sessions_dir, sid)
            except FileNotFoundError:
                raise HTTPException(404, "session not found")
            try:
                own = backend_for(sess.agent)
            except Exception:
                own = llm()  # that agent isn't usable any more: fall back to the default
            agents[sid] = Agent(cfg, own, sess, brain_llm())
            locks.setdefault(sid, threading.Lock())
        return agents[sid]

    def payload(a: Agent) -> dict:
        st = a._state_event()["state"]
        return {"state": st, "transcript": a.transcript()}

    @app.post("/api/calc")
    async def calc(request: Request):
        import asyncio

        from .calc import evaluate

        body = await request.json()
        return await asyncio.to_thread(evaluate, str(body.get("expr", ""))[:500], body.get("vars") or {},
                                       "deg" if body.get("angle") == "deg" else "rad")

    @app.post("/api/calc/parts")
    async def calc_parts(request: Request):
        from .calc import color_code, evaluate, nearest

        body = await request.json()
        r = evaluate(str(body.get("value", "")))
        if r.get("error"):
            raise HTTPException(400, r["error"])
        v = r["store"]["v"]
        if isinstance(v, list) or v <= 0:
            raise HTTPException(400, "give a positive value, e.g. 5.1k or 4321 Ω")
        out = {"value": v, "unit": r.get("unit", "")}
        for ser in ("E12", "E24", "E96"):
            n = nearest(v, ser)
            n["bands"] = color_code(n["nearest"], 5 if ser == "E96" else 4)
            out[ser] = n
        return out

    @app.get("/api/ping")
    def ping():
        return {"app": "uniharness", "data_dir": str(cfg.data_dir)}

    @app.get("/", response_class=HTMLResponse)
    def index():
        return (WEB / "index.html").read_text(encoding="utf-8")

    @app.get("/api/sessions")
    def sessions(limit: int = 30):
        return Session.list(cfg.sessions_dir, limit=max(1, min(limit, 1000)))

    wrapping: set = set()
    wrap_lock = threading.Lock()

    def wrap_async(sid: str | None):
        """Wrap a session up in the background (memory + summary), unless it's busy right now."""
        if not sid or sid not in agents:
            return

        with wrap_lock:
            if sid in wrapping:
                return
            wrapping.add(sid)

        def work():  # doesn't hold the chat lock: wrap_up works on a snapshot, so you can keep chatting
            try:
                agents[sid].wrap_up()
            except Exception:
                import traceback

                traceback.print_exc()
            finally:
                with wrap_lock:
                    wrapping.discard(sid)

        threading.Thread(target=work, daemon=True).start()

    def idle_wrapper():
        import time as _t

        while True:
            _t.sleep(120)
            for sid, a in list(agents.items()):
                s = a.session
                if s.wrapped_upto < len(s.messages) and _t.time() - s.last_active > 20 * 60:
                    wrap_async(sid)

    # Which browser tabs have each chat open: {chat id: {tab id: last report}}. A tab reports every minute, even hidden,
    # and says so when it closes. Leaving a chat wraps it only when no other tab still has it, so a chat open in two
    # tabs isn't wrapped while you use it. A tab that went quiet (a crash) stops counting after OPEN_FOR seconds.
    open_tabs: dict[str, dict[str, float]] = {}
    OPEN_FOR = 10 * 60

    def leave(sid: str | None, tab: str | None):
        """This tab is done with that chat: wrap it, unless another tab still has it open."""
        import time as _t

        if not sid:
            return
        tabs = open_tabs.get(sid, {})
        tabs.pop(tab or "", None)
        if not any(_t.time() - seen < OPEN_FOR for seen in list(tabs.values())):
            open_tabs.pop(sid, None)
            wrap_async(sid)

    if managed:  # the real app: wrap sessions that have gone quiet for 20 minutes
        threading.Thread(target=idle_wrapper, daemon=True).start()

    @app.post("/api/sessions/{sid}/active")
    def session_active(sid: str):
        """The page saw you reading, scrolling or typing: count it as study time. Saved with the next message."""
        return {"focus_minutes": get_agent(sid).session.touch_focus()}

    @app.post("/api/sessions/{sid}/open")
    def session_open(sid: str, tab: str):
        """A tab still has this chat open (sent every minute, also while the tab is hidden)."""
        import time as _t

        get_agent(sid)
        open_tabs.setdefault(sid, {})[tab] = _t.time()
        return {"ok": True}

    @app.post("/api/sessions/{sid}/wrap")
    def wrap(sid: str, tab: str = ""):
        """The tab left this chat (another chat, or the tab closed)."""
        get_agent(sid)
        leave(sid, tab)
        return {"ok": True}

    @app.post("/api/sessions")
    def new_session(course: str | None = Form(None), prev: str | None = Form(None), tab: str | None = Form(None)):
        """A fresh session. It has no subject unless one was asked for."""
        leave(prev, tab)
        try:
            a = Agent(cfg, llm(), brain_llm=brain_llm())
        except Exception as e:
            raise HTTPException(500, f"Could not start the model client: {e}")
        if course and a.materials.exists(course):
            a.session.course = course
        a.session.save(cfg.sessions_dir)
        agents[a.session.id] = a
        locks[a.session.id] = threading.Lock()
        return payload(a)

    @app.get("/api/sessions/{sid}")
    def get_session(sid: str):
        return payload(get_agent(sid))

    def session_files(a: Agent) -> list[dict]:
        """Every file the tutor may mention in this chat: this subject's first, then the other subjects'."""
        m, slug, seen = a.materials, a.session.course, {}
        for f in [*m.all_files(slug, a.session), *m.all_files(None, a.session)]:
            seen.setdefault((f["course"] if not f["file"].startswith("chat/") else "", f["file"]), f)
        return list(seen.values())

    @app.get("/api/sessions/{sid}/pages")
    def page_files(sid: str):
        """The names that become links when the tutor mentions them."""
        return [{"file": f["file"], "course": f["course"] or "", "name": f["path"].name} for f in session_files(get_agent(sid))]

    @app.get("/api/sessions/{sid}/page")
    def page_view(sid: str, file: str, course: str = "", n: int = 1):
        """One page of a file, as a picture (PDFs, photos) or as text."""
        from urllib.parse import quote

        from .docindex import page_count, page_images
        from .tools.materials import IMAGE_EXT, TEXT_EXT

        f = next((f for f in session_files(get_agent(sid)) if f["file"] == file and (f["course"] or "") == course), None)
        if not f:  # only listed files, so no path can lead anywhere else
            raise HTTPException(404, "This file is no longer here.")
        p, suf = f["path"], f["path"].suffix.lower()
        url = (f"/files/{quote(file.split('/')[1])}/{quote(p.name)}" if file.startswith("chat/")
               else f"/api/library/file?subject={quote(course)}&path={quote(file, safe='')}")
        out = {"name": p.name, "n": 1, "total": 1, "url": url}
        if suf in TEXT_EXT:
            pages = Materials(cfg.courses_dir).index.entry(p)["pages"] or [""]
            n = max(1, min(n, len(pages)))
            return {**out, "n": n, "total": len(pages), "text": pages[n - 1]}
        if suf != ".pdf" and suf not in IMAGE_EXT:
            return out  # nothing to draw: the page offers the file itself
        try:
            if suf == ".pdf":
                total = page_count(p.read_bytes())
                n = max(1, min(n, total))
                out.update(n=n, total=total, url=f"{url}#page={n}")
            img = page_images(p, [n], side=1700)[0]["source"]
        except Exception:
            return out
        return {**out, "image": f"data:{img['media_type']};base64,{img['data']}"}

    @app.post("/api/sessions/{sid}/skills")
    async def session_skills(sid: str, request: Request):
        """Choose this session's modes, the leading one first. No message is sent and no agent runs."""
        names = (await request.json()).get("names")
        if not isinstance(names, list):
            raise HTTPException(400, "names must be a list")
        a = get_agent(sid)
        try:
            a.choose_skills([str(n) for n in names])
        except ValueError as e:
            raise HTTPException(400, str(e))
        a.session.save(cfg.sessions_dir, touch=False)
        return a._state_event()["state"]

    @app.post("/api/sessions/{sid}/chat")
    async def chat(sid: str, text: str = Form(""), answer: str = Form(""), voice: str = Form(""), files: list[UploadFile] = File(default=[])):
        a = get_agent(sid)
        attachments, names, pdfs = [], [], []
        work = cfg.sessions_dir / f"{sid}_files"
        work.mkdir(parents=True, exist_ok=True)
        for f in files:
            data = await f.read()
            if len(data) > MAX_UPLOAD:
                raise HTTPException(413, f"{f.filename} is larger than 30 MB")
            name = Path(f.filename or "upload").name
            (work / name).write_bytes(data)
            names.append(name)
            mime = f.content_type or mimetypes.guess_type(name)[0] or ""
            if mime in IMAGE_TYPES:
                from .images import for_model

                small, small_mime = for_model(data, mime)  # the model gets a right-sized copy; the original stays on disk
                attachments.append({"type": "image", "source": {"type": "base64", "media_type": small_mime, "data": small}})
            elif mime == "application/pdf" or name.lower().endswith(".pdf"):
                pdfs.append((name, data))
            else:
                try:
                    attachments.append({"type": "text", "text": f"[Attached file {name}]\n{data.decode('utf-8')[:60000]}"})
                except UnicodeDecodeError:
                    raise HTTPException(415, f"Can't read {name}: send images, PDFs or text files")
        lock = locks[sid]
        if not lock.acquire(blocking=False):
            raise HTTPException(409, "Still answering the previous message")

        if pdfs:
            from .docindex import attachment_blocks

            attachments += attachment_blocks(pdfs)
        a.session.uploads = list(dict.fromkeys([*a.session.uploads, *names]))
        ans = None
        if answer:
            try:
                ans = json.loads(answer)
            except json.JSONDecodeError:
                lock.release()
                raise HTTPException(400, "bad answer")
        if names:
            a.materials.prepare(a.session.course, a.session)

        def stream():
            try:
                for ev in a.send(text, attachments, ans, voice=voice if voice in ("en", "es", "he") else ""):
                    if ev["type"] != "noop":
                        yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
            finally:
                lock.release()

        return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})

    # ------------------------------------------------------------ coding questions
    @app.post("/api/sessions/{sid}/code/{qid}/run")
    async def run_code_ep(sid: str, qid: str, request: Request):
        from .tools.interaction_tools import run_code

        a = get_agent(sid)
        q = a.session.questions.get(qid)
        if not q or q.get("kind") not in ("code", "predict"):
            raise HTTPException(404)
        body = await request.json()
        import asyncio

        if q["kind"] == "predict":  # "run it" after answering: the snippet as given, never before they've committed
            if q.get("answer") is None or q.get("language") != "python":
                raise HTTPException(409, "Answer first.")
            return await asyncio.to_thread(run_code, q["code"], "", cfg, sid)
        return await asyncio.to_thread(run_code, body.get("code", ""), q.get("tests", ""), cfg, sid)

    # ------------------------------------------------------------ solve panel
    def _solve_q(sid, qid):
        a = get_agent(sid)
        q = a.session.questions.get(qid)
        if not q or q.get("kind") != "solve":
            raise HTTPException(404)
        return a, q

    @app.post("/api/sessions/{sid}/solve/{qid}/check")
    async def solve_check(sid: str, qid: str, request: Request):
        import asyncio

        from .mathcheck import MathError, Q, check_steps, parse_unit, qeval
        from .tools.interaction_tools import solve_problem

        _, q = _solve_q(sid, qid)
        body = await request.json()

        def work():
            pb = solve_problem(q)
            rows = check_steps([str(x) for x in (body.get("steps") or [])][:40], pb)
            fin = None
            if (body.get("final") or "").strip():  # only its value as a preview: the verdict comes on submit
                try:
                    e = pb.parse(body["final"])[-1]
                    v = qeval(e, pb.env())
                    if body.get("unit") and v.d == (0,) * 6:
                        sc, d = parse_unit(body["unit"])
                        v = Q(v.v * sc, d)
                    fin = {"value": v.show(pb.prefer())}
                except MathError as e:
                    fin = {"msg": str(e)}
                except Exception:
                    fin = None
            return {"steps": rows, "final": fin}

        return await asyncio.to_thread(work)

    @app.post("/api/sessions/{sid}/solve/{qid}/hint")
    def solve_hint(sid: str, qid: str):
        a, q = _solve_q(sid, qid)
        if a.exam_active():
            raise HTTPException(403, "No hints during the exam.")
        hints = q.get("hints") or []
        k = q.get("hints_used", 0)
        if k >= len(hints):
            return {"hint": None, "used": k, "left": 0}
        q["hints_used"] = k + 1
        a.session.save(cfg.sessions_dir)
        return {"hint": hints[k], "used": k + 1, "left": len(hints) - k - 1, "all": hints[: k + 1]}

    @app.post("/api/sessions/{sid}/solve/{qid}/explore")
    async def solve_explore(sid: str, qid: str, request: Request):
        import asyncio

        from .mathcheck import MathError, explore, to_latex
        from .tools.interaction_tools import solve_problem

        _, q = _solve_q(sid, qid)
        if q.get("answer") is None:
            raise HTTPException(409, "Submit first, then explore.")
        body = await request.json()

        def work():
            pb = solve_problem(q)
            vary, values = body.get("vary"), {k: float(v) for k, v in (body.get("values") or {}).items()}
            out = {}
            mine = (q["answer"].get("final") or "").strip()
            try:  # a bare number can't be explored: sweep the formula instead
                if mine and not pb.parse(mine)[-1].free_symbols:
                    mine = ""
            except MathError:
                mine = ""
            for key, expr in (("mine", mine), ("ref", to_latex(pb.ref) if pb.ref is not None else "")):
                if not expr:
                    continue
                try:
                    out[key] = explore(expr, pb, vary, values)
                except (MathError, ZeroDivisionError, ValueError) as e:
                    out[key] = {"error": str(e)}
            if q.get("verdict") == "correct" or "mine" not in out:
                if "mine" not in out and "ref" in out:
                    out["mine"] = out.pop("ref")
                out.pop("ref", None)  # one curve when theirs is right (or they gave a number)
            return out

        return await asyncio.to_thread(work)

    # ------------------------------------------------------------ side questions
    @app.post("/api/sessions/{sid}/side")
    async def side(sid: str, request: Request):
        import asyncio

        a = get_agent(sid)
        if a.exam_active():
            raise HTTPException(403, "Side questions are off during the exam.")
        q = ((await request.json()).get("question") or "").strip()
        if not q:
            raise HTTPException(400)
        try:
            ans = await asyncio.to_thread(a.side_answer, q)
        except Exception as e:
            raise HTTPException(500, f"Couldn't answer: {e}")
        return {"answer": ans, "side": a.session.side[-20:]}

    # ------------------------------------------------------------ branches (dig into a topic, the lesson stays as it is)
    @app.post("/api/sessions/{sid}/branch")
    async def branch(sid: str, request: Request):
        from .branches import first_message, make_branch

        a = get_agent(sid)
        if a.exam_active():
            raise HTTPException(403, "Branches are off during the exam.")
        body = await request.json()
        topic = (body.get("topic") or "").strip()
        if not topic:
            raise HTTPException(400, "What do you want to dig into?")
        lock = locks[sid]
        if not lock.acquire(blocking=False):
            raise HTTPException(409, "Still answering in the lesson: branch once it's done")
        try:
            child = make_branch(a.session, topic, body.get("quote") or "")
            a.session.save(cfg.sessions_dir)
            child.save(cfg.sessions_dir)
        finally:
            lock.release()
        b = Agent(cfg, a.llm, child, brain_llm())  # same agent as the lesson
        agents[child.id], locks[child.id] = b, threading.Lock()
        return {**payload(b), "first": first_message(child)}

    @app.post("/api/sessions/{sid}/back")
    async def branch_back(sid: str):
        import asyncio

        from .branches import close_branch

        b = get_agent(sid)
        if not b.session.parent:
            raise HTTPException(400, "This conversation isn't a branch.")
        try:
            a = get_agent(b.session.parent)
        except HTTPException:
            raise HTTPException(404, "The lesson this branch came from was deleted. Restore it from the trash in the Library, or just carry on here.")
        summary = await asyncio.to_thread(b.branch_summary)
        lock = locks[a.session.id]
        if not lock.acquire(blocking=False):
            raise HTTPException(409, "The lesson is busy: try again in a moment")
        try:
            close_branch(a.session, b.session, summary)
            a.session.save(cfg.sessions_dir)
            b.session.save(cfg.sessions_dir)
        finally:
            lock.release()
        wrap_async(sid)  # the branch's own teaching goes into memory in the background
        return payload(a)

    # ------------------------------------------------------------ flashcards
    from .flashcards import Flashcards

    def cards():
        return Flashcards.shared(cfg.data_dir / "flashcards.json")

    @app.get("/api/flashcards")
    def flashcards(course: str | None = None, due: int = 1):
        fc = cards()
        items = fc.due(course or None) if due else sorted(fc.cards.values(), key=lambda c: c["due"])
        return {"cards": items, "stats": fc.stats(course or None)}

    @app.post("/api/flashcards/{cid}/grade")
    async def grade_card(cid: str, request: Request):
        fc = cards()
        if cid not in fc.cards:
            raise HTTPException(404)
        g = (await request.json()).get("grade")
        try:
            c = fc.grade(cid, g)
        except ValueError as e:
            raise HTTPException(400, str(e))
        if c.get("concept") and c.get("course"):  # reviews are evidence too
            outcome = {"again": "wrong", "hard": "partial", "good": "correct", "easy": "correct"}[g]
            LearnerModel.shared(cfg.learner_path).record(c["course"], c["concept"], outcome, f"flashcard: {c['front'][:80]}", proof="recall")
        return {"card": c, "stats": fc.stats()}

    @app.delete("/api/flashcards/{cid}")
    def delete_card(cid: str):
        fc = cards()
        ok = fc.cards.pop(cid, None) is not None
        fc.save()
        return {"ok": ok}

    @app.get("/files/{sid}/{name}")
    def files(sid: str, name: str):
        try:
            p = safe_join(cfg.sessions_dir / f"{slugify(sid)}_files", name)
        except ValueError:
            raise HTTPException(400)
        if not p.is_file():
            raise HTTPException(404)
        if p.suffix.lower() == ".html":  # tutor-written demos: sandboxed, no network, no access to the app
            return FileResponse(p, media_type="text/html", headers={
                "Content-Security-Policy": "sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:",
            })
        return FileResponse(p)

    # ------------------------------------------------------------ voice (voice.py): everything runs on this computer
    from . import podcast, voice as V

    @app.get("/api/voice")
    def voice_status():
        return V.VOICE.status()

    @app.post("/api/voice/get/{pack}")
    def voice_get(pack: str):
        if pack not in V.PACKS:
            raise HTTPException(404)
        V.VOICE.start_download(pack)
        return V.VOICE.status()

    @app.post("/api/voice/warm")
    def voice_warm(lang: str):
        if lang in V.VOICE.languages():
            threading.Thread(target=V.VOICE.warm, args=(lang,), daemon=True).start()
        return {"ok": True}

    @app.post("/api/voice/hear")
    async def voice_hear(request: Request, lang: str):
        """Raw 16-bit mono samples at 16 kHz → the words."""
        import asyncio

        if lang not in V.LANGS:
            raise HTTPException(400, "unknown language")
        limit, data = V.MAX_SECS * V.HEAR_RATE * 2, bytearray()
        async for part in request.stream():
            data += part
            if len(data) > limit + 65536:
                raise HTTPException(413, "That was too long. Say it in shorter parts.")
        try:
            return {"text": await asyncio.to_thread(V.VOICE.hear, V.pcm16(bytes(data)), lang)}
        except V.NotReady:
            raise HTTPException(409, "Voice isn't set up for this language yet.")

    @app.post("/api/voice/say")
    async def voice_say(request: Request):
        import asyncio

        b = await request.json()
        lang = b.get("lang") if b.get("lang") in V.LANGS else "en"
        text = V.speakable(str(b.get("text") or "")[:4000], lang)
        try:
            audio = await asyncio.to_thread(V.VOICE.say, text, lang, "A", bool(b.get("slow")))
        except V.NotReady:
            raise HTTPException(409, "Voice isn't set up for this language yet.")
        return Response(V.as_file(audio), media_type="audio/wav") if len(audio) else Response(status_code=204)

    @app.get("/api/sessions/{sid}/podcast/{n}")
    def podcast_status(sid: str, n: int):
        folder = cfg.sessions_dir / f"{slugify(sid)}_files"
        if not podcast.script_path(folder, n).is_file():
            raise HTTPException(404)
        return podcast.status(folder, n)

    @app.post("/api/sessions/{sid}/podcast/{n}")
    def podcast_again(sid: str, n: int):
        podcast_status(sid, n)
        folder = cfg.sessions_dir / f"{slugify(sid)}_files"
        if not podcast.status(folder, n)["ready"]:
            podcast.start(V.VOICE, folder, n)
        return podcast.status(folder, n)

    def course_map_of(slug: str) -> dict:
        from .coursemap import view
        from .tools.materials import Materials

        m, lm = Materials(cfg.courses_dir), LearnerModel.shared(cfg.learner_path)
        if slugify(slug) != slug or not m.exists(slug):
            raise HTTPException(404, "no such course")
        c = lm.data["courses"].get(slug, {})
        cmap = c.get("course_map")
        return {"slug": slug, "name": m.meta(slug).get("name", slug), "kind": m.kind(slug), "map": view(cmap, m.kind(slug), c.get("concepts"), lm.book.key) if cmap else None}

    @app.get("/api/courses/{slug}/map")
    def course_map(slug: str):
        return course_map_of(slug)

    @app.post("/api/courses/{slug}/kind")
    async def course_kind(slug: str, request: Request):
        """What proves mastery in this subject is the learner's to change."""
        from .tools.materials import Materials

        kind = (await request.json()).get("kind")
        course_map_of(slug)
        try:
            Materials(cfg.courses_dir).set_kind(slug, kind)
        except ValueError as e:
            raise HTTPException(400, str(e))
        return course_map_of(slug)

    @app.get("/api/courses/{slug}/glossary")
    def glossary_get(slug: str):
        from .tools.materials import Materials

        return Materials(cfg.courses_dir).glossary(slug)

    @app.post("/api/courses/{slug}/glossary")
    async def glossary_add(slug: str, request: Request):
        from .tools.materials import Materials

        body = await request.json()
        m = Materials(cfg.courses_dir)
        if not m.exists(slug):
            raise HTTPException(404)
        if body.get("remove"):
            return m.remove_term(slug, body["remove"])
        return m.add_terms(slug, body.get("terms") or [])[1]

    @app.post("/api/courses")
    def create_course(name: str = Form(...), lecturer: str = Form("")):
        from .tools.materials import Materials

        slug = Materials(cfg.courses_dir).create(name, lecturer)
        return {"slug": slug}

    @app.post("/api/courses/{slug}/upload")
    async def upload(slug: str, files: list[UploadFile] = File(...)):
        d = cfg.courses_dir / slugify(slug)
        if slug == Agent.GENERAL and not d.is_dir():  # files for sessions without a subject
            Materials(cfg.courses_dir).create("General")
        if not d.is_dir():
            raise HTTPException(404, "no such course")
        saved = []
        for f in files:
            data = await f.read()
            if len(data) > MAX_UPLOAD:
                raise HTTPException(413, f"{f.filename} is larger than 30 MB")
            p = safe_join(d / "materials", Path(f.filename or "upload").name)
            p.write_bytes(data)
            saved.append(p.name)
        Materials(cfg.courses_dir).prepare(d.name)
        return {"saved": saved}

    # ------------------------------------------------------------------ brain
    from .brain import Brain, Jobs, import_files, unimported_files
    from .tools.learner import LearnerModel
    from .tools.materials import Materials

    jobs = Jobs()
    if managed:
        Materials(cfg.courses_dir).prepare_all()

    def brain() -> Brain:
        return Brain.shared(cfg.brain_path)

    @app.get("/api/brain")
    def brain_graph(course: str | None = None, session: str | None = None, q: str | None = None):
        b = brain()
        g = b.export(course or None, session or None, q or None)
        lm = LearnerModel.shared(cfg.learner_path)
        mastery = lm.mastery_map()
        for n in g["nodes"]:
            ms = [mastery.get(slugify(c)) for c in n["concepts"]]
            ms = [m for m in ms if m]
            # A node is as solid as the best-held concept it belongs to (it may be tagged from several courses).
            n["mastery"] = max(ms, key=["shaky", "learning", "solid"].index) if ms else None
        return {**g, "stats": b.stats(), "courses": Materials(cfg.courses_dir).courses()}

    from .memory import memory_for

    def memory():
        return memory_for(cfg, brain(), LearnerModel.shared(cfg.learner_path), Materials(cfg.courses_dir))

    @app.get("/api/memory")
    def memory_graph(course: str | None = None, session: str | None = None, q: str | None = None, types: str | None = None):
        g = memory().export(course or None, session or None, q or None, types.split(",") if types else None)
        return {**g, "stats": brain().stats(), "courses": Materials(cfg.courses_dir).courses()}

    @app.get("/api/memory/node/{nid:path}")
    def memory_node(nid: str):
        d = memory().detail(nid)
        if not d:
            raise HTTPException(404)
        if d["type"] == "fact":
            d["fact"] = brain().node_detail(d["brain_id"])
        elif d["type"] == "concept":
            from .mistakes import about, evidence_for

            key = nid.split(":", 1)[1]
            d["answers"] = about(cfg, key)
            d["per_course"] = evidence_for(cfg, memory().learner, key, d.get("per_course", {}))
        return d

    @app.get("/api/teaching")
    def teaching():
        return preferences(LearnerModel.shared(cfg.learner_path))

    @app.post("/api/teaching")
    def update_teaching(key: str = Form(...), style: str = Form(...)):
        learner = LearnerModel.shared(cfg.learner_path)
        with learner.lock:
            row = next((r for r in preferences(learner) if r["id"] == key), None)
            if not row:
                raise HTTPException(404)
            if style == "forget":
                del learner.data["teaching"][key]
            elif style in row["choices"]:
                learner.data["teaching"][key] = {"style": style, "scope": row["scope"], "manual": True, "history": []}
            else:
                raise HTTPException(400)
            learner.save()
        return {"ok": True}

    @app.get("/api/mistakes")
    def mistakes():
        from .mistakes import listing

        return listing(cfg)

    @app.post("/api/mistakes/{sid}/{qid}")
    async def mark_mistake(sid: str, qid: str, request: Request):
        from .mistakes import mark

        try:
            mark(cfg, sid, qid, (await request.json()).get("status", ""))
        except ValueError as e:
            raise HTTPException(400, str(e))
        return {"ok": True}

    @app.get("/api/concepts/same")
    def same_ideas():
        """Pairs of names that may be one idea, waiting for the learner, and what was joined so far."""
        from .concepts import known

        lm = LearnerModel.shared(cfg.learner_path)
        book, have = lm.book, known(lm, brain())
        count: dict[str, int] = {}
        for c in lm.data["courses"].values():
            for k, v in c.get("concepts", {}).items():
                count[k] = count.get(k, 0) + len(v.get("evidence", []))
        side = lambda n: {"name": n, "id": book.key(n), "answers": count.get(book.key(n), 0)}  # noqa: E731
        return {"asks": [{"id": x["id"], "a": side(x["a"]), "b": side(x["b"]), "why": x["why"]} for x in book.asks if book.key(x["a"]) in have and book.key(x["b"]) in have],
                "joined": [{k: m[k] for k in ("id", "name", "other", "by", "t")} for m in reversed(book.merges)]}

    @app.post("/api/concepts/same/find")
    def same_find():
        from .concepts import find_doubles

        return find_doubles(brain_llm(), LearnerModel.shared(cfg.learner_path), brain())

    @app.post("/api/concepts/same/{aid}")
    async def same_decide(aid: str, request: Request):
        lm = LearnerModel.shared(cfg.learner_path)
        x = next((x for x in lm.book.asks if x["id"] == aid), None)
        if not x:
            raise HTTPException(404)
        if (await request.json()).get("same"):
            lm.book.join(x["a"], x["b"], lm)
        else:
            lm.book.keep_apart(x["a"], x["b"])
        return {"ok": True}

    @app.post("/api/concepts/joined/{mid}/undo")
    def same_undo(mid: str):
        lm = LearnerModel.shared(cfg.learner_path)
        try:
            if not lm.book.undo(mid, lm):
                raise HTTPException(404)
        except ValueError as e:
            raise HTTPException(409, str(e))
        return {"ok": True}

    @app.get("/api/brain/node/{nid}")
    def brain_node(nid: str):
        d = brain().node_detail(nid)
        if not d:
            raise HTTPException(404)
        return d

    @app.get("/api/brain/course")
    def brain_course(course: str = ""):
        sess_names = {x["id"]: x for x in Session.list(cfg.sessions_dir, limit=1000)}
        facts = brain().course_nodes(course or None)
        used = sorted({sid for f in facts for sid in f["sessions"]})
        return {"facts": facts, "sessions": [{"id": sid, "title": (sess_names.get(sid) or {}).get("title") or sid,
                                              "course": (sess_names.get(sid) or {}).get("course")} for sid in used]}

    @app.post("/api/brain/courses")
    async def brain_set_courses(request: Request):
        body = await request.json()
        action = body.get("action")
        if action not in ("move", "add", "remove", "delete"):
            raise HTTPException(400, "unknown action")
        course = body.get("course") or None
        if course and not Materials(cfg.courses_dir).exists(course):
            raise HTTPException(404, "no such course")
        return {"changed": brain().set_courses([str(i) for i in body.get("ids") or []], action, course, body.get("from") or None)}

    # ------------------------------------------------------------------ presentations
    from . import deck as deckmod

    decks = deckmod.Decks(cfg.data_dir / "decks")

    def deck_image(did: str):
        def resolve(src: str):
            src = str(src or "")
            try:
                m = re.match(r"^/files/([^/]+)/([^/?#]+)$", src)
                if m:
                    return safe_join(cfg.sessions_dir / f"{slugify(m.group(1))}_files", m.group(2))
                m = re.match(r"^materials:([a-z0-9-]+)/(.+)$", src)
                if m:
                    return safe_join(cfg.courses_dir / m.group(1) / "materials", m.group(2))
                return safe_join(cfg.data_dir / "decks" / did, src)
            except ValueError:
                return None
        return resolve

    def deck_payload(did: str):
        spec = decks.get(did)
        if spec is None:
            raise HTTPException(404, "no such deck")
        return {"spec": spec, "plan": deckmod.plan(spec)}

    @app.get("/deck/{did}")
    def deck_page(did: str):
        return FileResponse(WEB / "deck" / "index.html", headers={"Cache-Control": "no-cache"})

    @app.get("/api/decks")
    def decks_list():
        return decks.list()

    @app.get("/api/decks/{did}/plan")
    def deck_plan(did: str, since: float | None = None):
        spec = decks.get(did)
        if spec is None:
            raise HTTPException(404, "no such deck")
        if since is not None and abs(float(spec.get("updated", 0)) - since) < 1e-6:
            return Response(status_code=204)
        return {"spec": spec, "plan": deckmod.plan(spec)}

    @app.post("/api/decks/{did}/edit")
    async def deck_edit(did: str, request: Request):
        body = await request.json()
        spec = decks.get(did)
        if spec is None:
            raise HTTPException(404)
        path = str(body.get("path", ""))
        if not re.fullmatch(r"(title|author|minutes|date|slides\.\d+(\.[A-Za-z_]+|\.\d+){1,4})", path):
            raise HTTPException(400, "can't edit that")
        try:
            deckmod.set_path(spec, path, body.get("value"))
        except (KeyError, IndexError, ValueError, TypeError):
            raise HTTPException(400, "can't edit that")
        decks.save(did, spec)
        return deck_payload(did)

    @app.post("/api/decks/{did}/undo")
    def deck_undo(did: str):
        if decks.get(did) is None:
            raise HTTPException(404)
        if decks.undo(did) is None:
            raise HTTPException(409, "nothing to undo")
        return deck_payload(did)

    @app.get("/api/decks/{did}/asset")
    def deck_asset(did: str, src: str):
        p = deck_image(did)(src)
        if not p or not Path(p).is_file() or Path(p).suffix.lower() not in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"):
            raise HTTPException(404)
        return FileResponse(p)

    @app.get("/api/decks/{did}/pptx")
    def deck_pptx(did: str):
        spec = decks.get(did)
        if spec is None:
            raise HTTPException(404)
        data, _ = deckmod.to_pptx(spec, deck_image(did))
        name = re.sub(r"[^A-Za-z0-9 ._-]+", "", spec.get("title", "slides")).strip()[:60] or "slides"
        return Response(data, media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
                        headers={"Content-Disposition": f'attachment; filename="{name}.pptx"'})

    @app.get("/api/settings")
    def settings_get():
        return {"course_lock": cfg.course_locked()}

    @app.post("/api/settings")
    async def settings_set(request: Request):
        body = await request.json()
        if "course_lock" in body:
            cfg.set_course_lock(bool(body["course_lock"]))
        return {"course_lock": cfg.course_locked()}

    @app.post("/api/sessions/{sid}/course")
    async def session_course(sid: str, request: Request):
        """Re-file a whole lesson: the session, what the brain learned from it and your progress move to another course."""
        body = await request.json()
        new = body.get("course")
        m = Materials(cfg.courses_dir)
        a = get_agent(sid)
        if new == a.GENERAL:  # "no subject"
            a.ensure_general()
        if not new or not m.exists(new):
            raise HTTPException(404, "no such subject")
        old = a.session.course
        if old == new:
            return {"moved": 0}
        a.session.course = new
        n = brain().retag_session(sid, old, new)
        if old:
            a.learner.move_session(sid, old, new)
        a.session.save(cfg.sessions_dir)
        return {"moved": n, "from": old, "to": new}

    @app.delete("/api/brain/node/{nid}")
    def brain_delete(nid: str):
        return {"ok": brain().delete_node(nid)}

    @app.get("/api/brain/pending")
    def brain_pending(course: str):
        return {"files": unimported_files(brain(), Materials(cfg.courses_dir), course)}

    @app.post("/api/brain/import")
    def brain_import(course: str = Form(...)):
        mats = Materials(cfg.courses_dir)
        if not mats.exists(course):
            raise HTTPException(404, "no such course")
        files = unimported_files(brain(), mats, course)
        if not files:
            return {"job": None, "files": []}
        jid = jobs.start(f"Import {course}", len(files))
        model = brain_llm()
        threading.Thread(target=import_files, args=(model, brain(), mats, course, files, jobs, jid), daemon=True).start()
        return {"job": jid, "files": files}

    @app.get("/api/brain/jobs")
    def brain_jobs():
        return jobs.list()

    # ------------------------------------------------------------------ Moodle
    from .moodle import MoodleSync, MoodleError, sso_launch_url, token_from_password, token_from_sso_link, upcoming_deadlines
    from .tools.learner import LearnerModel

    moodle_client = {"c": None}  # tests inject an httpx client pointed at a fake Moodle

    def moodle() -> MoodleSync:
        return MoodleSync(cfg, moodle_client["c"])

    app.state.moodle_client = moodle_client

    @app.get("/api/moodle")
    def moodle_status():
        st = moodle().status()
        st["sso_url"] = sso_launch_url(st["site"]) if st["site"] else ""
        return st

    @app.post("/api/moodle/connect")
    async def moodle_connect(request: Request):
        import asyncio

        body = await request.json()
        site = body.get("site") or ""

        def work():
            if body.get("token"):
                tok = body["token"].strip()
            elif body.get("sso"):
                pend = moodle().state.get("sso") or {}
                tok = token_from_sso_link(body["sso"], pend.get("site"), pend.get("passport"))
            elif body.get("username") and body.get("password"):  # used once to get a token; never stored
                import httpx

                tok = token_from_password(site, body["username"], body["password"], moodle_client["c"] or httpx.Client(timeout=30, follow_redirects=True))
            else:
                raise MoodleError("Give a username and password, a token, or the sign-in link.")
            return moodle().connect(site, tok)

        try:
            return await asyncio.to_thread(work)
        except MoodleError as e:
            raise HTTPException(400, str(e))
        except Exception as e:
            raise HTTPException(502, f"Couldn't reach {site}: {e}")

    @app.post("/api/moodle/sso/start")
    async def moodle_sso_start(request: Request):
        """One-click sign-in: remember a fresh passport, make sure moodlemobile:// links come back to us, open the login."""
        import secrets
        import sys as _sys

        from .moodle import install_url_handler, normalise_site

        body = await request.json()
        L = moodle()
        try:
            site = normalise_site(body.get("site") or L.state.get("site") or "")
        except MoodleError as e:
            raise HTTPException(400, str(e))
        passport = secrets.token_hex(8)
        L.state["sso"] = {"site": site, "passport": passport, "started": __import__("time").time()}
        L.save()
        handler = install_url_handler(_sys.executable, str(cfg.data_dir)) if body.get("install", True) else {"ok": False, "reason": "skipped"}
        return {"launch_url": sso_launch_url(site, passport), "handler": handler}

    @app.post("/api/moodle/sso-callback")
    async def moodle_sso_callback(request: Request):
        import asyncio

        if request.client and request.client.host not in ("127.0.0.1", "::1", "localhost", "testclient"):
            raise HTTPException(403, "local only")
        body = await request.json()
        L = moodle()
        pend = L.state.get("sso") or {}
        try:
            tok = token_from_sso_link(body.get("url", ""), pend.get("site"), pend.get("passport"))
            st = await asyncio.to_thread(L.connect, pend.get("site") or "", tok)
        except MoodleError as e:
            raise HTTPException(400, str(e))
        return st

    @app.delete("/api/moodle")
    def moodle_disconnect():
        moodle().disconnect()
        return {"ok": True}

    @app.get("/api/moodle/courses")
    async def moodle_courses():
        import asyncio

        L, mats = moodle(), Materials(cfg.courses_dir)
        try:
            cs = await asyncio.to_thread(lambda: L.api().courses())
        except MoodleError as e:
            raise HTTPException(400, str(e))
        mapping = L.state.get("mapping", {})
        for c in cs:
            c["mapped"] = mapping.get(str(c["id"]), "")
            c["suggest"] = mats.resolve(c["name"]) or mats.resolve(c["short"]) or ""
        return {"courses": cs, "uh_courses": mats.courses()}

    @app.put("/api/moodle/mapping")
    async def moodle_mapping(request: Request):
        body = await request.json()
        mats, L = Materials(cfg.courses_dir), moodle()
        mapping = {}
        for cid, v in (body.get("mapping") or {}).items():
            if not v:
                continue
            if v.startswith("new:"):  # create a UniHarness course named after the Moodle course
                v = mats.resolve(v[4:]) or mats.create(v[4:])
            mapping[cid] = v
        L.set_mapping(mapping)
        return L.status()

    def run_moodle_sync(jid: str):
        L, mats = moodle(), Materials(cfg.courses_dir)
        learner = LearnerModel.shared(cfg.learner_path)
        try:
            res = L.sync(mats, learner, progress=lambda i, n, name: jobs.update(jid, message=f"Moodle: {name}", done=i, total=n))
            new = sum(len(v) for v in res["files"].values())
            msg = f"Moodle: {new} new file(s), {res['deadlines']} deadline(s)" + (f", {len(res['errors'])} problem(s)" if res["errors"] else "")
            jobs.update(jid, message=msg)
            for slug in res["files"]:  # straight into memory
                files = unimported_files(brain(), mats, slug)
                if files:
                    jobs.update(jid, message=msg + f" · adding {slug} to memory")
                    import_files(brain_llm(), brain(), mats, slug, files)
            jobs.update(jid, status="done", message=msg)
        except MoodleError as e:
            jobs.update(jid, status="error", message=f"Moodle: {e}")
        except Exception as e:
            jobs.update(jid, status="error", message=f"Moodle sync failed: {e}")

    @app.post("/api/moodle/sync")
    def moodle_sync():
        if not moodle().connected:
            raise HTTPException(400, "Not connected to Moodle.")
        jid = jobs.start("Moodle sync", 1)
        threading.Thread(target=run_moodle_sync, args=(jid,), daemon=True).start()
        return {"job": jid}

    def moodle_auto():
        import time as _t

        _t.sleep(30)
        while True:
            L = moodle()
            if L.connected and not L.state.get("blocked") and L.state.get("mapping") and _t.time() - (L.state.get("last_sync") or 0) > 6 * 3600:
                run_moodle_sync(jobs.start("Moodle sync (auto)", 1))
            _t.sleep(15 * 60)

    if managed:
        threading.Thread(target=moodle_auto, daemon=True).start()

    # ------------------------------------------------------------------ 📱 phone buddy (Telegram)
    from .telegram import PhoneBuddy

    phone_lock = threading.Lock()

    def ask_from_phone(text: str) -> str:
        """Phone messages go to one long-running '📱 Phone' session, with the same memory as the app."""
        with phone_lock:
            P = phone["bot"]
            sid = P.state.get("session")
            a = None
            if sid:
                try:
                    a = get_agent(sid)
                except HTTPException:
                    a = None
            if a is None:
                a = Agent(cfg, llm(), brain_llm=brain_llm())
                a.session.title, a.session.channel = "📱 Phone", "phone"
                a.session.save(cfg.sessions_dir)
                agents[a.session.id] = a
                locks[a.session.id] = threading.Lock()
                P.state["session"] = a.session.id
                P.save()
            out, err = [], None
            for ev in a.send(text):
                if ev["type"] == "text":
                    out.append(ev["text"])
                elif ev["type"] == "error":
                    err = ev.get("message")
            return "".join(out).strip() or (f"⚠ {err}" if err else "(no answer)")

    phone = {"bot": PhoneBuddy(cfg, ask_from_phone)}
    app.state.phone = phone
    if managed and phone["bot"].configured:
        phone["bot"].start()

    @app.get("/api/phone")
    def phone_status():
        return phone["bot"].status()

    @app.post("/api/phone")
    async def phone_setup(request: Request):
        import asyncio

        body = await request.json()
        P = phone["bot"]
        try:
            if body.get("token"):
                P.stop.set()
                P = phone["bot"] = PhoneBuddy(cfg, ask_from_phone, client=P.c if not managed else None, api=P.api)
                await asyncio.to_thread(P.configure, body["token"], body.get("daily_time") or "19:00")
                if managed:
                    P.start()
            elif body.get("daily_time"):
                P.set_daily(body["daily_time"])
        except (RuntimeError, ValueError) as e:
            raise HTTPException(400, str(e))
        except Exception as e:
            raise HTTPException(502, f"Couldn't reach Telegram: {e}")
        return P.status()

    @app.delete("/api/phone")
    def phone_forget():
        phone["bot"].forget()
        return {"ok": True}

    @app.get("/api/deadlines")
    def deadlines(days: int = 21, course: str | None = None):
        return upcoming_deadlines(LearnerModel.shared(cfg.learner_path), days, course)

    # ------------------------------------------------------------------ agents
    from . import backends as B
    from .openai_compat import ENDPOINT_PRESETS

    @app.get("/api/agents")
    def get_agents():
        s = B.load_settings(cfg)
        return {
            "settings": s,
            "agents": [B.agent_status(cfg, k, s) for k in B.AGENTS],
            "endpoint_presets": ENDPOINT_PRESETS,
            "managed": managed,
        }

    @app.get("/api/usage")
    def get_usage(agent: str = ""):
        """How much of the plan is used, as the agent itself reports it (free). No limits: it can't say."""
        from . import usage

        kind = agent or B.load_settings(cfg)["agent"]
        if kind not in B.AGENTS:
            raise HTTPException(400, "unknown agent")
        return {"agent": B.AGENTS[kind]["label"], "limits": usage.plan_usage(kind)}

    @app.put("/api/agents")
    async def put_agents(request: Request):
        if not managed:
            raise HTTPException(400, "agent switching is disabled in this mode")
        body = await request.json()
        s = {**B.load_settings(cfg), **body}
        s["effort"] = s.get("effort") or ""
        if s["effort"] not in ("", *B.EFFORTS):
            return JSONResponse({"ok": False, "error": f"Unknown effort level {s['effort']!r}: use one of {', '.join(B.EFFORTS)}, or empty for the agent's default."}, status_code=400)
        if not isinstance(s.get("show_thinking"), bool):
            return JSONResponse({"ok": False, "error": "show_thinking must be true or false."}, status_code=400)
        try:
            new_llm = B.make_backend(cfg, s)
            new_brain = B.make_brain_backend(cfg, s) or new_llm
        except Exception as e:
            return JSONResponse({"ok": False, "error": str(e)}, status_code=400)
        B.save_settings(cfg, s)
        new_llm.agent_label = B.AGENTS[s["agent"]]["label"]
        llm_holder["llm"], llm_holder["brain"] = new_llm, new_brain
        backend_cache.clear()
        for a in agents.values():  # open sessions switch on their next message, unless you picked an agent for that one
            a.brain_llm = new_brain
            if a.session.agent:
                try:
                    a.llm = backend_for(a.session.agent)
                except Exception:
                    a.llm = new_llm
            else:
                a.llm = new_llm
        return {"ok": True}

    # ------------------------------------------------------------------ first-run setup
    from . import setup as S

    sign_ins = S.SignIns()

    def own_page(request: Request):
        """Another website open in the same browser must not be able to start a sign-in or change the setup."""
        origin = request.headers.get("origin")
        if origin and origin.split("://", 1)[-1] != request.headers.get("host"):
            raise HTTPException(403, "Only UniHarness itself can do this.")
        if not managed:
            raise HTTPException(400, "setup is disabled in this mode")

    @app.get("/api/setup")
    def setup_get():
        s = B.load_settings(cfg)
        return {"managed": managed, "done": not managed or S.setup_done(cfg), "agent": s["agent"],
                "agents": [B.agent_status(cfg, k, s) for k in ("claude-code", "codex", "gemini")] if managed else [],
                "current": B.agent_status(cfg, s["agent"], s) if managed else None,
                "profile": S.profile_form(load_profile(cfg.profile_path)), "data_dir": str(cfg.data_dir)}

    @app.get("/api/setup/login/{kind}")
    def setup_login_status(kind: str):
        if kind not in ("claude-code", "codex"):
            raise HTTPException(404, "unknown agent")
        return {**sign_ins.status(kind), "agent": B.agent_status(cfg, kind)}

    @app.post("/api/setup/login/{kind}")
    def setup_login(kind: str, request: Request):
        own_page(request)
        try:
            return sign_ins.start(kind)
        except (RuntimeError, OSError) as e:
            raise HTTPException(400, str(e))

    @app.post("/api/setup/login/{kind}/code")
    async def setup_login_code(kind: str, request: Request):
        own_page(request)
        try:
            sign_ins.code(kind, str((await request.json()).get("code", "")))
        except RuntimeError as e:
            raise HTTPException(400, str(e))
        return {"ok": True}

    @app.delete("/api/setup/login/{kind}")
    def setup_login_cancel(kind: str, request: Request):
        own_page(request)
        sign_ins.cancel(kind)
        return {"ok": True}

    @app.post("/api/setup/test")
    def setup_test(request: Request):
        """One tiny message to the current agent, for agents that can't tell us whether they're signed in."""
        own_page(request)
        try:
            reply = llm().complete("Reply with the single word: ready", 20)
        except Exception as e:
            return {"ok": False, "error": str(e)[:300]}
        return {"ok": bool(reply), "error": "" if reply else "It didn't answer. Check that it's signed in, then try again."}

    @app.post("/api/setup/interview")
    def setup_interview(request: Request, body: dict):
        """The short chat that helps you say how you like to learn, with the agent you connected."""
        own_page(request)
        messages = body.get("messages")
        try:
            return S.interview(llm(), messages if isinstance(messages, list) else [], body)
        except Exception as e:
            raise HTTPException(400, str(e)[:300] or "The AI didn't answer. Try again.")

    @app.put("/api/setup/profile")
    async def setup_profile(request: Request):
        own_page(request)
        form = await request.json()
        import yaml

        load_profile(cfg.profile_path)
        try:
            text = S.update_profile(cfg.profile_path.read_text(encoding="utf-8"), form)
        except yaml.YAMLError:
            raise HTTPException(400, "profile.yaml has a syntax error. Fix it in the advanced editor first.")
        cfg.profile_path.write_text(text, encoding="utf-8")
        return {"ok": True}

    @app.post("/api/setup/done")
    def setup_finish(request: Request):
        own_page(request)
        S.finish_setup(cfg)
        return {"ok": True}

    from .backup import register as register_backup

    register_backup(app, cfg, managed=managed, own_page=own_page)

    @app.post("/api/sessions/{sid}/agent")
    async def session_agent(sid: str, request: Request):
        """Change the agent for this conversation only. The new agent gets the whole conversation so far."""
        if not managed:
            raise HTTPException(400, "agent switching is disabled in this mode")
        body = await request.json()
        kind = body.get("agent") or None
        if kind and kind not in B.AGENTS:
            raise HTTPException(400, "unknown agent")
        a = get_agent(sid)
        lk = locks[sid]
        if not lk.acquire(blocking=False):
            raise HTTPException(409, "Wait for the current reply to finish, then switch.")
        try:
            try:
                new = backend_for(kind)
            except Exception as e:
                return JSONResponse({"ok": False, "error": str(e)}, status_code=400)
            old_label = getattr(a.llm, "agent_label", None)
            a.session.agent, a.llm = kind, new
            label = getattr(new, "agent_label", None) or (B.AGENTS[kind]["label"] if kind else "default")
            log, n = a.session.agent_log, len(a.session.messages)
            if log and log[-1]["at"] == n:  # switched again before anyone spoke: one divider, from the original agent
                old_label = log.pop().get("from", old_label)
            if a.session.messages and label != old_label:
                log.append({"at": n, "agent": label, "from": old_label})
            a.session.save(cfg.sessions_dir)
        finally:
            lk.release()
        return payload(a)

    @app.post("/api/sessions/{sid}/model")
    async def session_model(sid: str, request: Request):
        """Pick the model and/or effort level for this conversation only. A key left out stays as it is;
        null or "" goes back to the default (global setting, then the agent's own)."""
        body = await request.json()
        if not isinstance(body, dict):
            raise HTTPException(400, "send a JSON object")
        a = get_agent(sid)
        model, effort = body.get("model"), body.get("effort")
        if "model" in body and model not in (None, "") and not B.valid_model(model):
            raise HTTPException(400, "A model name is 1–80 characters of letters, digits and . _ : / @ + -")
        if "effort" in body and effort not in (None, ""):
            kind = B.backend_kind(a.llm) or a.session.agent or B.load_settings(cfg)["agent"]
            allowed = B.AGENT_EFFORTS.get(kind, B.EFFORTS)
            if effort not in allowed:
                label = B.AGENTS.get(kind, {}).get("label", kind)
                raise HTTPException(400, f"{label} doesn't take effort {effort!r}" + (f": use one of {', '.join(allowed)}." if allowed else " (it has no effort setting)."))
        lk = locks[sid]
        if not lk.acquire(blocking=False):
            raise HTTPException(409, "Wait for the current reply to finish, then change it.")
        try:
            if "model" in body:
                a.session.model = model or None
            if "effort" in body:
                a.session.effort = effort or None
            a.session.save(cfg.sessions_dir)
        finally:
            lk.release()
        return payload(a)

    from .library import register as register_library

    register_library(app, cfg, agents=agents, locks=locks, brain=brain, learner=lambda: LearnerModel.shared(cfg.learner_path),
                     materials=lambda: Materials(cfg.courses_dir), memory=memory, jobs=jobs, brain_llm=brain_llm, backends_status=get_agents)

    @app.get("/library.js")
    def library_js():
        return FileResponse(WEB / "library.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    @app.get("/i18n.js")
    def i18n_js():
        return FileResponse(WEB / "i18n.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    @app.get("/voice.js")
    def voice_js():
        return FileResponse(WEB / "voice.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    @app.get("/coursemap.js")
    def coursemap_js():
        return FileResponse(WEB / "coursemap.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    @app.get("/hubmap.js")
    def hubmap_js():
        return FileResponse(WEB / "hubmap.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    @app.get("/setup.js")
    def setup_js():
        return FileResponse(WEB / "setup.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    @app.get("/api/skills")
    def skills():
        from .skills import load_skills

        return [
            {"name": s.name, "command": s.command, "description": s.description, "blurb": s.blurb, "source": s.source}
            for s in load_skills(cfg.builtin_skills_dir, cfg.user_skills_dir).values()
        ]

    @app.get("/api/profile", response_class=PlainTextResponse)
    def get_profile():
        load_profile(cfg.profile_path)
        return cfg.profile_path.read_text(encoding="utf-8")

    @app.put("/api/profile")
    def put_profile(text: str = Form(...)):
        import yaml

        try:
            yaml.safe_load(text)
        except yaml.YAMLError as e:
            return JSONResponse({"ok": False, "error": str(e)}, status_code=400)
        cfg.profile_path.write_text(text, encoding="utf-8")
        return {"ok": True}

    return app
