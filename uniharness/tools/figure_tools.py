"""Figure workspace: the tools behind the /anatomy mode (isometric figures built with the Anatomy kit).

The tutor has no shell, so a folder skill's working loop (read a reference, write a Node build script, run it and its
checks, look at the screenshots) runs through these tools instead. Each session gets a workspace whose root mirrors the
skill's folder: kit/, scripts/ and references/ are linked in read-only, examples/ is copied (a build writes its page beside
its script), and the tutor's own files go under figures/. So every path and command in the skill's instructions works as written.

run_node runs arbitrary JavaScript, with the same trust as run_python: code the tutor wrote, on the learner's machine.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from . import Tool, ToolContext, ToolResult, obj

SKILL = "anatomy"
LINKED = ("kit", "scripts", "references")  # the skill's own files, shared read-only
COPIED = ("examples",)  # an example's build writes its page next to itself, so each session gets its own copy
WRITABLE = "figures"
READ_CHUNK = 60_000  # characters per figure_read call
MAX_OUT = 8000
MAX_IMAGES_TO_MODEL = 3
NODE_TIMEOUT = 170  # seconds; under Codex's 180 s MCP tool limit
MIN_NODE = (20, 10)
MAX_PAGE = 8_000_000  # a built page with an inlined kit and a dense drawing runs to a few MB


def skill_dir(ctx: ToolContext) -> Path | None:
    s = ctx.skills.get(SKILL)
    return s.dir if s else None


def workspace(ctx: ToolContext) -> Path:
    """The session's figure workspace, with the skill's folders linked in (copied where links aren't allowed)."""
    src = skill_dir(ctx)
    if src is None:
        raise RuntimeError("The anatomy skill's folder wasn't found, so there is no kit to build with.")
    root = ctx.cfg.sessions_dir / f"{ctx.session.id}_files" / "anatomy"
    (root / WRITABLE).mkdir(parents=True, exist_ok=True)
    for name in (*LINKED, *COPIED):
        target, link = src / name, root / name
        if link.exists() or link.is_symlink() or not target.exists():
            continue
        try:
            if name in COPIED:
                raise OSError
            link.symlink_to(target, target_is_directory=True)
        except OSError:  # copied by design, or Windows without developer mode: a copy works the same, it's just bigger
            shutil.copytree(target, link, ignore=shutil.ignore_patterns("*.html", "*.pdf", "*.png"))
    return root


def _rel(root: Path, rel: str) -> Path:
    """A workspace path from a model-supplied relative one. Normalised without following links, so the linked skill
    folders stay reachable, while '..' and absolute paths are refused."""
    rel = (rel or "").replace("\\", "/").strip()
    if rel.startswith("/") or re.match(r"^[A-Za-z]:", rel):
        raise ValueError("Use a path relative to the workspace, like figures/lock/build.mjs.")
    parts = [p for p in rel.split("/") if p not in ("", ".")]
    if ".." in parts:
        raise ValueError("Paths can't go above the workspace ('..').")
    return root.joinpath(*parts) if parts else root


def _writable(root: Path, rel: str) -> Path:
    p = _rel(root, rel)
    parts = p.relative_to(root).parts
    if len(parts) < 2 or parts[0] != WRITABLE:
        raise ValueError(f"You can only write under {WRITABLE}/ (for example {WRITABLE}/lock/build.mjs); the skill's own files are read-only.")
    return p


def _err(e: Exception, what: str) -> ToolResult:
    return ToolResult(str(e), is_error=True, summary=what)


# --------------------------------------------------------------------------- read / write / edit
def t_read(args, ctx: ToolContext) -> ToolResult:
    try:
        root = workspace(ctx)
        p = _rel(root, args.get("path", ""))
    except (ValueError, RuntimeError) as e:
        return _err(e, "bad path")
    if p.is_dir():
        rows = []
        for c in sorted(p.iterdir()):
            if c.name.startswith("."):
                continue
            rows.append(f"{c.name}/" if c.is_dir() else f"{c.name}  ({c.stat().st_size:,} bytes)")
        return ToolResult("\n".join(rows) or "(empty folder)", summary=f"listed {p.relative_to(root).as_posix() or '.'}")
    if not p.is_file():
        return ToolResult(f"No such file: {args.get('path')}. List a folder (e.g. path 'references') to see what's there.", is_error=True, summary="not found")
    if p.suffix.lower() in (".png", ".pdf", ".webp", ".jpg"):
        return ToolResult("That's a binary file. PNGs come back to you from run_node; show a page or PDF with figure_show.", is_error=True, summary="binary")
    text = p.read_text(encoding="utf-8", errors="replace")
    off = max(0, int(args.get("offset") or 0))
    chunk = text[off:off + READ_CHUNK]
    more = off + len(chunk) < len(text)
    tail = f"\n\n[characters {off:,}–{off + len(chunk):,} of {len(text):,}; read on with offset {off + len(chunk)}]" if more or off else ""
    return ToolResult(chunk + tail, summary=f"read {p.relative_to(root).as_posix()}")


def t_write(args, ctx: ToolContext) -> ToolResult:
    try:
        root = workspace(ctx)
        p = _writable(root, args.get("path", ""))
    except (ValueError, RuntimeError) as e:
        return _err(e, "bad path")
    p.parent.mkdir(parents=True, exist_ok=True)
    content = args.get("content", "")
    p.write_text(content, encoding="utf-8")
    return ToolResult(f"Wrote {p.relative_to(root).as_posix()} ({len(content):,} characters).", summary=f"wrote {p.name}")


def t_edit(args, ctx: ToolContext) -> ToolResult:
    try:
        root = workspace(ctx)
        p = _writable(root, args.get("path", ""))
    except (ValueError, RuntimeError) as e:
        return _err(e, "bad path")
    if not p.is_file():
        return ToolResult(f"No such file: {args.get('path')}. Create it with figure_write.", is_error=True, summary="not found")
    text, old, new = p.read_text(encoding="utf-8"), args.get("old_text", ""), args.get("new_text", "")
    n = text.count(old) if old else 0
    if n != 1:
        why = "doesn't occur" if n == 0 else f"occurs {n} times; include more of the surrounding text"
        return ToolResult(f"old_text {why} in {p.name}. Nothing changed.", is_error=True, summary="no match" if n == 0 else "ambiguous")
    p.write_text(text.replace(old, new, 1), encoding="utf-8")
    return ToolResult(f"Edited {p.relative_to(root).as_posix()}.", summary=f"edited {p.name}")


# --------------------------------------------------------------------------- run
def node_binary() -> tuple[str | None, str]:
    exe = shutil.which("node")
    if not exe:
        return None, "Node.js isn't installed, so figures can't be built. Install Node 20.10 or later (https://nodejs.org) and restart UniHarness."
    try:
        v = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=10).stdout.strip().lstrip("v")
        major, minor = (int(x) for x in v.split(".")[:2])
    except Exception:
        return exe, ""
    if (major, minor) < MIN_NODE:
        return None, f"Node {v} is too old for the Anatomy kit; it needs 20.10 or later."
    return exe, ""


