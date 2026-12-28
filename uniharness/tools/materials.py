"""Courses and their materials.

    data/courses/<course>/
        course.yaml        name, lecturer, kind (language / engineering / other), anything else
        conventions.md     the lecturer's notation & sign conventions (always in the agent's context)
        materials/         lecture PDFs, slides, homework, photos of the board, .md/.txt notes
        notes/             notes and cheat sheets the agent writes for you

Search works per page, by words and (once its model is downloaded) by meaning: see docindex.py.
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

from ..levels import COURSE_KINDS
from ..store import read_json, safe_join, slugify, write_json
from . import Tool, ToolContext, ToolResult, obj

TEXT_EXT = {".md", ".txt", ".tex", ".py", ".m", ".csv"}
IMAGE_EXT = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif"}
CHUNK_CHARS = 1500

HEB = re.compile(r"[\u0590-\u05FF]")
FINALS, NONFINAL = set("ךםןףץ"), set("כמנפצ")


def _reversed_line(line: str) -> bool:
    """Correct Hebrew ends words with final forms (ך ם ן ף ץ) and starts them with regular ones (כ מ נ פ צ).
    Text stored in visual (reversed) order shows the opposite."""
    words = [w for w in re.findall(r"[\u0590-\u05FF]+", line) if len(w) > 1]
    backwards = sum(w[0] in FINALS for w in words) + sum(w[-1] in NONFINAL for w in words)
    forwards = sum(w[-1] in FINALS for w in words) + sum(w[0] in NONFINAL for w in words)
    return backwards > forwards


def _unvisual(line: str) -> str:
    """Reverse a visually-ordered line, keeping numbers and Latin runs (formulas, English terms) readable."""
    rev = line[::-1]
    rev = re.sub(r"[A-Za-z0-9][A-Za-z0-9 .,=+\-*/^_()%]*[A-Za-z0-9)%]|[A-Za-z0-9]", lambda m: m.group(0)[::-1], rev)
    swap = str.maketrans("()[]{}<>", ")(][}{><")
    return rev.translate(swap)


def fix_hebrew(text: str) -> str:
    if not HEB.search(text):
        return text
    lines = text.split("\n")
    bad = sum(_reversed_line(ln) for ln in lines if HEB.search(ln))
    total = sum(1 for ln in lines if HEB.search(ln))
    if total and bad / total >= 0.5:  # the PDF stores this page backwards: flip its Hebrew lines
        return "\n".join(_unvisual(ln) if HEB.search(ln) else ln for ln in lines)
    return text


def extract_pages(path: Path) -> list[str]:
    """Return text per page (PDF) or per chunk (text files). Images have no text."""
    suf = path.suffix.lower()
    if suf == ".pdf":
        from pypdf import PdfReader

        try:
            reader = PdfReader(str(path))
            return [fix_hebrew(p.extract_text() or "") for p in reader.pages]
        except Exception as e:  # scanned/odd PDFs: still listable, just not searchable
            return [f"[could not extract text: {e}]"]
    if suf in TEXT_EXT:
        text = path.read_text(encoding="utf-8", errors="replace")
        return [text[i : i + CHUNK_CHARS] for i in range(0, max(len(text), 1), CHUNK_CHARS)]
    return []


class Materials:
    def __init__(self, courses_dir: Path):
        self.root = courses_dir
        self.root.mkdir(parents=True, exist_ok=True)

    # --- courses ---------------------------------------------------------
    def courses(self) -> list[dict]:
        out = []
        for d in sorted(p for p in self.root.iterdir() if p.is_dir()):
            meta = self.meta(d.name)
            out.append({"slug": d.name, "name": meta.get("name", d.name), "files": len(self.files(d.name))})
        return out

    def create(self, name: str, lecturer: str = "", conventions: str = "") -> str:
        slug = slugify(name)
        d = self.root / slug
        (d / "materials").mkdir(parents=True, exist_ok=True)
        (d / "notes").mkdir(exist_ok=True)
        if not (d / "course.yaml").exists():
            (d / "course.yaml").write_text(yaml.safe_dump({"name": name, "lecturer": lecturer}, allow_unicode=True))
        conv = d / "conventions.md"
        if not conv.exists():
            conv.write_text(
                conventions
                or (
                    f"# {name}: lecturer's conventions\n\n"
                    "Write down how THIS course does things, as you notice them. The tutor always follows this file.\n"
                    "Examples:\n"
                    "- Nyquist D-contour is traversed counterclockwise\n"
                    "- Vectors are bold lowercase; matrices bold uppercase\n"
                    "- Answers must cite the relevant statute section\n"
                    "- Use IUPAC names, not common names\n"
                ),
                encoding="utf-8",
            )
        return slug

    def exists(self, slug: str | None) -> bool:
        return bool(slug) and (self.root / slug).is_dir()

    def resolve(self, name_or_slug: str) -> str | None:
        """Accept 'dsp', 'DSP 1', or a slug; return the slug if a course matches."""
        if not name_or_slug:
            return None
        s = slugify(name_or_slug)
        if (self.root / s).is_dir():
            return s
        for c in self.courses():
            if s in c["slug"] or s in slugify(c["name"]):
                return c["slug"]
        return None

    def meta(self, slug: str) -> dict:
        p = self.root / slug / "course.yaml"
        try:
            m = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
            return {**m, "name": "No subject"} if slug == "general" else m
        except Exception:
            return {}

    def kind(self, slug: str | None) -> str | None:
        """language, engineering or other: which proof shows that a concept is mastered (levels.py). None: not set yet."""
        k = self.meta(slug).get("kind") if slug else None
        return k if k in COURSE_KINDS else None

    def set_kind(self, slug: str, kind: str) -> None:
        if kind not in COURSE_KINDS:
            raise ValueError(f"kind must be one of {COURSE_KINDS}")
        p = self.root / slug / "course.yaml"
        m = yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else None
        p.write_text(yaml.safe_dump({**(m or {"name": slug}), "kind": kind}, allow_unicode=True), encoding="utf-8")

    def conventions(self, slug: str) -> str:
        p = self.root / slug / "conventions.md"
        return p.read_text(encoding="utf-8") if p.exists() else ""

    # --- Hebrew ↔ English glossary -----------------------------------------
    def glossary(self, slug: str) -> list[dict]:
        import json

        p = self.root / slug / "glossary.json"
        try:
            return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []
        except ValueError:
            return []

    def add_terms(self, slug: str, terms: list[dict]) -> tuple[int, list[dict]]:
        import json

        g = self.glossary(slug)
        have = {t["en"].lower(): t for t in g}
        added = 0
        for t in terms:
            he, en = str(t.get("he", "")).strip(), str(t.get("en", "")).strip()
            if not he or not en:
                continue
            if en.lower() in have:
                have[en.lower()].update({"he": he, **({"note": t["note"]} if t.get("note") else {})})
            else:
                item = {"he": he, "en": en, **({"note": str(t["note"])[:200]} if t.get("note") else {})}
                g.append(item)
                have[en.lower()] = item
                added += 1
        (self.root / slug).mkdir(parents=True, exist_ok=True)
        (self.root / slug / "glossary.json").write_text(json.dumps(g, ensure_ascii=False, indent=1), encoding="utf-8")
        return added, g

    def remove_term(self, slug: str, en: str) -> list[dict]:
        import json

        g = [t for t in self.glossary(slug) if t["en"].lower() != en.lower()]
        (self.root / slug / "glossary.json").write_text(json.dumps(g, ensure_ascii=False, indent=1), encoding="utf-8")
        return g

    def files(self, slug: str) -> list[str]:
        d = self.root / slug
        out = []
        for sub in ("materials", "notes"):
            base = d / sub
            if base.exists():
                out += [str(p.relative_to(d)) for p in sorted(base.rglob("*")) if p.is_file() and not p.name.startswith(".")]
        return out

    # --- index & search (see docindex.py) ---------------------------------
    @property
    def index(self):
        from ..docindex import DocIndex

        return DocIndex.of(self.root.parent)

    def chat_files(self, slug: str | None, session=None) -> list[dict]:
        """Files attached in chats that this subject's sessions may use: this conversation's own (and those of the lesson it
        branched from), then the ones from the subject's other chats."""
        base = self.root.parent / "sessions"
        rows = read_json(base / "_index.json", {})
        ids = []
        if session is not None:
            rows[session.id] = {**rows.get(session.id, {}), "uploads": session.attached(), "parent": session.parent}
            sid = session.id
            while sid and sid not in ids:
                ids.append(sid)
                sid = rows.get(sid, {}).get("parent")
        if slug and slug != "general":
            ids += [k for k, r in rows.items() if r.get("course") == slug and k not in ids]
        out = []
        for sid in ids:
            for name in rows.get(sid, {}).get("uploads") or []:
                p = base / f"{sid}_files" / Path(name).name
                if p.is_file():
                    out.append({"path": p, "file": f"chat/{sid}/{p.name}", "course": slug})
        return out

    def all_files(self, slug: str | None, session=None) -> list[dict]:
        """Everything searchable from a session: the subject's files first, then files attached in chats."""
        slugs = [slug] if slug else [c["slug"] for c in self.courses()]
        own = [{"path": self.root / s / rel, "file": rel, "course": s} for s in slugs if self.exists(s) for rel in self.files(s)]
        return own + self.chat_files(slug, session)

    def search(self, query: str, slug: str | None = None, k: int = 5, session=None) -> list[dict]:
        return self.index.search(self.index.chunks(self.all_files(slug, session)), query, k)

    def prepare_all(self) -> None:
        """At startup: get every subject's files ready for search, in the background. Only new files take any time."""
        import threading

        def run():
            for c in self.courses():
                try:
                    chunks = self.index.chunks(self.all_files(c["slug"]))
                    if self.index.missing(chunks) and self.index.embedder.ready():
                        self.index.embed(chunks)
                except Exception as e:  # never in the way of the app
                    print(f"Search index ({c['slug']}): {e}")

        threading.Thread(target=run, daemon=True).start()

    def prepare(self, slug: str | None, session=None) -> None:
        """Get new files ready for search in the background, so the first question doesn't wait for them."""
        import threading

        threading.Thread(target=lambda: self.index.embed_soon(self.index.chunks(self.all_files(slug, session))), daemon=True).start()

    def read(self, slug: str | None, rel: str, pages: str | None = None, look: bool = False, session=None) -> tuple[str, list]:
        """Return (text, image_blocks). look: also the pages themselves as pictures (at most 4)."""
        if rel.startswith("chat/"):
            p = next((f["path"] for f in self.chat_files(slug, session) if f["file"] == rel), None)
        else:
            p = safe_join(self.root / slug, rel) if slug else None
        if not p or not p.exists():
            raise FileNotFoundError(rel)
        suf = p.suffix.lower()
        if suf in IMAGE_EXT:
            from ..images import for_model

            data, mime = for_model(p.read_bytes(), IMAGE_EXT[suf])
            return f"Image {rel}:", [{"type": "image", "source": {"type": "base64", "media_type": mime, "data": data}}]
        e = self.index.entry(p)
        all_pages, shown = e["pages"], self.index.described(e["sha"])
        sel = parse_pages(pages, len(all_pages))
        parts = [f"--- {rel} p.{i} ---\n{all_pages[i - 1]}" + (f"\n[What the page shows] {shown[str(i)]}" if str(i) in shown else "") for i in sel]
        text = "\n\n".join(parts)
        if len(text) > 30000:
            text = text[:30000] + "\n[truncated — request fewer pages]"
        images = []
        if look and suf == ".pdf":
            from ..docindex import page_images

            images = page_images(p, sel[:4])
            text += f"\n\n(Pictures of p.{', '.join(map(str, sel[:4]))} follow.)"
        return f"{rel}: {len(all_pages)} page(s)/chunk(s), showing {pages or 'first 8'}\n\n{text}", images


