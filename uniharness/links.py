"""Connections between subjects: pages of different subjects that are about related ideas.

This is the GraphRAG Zero idea, small and local: links come from how close two pages are in meaning, not from a model reading
everything. Nothing is built ahead of time. The page vectors already exist for search (docindex.py), so the links of a page
are worked out when they're needed: a new file is linked as soon as it's readable, a deleted one takes its links with it.

    suggested   two pages are close in meaning. A hint for the tutor, never a fact.
    explained   the tutor read both pages and wrote what is the same and what is different
    removed     not related after all; it doesn't come back

Only the last two are stored (data/brain/links.json), by the pages' text, so they survive renaming and moving files.
A link says "related", nothing about what the learner knows: progress stays separate in each subject.
"""
from __future__ import annotations

import re
import threading
import time
from collections import Counter
from pathlib import Path

from .store import read_json, write_json

MIN_PAGES = 20  # with fewer pages there is no telling "close" from "written in the same style"
MIN_WORDS = 8  # title pages and near-empty slides link to anything
NEAR = 0.24  # how close two pages must be (cosine, after removing what all pages have in common)
RANK = 3  # and each must be among the other's nearest pages in that subject
_lock = threading.RLock()


def _hebrew(text: str) -> bool:
    he = len(re.findall(r"[\u0590-\u05FF]", text))
    return he > len(re.findall(r"[A-Za-z]", text))


class Connections:
    def __init__(self, materials):
        self.mats, self.index = materials, materials.index
        self.path = Path(materials.root).parent / "brain" / "links.json"

    # --- what's stored
    def saved(self) -> dict[str, dict]:
        return read_json(self.path, {})

    def key(self, a: dict, b: dict) -> str:
        return "~".join(sorted(self.index._key(p["mean"][0])[:20] for p in (a, b)))

    # --- the pages
    def pages(self) -> list[dict]:
        """Every page that can be linked, with its vector. Pages still waiting for one are prepared in the background."""
        if not self.index.embedder.ready():
            return []
        import numpy as np

        out, waiting = [], []
        for c in self.mats.courses():
            got = [(p, re.findall(r"[^\W\d_]{2,}", p["mean"][0])) for p in self.index.chunks(self.mats.all_files(c["slug"]))]
            same = Counter(" ".join(w) for _, w in got)  # a page that comes back in file after file is a licence or a cover
            got = [p for p, w in got if len(w) >= MIN_WORDS and same[" ".join(w)] < 3]
            waiting += got if self.index.missing(got) else []
            out += [{**p, "course": c["slug"], "name": c["name"]} for p in got]
        have = self.index._load_vectors()
        out = [p for p in out if self.index._key(p["mean"][0]) in have]
        if waiting:
            self.index.embed_soon(waiting)
        if len(out) < MIN_PAGES:
            return []
        V = np.array([have[self.index._key(p["mean"][0])] for p in out])
        he = np.array([_hebrew(p["mean"][0]) for p in out])
        V = V - V.mean(0)  # what every page has in common says nothing about a link
        for g in (he, ~he):
            if g.sum() >= MIN_PAGES:  # nor does the language it's written in
                V[g] -= V[g].mean(0)
        V /= np.linalg.norm(V, axis=1, keepdims=True) + 1e-9
        for p, v in zip(out, V):
            p["vec"] = v
        return out

    # --- links of some pages
    def of(self, starts: list[tuple[str, str, int]], k: int = 2, near: float | None = None) -> list[dict]:
        """The best links from these pages (subject, file, page) to other subjects, explained ones first."""
        import numpy as np

        pages = self.pages()
        if not pages:
            return []
        near = NEAR if near is None else near
        where = {(p["course"], p["file"], p["page"]): i for i, p in enumerate(pages)}
        V, course = np.stack([p["vec"] for p in pages]), np.array([p["course"] for p in pages])
        saved, found = self.saved(), {}
        for place, i in enumerate(where[s] for s in starts if s in where):
            sim = V @ V[i]
            for c in set(course) - {course[i]}:
                theirs = np.flatnonzero(course == c)
                for j in theirs[np.argsort(-sim[theirs])[:RANK]]:
                    link = saved.get(self.key(pages[i], pages[j]), {})
                    if link.get("status") == "removed":
                        continue
                    if link.get("status") != "explained":
                        ours = V[course == course[i]] @ V[j]
                        if sim[j] < near or (ours > sim[j]).sum() >= RANK:
                            continue
                    score = float(sim[j]) + (1 if link.get("status") == "explained" else 0) - 0.02 * place
                    if j not in found or found[j]["score"] < score:
                        found[int(j)] = {"score": score, "near": round(float(sim[j]), 2), "here": pages[i], "there": pages[j], "status": link.get("status", "suggested"),
                                         "same": link.get("same", ""), "different": link.get("different", "")}
        return sorted(found.values(), key=lambda x: -x["score"])[:k]

    # --- what the tutor found out
    def decide(self, a: tuple[str, str, int], b: tuple[str, str, int], related: bool, same: str = "", different: str = "") -> None:
        """Keep what the tutor learned from reading both pages: how they relate, or that they don't."""
        if a[0] == b[0]:
            raise ValueError("Both pages are in the same subject. A connection joins two subjects.")
        if related and not (same.strip() and different.strip()):
            raise ValueError("Say what is the same and what is different.")
        ends = []
        for course, file, page in (a, b):
            file = file.removeprefix(f"{course}/")  # search results show it with the subject in front
            files = self.mats.all_files(course) if self.mats.exists(course) else []
            p = next((p for p in self.index.chunks([f for f in files if f["file"] == file]) if p["page"] == page), None)
            if not p:
                raise ValueError(f"No page {page} in {course}/{file}.")
            ends.append(p)
        with _lock:
            d = self.saved()
            d[self.key(*ends)] = {"status": "explained" if related else "removed", "same": same.strip()[:600], "different": different.strip()[:600],
                                  "pages": [{"course": c, "file": f, "page": n} for c, f, n in (a, b)], "t": time.time()}
            write_json(self.path, d)


def describe(links: list[dict]) -> str:
    """For the tutor, under its search results."""
    if not links:
        return ""
    out = ["# In their other subjects\nConnecting subjects is something the learner wants. When one of these is about the idea you are explaining, say so in a sentence or "
           "two, even in a short answer: where they have met it, and what changes here. How well they know the other subject says nothing about "
           "this one, so still check them here."]
    for x in links:
        h, t = x["here"], x["there"]
        head = f"- {h['file']} p.{h['page']} ↔ [{t['course']}] {t['file']} p.{t['page']}"
        if x["status"] == "explained":
            out.append(f"{head}\n  Same: {x['same']}\n  Different: {x['different']}")
        else:
            out.append(f"{head} (a guess from similar wording, not checked)\n  {' '.join(t['text'].split())[:300]}")
    if any(x["status"] == "suggested" for x in links):
        out.append("Leave out a guess that is about something else. Before you mention one, read both pages (read_material with course), then call "
                   "save_connection with what is the same and what is different, or related: false if they aren't really related.")
    return "\n".join(out)