def _pngs(root: Path) -> dict[Path, float]:
    d = root / WRITABLE
    return {p: p.stat().st_mtime for p in d.rglob("*.png")} if d.exists() else {}


def t_run_node(args, ctx: ToolContext) -> ToolResult:
    argv = args.get("args") or []
    if isinstance(argv, str):
        argv = argv.split()
    if not argv:
        return ToolResult("Give the script and its arguments, e.g. [\"figures/lock/build.mjs\", \"--audit\"].", is_error=True, summary="no args")
    exe, why = node_binary()
    if not exe:
        return ToolResult(why, is_error=True, summary="no node")
    try:
        root = workspace(ctx)
        _rel(root, argv[0])  # the script itself must be inside the workspace
    except (ValueError, RuntimeError) as e:
        return _err(e, "bad path")
    timeout = min(int(args.get("timeout") or NODE_TIMEOUT), NODE_TIMEOUT)
    before = _pngs(root)
    env = dict(os.environ)
    t0 = time.time()
    try:
        proc = subprocess.run([exe, *map(str, argv)], cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              env=env, timeout=timeout)
        out, err, rc = proc.stdout, proc.stderr, proc.returncode
    except subprocess.TimeoutExpired as e:
        out = (e.stdout or b"").decode("utf-8", "replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
        return ToolResult(f"Stopped after {timeout}s.\n{out[-3000:]}\nRun a quicker check (fewer frames, --quick, one pose) instead.",
                          is_error=True, summary="timed out")
    took = time.time() - t0
    after = _pngs(root)
    new = sorted((p for p, m in after.items() if before.get(p) != m), key=lambda p: after[p])

    text = out[-MAX_OUT:] if len(out) > MAX_OUT else out
    if err.strip():
        text += "\n[stderr]\n" + err[-3000:]
    text = text.strip() or "(ran OK, no output)"
    text += f"\n[exit {rc}, {took:.1f}s]"
    if new:
        text += f"\n[{len(new)} PNG(s) written: " + ", ".join(p.relative_to(root).as_posix() for p in new[:12]) + (" …" if len(new) > 12 else "") + "]"
        if len(new) > MAX_IMAGES_TO_MODEL:
            text += f"\n(The last {MAX_IMAGES_TO_MODEL} are attached; capture fewer per run to see the rest.)"

    from ..images import for_model

    blocks: list = [{"type": "text", "text": text}]
    for p in new[-MAX_IMAGES_TO_MODEL:]:
        data, mime = for_model(p.read_bytes(), "image/png")
        blocks.append({"type": "image", "source": {"type": "base64", "media_type": mime, "data": data}})
    summary = f"{'error' if rc else 'ok'} · {Path(str(argv[0])).name}" + (f", {len(new)} shot(s)" if new else "")
    # Screenshots are the tutor's own checks: they go to the model, not into the learner's chat.
    return ToolResult(blocks if new else text, is_error=rc != 0, summary=summary)


# --------------------------------------------------------------------------- show
def t_show(args, ctx: ToolContext) -> ToolResult:
    try:
        root = workspace(ctx)
        p = _rel(root, args.get("path", ""))
    except (ValueError, RuntimeError) as e:
        return _err(e, "bad path")
    if not p.is_file() or p.suffix.lower() not in (".html", ".pdf"):
        return ToolResult(f"No built page or PDF at {args.get('path')}. Run the build first, then show the .html it wrote.", is_error=True, summary="not found")
    if p.stat().st_size > MAX_PAGE:
        return ToolResult(f"The page is {p.stat().st_size / 1e6:.1f} MB, over the {MAX_PAGE / 1e6:.0f} MB limit.", is_error=True, summary="too large")
    files = ctx.cfg.sessions_dir / f"{ctx.session.id}_files"
    title = args.get("title") or p.stem.replace("-", " ").capitalize()
    if p.suffix.lower() == ".pdf":
        n = len(list(files.glob("sheet_*.pdf"))) + 1
        shutil.copyfile(p, files / f"sheet_{n}.pdf")
        url = f"/files/{ctx.session.id}/sheet_{n}.pdf"
        return ToolResult(f"The learner has a download link for '{title}'.", summary=title, card=f"📄 [{title} (PDF)]({url})")
    n = len(list(files.glob("figure_*.html"))) + 1
    shutil.copyfile(p, files / f"figure_{n}.html")
    demo = {"url": f"/files/{ctx.session.id}/figure_{n}.html", "title": title, "height": int(args.get("height") or 620)}
    if (step := (ctx.session.plan or {}).get("current")) and step not in ctx.session.pictures:
        ctx.session.pictures.append(step)
    return ToolResult(f"Figure '{title}' is shown to the learner in the chat (sandboxed). Ask them to predict what a control will do, "
                      "then to play with it and tell you what they saw.", summary=title, demo=demo)


TOOLS = [
    Tool(
        name="figure_read",
        label="Reading the figure kit",
        description=(
            "Read a file in the figure workspace, or list a folder. The workspace mirrors the Anatomy skill: references/ (craft, kit API, "
            "motion, verify, webgl, 3d, print), kit/, scripts/, examples/ (source of every example), plus your own figures/. "
            "Long files come in parts; pass offset to read on."
        ),
        schema=obj({"path": {"type": "string", "description": "Relative path, e.g. references/craft.md or examples/dial-indicator/build.mjs; a folder lists it."},
                    "offset": {"type": "integer", "description": "Character offset to start from (for long files)."}}, ["path"]),
        fn=t_read,
    ),
    Tool(
        name="figure_write",
        label="Writing the figure",
        description="Create or overwrite a file under figures/ in the figure workspace (e.g. figures/lock/build.mjs). The skill's own folders are read-only.",
        schema=obj({"path": {"type": "string"}, "content": {"type": "string", "description": "The whole file."}}, ["path", "content"]),
        fn=t_write,
    ),
    Tool(
        name="figure_edit",
        label="Editing the figure",
        description="Replace one exact, unique piece of text in a file under figures/. Use it instead of rewriting a long build script.",
        schema=obj({"path": {"type": "string"}, "old_text": {"type": "string", "description": "Must occur exactly once."},
                    "new_text": {"type": "string"}}, ["path", "old_text", "new_text"]),
        fn=t_edit,
    ),
    Tool(
        name="run_node",
        label="Building the figure",
        description=(
            "Run `node <args>` in the figure workspace root: a build (figures/x/build.mjs, --light, --audit) or a check script "
            "(scripts/capture.mjs, scripts/drive.mjs, scripts/lines.mjs, scripts/print.mjs). Returns the output; PNGs the run writes "
            "under figures/ come back to you as images (the last 3). Time limit about 170 s per call."
        ),
        schema=obj({"args": {"type": "array", "items": {"type": "string"}, "description": "Script path then its arguments."},
                    "timeout": {"type": "integer", "description": "Seconds, at most 170."}}, ["args"]),
        fn=t_run_node,
    ),
    Tool(
        name="figure_show",
        label="Showing the figure",
        description="Show a built figure page (.html under figures/) to the learner in the chat, sandboxed and interactive; a .pdf sheet is given as a download link.",
        schema=obj({"path": {"type": "string", "description": "e.g. figures/lock/lock.html"}, "title": {"type": "string"},
                    "height": {"type": "integer", "description": "Frame height in px (default 620)."}}, ["path"]),
        fn=t_show,
    ),
]