def parse_pages(spec: str | None, total: int) -> list[int]:
    if total == 0:
        return []
    if not spec:
        return list(range(1, min(total, 8) + 1))
    out: list[int] = []
    for part in str(spec).split(","):
        part = part.strip()
        if "-" in part:
            a, b = part.split("-", 1)
            out += list(range(max(1, int(a)), min(total, int(b)) + 1))
        elif part.isdigit():
            if 1 <= int(part) <= total:
                out.append(int(part))
    return out[:40]


# --- tool functions ----------------------------------------------------------

def _course_or_active(args: dict, ctx: ToolContext) -> str | None:
    c = args.get("course")
    return ctx.materials.resolve(c) if c else ctx.session.course


def t_list_courses(args, ctx: ToolContext) -> ToolResult:
    cs = ctx.materials.courses()
    if not cs:
        return ToolResult("No courses yet. Use create_course.", summary="no courses")
    lines = []
    for c in cs:
        lines.append(f"## {c['name']} (slug: {c['slug']})")
        for f in ctx.materials.files(c["slug"])[:60]:
            lines.append(f"- {f}")
    return ToolResult("\n".join(lines), summary=f"{len(cs)} course(s)")


def t_create_course(args, ctx: ToolContext) -> ToolResult:
    slug = ctx.materials.create(args["name"], args.get("lecturer", ""), args.get("conventions", ""))
    if ctx.cfg.course_locked() and ctx.session.course:
        return ToolResult(f"Created course '{slug}', but the learner locked this session's course ({ctx.session.course}), so it "
                          "was NOT made active. Tell them it exists; they can switch to it from the course menu.",
                          summary=f"{slug} created", state_changed=True)
    ctx.session.course = slug
    return ToolResult(
        f"Created course '{slug}' and made it active. Materials go in data/courses/{slug}/materials/.",
        summary=slug,
        state_changed=True,
    )


