"""The /anatomy mode: a folder skill, and the figure workspace tools that stand in for a shell."""
import shutil

import pytest

from uniharness.agent import Agent
from uniharness.config import Config
from uniharness.llm import FakeLLM
from uniharness.skills import load_skills
from uniharness.tools import ToolContext
from uniharness.tools import figure_tools as F
from uniharness.tools import groups as G

needs_node = pytest.mark.skipif(F.node_binary()[0] is None, reason="Node 20.10+ not installed")

TINY = """import { writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import * as k from "../../kit/iso-kit.mjs";
const HERE = dirname(fileURLToPath(import.meta.url));
writeFileSync(join(HERE, "tiny.html"), "<!DOCTYPE html><html><body>" + Object.keys(k).length + " exports</body></html>");
console.log("built tiny");
"""


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("UNIHARNESS_DATA", str(tmp_path / "data"))
    c = Config()
    c.ensure_dirs()
    return c


@pytest.fixture
def ctx(cfg):
    a = Agent(cfg, llm=FakeLLM([]))
    return ToolContext(a.cfg, a.session, a.learner, a.materials, a.skills(), llm=a.llm, brain=a.brain)


def test_folder_skill_loads_with_its_own_dir(cfg):
    skills = load_skills(cfg.builtin_skills_dir, cfg.user_skills_dir)
    s = skills["anatomy"]
    assert s.command == "anatomy" and s.dir == cfg.builtin_skills_dir / "anatomy"
    assert (s.dir / "kit" / "iso-kit.mjs").is_file() and (s.dir / "references" / "craft.md").is_file()
    assert "figure_read" in s.body and "Workflow" in s.body  # our adapter plus the upstream method
    assert "publish.mjs" not in s.body  # the gallery publisher isn't shipped
    assert all(x.dir is None for n, x in skills.items() if n != "anatomy")  # single-file modes are unchanged


def test_user_folder_skill_overrides_builtin(cfg):
    d = cfg.user_skills_dir / "anatomy"
    d.mkdir(parents=True)
    (d / "SKILL.md").write_text("---\ncommand: iso\ndescription: mine\n---\nbody", encoding="utf-8")
    s = load_skills(cfg.builtin_skills_dir, cfg.user_skills_dir)["anatomy"]  # name falls back to the folder's
    assert s.source == "user" and s.command == "iso" and s.dir == d


def test_mode_loads_the_figures_group(cfg):
    a = Agent(cfg, llm=FakeLLM([]))
    assert "run_node" not in a.tools
    a.session.skill = "anatomy"
    assert {"figure_read", "figure_write", "figure_edit", "run_node", "figure_show"} <= set(a.tools)
    assert G.triggered("can you draw an isometric figure of a cache?") >= {"figures"}


def test_read_lists_and_pages(ctx):
    r = F.t_read({"path": ""}, ctx)
    assert {"kit/", "scripts/", "references/", "examples/", "figures/"} <= set(r.content.splitlines())
    r = F.t_read({"path": "references/kit.md"}, ctx)
    assert not r.is_error and "read on with offset" in r.content
    r2 = F.t_read({"path": "references/kit.md", "offset": F.READ_CHUNK}, ctx)
    assert not r2.is_error and r2.content[:50] != r.content[:50]


@pytest.mark.parametrize("path", ["../secrets.txt", "/etc/passwd", "figures/../../x", "C:/x"])
def test_paths_cannot_escape(ctx, path):
    assert F.t_read({"path": path}, ctx).is_error
    assert F.t_write({"path": path, "content": "x"}, ctx).is_error


def test_skill_files_are_read_only(ctx):
    for p in ("kit/iso-kit.mjs", "references/new.md", "figures", "notes.md"):
        r = F.t_write({"path": p, "content": "x"}, ctx)
        assert r.is_error and "figures/" in r.content
    assert "iso" in (ctx.skills["anatomy"].dir / "kit" / "iso-kit.mjs").read_text(encoding="utf-8")[:2000]


def test_write_and_edit(ctx):
    assert not F.t_write({"path": "figures/a/build.mjs", "content": "one two two"}, ctx).is_error
    assert F.t_edit({"path": "figures/a/build.mjs", "old_text": "two", "new_text": "3"}, ctx).summary == "ambiguous"
    assert F.t_edit({"path": "figures/a/build.mjs", "old_text": "nine", "new_text": "3"}, ctx).summary == "no match"
    assert not F.t_edit({"path": "figures/a/build.mjs", "old_text": "one", "new_text": "1"}, ctx).is_error
    assert F.t_read({"path": "figures/a/build.mjs"}, ctx).content == "1 two two"


def test_workspace_falls_back_to_copies(ctx, monkeypatch):
    def no_links(*a, **k):
        raise OSError("no symlinks here")

    monkeypatch.setattr("pathlib.Path.symlink_to", no_links)
    root = F.workspace(ctx)
    assert (root / "kit" / "iso-kit.mjs").is_file() and not (root / "kit").is_symlink()


def test_run_node_without_node(ctx, monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name: None)
    r = F.t_run_node({"args": ["figures/x/build.mjs"]}, ctx)
    assert r.is_error and "Node.js isn't installed" in r.content


@needs_node
def test_build_and_show_a_figure(ctx):
    F.t_write({"path": "figures/tiny/build.mjs", "content": TINY}, ctx)
    r = F.t_run_node({"args": ["figures/tiny/build.mjs"]}, ctx)
    assert not r.is_error, r.content
    assert "built tiny" in r.content and "[exit 0" in r.content
    r = F.t_show({"path": "figures/tiny/tiny.html", "title": "Tiny"}, ctx)
    assert not r.is_error and r.demo["url"].endswith("/figure_1.html") and r.demo["title"] == "Tiny"
    served = ctx.cfg.sessions_dir / f"{ctx.session.id}_files" / "figure_1.html"
    assert "exports" in served.read_text(encoding="utf-8")


@needs_node
def test_examples_build_from_source(ctx):
    r = F.t_run_node({"args": ["examples/dial-indicator/build.mjs"]}, ctx)
    assert not r.is_error, r.content
    root = F.workspace(ctx)
    assert (root / "examples" / "dial-indicator" / "dial-indicator.html").is_file()
    assert not (ctx.skills["anatomy"].dir / "examples" / "dial-indicator" / "dial-indicator.html").exists()  # the package stays clean


@needs_node
def test_run_node_reports_errors_and_refuses_outside_scripts(ctx):
    F.t_write({"path": "figures/bad/build.mjs", "content": "throw new Error('boom')"}, ctx)
    r = F.t_run_node({"args": ["figures/bad/build.mjs"]}, ctx)
    assert r.is_error and "boom" in r.content
    assert F.t_run_node({"args": ["../../outside.mjs"]}, ctx).is_error


def test_show_rejects_missing_and_other_types(ctx):
    assert F.t_show({"path": "figures/none.html"}, ctx).is_error
    F.t_write({"path": "figures/a/notes.txt", "content": "x"}, ctx)
    assert F.t_show({"path": "figures/a/notes.txt"}, ctx).is_error


def test_show_pdf_is_a_download_link(ctx):
    F.t_write({"path": "figures/a/sheet.pdf", "content": "%PDF-1.4"}, ctx)
    r = F.t_show({"path": "figures/a/sheet.pdf", "title": "Lock poster"}, ctx)
    assert not r.is_error and "sheet_1.pdf" in r.card and r.demo is None
