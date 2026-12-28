"""The library: see everything UniHarness has stored, and move, rename or delete any of it.

Deleting never destroys anything straight away. Each delete becomes one entry in data/trash/<id>/ (a manifest plus any
files), which can be restored until you empty the trash.
"""

from __future__ import annotations

import secrets
import filecmp
import shutil
import threading
import time
from pathlib import Path

import yaml
from fastapi import HTTPException, Request
from fastapi.responses import FileResponse

from . import session as sessmod
from .session import Session
from .store import read_json, safe_join, slugify, write_json

OPEN = "general"  # where sessions without a subject keep their progress
READABLE = (".pdf", ".md", ".txt", ".tex")  # files that can be read into memory
_lock = threading.RLock()


class LibraryError(ValueError):
    pass


def _size(p: Path) -> int:
    if p.is_file():
        return p.stat().st_size
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.is_dir() else 0


class Library:
    def __init__(self, cfg, brain, learner, materials, memory, agents: dict | None = None):
        self.cfg, self.brain, self.learner, self.mats, self.memory = cfg, brain, learner, materials, memory
        self.agents = agents if agents is not None else {}  # sessions open in the app: kept in step with the files
        self.trash = Path(cfg.data_dir) / "trash"

    # ------------------------------------------------------------------- looking
    def _origin_counts(self) -> tuple[dict, dict]:
        by_file, by_session = {}, {}
        for n in self.brain.nodes.values():
            for s in n["sources"]:
                d = by_file if s.get("type") == "file" else by_session if s.get("type") == "session" else None
                if d is not None and s.get("ref"):
                    d[s["ref"]] = d.get(s["ref"], 0) + 1
        return by_file, by_session

    def overview(self) -> dict:
        sess = self._index()
        with self.brain.lock:
            per = self.brain.stats()["per_course"]
            nodes = len(self.brain.nodes)
        prog = self.learner.overview()
        subjects = []
        for c in self.mats.courses():
            slug, mine = c["slug"], [s for s in sess if (s.get("course") or OPEN) == c["slug"]]
            L = prog.get(slug) or {}
            subjects.append({**c, "facts": per.get(slug, 0), "sessions": len(mine), "size": _size(self.mats.root / slug),
                             "concepts": sum(L.get(k, 0) for k in ("solid", "learning", "shaky")), "due": L.get("due", 0),
                             "last": max((s.get("last_active") or 0 for s in mine), default=0), "open": slug == OPEN, "chat_files": len(self.chat_files(slug))})
        d = Path(self.cfg.data_dir)
        return {"subjects": subjects, "unfiled_facts": per.get("(none)", 0), "facts": nodes, "sessions": len(sess),
                "trash": len(self.trash_list()), "data_dir": str(d),
                "sizes": {"files": _size(d / "courses"), "sessions": _size(d / "sessions"), "memory": _size(d / "brain") + _size(d / "learner.json"),
                          "presentations": _size(d / "decks"), "agent work folders": _size(d / "agent_work"), "search index": _size(d / "index"), "trash": _size(self.trash)}}

    def files(self, slug: str) -> list[dict]:
        if not self.mats.exists(slug):
            raise LibraryError("No such subject.")
        by_file, _ = self._origin_counts()
        out = []
        for rel in self.mats.files(slug):
            p, ref = self.mats.root / slug / rel, f"{slug}/{rel}"
            st = p.stat()
            got = self.brain.imports.get(ref)
            out.append({"path": rel, "name": p.name, "note": rel.startswith("notes/"), "size": st.st_size, "modified": st.st_mtime,
                        "facts": by_file.get(ref, 0), "readable": p.suffix.lower() in READABLE,
                        "read": "yes" if got == st.st_mtime else "changed" if got else "no"})
        return out

    def chat_files(self, slug: str) -> list[dict]:
        """Files attached in this subject's chats. `kept`: the subject's own copy of the same file, if it has one."""
        own = [(rel, self.mats.root / slug / rel) for rel in (self.mats.files(slug) if self.mats.exists(slug) else [])]
        out, seen = [], []
        for s in self._index():
            if (s.get("course") or OPEN) != slug:
                continue
            for name in s.get("uploads") or []:
                p = self.cfg.sessions_dir / f"{s['id']}_files" / Path(name).name
                if not p.is_file():
                    continue
                st = p.stat()
                same = lambda rows: next((r for r, q in rows if q.stat().st_size == st.st_size and filecmp.cmp(p, q, shallow=True)), None)
                kept, twin = same(own), same(seen)
                seen.append((p.name, p))
                out.append({"path": f"chat/{s['id']}/{p.name}", "name": p.name, "size": st.st_size, "modified": st.st_mtime,
                            "session": s["id"], "title": s.get("title", ""), "kept": kept, "same_as": twin, "readable": p.suffix.lower() in READABLE})
        return out

    def chat_file_path(self, slug: str, rel: str) -> Path:
        if not any(f["path"] == rel for f in self.chat_files(slug)):
            raise LibraryError("No such file.")
        _, sid, name = rel.split("/", 2)
        return safe_join(self.cfg.sessions_dir / f"{sid}_files", name)

    def keep_files(self, slug: str, rels: list[str]) -> dict:
        """Copy files attached in a chat into the subject, so they stay when the chat is deleted. Identical files are added once."""
        if not self.mats.exists(slug):
            raise LibraryError("No such subject.")
        added = []
        with _lock:
            for rel in rels:
                p = self.chat_file_path(slug, rel)
                if next(f for f in self.chat_files(slug) if f["path"] == rel)["kept"]:
                    continue
                dst = self._free(self.mats.root / slug / "materials" / p.name)
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, dst)
                added.append(dst.name)
        return {"added": added, "skipped": len(rels) - len(added)}

    def file_path(self, slug: str, rel: str) -> Path:
        """Only files the library lists can be opened or changed (never the subject's own settings)."""
        if not self.mats.exists(slug) or rel not in self.mats.files(slug):
            raise LibraryError("No such file.")
        return safe_join(self.mats.root / slug, rel)

    def _index(self) -> list[dict]:
        """The session list, with details filled in (once) for sessions written by an older version."""
        rows = []
        for s in Session.list(self.cfg.sessions_dir, limit=100_000):
            if "uploads" not in s:  # written by an older version: fill in the details once
                try:
                    live = self.agents.get(s["id"])
                    s = (live.session if live else Session.load(self.cfg.sessions_dir, s["id"])).reindex(self.cfg.sessions_dir)
                except (FileNotFoundError, KeyError, TypeError):
                    pass
            rows.append(s)
        return rows

    def sessions(self) -> list[dict]:
        _, by_session = self._origin_counts()
        rows = self._index()
        loose: dict[str, int] = {}  # files that only live in a chat: what deleting it would take away from the subject
        for slug in {s.get("course") or OPEN for s in rows if s.get("uploads")}:
            for f in self.chat_files(slug):
                loose[f["session"]] = loose.get(f["session"], 0) + (not f["kept"])
        out = []
        for s in rows:
            p = self.cfg.sessions_dir / f"{s['id']}.json"
            out.append({**s, "loose": loose.get(s["id"], 0), "facts": by_session.get(s["id"], 0), "size": _size(p) + _size(self.cfg.sessions_dir / f"{s['id']}_files")})
        return out

    def memory_items(self) -> list[dict]:
        """Every deletable memory as one flat list, newest first."""
        g = self.memory.ensure()
        out = []
        titles = {nid: n["label"] for nid, n in g.nodes.items() if n["type"] == "session"}
        mastery = self.learner.mastery_map()
        for nid, n in list(g.nodes.items()):
            t = n["type"]
            if t in ("course", "session"):
                continue  # these have their own tabs
            item = {"id": nid, "type": t, "text": n["text"], "subjects": n.get("courses") or ([n["course"]] if n.get("course") else list(n.get("per_course") or {})),
                    "links": sum(1 for _, k, _ in g.adj.get(nid, []) if k in ("because", "about", "needed_for", "mistake", "from", "tests")), "created": 0, "origin": "", "status": None}
            if t == "fact" and (b := self.brain.nodes.get(n["brain_id"])):
                src = b["sources"][0] if b["sources"] else {}
                item["created"] = b.get("created", 0)
                item["origin"] = titles.get(f"session:{src.get('ref')}", "deleted session") if src.get("type") == "session" else src.get("title") or src.get("ref") or ""
                ms = [m for m in (mastery.get(slugify(c)) for c in b["concepts"]) if m]
                item["status"] = max(ms, key=["shaky", "learning", "solid"].index) if ms else None
            elif t == "concept":
                st = [v.get("status") for v in (n.get("per_course") or {}).values() if v.get("status")]
                item["status"] = max(st, key=["shaky", "learning", "solid"].index) if st else None
            elif t == "misconception":
                item["origin"] = n.get("concept", "")
            out.append(item)
        return sorted(out, key=lambda x: -x["created"])

    # --------------------------------------------------------------------- trash
    def _new_entry(self, kind: str, label: str) -> tuple[Path, dict]:
        tid = f"{int(time.time() * 1000)}-{secrets.token_hex(2)}"
        return self.trash / tid, {"id": tid, "kind": kind, "label": label[:160], "t": time.time()}

    def trash_list(self) -> list[dict]:
        out = []
        for p in self.trash.glob("*/manifest.json") if self.trash.exists() else []:
            m = read_json(p, None)
            if m:
                out.append({k: m.get(k) for k in ("id", "kind", "label", "t")} | {"size": _size(p.parent)})
        return sorted(out, key=lambda m: -m["t"])

    def _entry(self, tid: str) -> Path:
        d = safe_join(self.trash, tid)
        if d == self.trash.resolve() or not (d / "manifest.json").exists():
            raise LibraryError("That's no longer in the trash.")
        return d

    def empty_trash(self, ids: list[str] | None = None) -> int:
        with _lock:
            todo = [m["id"] for m in self.trash_list()] if ids is None else ids
            for tid in todo:
                shutil.rmtree(self._entry(tid))
            return len(todo)

    def restore(self, tid: str) -> dict:
        with _lock:
            d = self._entry(tid)
            m = read_json(d / "manifest.json", {})
            if m["kind"] == "file":
                if not self.mats.exists(m["slug"]):
                    raise LibraryError("Its subject is gone. Restore the subject first.")
                dst = self._free(self.mats.root / m["slug"] / m["path"])
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(d / "file", dst)
                rel = str(dst.relative_to(self.mats.root / m["slug"]))
                if m.get("imported") is not None:
                    self.brain.imports[f"{m['slug']}/{rel}"] = m["imported"]
            elif m["kind"] == "session":
                sid = m["session"]
                sessmod.DELETED.discard(sid)
                shutil.move(d / f"{sid}.json", self.cfg.sessions_dir / f"{sid}.json")
                if (d / f"{sid}_files").exists():
                    shutil.move(d / f"{sid}_files", self.cfg.sessions_dir / f"{sid}_files")
                s = Session.load(self.cfg.sessions_dir, sid)
                if s.course and not self.mats.exists(s.course):
                    s.course = None
                s.save(self.cfg.sessions_dir, touch=False)
                with self.learner.lock:
                    for slug, x in m.get("summaries", []):
                        if slug in self.learner.data["courses"]:
                            self.learner.course(slug)["sessions"].append(x)
            elif m["kind"] == "subject":
                slug = m["slug"]
                if self.mats.exists(slug):
                    raise LibraryError("A subject with that name exists again. Rename or delete it first.")
                shutil.move(d / "folder", self.mats.root / slug)
                with self.learner.lock:
                    if m.get("learner"):
                        self.learner.data["courses"][slug] = m["learner"]
                for sid in m.get("sessions", []):
                    self._set_session_course(sid, slug, only_if=None)
                for nid in m.get("untagged", []):
                    n = self.brain.nodes.get(nid)
                    if n and slug not in n["courses"]:
                        n["courses"].append(slug)
            self._put_back(m.get("memory") or {})
            self.brain.save()
            self.learner.save()
            shutil.rmtree(d)
            return {"kind": m["kind"], "label": m["label"]}

    @staticmethod
    def _free(p: Path) -> Path:
        """p, or 'name (2).ext' if something already has that name."""
        q, i = p, 2
        while q.exists():
            q, i = p.with_name(f"{p.stem} ({i}){p.suffix}"), i + 1
        return q

    # -------------------------------------------------------------------- memory
    def _take_out(self, ids: list[str]) -> dict:
        """Remove memories and return everything needed to put them back."""
        b, out = self.brain, {"facts": {}, "chains": {}, "concepts": [], "tags": [], "links": {}, "mistakes": [], "exams": [], "sources": []}
        nodes = self.memory.ensure().nodes
        picked = [nodes[i] for i in dict.fromkeys(ids) if i in nodes]
        drop = {n["brain_id"] for n in picked if n["type"] == "fact"}
        with b.lock, self.learner.lock:
            for n in picked:
                if n["type"] == "source":  # forget a source: facts known only from it go, others just lose the reference
                    for nid, f in b.nodes.items():
                        hit = [s for s in f["sources"] if s.get("type") == n["kind"] and s.get("ref") == n["ref"]]
                        if hit and len(hit) == len(f["sources"]):
                            drop.add(nid)
                        elif hit:
                            f["sources"] = [s for s in f["sources"] if s not in hit]
                            out["sources"] += [[nid, s] for s in hit]
                elif n["type"] == "misconception":
                    _, slug, key, _ = n["id"].split(":", 3)
                    c = self.learner.data["courses"].get(slug, {}).get("concepts", {}).get(key)
                    if c and n["text"] in c.get("misconceptions", []):
                        c["misconceptions"].remove(n["text"])
                        out["mistakes"].append([slug, key, n["text"]])
                elif n["type"] == "exam":
                    c = self.learner.data["courses"].get(n["course"], {})
                    gone = [e for e in c.get("exams", []) if e["date"] == n["date"]]
                    c["exams"] = [e for e in c.get("exams", []) if e not in gone]
                    out["exams"] += [[n["course"], e] for e in gone]
            for n in picked:  # concepts last: a mistake picked together with its concept is already noted
                if n["type"] != "concept":
                    continue
                key = n["id"].split(":", 1)[1]
                for slug, c in self.learner.data["courses"].items():
                    if key in c.get("concepts", {}):
                        out["concepts"].append([slug, key, c["concepts"].pop(key)])
                for nid, f in b.nodes.items():
                    for name in [x for x in f["concepts"] if self.learner.book.key(x) == key]:
                        f["concepts"].remove(name)
                        out["tags"].append([nid, name])
                for k in [k for k, v in b.concept_links.items() if key in (self.learner.book.key(v["from"]), self.learner.book.key(v["to"]))]:
                    out["links"][k] = b.concept_links.pop(k)
            for nid in drop & set(b.nodes):
                out["facts"][nid] = b.nodes.pop(nid)
                b._tri.pop(nid, None)
            for k in [k for k, c in b.chains.items() if c["conclusion"] in drop or drop & set(c["premises"])]:
                out["chains"][k] = b.chains.pop(k)
            b._index = None
        return out

    def _put_back(self, m: dict) -> None:
        from .search import trigrams

        b = self.brain
        with b.lock, self.learner.lock:
            for nid, f in m.get("facts", {}).items():
                if nid not in b.nodes:
                    f["courses"] = [c for c in f["courses"] if self.mats.exists(c)]
                    b.nodes[nid] = f
                    b._tri[nid] = trigrams(f["statement"])
            for k, c in m.get("chains", {}).items():
                if c["conclusion"] in b.nodes and all(p in b.nodes for p in c["premises"]):
                    b.chains.setdefault(k, c)
            for nid, s in m.get("sources", []):
                if nid in b.nodes and s not in b.nodes[nid]["sources"]:
                    b.nodes[nid]["sources"].append(s)
            for nid, name in m.get("tags", []):
                if nid in b.nodes and name not in b.nodes[nid]["concepts"]:
                    b.nodes[nid]["concepts"] = sorted([*b.nodes[nid]["concepts"], name])
            for k, v in m.get("links", {}).items():
                b.concept_links.setdefault(k, v)
            for slug, key, data in m.get("concepts", []):
                if self.mats.exists(slug):
                    self.learner.course(slug)["concepts"].setdefault(key, data)
            for slug, key, text in m.get("mistakes", []):
                c = self.learner.data["courses"].get(slug, {}).get("concepts", {}).get(key)
                if c and text not in c["misconceptions"]:
                    c["misconceptions"].append(text)
            for slug, e in m.get("exams", []):
                if self.mats.exists(slug) and e not in self.learner.course(slug)["exams"]:
                    self.learner.course(slug)["exams"].append(e)
            b._index = None

    def _facts_only_from(self, type_: str, ref: str) -> list[str]:
        return [f"fact:{nid}" for nid, n in self.brain.nodes.items()
                if n["sources"] and all(s.get("type") == type_ and s.get("ref") == ref for s in n["sources"])]

    def delete_memory(self, ids: list[str]) -> dict:
        with _lock:
            nodes = self.memory.ensure().nodes
            picked = [nodes[i] for i in dict.fromkeys(ids) if i in nodes and nodes[i]["type"] not in ("course", "session")]
            if not picked:
                raise LibraryError("Nothing to delete.")
            d, m = self._new_entry("memory", picked[0]["text"] if len(picked) == 1 else f"{len(picked)} memories, e.g. “{picked[0]['text'][:80]}”")
            m["memory"] = self._take_out([n["id"] for n in picked])
            write_json(d / "manifest.json", m)  # saved before the stores are, so a crash can't lose anything
            self.brain.save()
            self.learner.save()
            return {"deleted": len(picked), "facts": len(m["memory"]["facts"]), "trash": m["id"]}

    # --------------------------------------------------------------------- files
    def delete_file(self, slug: str, rel: str, forget: bool = False) -> dict:
        with _lock:
            p, ref = self.file_path(slug, rel), f"{slug}/{rel}"
            d, m = self._new_entry("file", f"{p.name} ({self.mats.meta(slug).get('name', slug)})")
            m.update(slug=slug, path=rel, imported=self.brain.imports.pop(ref, None))
            if forget:
                m["memory"] = self._take_out([f"source:file:{ref}", *self._facts_only_from("file", ref)])
            d.mkdir(parents=True)
            write_json(d / "manifest.json", m)
            shutil.move(p, d / "file")
            self.brain.save()
            return {"facts": len((m.get("memory") or {}).get("facts", {})), "trash": m["id"]}

    def move_file(self, slug: str, rel: str, to: str) -> dict:
        with _lock:
            p = self.file_path(slug, rel)
            if not self.mats.exists(to):
                raise LibraryError("No such subject.")
            if to == slug:
                return {"path": rel, "facts": 0}
            dst = self._free(self.mats.root / to / rel)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(p, dst)
            new = str(dst.relative_to(self.mats.root / to))
            old_ref, new_ref, n = f"{slug}/{rel}", f"{to}/{new}", 0
            with self.brain.lock:  # what was learned from the file moves with it
                for f in self.brain.nodes.values():
                    mine = [s for s in f["sources"] if s.get("type") == "file" and s.get("ref") == old_ref]
                    for s in mine:
                        s["ref"] = new_ref
                    if mine:
                        n += 1
                        if not any(s.get("ref", "").startswith(f"{slug}/") for s in f["sources"] if s.get("type") == "file"):
                            f["courses"] = [c for c in f["courses"] if c != slug]
                        if to not in f["courses"]:
                            f["courses"].append(to)
                if old_ref in self.brain.imports:
                    self.brain.imports[new_ref] = self.brain.imports.pop(old_ref)
                self.brain.save()
            return {"path": new, "facts": n}

    # ------------------------------------------------------------------ sessions
    def _set_session_course(self, sid: str, slug: str | None, only_if: object = ...) -> None:
        a = self.agents.get(sid)
        try:
            s = a.session if a else Session.load(self.cfg.sessions_dir, sid)
        except FileNotFoundError:
            return
        if only_if is not ... and s.course != only_if:
            return
        s.course = slug
        s.save(self.cfg.sessions_dir, touch=False)

    def rename_session(self, sid: str, title: str) -> None:
        a = self.agents.get(sid)
        s = a.session if a else Session.load(self.cfg.sessions_dir, sid)
        s.title = " ".join(title.split())[:80] or s.title
        s.title_auto = False  # their own name for it stays
        s.save(self.cfg.sessions_dir, touch=False)

    def delete_session(self, sid: str, forget: bool = False, drop_files: bool = False) -> dict:
        """Memory belongs to the subject, not to the chat: a chat in a subject leaves its facts and lesson summary behind,
        and its files too unless `drop_files`. `forget` is only for chats without a subject."""
        with _lock:
            p = self.cfg.sessions_dir / f"{sid}.json"
            if slugify(sid) != sid or not p.is_file():
                raise LibraryError("No such session.")
            row = next((s for s in self._index() if s["id"] == sid), {})
            title, slug = row.get("title") or sid, row.get("course") or OPEN
            in_subject = slug != OPEN and self.mats.exists(slug)
            if in_subject and not drop_files:
                self.keep_files(slug, [f["path"] for f in self.chat_files(slug) if f["session"] == sid])
            d, m = self._new_entry("session", title)
            m["session"] = sid
            if forget and not in_subject:
                m["memory"] = self._take_out(self._facts_only_from("session", sid))
            with self.learner.lock:
                m["summaries"] = [[slug, x] for slug, c in self.learner.data["courses"].items() for x in c.get("sessions", []) if x.get("session") == sid and slug == OPEN]
                for c in [c for slug, c in self.learner.data["courses"].items() if slug == OPEN]:
                    c["sessions"] = [x for x in c.get("sessions", []) if x.get("session") != sid]
            d.mkdir(parents=True)
            write_json(d / "manifest.json", m)
            sessmod.DELETED.add(sid)  # background work that is still finishing must not write it back
            live = self.agents.pop(sid, None)
            shutil.move(p, d / p.name)
            if (f := self.cfg.sessions_dir / f"{sid}_files").exists():
                shutil.move(f, d / f.name)
            Session.forget(self.cfg.sessions_dir, sid)
            self.learner.save()
            self.brain.save()
            if live and in_subject:  # the newest teaching may not be in memory yet: save it to the subject, in the background
                threading.Thread(target=live.wrap_up, daemon=True).start()
            return {"facts": len((m.get("memory") or {}).get("facts", {})), "trash": m["id"]}

    # ------------------------------------------------------------------ subjects
    def rename_subject(self, slug: str, name: str) -> None:
        name = " ".join(name.split())[:80]
        if slug == OPEN or not self.mats.exists(slug) or not name:
            raise LibraryError("Can't rename that.")
        (self.mats.root / slug / "course.yaml").write_text(
            yaml.safe_dump({**self.mats.meta(slug), "name": name}, allow_unicode=True), encoding="utf-8")

    def delete_subject(self, slug: str, forget: bool = False) -> dict:
        """The files and progress go to the trash. Sessions stay, without a subject. Facts stay too, unless `forget`."""
        if slug == OPEN or not self.mats.exists(slug) or slugify(slug) != slug:
            raise LibraryError("Can't delete that.")
        with _lock:
            d, m = self._new_entry("subject", self.mats.meta(slug).get("name", slug))
            m["slug"] = slug
            if forget:
                m["memory"] = self._take_out([f"fact:{i}" for i, n in self.brain.nodes.items() if n["courses"] == [slug]])
            with self.learner.lock:
                m["learner"] = self.learner.data["courses"].pop(slug, None)
            m["sessions"] = [s["id"] for s in Session.list(self.cfg.sessions_dir, 100_000) if s.get("course") == slug]
            with self.brain.lock:
                m["untagged"] = [i for i, n in self.brain.nodes.items() if slug in n["courses"]]
                for i in m["untagged"]:
                    self.brain.nodes[i]["courses"].remove(slug)
            d.mkdir(parents=True)
            write_json(d / "manifest.json", m)
            for sid in m["sessions"]:
                self._set_session_course(sid, None)
            shutil.move(self.mats.root / slug, d / "folder")
            mp = Path(self.cfg.data_dir) / "moodle.json"
            if (st := read_json(mp, None)) and slug in (st.get("mapping") or {}).values():  # stop syncing into a deleted subject
                st["mapping"] = {k: v for k, v in st["mapping"].items() if v != slug}
                write_json(mp, st)
            self.learner.save()
            self.brain.save()
            return {"sessions": len(m["sessions"]), "facts": len((m.get("memory") or {}).get("facts", {})), "trash": m["id"]}