def t_search(args, ctx: ToolContext) -> ToolResult:
    course = _course_or_active(args, ctx)
    hits = ctx.materials.search(args["query"], course, int(args.get("k", 5)), session=ctx.session)
    if not hits:
        return ToolResult("No matches in course materials.", summary="no matches")
    out = []
    for h in hits:
        snippet = " ".join(h["text"].split())[:900]
        out.append(f"[{h['course']}/{h['file']} p.{h['page']} score {h['score']}]\n{snippet}")
    if course and course != "general":
        from ..links import Connections, describe

        try:
            more = describe(Connections(ctx.materials).of([(course, h["file"], h["page"]) for h in hits]))
        except Exception as e:  # the search result is what matters
            print(f"Connections: {e}")
            more = ""
        if more:
            out.append(more)
    return ToolResult("\n\n".join(out), summary=f"{len(hits)} match(es)")


def t_read(args, ctx: ToolContext) -> ToolResult:
    course = _course_or_active(args, ctx)
    if not course and not str(args["file"]).startswith("chat/"):
        return ToolResult("Which course? Pass `course`.", is_error=True)
    try:
        text, images = ctx.materials.read(course, args["file"], args.get("pages"), bool(args.get("look")), ctx.session)
    except (FileNotFoundError, ValueError) as e:
        return ToolResult(f"Can't read: {e}. Use list_courses to see files.", is_error=True)
    return ToolResult([{"type": "text", "text": text}, *images] if images else text, summary=args["file"])


def t_save_connection(args, ctx: ToolContext) -> ToolResult:
    from ..links import Connections

    course = _course_or_active(args, ctx)
    if not course:
        return ToolResult("No active course.", is_error=True)
    related = bool(args["related"])
    try:
        Connections(ctx.materials).decide((course, args["file"], int(args["page"])), (args["other_course"], args["other_file"], int(args["other_page"])),
                                          related, str(args.get("same") or ""), str(args.get("different") or ""))
    except ValueError as e:
        return ToolResult(str(e), is_error=True)
    return ToolResult("Saved." if related else "Removed: it won't be suggested again.", summary="connected" if related else "not related")


def t_save_note(args, ctx: ToolContext) -> ToolResult:
    course = _course_or_active(args, ctx)
    if not course:
        return ToolResult("No active course to save into.", is_error=True)
    name = slugify(args["title"]) + ".md"
    p = ctx.materials.root / course / "notes" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(f"# {args['title']}\n\n{args['markdown']}\n", encoding="utf-8")
    return ToolResult(f"Saved notes/{name} in {course}.", summary=f"saved {name}")


def t_add_convention(args, ctx: ToolContext) -> ToolResult:
    course = _course_or_active(args, ctx)
    if not course:
        return ToolResult("No active course.", is_error=True)
    p = ctx.materials.root / course / "conventions.md"
    with p.open("a", encoding="utf-8") as f:
        f.write(f"\n- {args['convention'].strip()}\n")
    return ToolResult("Convention recorded; it will be in context from now on.", summary="convention saved", state_changed=True)


def t_glossary(args, ctx: ToolContext) -> ToolResult:
    slug = args.get("course") or ctx.session.course
    if not slug:
        return ToolResult("No active course.", is_error=True)
    added, g = ctx.materials.add_terms(slug, args.get("terms") or [])
    return ToolResult(f"Glossary for {slug}: +{added} term(s), {len(g)} in total. Use these exact Hebrew terms from now on.",
                      summary=f"+{added} terms", state_changed=True)