def register(app, cfg, *, agents: dict, locks: dict, brain, learner, materials, memory, jobs, brain_llm, backends_status) -> None:
    """The library's web API."""
    from .brain import import_files

    def lib() -> Library:
        return Library(cfg, brain(), learner(), materials(), memory(), agents)

    def guard(fn, *a, **k):
        try:
            return fn(*a, **k)
        except LibraryError as e:
            raise HTTPException(400, str(e))
        except (FileNotFoundError, ValueError) as e:
            raise HTTPException(404, str(e) or "not found")

    @app.get("/api/library")
    def library_overview():
        return lib().overview()

    @app.get("/api/library/files")
    def library_files(subject: str):
        return guard(lib().files, subject)

    @app.get("/api/library/index")
    def library_index(subject: str):
        """How well this subject can be searched, and what would improve it."""
        m = materials()
        files = m.all_files(subject)
        st = m.index.status(files)
        if st["meaning"] < st["pages"]:
            m.index.embed_soon(m.index.chunks(files))
        return st

    @app.post("/api/library/index")
    async def library_index_action(request: Request):
        b = await request.json()
        m, act, slug = materials(), b.get("action"), str(b.get("subject") or "")
        files = m.all_files(slug) if slug else []
        if act == "download":
            e = m.index.embedder
            if not e.installed():
                raise HTTPException(400, "First run: pip install 'uniharness[semantic]'")
            jid = jobs.start("Search by meaning", e.MB)

            def get():
                try:
                    e.download(lambda mb: jobs.update(jid, done=mb, message=f"{mb} of {e.MB} MB"))
                    jobs.update(jid, message="Reading your files")
                    m.index.embed(m.index.chunks(files))
                    jobs.update(jid, status="done", message="ready")
                except Exception as x:
                    jobs.update(jid, status="done", message=f"failed: {x}")

            threading.Thread(target=get, daemon=True).start()
            return {"job": jid}
        if act == "describe":  # uses the background agent, so only when asked
            n = sum(len(p) for _, p in m.index.to_describe(files))
            jid, model = jobs.start("Picture pages", n), brain_llm()
            threading.Thread(target=m.index.describe, args=(model, files, jobs, jid), daemon=True).start()
            return {"job": jid, "pages": n}
        raise HTTPException(400, "unknown action")

    @app.get("/api/library/chat-files")
    def library_chat_files(subject: str):
        return guard(lib().chat_files, subject)

    @app.get("/api/library/file")
    def library_open(subject: str, path: str):
        p = guard(lib().chat_file_path if path.startswith("chat/") else lib().file_path, subject, path)
        web = p.suffix.lower() in (".html", ".htm", ".svg", ".xml", ".xhtml")  # never run a stored page inside the app
        return FileResponse(p, media_type="text/plain; charset=utf-8" if web or p.suffix.lower() in (".md", ".tex", ".py", ".m") else None,
                            filename=p.name, content_disposition_type="inline", headers={"X-Content-Type-Options": "nosniff"})

    @app.post("/api/library/file")
    async def library_file_action(request: Request):
        b = await request.json()
        L, act, slug, path = lib(), b.get("action"), str(b.get("subject") or ""), str(b.get("path") or "")
        if act == "keep":
            r = guard(L.keep_files, slug, [str(x) for x in b.get("paths") or []])
            materials().prepare(slug)
            return r
        if act == "delete":
            return guard(L.delete_file, slug, path, bool(b.get("forget")))
        if act == "move":
            return guard(L.move_file, slug, path, str(b.get("to") or ""))
        if act == "read":  # read one file into memory, in the background
            p = guard(L.file_path, slug, path)
            if p.suffix.lower() not in READABLE:
                raise HTTPException(400, "Only PDF and text files can be read into memory.")
            jid = jobs.start(f"Read {p.name}", 1)
            threading.Thread(target=import_files, args=(brain_llm(), brain(), materials(), slug, [path], jobs, jid), daemon=True).start()
            return {"job": jid}
        raise HTTPException(400, "unknown action")

    @app.post("/api/library/subject")
    async def library_subject_action(request: Request):
        b = await request.json()
        L, act = lib(), b.get("action")
        if act == "create":
            name = " ".join(str(b.get("name") or "").split())[:80]
            if not name:
                raise HTTPException(400, "Give it a name.")
            return {"slug": L.mats.create(name)}
        if act == "rename":
            guard(L.rename_subject, str(b.get("subject") or ""), str(b.get("name") or ""))
            return {"ok": True}
        if act == "delete":
            busy = [a for sid, a in agents.items() if a.session.course == b.get("subject") and locks.get(sid) and locks[sid].locked()]
            if busy:
                raise HTTPException(409, "The tutor is answering in this subject. Wait for it to finish.")
            return guard(L.delete_subject, str(b.get("subject") or ""), bool(b.get("forget")))
        raise HTTPException(400, "unknown action")

    @app.get("/api/library/sessions")
    def library_sessions():
        return lib().sessions()

    @app.post("/api/library/sessions")
    async def library_session_action(request: Request):
        b = await request.json()
        L, ids = lib(), [str(i) for i in b.get("ids") or []]
        if b.get("action") == "rename" and len(ids) == 1:
            guard(L.rename_session, ids[0], str(b.get("title") or ""))
            return {"ok": True}
        if b.get("action") == "delete" and ids:
            if any(locks.get(i) and locks[i].locked() for i in ids):
                raise HTTPException(409, "The tutor is still answering in one of these. Wait for it to finish.")
            res = [guard(L.delete_session, i, bool(b.get("forget")), bool(b.get("drop_files"))) for i in ids]
            return {"deleted": len(res), "facts": sum(r["facts"] for r in res), "trash": [r["trash"] for r in res]}
        raise HTTPException(400, "unknown action")

    @app.get("/api/library/memory")
    def library_memory():
        return lib().memory_items()

    @app.post("/api/library/memory/delete")
    async def library_memory_delete(request: Request):
        return guard(lib().delete_memory, [str(i) for i in (await request.json()).get("ids") or []])

    @app.get("/api/library/trash")
    def library_trash():
        return lib().trash_list()

    @app.post("/api/library/trash")
    async def library_trash_action(request: Request):
        b = await request.json()
        if b.get("action") == "restore":
            return guard(lib().restore, str(b.get("id") or ""))
        if b.get("action") == "empty":
            ids = b.get("ids")
            return {"deleted": guard(lib().empty_trash, [str(i) for i in ids] if ids is not None else None)}
        raise HTTPException(400, "unknown action")

    @app.get("/api/library/agents")
    def library_agents():
        """Every agent UniHarness can use: what it is, what it runs, and what it has been used for."""
        info = backends_status()
        use: dict = {}
        for s in lib().sessions():
            for x in s.get("agents") or []:
                u = use.setdefault(x.get("kind") or x.get("agent"), {"sessions": 0, "models": set()})
                u["sessions"] += 1
                if x.get("model"):
                    u["models"].add(x["model"])
        for a in info["agents"]:
            u = use.get(a["key"], {"sessions": 0, "models": set()})
            a["used_in"], a["used_models"] = u["sessions"], sorted(u["models"])
        return info