TOOLS = [
    Tool(
        "glossary_add",
        "Add Hebrew ↔ English term pairs to the course glossary (e.g. {he: 'התנגדות', en: 'resistance'}), so Hebrew lectures "
        "and English textbooks line up. Add terms when the lecturer's Hebrew word differs from the textbook's English, or "
        "when the learner asks what something is called. Optional note (e.g. 'the lecturer says מוליכות for G').",
        obj({"terms": {"type": "array", "items": {"type": "object", "properties": {"he": {"type": "string"}, "en": {"type": "string"},
                                                                                  "note": {"type": "string"}}, "required": ["he", "en"]}},
             "course": {"type": "string"}}, ["terms"]),
        t_glossary,
        label="Glossary",
    ),
    Tool("list_courses", "List the learner's courses and every file in them.", obj({}), t_list_courses, label="Looking at your courses"),
    Tool(
        "create_course",
        "Create a new course folder (and make it the active course). Ask the learner for the lecturer's conventions when relevant.",
        obj(
            {
                "name": {"type": "string"},
                "lecturer": {"type": "string"},
                "conventions": {"type": "string", "description": "Optional initial conventions.md content"},
            },
            ["name"],
        ),
        t_create_course,
        label="Creating course",
    ),
    Tool(
        "search_materials",
        "Search the subject's files, saved notes and files attached in chats. Returns the best pages (file + page). "
        "Search before explaining a topic so you teach it the way their material does, and read only the pages you need: "
        "never go through whole files. Any language works; if the results look off, try again in the files' own language or terms.",
        obj(
            {
                "query": {"type": "string"},
                "course": {"type": "string", "description": "Defaults to the active course; omit to search all if none active."},
                "k": {"type": "integer", "default": 5},
            },
            ["query"],
        ),
        t_search,
        label="Searching your materials",
    ),
    Tool(
        "read_material",
        "Read pages of a file. PDFs by page ('3-5', '1,4'); images (photos of homework, board, slides) are shown to you. "
        "look: true also shows you the PDF pages as pictures (up to 4), for figures and equations the text misses.",
        obj(
            {
                "file": {"type": "string", "description": "Path as listed by list_courses or search_materials, e.g. materials/lecture3.pdf or chat/<id>/notes.pdf"},
                "pages": {"type": "string"},
                "look": {"type": "boolean"},
                "course": {"type": "string"},
            },
            ["file"],
        ),
        t_read,
        label="Reading",
    ),
    Tool(
        "save_connection",
        "Record how a page of this subject relates to a page of another subject, after reading both: what is the same, and what is "
        "different (the same tool is often used differently). related: false removes a wrong suggestion for good. It never changes "
        "what the learner is marked as knowing.",
        obj(
            {
                "file": {"type": "string"},
                "page": {"type": "integer"},
                "other_course": {"type": "string"},
                "other_file": {"type": "string"},
                "other_page": {"type": "integer"},
                "related": {"type": "boolean"},
                "same": {"type": "string", "description": "The shared idea, one or two sentences"},
                "different": {"type": "string", "description": "What changes between the two subjects, one or two sentences"},
                "course": {"type": "string", "description": "Defaults to the active course"},
            },
            ["file", "page", "other_course", "other_file", "other_page", "related"],
        ),
        t_save_connection,
        label="Connecting subjects",
    ),
    Tool(
        "save_note",
        "Save a Markdown note into the course's notes/ (summaries, cheat sheets, worked examples, exam plans). "
        "Use LaTeX for math. Overwrites a note with the same title.",
        obj({"title": {"type": "string"}, "markdown": {"type": "string"}, "course": {"type": "string"}}, ["title", "markdown"]),
        t_save_note,
        label="Saving note",
    ),
    Tool(
        "add_convention",
        "Record one of the lecturer's notation/sign conventions in the course's conventions.md (always in your context). "
        "Use when the learner corrects your notation or a material shows a convention that differs from the textbook.",
        obj({"convention": {"type": "string"}, "course": {"type": "string"}}, ["convention"]),
        t_add_convention,
        label="Recording convention",
    ),
]
