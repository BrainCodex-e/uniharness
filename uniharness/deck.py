"""Presentations: one deck spec, laid out once, drawn twice (PowerPoint file and the in-app viewer).

The design rules (one message per slide, bold content-specific palette, a visual on every slide, no accent bars,
safe fonts, 14pt body floor, ~1.5-2 min per slide) are adapted from Anthropic's pptx skill (Apache-2.0, see
licenses/anthropic-skills-pptx-LICENSE.txt). The layout engine, renderer and checks here are UniHarness's own.

A spec looks like:
  {"title": "...", "author": "...", "minutes": 15, "theme": "Teal Trust" | {...colors},
   "slides": [{"layout": "title", "title": "...", "subtitle": "...", "notes": "..."}, ...]}
Every slide is planned into absolutely positioned elements (inches on a 13.333 x 7.5 canvas). Text is shrunk to fit
but never below the floor; anything that still doesn't fit is reported as an issue to fix by cutting or splitting.
"""

from __future__ import annotations

import io
import json
import math
import re
import secrets
import time
from pathlib import Path

W, H, M = 13.333, 7.5, 0.6
TITLE_Y, TITLE_H = 0.42, 0.95
BODY_Y = 1.62
BODY_B = H - 0.62  # bottom of the content area (slide number sits below)

PALETTES = {  # primary (dominant), secondary, accent
    "Midnight Executive": ("1E2761", "CADCFC", "F2A541"),
    "Forest & Moss": ("2C5F2D", "97BC62", "E9C46A"),
    "Coral Energy": ("2F3C7E", "F9E795", "F96167"),
    "Warm Terracotta": ("B85042", "E7E8D1", "4F6D5E"),
    "Ocean Gradient": ("065A82", "9FD3E6", "F4A259"),
    "Charcoal Minimal": ("36454F", "E5E7EB", "E4572E"),
    "Teal Trust": ("02575F", "A8E6CF", "FF8C42"),
    "Berry & Cream": ("6D2E46", "ECE2D0", "D4A373"),
    "Sage Calm": ("3E5C55", "B8D8C8", "E07A5F"),
    "Cherry Bold": ("990011", "FCE4E4", "2F3C7E"),
    "Circuit Night": ("111827", "93C5FD", "22D3EE"),
    "Signal Violet": ("3B1F5C", "D9C8F5", "F59E0B"),
}
FONT_PAIRS = {"classic": ("Cambria", "Calibri"), "clean": ("Calibri", "Calibri"), "arial": ("Arial", "Arial"),
              "bookish": ("Bookman Old Style", "Calibri"), "school": ("Century Schoolbook", "Arial")}
LAYOUTS = ["title", "section", "bullets", "cards", "stats", "equation", "compare", "steps", "image", "chart", "table", "code",
           "quote", "closing"]
S = 1.25  # type sizes below are for a 10-inch-wide slide (the usual guidance); this canvas is 13.33 inches wide
BODY_MIN, CAPTION_MIN = 14, 10
CHAR_W = {"Calibri": .44, "Arial": .49, "Cambria": .48, "Bookman Old Style": .58, "Century Schoolbook": .56,
          "Times New Roman": .47, "Courier New": .6}


# ------------------------------------------------------------------ colours

def _rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _hex(c) -> str:
    return "".join(f"{max(0, min(255, round(v))):02X}" for v in c)


def mix(a: str, b: str, t: float) -> str:
    """t of a, 1-t of b."""
    x, y = _rgb(a), _rgb(b)
    return _hex(tuple(x[i] * t + y[i] * (1 - t) for i in range(3)))


def lum(h: str) -> float:
    r, g, b = (v / 255 for v in _rgb(h))
    f = lambda c: c / 12.92 if c <= .03928 else ((c + .055) / 1.055) ** 2.4  # noqa: E731
    return .2126 * f(r) + .7152 * f(g) + .0722 * f(b)


def contrast(a: str, b: str) -> float:
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + .05) / (lb + .05)


def _color(v, default: str) -> str:
    v = str(v or "").lstrip("#").upper()
    return v if re.fullmatch(r"[0-9A-F]{6}", v) else default


def theme_of(spec: dict) -> dict:
    t = spec.get("theme") or "Teal Trust"
    if isinstance(t, str):
        name = next((k for k in PALETTES if k.lower() == t.lower()), "Teal Trust")
        t = {"name": name}
    base = PALETTES.get(t.get("name", ""), PALETTES["Teal Trust"])
    primary, secondary, accent = _color(t.get("primary"), base[0]), _color(t.get("secondary"), base[1]), _color(t.get("accent"), base[2])
    head, body = FONT_PAIRS.get(str(t.get("fonts", "classic")).lower(), FONT_PAIRS["classic"])
    if lum(primary) > .35:  # the dominant colour fills title slides: it must carry white text
        primary = mix(primary, "000000", .55)
    ink = "1F2937"
    return {
        "name": t.get("name", "custom"), "primary": primary, "secondary": secondary, "accent": accent,
        "bg": "FFFFFF", "ink": ink, "muted": "64748B", "line": "E2E8F0",
        "tint": mix(primary, "FFFFFF", .07), "tint2": mix(accent, "FFFFFF", .14),
        "on_dark": "FFFFFF", "on_dark_soft": mix(secondary, "FFFFFF", .85) if lum(secondary) > .25 else "D1D5DB",
        "accent_text": accent if contrast(accent, "FFFFFF") >= 3 else mix(accent, "000000", .62),
        "head": head, "body": body, "code": "Courier New",
    }


# ------------------------------------------------------------------ text fitting

def strip_markup(s: str) -> str:
    s = re.sub(r"\$([^$]+)\$", lambda m: m.group(1).replace("\\", "")[: max(1, len(m.group(1)) // 2)], s)
    return s.replace("**", "").replace("*", "")


def _lines(text: str, w_in: float, size: float, font: str, bold=False) -> int:
    cw = CHAR_W.get(font, .52) * (1.07 if bold else 1) * size / 72  # inches per character
    per = max(1, int(w_in / cw))
    n = 0
    for para in str(text).split("\n"):
        words, cur = strip_markup(para).split(), 0
        if not words:
            n += 1
            continue
        lines = 1
        for wd in words:
            L = len(wd)
            if cur == 0:
                cur = L
                while cur > per:  # a word longer than the line wraps mid-word
                    lines += 1
                    cur -= per
            elif cur + 1 + L <= per:
                cur += 1 + L
            else:
                lines += 1
                cur = L
        n += lines
    return n


def text_height(text, w_in, size, font, bold=False, spacing=1.18, para_gap=0.0) -> float:
    items = text if isinstance(text, list) else [text]
    h = sum(_lines(t, w_in - .1, size, font, bold) * size * spacing / 72 for t in items)
    return h + para_gap * max(0, len(items) - 1) + .08


def fit(text, w, h, size, floor, font, bold=False, para_gap=0.0) -> tuple[float, bool]:
    s = size
    while s > floor and text_height(text, w, s, font, bold, para_gap=para_gap * s / size) > h:
        s -= 1
    return s, text_height(text, w, s, font, bold, para_gap=para_gap * s / size) <= h


# ------------------------------------------------------------------ planning

class Planner:
    def __init__(self, spec: dict):
        self.spec = spec
        self.th = theme_of(spec)
        self.issues: list[str] = []

    # element helpers -------------------------------------------------
    def rect(self, x, y, w, h, fill, shape="rect", alpha=0.0, line=None):
        return {"t": "rect", "x": x, "y": y, "w": w, "h": h, "fill": fill, "shape": shape, "alpha": alpha, "line": line}

    def text(self, x, y, w, h, text, size, color, path=None, font=None, bold=False, italic=False, align="l", valign="t",
             floor=None, kind="body", n=None, items=False, gap=0.0):
        th = self.th
        font = font or (th["head"] if kind == "head" else th["body"])
        floor = floor if floor is not None else (size if kind == "head" and size >= 36 else BODY_MIN)
        size, floor = round(size * S), round(floor * S)
        fitted, ok = fit(text, w, h, size, min(floor, size), font, bold, para_gap=gap)
        if not ok and n is not None:
            what = "the list" if items else ("the title" if kind == "head" else "the text")
            self.issues.append(f"slide {n}: {what} doesn't fit even at {fitted:g}pt: cut words or split the slide")
        return {"t": "text", "x": x, "y": y, "w": w, "h": h, "text": text, "size": fitted, "color": color, "font": font,
                "bold": bold, "italic": italic, "align": align, "valign": valign, "path": path, "items": items, "gap": gap}

    def math(self, x, y, w, h, tex, color, size=40, path=None):
        return {"t": "math", "x": x, "y": y, "w": w, "h": h, "tex": tex, "color": color, "size": round(size * S), "path": path}

    def title(self, s, n, color=None, y=TITLE_Y, size=36):
        return self.text(M, y, W - 2 * M, TITLE_H, s.get("title", ""), size, color or self.th["ink"], f"slides.{n - 1}.title",
                         kind="head", bold=True, valign="b", n=n, floor=28)

    def number(self, n, dark=False):
        return {"t": "text", "x": W - M - 1.2, "y": H - .48, "w": 1.2, "h": .3, "text": str(n), "size": 12,
                "color": self.th["on_dark_soft"] if dark else self.th["muted"], "font": self.th["body"], "bold": False,
                "italic": False, "align": "r", "valign": "m", "path": None, "items": False, "gap": 0}

    def icon_circle(self, x, y, d, glyph, fill, color="FFFFFF", size=None):
        return [self.rect(x, y, d, d, fill, "ellipse"),
                {"t": "text", "x": x, "y": y, "w": d, "h": d, "text": str(glyph), "size": min(round(size * S), round(d * 72 * .5)) if size else round(d * 72 * .45),
                 "color": color, "font": self.th["body"], "bold": True, "italic": False, "align": "c", "valign": "m",
                 "path": None, "items": False, "gap": 0, "glyph": True}]

    @staticmethod
    def unify(els, *suffixes):
        """Siblings (all card texts, all step titles…) share one size: the smallest any of them needed."""
        for suf in suffixes:
            group = [e for e in els if e.get("t") == "text" and re.search(suf, e.get("path") or "")]
            if len(group) > 1:
                m = min(e["size"] for e in group)
                for e in group:
                    e["size"] = m

    # layouts -----------------------------------------------------------
    def plan(self) -> dict:
        slides = self.spec.get("slides") or []
        out = []
        for i, s in enumerate(slides, 1):
            lay = s.get("layout", "bullets")
            fn = getattr(self, "l_" + lay, None)
            if not fn:
                self.issues.append(f"slide {i}: unknown layout '{lay}' (shown as bullets)")
                fn = self.l_bullets
            bg, els = fn(s, i)
            self.unify(els, r"\.cards\.\d+\.title$", r"\.cards\.\d+\.text$", r"\.steps\.\d+\.title$", r"\.steps\.\d+\.text$",
                       r"\.stats\.\d+\.value$", r"\.stats\.\d+\.label$", r"\.(left|right)\.points$", r"\.(left|right)\.heading$",
                       r"\.points\.\d+$", r"\.terms\.\d+\.meaning$")
            out.append({"layout": lay, "bg": bg, "elements": els, "notes": s.get("notes", ""), "dark": bg != self.th["bg"]})
        self.lint(slides)
        return {"title": self.spec.get("title", "Presentation"), "w": W, "h": H, "theme": self.th, "slides": out,
                "issues": self.issues, "minutes": self.spec.get("minutes")}

    def l_title(self, s, n):
        th, p = self.th, f"slides.{n - 1}"
        els = [self.rect(W - 4.6, -1.6, 7.2, 7.2, th["secondary"], "ellipse", alpha=.82),
               self.rect(W - 2.3, 4.6, 3.4, 3.4, th["accent"], "ellipse", alpha=.35)]
        if s.get("kicker"):
            els.append(self.text(M, 1.75, 8.6, .45, s["kicker"].upper(), 14, th["accent"], p + ".kicker", bold=True, n=n))
        els.append(self.text(M, 2.25, 8.9, 2.1, s.get("title", ""), 44, th["on_dark"], p + ".title", kind="head", bold=True,
                             valign="b", n=n, floor=32))
        if s.get("subtitle"):
            els.append(self.text(M, 4.5, 8.6, 1.0, s["subtitle"], 20, th["on_dark_soft"], p + ".subtitle", n=n, floor=16))
        meta = " · ".join(x for x in (self.spec.get("author"), s.get("date") or self.spec.get("date")) if x)
        if meta:
            els.append(self.text(M, 6.3, 8.6, .45, meta, 14, th["on_dark_soft"], None, n=n))
        return th["primary"], els

    def l_section(self, s, n):
        th, p = self.th, f"slides.{n - 1}"
        num = s.get("number") or f"{sum(1 for x in self.spec['slides'][:n] if x.get('layout') == 'section'):02d}"
        els = [self.rect(W - 3.1, 1.2, 5.2, 5.2, th["secondary"], "ellipse", alpha=.85),
               self.text(M, 1.35, 4, 1.65, str(num), 64, th["accent"], p + ".number", kind="head", bold=True, valign="b", n=n),
               self.text(M, 3.1, 9.2, 1.6, s.get("title", ""), 40, th["on_dark"], p + ".title", kind="head", bold=True, n=n, floor=30)]
        if s.get("subtitle"):
            els.append(self.text(M, 4.75, 9, 1.0, s["subtitle"], 20, th["on_dark_soft"], p + ".subtitle", n=n, floor=16))
        return th["primary"], els

    def _visual(self, v, x, y, w, h, n):
        th, p = self.th, f"slides.{n - 1}.visual"
        els = [self.rect(x, y, w, h, th["tint"], "round")]
        if v.get("equation"):
            els.append(self.math(x + .25, y + .3, w - .5, h - (1.5 if v.get("caption") else .6), v["equation"], th["ink"], 40, p + ".equation"))
        elif v.get("stat"):
            st = v["stat"]
            els.append(self.text(x + .3, y + h * .2, w - .6, 1.5, str(st.get("value", "")), 66, th["accent_text"], p + ".stat.value",
                                 kind="head", bold=True, align="c", valign="m", n=n, floor=40))
            els.append(self.text(x + .3, y + h * .2 + 1.55, w - .6, 1.0, st.get("label", ""), 16, th["muted"], p + ".stat.label",
                                 align="c", n=n))
        elif v.get("image"):
            els = [{"t": "image", "x": x, "y": y, "w": w, "h": h - (.7 if v.get("caption") else 0), "src": v["image"], "path": p + ".image"}]
        elif v.get("icon"):
            d = min(w, h) * .42
            els += self.icon_circle(x + (w - d) / 2, y + h * .22, d, v["icon"], th["primary"], size=round(d * 72 * .42))
        if v.get("caption"):
            els.append(self.text(x + .25, y + h - 1.15 if not v.get("image") else y + h - .62, w - .5, .55 if v.get("image") else 1.0,
                                 v["caption"], 14, th["muted"], p + ".caption", align="c", n=n, floor=CAPTION_MIN))
        return els

    def l_bullets(self, s, n):
        th, p = self.th, f"slides.{n - 1}"
        pts = [str(x) for x in (s.get("points") or [])][:7]
        if len(s.get("points") or []) > 7:
            self.issues.append(f"slide {n}: {len(s['points'])} points is too many for one slide (showing 7): split it")
        els = [self.title(s, n)]
        vis = s.get("visual") or {}
        tw = W - 2 * M - (4.55 if vis else 0)
        if pts:
            gap = .22
            row_h = (BODY_B - BODY_Y - gap * (len(pts) - 1)) / len(pts)
            size, ok = round(22 * S), False
            while size >= round(BODY_MIN * S):
                if all(text_height(t, tw - .75, size, th["body"]) <= min(row_h, 1.9) for t in pts):
                    ok = True
                    break
                size -= 1
            size = max(size, round(BODY_MIN * S))
            if not ok:
                self.issues.append(f"slide {n}: the points don't fit even at {BODY_MIN}pt: cut words or split the slide")
            used = [min(row_h, max(.5, text_height(t, tw - .75, size, th["body"]))) for t in pts]
            total = sum(used) + gap * (len(pts) - 1)
            y = BODY_Y + max(0, (BODY_B - BODY_Y - total) / 2 * .5)
            for i, (t, hh) in enumerate(zip(pts, used)):
                d = .42
                els += self.icon_circle(M, y + .05, d, i + 1, th["accent"] if i == 0 else th["primary"], size=14)
                els.append({**self.text(M + .7, y, tw - .75, hh, t, size / S, th["ink"], f"{p}.points.{i}", n=None), "size": size})
                y += hh + gap
        if vis:
            els += self._visual(vis, W - M - 4.25, BODY_Y, 4.25, BODY_B - BODY_Y, n)
        return th["bg"], els + [self.number(n)]

    def l_cards(self, s, n):
        th, p = self.th, f"slides.{n - 1}"
        cards = (s.get("cards") or [])[:6]
        els = [self.title(s, n)]
        if not cards:
            return th["bg"], els + [self.number(n)]
        cols = len(cards) if len(cards) <= 3 else (2 if len(cards) == 4 else 3)
        rows = math.ceil(len(cards) / cols)
        g = .35
        cw = (W - 2 * M - g * (cols - 1)) / cols
        ch = (BODY_B - BODY_Y - g * (rows - 1)) / rows
        d = .7 if rows == 1 else .55
        need = max(text_height(c.get("text", ""), cw - .7, 18 * S, th["body"]) for c in cards) + text_height(cards[0].get("title", ""), cw - .7, 22 * S, th["head"], True)
        ch = min(ch, max(2.2 if rows == 1 else 1.8, .45 + d + .25 + need + .45))
        for i, c in enumerate(cards):
            r, k = divmod(i, cols)
            x, y = M + k * (cw + g), BODY_Y + r * (ch + g)
            els.append(self.rect(x, y, cw, ch, th["tint"], "round"))
            els += self.icon_circle(x + .35, y + .35, d, c.get("icon") or (i + 1), th["accent"] if i == 0 else th["primary"])
            th_h = text_height(c.get("title", ""), cw - .7, 22 * S, th["head"], True)
            ty = y + .35 + d + .2
            els.append(self.text(x + .35, ty, cw - .7, th_h, c.get("title", ""), 22, th["ink"], f"{p}.cards.{i}.title",
                                 kind="head", bold=True, n=n, floor=16))
            els.append(self.text(x + .35, ty + th_h + .05, cw - .7, y + ch - (ty + th_h + .05) - .25, c.get("text", ""), 18, th["ink"],
                                 f"{p}.cards.{i}.text", n=n))
        return th["bg"], els + [self.number(n)]

    def l_stats(self, s, n):
        th, p = self.th, f"slides.{n - 1}"
        st = (s.get("stats") or [])[:4]
        els = [self.title(s, n)]
        k = max(1, len(st))
        g = .4
        cw = (W - 2 * M - g * (k - 1)) / k
        take = s.get("takeaway")
        ch = 3.3 if take else BODY_B - BODY_Y - .2
        for i, x in enumerate(st):
            xx = M + i * (cw + g)
            els.append(self.rect(xx, BODY_Y + .1, cw, ch, th["tint"], "round"))
            els.append(self.text(xx + .2, BODY_Y + .45, cw - .4, 1.4, str(x.get("value", "")), 66 if k <= 3 else 54,
                                 th["accent_text"] if i == 0 else th["primary"], f"{p}.stats.{i}.value", kind="head", bold=True,
                                 align="c", valign="m", n=n, floor=36))
            els.append(self.text(xx + .3, BODY_Y + 2.0, cw - .6, ch - 2.0, x.get("label", ""), 20, th["ink"], f"{p}.stats.{i}.label",
                                 align="c", n=n))
        if take:
            els.append(self.text(M, BODY_Y + 3.75, W - 2 * M, BODY_B - BODY_Y - 3.75, take, 26, th["ink"], p + ".takeaway",
                                 italic=True, kind="head", n=n, floor=16))
        return th["bg"], els + [self.number(n)]

    def l_equation(self, s, n):
        th, p = self.th, f"slides.{n - 1}"
        els = [self.title(s, n)]
        terms = (s.get("terms") or [])[:5]
        top_h = 2.3
        els.append(self.rect(M, BODY_Y, W - 2 * M, top_h, th["tint"], "round"))
        els.append(self.math(M + .4, BODY_Y + .25, W - 2 * M - .8, top_h - .5, s.get("equation", ""), th["ink"], 48, p + ".equation"))
        y = BODY_Y + top_h + .35
        lw = (W - 2 * M) * (.55 if terms else 1)
        if s.get("explanation"):
            els.append(self.text(M, y, lw - .3, BODY_B - y, s["explanation"], 22, th["ink"], p + ".explanation", n=n))
        if terms:
            x0 = M + lw + .1
            rh = min(.72, (BODY_B - y) / len(terms))
            for i, t in enumerate(terms):
                yy = y + i * rh
                els.append(self.math(x0, yy + .06, 1.3, rh - .12, t.get("symbol", ""), th["accent_text"], 26, f"{p}.terms.{i}.symbol"))
                els.append(self.text(x0 + 1.45, yy, W - M - x0 - 1.45, rh, t.get("meaning", ""), 20, th["ink"],
                                     f"{p}.terms.{i}.meaning", valign="m", n=n))
        return th["bg"], els + [self.number(n)]

    def l_compare(self, s, n):
        th, p = self.th, f"slides.{n - 1}"
        els = [self.title(s, n)]
        g = .45
        cw = (W - 2 * M - g) / 2
        sides = [s.get("left") or {}, s.get("right") or {}]
        pts_all = [[str(x) for x in (c.get("points") or [])][:6] for c in sides]
        need = max(text_height(p_, cw - .8, 20 * S, th["body"], para_gap=.25) for p_ in pts_all) if any(pts_all) else 1
        bh = min(BODY_B - BODY_Y, max(3.2, 1.3 + need + .45))
        for k, side in enumerate(("left", "right")):
            c, pts = sides[k], pts_all[k]
            x = M + k * (cw + g)
            col = th["primary"] if k == 0 else th["accent"]
            els.append(self.rect(x, BODY_Y, cw, bh, th["tint"] if k == 0 else th["tint2"], "round"))
            els.append(self.rect(x + .3, BODY_Y + .3, cw - .6, .66, col, "round"))
            els.append(self.text(x + .45, BODY_Y + .3, cw - .9, .66, c.get("heading", ""), 22,
                                 "FFFFFF" if contrast(col, "FFFFFF") >= 3 else th["ink"], f"{p}.{side}.heading", kind="head", bold=True,
                                 valign="m", n=n, floor=16))
            els.append(self.text(x + .4, BODY_Y + 1.25, cw - .8, bh - 1.5, pts, 20, th["ink"], f"{p}.{side}.points",
                                 n=n, items=True, gap=.2))
        return th["bg"], els + [self.number(n)]

    def l_steps(self, s, n):
        th, p = self.th, f"slides.{n - 1}"
        st = (s.get("steps") or [])[:5]
        els = [self.title(s, n)]
        k = max(1, len(st))
        g = .3
        cw = (W - 2 * M - g * (k - 1)) / k
        d = .8
        cy = BODY_Y + .35
        if k > 1:
            els.append(self.rect(M + cw / 2, cy + d / 2 - .03, (k - 1) * (cw + g), .06, th["line"]))
        for i, x in enumerate(st):
            xx = M + i * (cw + g)
            els += self.icon_circle(xx + (cw - d) / 2, cy, d, x.get("icon") or i + 1, th["accent"] if i == k - 1 else th["primary"], size=22)
            els.append(self.text(xx, cy + d + .3, cw, .8, x.get("title", ""), 22, th["ink"], f"{p}.steps.{i}.title", kind="head", bold=True,
                                 align="c", n=n, floor=16))
            els.append(self.text(xx + .05, cy + d + 1.15, cw - .1, BODY_B - (cy + d + 1.15), x.get("text", ""), 18, th["ink"],
                                 f"{p}.steps.{i}.text", align="c", n=n))
        return th["bg"], els + [self.number(n)]

    def l_image(self, s, n):
        th, p = self.th, f"slides.{n - 1}"
        els = [self.title(s, n)]
        pts = [str(x) for x in (s.get("points") or [])][:5]
        iw = (W - 2 * M) * (.6 if pts else 1)
        ih = BODY_B - BODY_Y - (.6 if s.get("caption") else 0)
        els.append({"t": "image", "x": M, "y": BODY_Y, "w": iw, "h": ih, "src": s.get("image", ""), "path": p + ".image"})
        if s.get("caption"):
            els.append(self.text(M, BODY_B - .5, iw, .5, s["caption"], 12, th["muted"], p + ".caption", align="c", n=n, floor=CAPTION_MIN))
        if pts:
            x = M + iw + .4
            els.append(self.rect(x, BODY_Y, W - M - x, BODY_B - BODY_Y, th["tint"], "round"))
            els.append(self.text(x + .3, BODY_Y + .3, W - M - x - .6, BODY_B - BODY_Y - .6, pts, 20, th["ink"], p + ".points",
                                 n=n, items=True, gap=.2))
        return th["bg"], els + [self.number(n)]

    def l_chart(self, s, n):
        th, p = self.th, f"slides.{n - 1}"
        els = [self.title(s, n)]
        take = s.get("takeaway")
        cw = (W - 2 * M) * (.66 if take else 1)
        els.append({"t": "chart", "x": M, "y": BODY_Y, "w": cw, "h": BODY_B - BODY_Y, "chart": s.get("chart") or {}, "path": p + ".chart"})
        if take:
            x = M + cw + .4
            els.append(self.rect(x, BODY_Y, W - M - x, BODY_B - BODY_Y, th["primary"], "round"))
            els.append(self.text(x + .35, BODY_Y + .4, W - M - x - .7, BODY_B - BODY_Y - .8, take, 24, "FFFFFF", p + ".takeaway",
                                 kind="head", bold=True, valign="m", n=n, floor=16))
        return th["bg"], els + [self.number(n)]

    def l_table(self, s, n):
        th, p = self.th, f"slides.{n - 1}"
        rows = (s.get("rows") or [])[:10]
        head = s.get("header") or []
        rh = min(.72, (BODY_B - BODY_Y - (.6 if s.get("caption") else 0)) / max(1, len(rows) + 1))
        els = [self.title(s, n), {"t": "table", "x": M, "y": BODY_Y, "w": W - 2 * M, "h": rh * (len(rows) + 1), "header": head,
                                  "rows": rows, "size": round((18 if rh >= .66 else (16 if rh >= .55 else 13)) * S), "path": p + ".rows"}]
        if len(s.get("rows") or []) > 10:
            self.issues.append(f"slide {n}: a table of {len(s['rows'])} rows won't read from the back of the room: show the top 10")
        if s.get("caption"):
            els.append(self.text(M, BODY_B - .5, W - 2 * M, .5, s["caption"], 12, th["muted"], p + ".caption", n=n, floor=CAPTION_MIN))
        return th["bg"], els + [self.number(n)]

    def l_code(self, s, n):
        th, p = self.th, f"slides.{n - 1}"
        els = [self.title(s, n)]
        code = str(s.get("code", "")).rstrip()
        lines = code.split("\n")
        cap = s.get("caption")
        longest = max((len(x) for x in lines), default=0)
        cw = (W - 2 * M) * ((.72 if longest * .6 * 16 / 72 > (W - 2 * M) * .64 - .8 else .64) if cap else 1)
        size = round(18 * S)
        while size > round(11 * S) and (len(lines) * size * 1.25 / 72 > BODY_B - BODY_Y - .5 or longest * .6 * size / 72 > cw - .85):
            size -= 1
        if longest * .6 * size / 72 > cw - .85:
            self.issues.append(f"slide {n}: a code line of {longest} characters is too wide: shorten it (it would be cut off)")
        if len(lines) * size * 1.25 / 72 > BODY_B - BODY_Y - .5:
            self.issues.append(f"slide {n}: {len(lines)} lines of code is too long to read on a slide: show the key 10-15")
        bh = min(BODY_B - BODY_Y, len(lines) * size * 1.25 / 72 + .7)
        els.append(self.rect(M, BODY_Y, cw, bh, "1E1E2E", "round"))
        els.append({"t": "code", "x": M + .35, "y": BODY_Y + .3, "w": cw - .7, "h": bh - .55, "code": code, "size": size,
                    "color": "E5E7EB", "font": th["code"], "path": p + ".code"})
        if cap:
            x = M + cw + .4
            els.append(self.text(x, BODY_Y, W - M - x, bh, cap, 22, th["ink"], p + ".caption", kind="head", italic=True, valign="m", n=n))
        return th["bg"], els + [self.number(n)]

    def l_quote(self, s, n):
        th, p = self.th, f"slides.{n - 1}"
        els = [self.text(M + .2, .6, 2, 1.6, "\u201C", 120, th["accent"], None, kind="head", bold=True),
               self.text(M + 1.0, 1.9, W - 2 * M - 2.0, 3.4, s.get("quote", ""), 32, th["ink"], p + ".quote", kind="head",
                         italic=True, valign="m", n=n, floor=22)]
        if s.get("by"):
            els.append(self.text(M + 1.0, 5.5, W - 2 * M - 2.0, .5, "— " + s["by"], 18, th["muted"], p + ".by", n=n))
        return th["tint"], els + [self.number(n)]

    def l_closing(self, s, n):
        th, p = self.th, f"slides.{n - 1}"
        pts = [str(x) for x in (s.get("points") or [])][:5]
        els = [self.rect(W - 4.0, 3.2, 6.0, 6.0, th["secondary"], "ellipse", alpha=.85),
               self.text(M, .9, W - 2 * M - 2, 1.3, s.get("title", "Thank you"), 44, th["on_dark"], p + ".title", kind="head",
                         bold=True, n=n, floor=32)]
        y = 2.55
        hh = max([.6] + [min(1.15, text_height(t, 8.6, 22 * S, th["body"])) for t in pts])
        for i, t in enumerate(pts):
            els += self.icon_circle(M, y + .05, .42, "✓", th["accent"], color=th["primary"] if lum(th["accent"]) > .4 else "FFFFFF", size=15)
            els.append(self.text(M + .7, y - .02, 8.6, hh, t, 22, th["on_dark"], f"{p}.points.{i}", n=n, floor=BODY_MIN))
            y += hh + .25
        if s.get("contact"):
            els.append(self.text(M, H - 1.05, 8, .5, s["contact"], 16, th["on_dark_soft"], p + ".contact", n=n))
        return th["primary"], els

    # checks ---------------------------------------------------------------
    def lint(self, slides):
        lays = [s.get("layout", "bullets") for s in slides]
        for i, s in enumerate(slides, 1):
            t = str(s.get("title", "")).strip()
            if t.endswith(".") and not t.endswith("..."):
                self.issues.append(f"slide {i}: titles don't end with a period")
            if s.get("layout") not in ("title", "section", "quote") and not str(s.get("notes", "")).strip():
                self.issues.append(f"slide {i}: no speaker notes (what you'll say)")
        for i in range(2, len(lays)):
            if lays[i] == lays[i - 1] == lays[i - 2] and lays[i] not in ("section",):
                self.issues.append(f"slides {i - 1}-{i + 1}: three '{lays[i]}' slides in a row: vary the layout")
                break
        mins = self.spec.get("minutes")
        if mins:
            est = estimate_minutes(self.spec)
            content = sum(1 for x in lays if x not in ("title", "section", "closing"))
            if est > mins * 1.15:
                self.issues.append(f"about {est:g} min of slides for a {mins}-min talk: cut to {max(1, round(mins / 1.75))} content slides "
                                   f"(you have {content}), or move detail to backup slides after the closing")
            elif est < mins * .6 and mins >= 6:
                self.issues.append(f"only about {est:g} min of slides for a {mins}-min talk: there's room for an example or a demo")


def plan(spec: dict) -> dict:
    return Planner(spec).plan()


def estimate_minutes(spec: dict) -> float:
    lays = [s.get("layout", "bullets") for s in spec.get("slides") or []]
    return round(sum(.4 if x in ("title", "section", "closing") else 1.75 for x in lays), 1)


# ------------------------------------------------------------------ inline markup

def runs(text: str) -> list[tuple[str, bool, bool, bool]]:
    """'a **b** $x^2$' -> [(text, bold, italic, is_math)]."""
    out = []
    for part in re.split(r"(\$[^$\n]+\$|\*\*[^*]+\*\*|(?<![\w*])\*[^*\n]+\*(?![\w*]))", str(text)):
        if not part:
            continue
        if part.startswith("$") and part.endswith("$") and len(part) > 1:
            out.append((part[1:-1], False, False, True))
        elif part.startswith("**"):
            out.append((part[2:-2], True, False, False))
        elif part.startswith("*") and len(part) > 1:
            out.append((part[1:-1], False, True, False))
        else:
            out.append((part, False, False, False))
    return out


def _auto_bold(text: str) -> str:
    """'Label: rest' -> '**Label:** rest' (a common, readable slide pattern)."""
    m = re.match(r"^([^:*$]{2,40}):\s+(.+)$", text)
    return f"**{m.group(1)}:** {m.group(2)}" if m and "**" not in text else text


# ------------------------------------------------------------------ math images (PowerPoint)

def _mathtext(tex: str) -> str:
    t = tex.strip().strip("$")
    t = re.sub(r"\\[dt]frac", r"\\frac", t)
    t = re.sub(r"\\operatorname\{([^}]*)\}", r"\\mathrm{\1}", t)
    t = t.replace("\\displaystyle", "").replace("\\!", "").replace("\\left.", "").replace("\\right.", "")
    t = re.sub(r"\\(begin|end)\{(aligned|align\*?|gathered)\}", "", t).replace("&", "").replace("\\\\", r"\quad")
    t = t.replace("\\ell", "l").replace("\\boxed", "")
    return t


def math_png(tex: str, color: str, size_pt: float = 40, dpi: int = 300) -> tuple[bytes, float, float]:
    """Render LaTeX with matplotlib's mathtext. Returns (png, width_in, height_in) at size_pt."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig = plt.figure(figsize=(.01, .01))
    try:
        fig.text(0, 0, f"${_mathtext(tex)}$", fontsize=size_pt, color="#" + color)
        buf = io.BytesIO()
        fig.savefig(buf, dpi=dpi, transparent=True, bbox_inches="tight", pad_inches=.04, format="png")
    finally:
        plt.close(fig)
    from PIL import Image

    data = buf.getvalue()
    w, h = Image.open(io.BytesIO(data)).size
    return data, w / dpi, h / dpi


# ------------------------------------------------------------------ PowerPoint

def to_pptx(spec: dict, resolve_image=None) -> tuple[bytes, list[str]]:
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.dml.color import RGBColor
    from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.oxml.ns import qn
    from pptx.util import Emu, Inches, Pt

    from .telegram import latex_to_text

    pl = plan(spec)
    th = pl["theme"]
    issues = list(pl["issues"])
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(W), Inches(H)
    prs.core_properties.title = spec.get("title", "")
    prs.core_properties.author = spec.get("author", "") or "UniHarness"
    blank = prs.slide_layouts[6]
    RGB = lambda h: RGBColor.from_string(h)  # noqa: E731
    AL = {"l": PP_ALIGN.LEFT, "c": PP_ALIGN.CENTER, "r": PP_ALIGN.RIGHT}
    VA = {"t": MSO_ANCHOR.TOP, "m": MSO_ANCHOR.MIDDLE, "b": MSO_ANCHOR.BOTTOM}

    def shape_alpha(shp, alpha):
        if alpha <= 0:
            return
        srgb = shp.fill._xPr.find(qn("a:solidFill")).find(qn("a:srgbClr"))
        a = srgb.makeelement(qn("a:alpha"), {"val": str(int((1 - alpha) * 100000))})
        srgb.append(a)

    def add_runs(par, text, size, color, font, bold, italic):
        for t, b, i, is_math in runs(text):
            r = par.add_run()
            r.text = latex_to_text(f"${t}$") if is_math else t
            f = r.font
            f.size, f.name, f.bold, f.italic = Pt(size), font, bold or b, italic or i or (is_math and bool(re.fullmatch(r"[A-Za-z]", t.strip())))
            f.color.rgb = RGB(color)
            if is_math:
                f.name = "Cambria Math"

    def bullet(par, color, size):
        pPr = par._p.get_or_add_pPr()
        pPr.set("marL", str(int(Emu(Inches(.3)))))
        pPr.set("indent", str(-int(Emu(Inches(.3)))))
        for tag in ("a:buNone", "a:buChar", "a:buAutoNum"):
            for e in pPr.findall(qn(tag)):
                pPr.remove(e)
        bc = pPr.makeelement(qn("a:buClr"), {})
        sc = bc.makeelement(qn("a:srgbClr"), {"val": color})
        bc.append(sc)
        pPr.append(bc)
        pPr.append(pPr.makeelement(qn("a:buSzPct"), {"val": "100000"}))
        pPr.append(pPr.makeelement(qn("a:buFont"), {"typeface": "Arial"}))
        pPr.append(pPr.makeelement(qn("a:buChar"), {"char": "•"}))

    for sl in pl["slides"]:
        slide = prs.slides.add_slide(blank)
        bg = slide.background.fill
        bg.solid()
        bg.fore_color.rgb = RGB(sl["bg"])
        for e in sl["elements"]:
            x, y, w, h = (Inches(e[k]) for k in ("x", "y", "w", "h"))
            t = e["t"]
            if t == "rect":
                kind = {"rect": MSO_SHAPE.RECTANGLE, "round": MSO_SHAPE.ROUNDED_RECTANGLE, "ellipse": MSO_SHAPE.OVAL}[e["shape"]]
                shp = slide.shapes.add_shape(kind, x, y, w, h)
                if e["shape"] == "round":
                    shp.adjustments[0] = min(.5, .18 / max(.3, min(e["w"], e["h"])))
                shp.fill.solid()
                shp.fill.fore_color.rgb = RGB(e["fill"])
                shape_alpha(shp, e.get("alpha") or 0)
                shp.line.fill.background()
                shp.shadow.inherit = False
                shp.name = "decor"
            elif t in ("text", "code"):
                tb = slide.shapes.add_textbox(x, y, w, h)
                tf = tb.text_frame
                tf.word_wrap = True
                tf.margin_left = tf.margin_right = Inches(.05 if t == "text" else 0)
                tf.margin_top = tf.margin_bottom = Inches(.03)
                tf.vertical_anchor = VA.get(e.get("valign", "t"), MSO_ANCHOR.TOP)
                if t == "code":
                    tf.word_wrap = False
                    for i, line in enumerate(e["code"].split("\n")):
                        par = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
                        r = par.add_run()
                        r.text = line or " "
                        r.font.size, r.font.name = Pt(e["size"]), e["font"]
                        r.font.color.rgb = RGB(e["color"])
                    tb.name = "code"
                    continue
                items = e["text"] if e.get("items") else [e["text"]]
                for i, item in enumerate(items):
                    par = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
                    par.alignment = AL.get(e["align"], PP_ALIGN.LEFT)
                    if e.get("items"):
                        bullet(par, th["accent_text"], e["size"])
                        par.space_after = Pt(e["size"] * .55)
                    item = _auto_bold(str(item)) if (e.get("items") or (e.get("path") or "").count(".points.")) else str(item)
                    if re.search(r"[\u0590-\u05FF]", item):  # Hebrew: right-to-left paragraph
                        par._p.get_or_add_pPr().set("rtl", "1")
                        if e["align"] == "l":
                            par.alignment = PP_ALIGN.RIGHT
                    add_runs(par, item, e["size"], e["color"], e["font"], e["bold"], e["italic"])
                tb.name = (e.get("path") or "text").split(".", 2)[-1]
            elif t == "math":
                try:
                    png, mw, mh = math_png(e["tex"], e["color"], e["size"])
                except Exception:
                    issues.append(f"{e.get('path')}: couldn't typeset ${e['tex']}$ for PowerPoint (shown as text)")
                    tb = slide.shapes.add_textbox(x, y, w, h)
                    tb.text_frame.word_wrap = True
                    tb.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
                    par = tb.text_frame.paragraphs[0]
                    par.alignment = PP_ALIGN.CENTER
                    add_runs(par, f"${e['tex']}$", min(40, e["size"]), e["color"], "Cambria Math", False, False)
                    continue
                s = min(1.0, e["w"] / mw, e["h"] / mh)
                pw, ph = mw * s, mh * s
                pic = slide.shapes.add_picture(io.BytesIO(png), Inches(e["x"] + (e["w"] - pw) / 2), Inches(e["y"] + (e["h"] - ph) / 2),
                                               Inches(pw), Inches(ph))
                pic.name = "equation"
                pic._element.nvPicPr.cNvPr.set("descr", e["tex"])
            elif t == "image":
                p = resolve_image(e["src"]) if resolve_image else None
                if not p or not Path(p).is_file():
                    issues.append(f"{e.get('path')}: image '{e['src']}' not found")
                    continue
                from PIL import Image

                iw, ih = Image.open(p).size
                s = min(e["w"] / (iw / 96), e["h"] / (ih / 96))
                pw, ph = iw / 96 * s, ih / 96 * s
                slide.shapes.add_picture(str(p), Inches(e["x"] + (e["w"] - pw) / 2), Inches(e["y"] + (e["h"] - ph) / 2), Inches(pw), Inches(ph))
            elif t == "chart":
                c = e["chart"]
                labels = [str(v) for v in c.get("labels") or []]
                series = c.get("series") or []
                if not labels or not series:
                    issues.append(f"{e.get('path')}: chart needs labels and series")
                    continue
                cd = CategoryChartData()
                cd.categories = labels
                for sr in series:
                    cd.add_series(sr.get("name", ""), [float(v) for v in sr.get("values", [])][: len(labels)])
                kind = {"bar": XL_CHART_TYPE.COLUMN_CLUSTERED, "column": XL_CHART_TYPE.COLUMN_CLUSTERED, "hbar": XL_CHART_TYPE.BAR_CLUSTERED,
                        "line": XL_CHART_TYPE.LINE_MARKERS, "pie": XL_CHART_TYPE.PIE}.get(c.get("type", "bar"), XL_CHART_TYPE.COLUMN_CLUSTERED)
                gf = slide.shapes.add_chart(kind, x, y, w, h, cd)
                ch = gf.chart
                ch.font.size, ch.font.name = Pt(16), th["body"]
                ch.font.color.rgb = RGB(th["muted"])
                ch.has_title = False
                ch.has_legend = len(series) > 1 or kind == XL_CHART_TYPE.PIE
                if ch.has_legend:
                    ch.legend.position = XL_LEGEND_POSITION.BOTTOM
                    ch.legend.include_in_layout = False
                cols = [th["primary"], th["accent"], th["secondary"], mix(th["primary"], "FFFFFF", .55)]
                plot = ch.plots[0]
                plot.has_data_labels = True
                dl = plot.data_labels
                dl.font.size, dl.font.color.rgb = Pt(15), RGB(th["ink"])
                if c.get("unit"):
                    dl.number_format, dl.number_format_is_linked = f'0.##"{c["unit"]}"', False
                if kind == XL_CHART_TYPE.PIE:
                    for i, pt in enumerate(plot.series[0].points):
                        pt.format.fill.solid()
                        pt.format.fill.fore_color.rgb = RGB(cols[i % len(cols)] if i < len(cols) else mix(cols[i % 2], "FFFFFF", .6))
                else:
                    if kind != XL_CHART_TYPE.LINE_MARKERS:
                        plot.gap_width = 70
                    for i, sr in enumerate(plot.series):
                        col = RGB(cols[i % len(cols)])
                        if kind == XL_CHART_TYPE.LINE_MARKERS:
                            sr.format.line.color.rgb, sr.format.line.width = col, Pt(3)
                            sr.marker.format.fill.solid()
                            sr.marker.format.fill.fore_color.rgb = col
                            sr.smooth = False
                        else:
                            sr.format.fill.solid()
                            sr.format.fill.fore_color.rgb = col
                    va = ch.value_axis
                    va.has_major_gridlines = True
                    va.major_gridlines.format.line.color.rgb = RGB(th["line"])
                    va.format.line.fill.background()
                    va.tick_labels.font.size = Pt(14)
                    if c.get("y_label"):
                        va.has_title = True
                        va.axis_title.text_frame.text = c["y_label"]
                        va.axis_title.text_frame.paragraphs[0].runs[0].font.size = Pt(14)
                    ca = ch.category_axis
                    ca.tick_labels.font.size = Pt(15)
                    ca.format.line.color.rgb = RGB(th["line"])
                gf.name = "chart"
            elif t == "table":
                head, rows = e["header"], e["rows"]
                ncol = max([len(head)] + [len(r) for r in rows] or [1])
                nrow = len(rows) + (1 if head else 0)
                if not nrow:
                    continue
                tbl = slide.shapes.add_table(nrow, ncol, x, y, w, h).table
                tpr = tbl._tbl.tblPr
                sid = tpr.find(qn("a:tableStyleId"))
                if sid is not None:
                    sid.text = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"  # "No Style, No Grid": our own fills and rules follow
                all_rows = ([head] if head else []) + rows
                for r, row in enumerate(all_rows):
                    for c in range(ncol):
                        cell = tbl.cell(r, c)
                        cell.fill.solid()
                        is_head = bool(head) and r == 0
                        cell.fill.fore_color.rgb = RGB(th["primary"] if is_head else (th["tint"] if r % 2 == 0 else "FFFFFF"))
                        cell.margin_left = cell.margin_right = Inches(.12)
                        tf = cell.text_frame
                        tf.paragraphs[0].text = ""
                        val = str(row[c]) if c < len(row) else ""
                        add_runs(tf.paragraphs[0], val, e["size"], "FFFFFF" if is_head else th["ink"], th["body"], is_head, False)
                        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        if sl.get("notes"):
            slide.notes_slide.notes_text_frame.text = latex_to_text(str(sl["notes"]))
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue(), issues


# ------------------------------------------------------------------ storage

class Decks:
    def __init__(self, root: Path):
        self.root = Path(root)

    def path(self, did: str) -> Path:
        if not re.fullmatch(r"[a-z0-9-]{3,80}", did or ""):
            raise ValueError("bad deck id")
        return self.root / did / "deck.json"

    def get(self, did: str) -> dict | None:
        try:
            p = self.path(did)
        except ValueError:
            return None
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None

    def save(self, did: str, spec: dict) -> None:
        p = self.path(did)
        p.parent.mkdir(parents=True, exist_ok=True)
        spec["updated"] = time.time()
        # keep the last few versions so an edit can be undone
        if p.exists():
            hist = p.parent / "history"
            hist.mkdir(exist_ok=True)
            (hist / f"{int(time.time() * 1000)}.json").write_text(p.read_text(encoding="utf-8"), encoding="utf-8")
            for old in sorted(hist.glob("*.json"))[:-20]:
                old.unlink()
        p.write_text(json.dumps(spec, ensure_ascii=False, indent=1), encoding="utf-8")

    def create(self, spec: dict) -> str:
        base = re.sub(r"[^a-z0-9]+", "-", str(spec.get("title", "deck")).lower()).strip("-")[:40] or "deck"
        did = f"{base}-{secrets.token_hex(2)}"
        spec.setdefault("created", time.time())
        self.save(did, spec)
        return did

    def undo(self, did: str) -> dict | None:
        hist = self.path(did).parent / "history"
        vs = sorted(hist.glob("*.json")) if hist.exists() else []
        if not vs:
            return None
        spec = json.loads(vs[-1].read_text(encoding="utf-8"))
        self.path(did).write_text(json.dumps(spec, ensure_ascii=False, indent=1), encoding="utf-8")
        vs[-1].unlink()
        return spec

    def list(self) -> list[dict]:
        out = []
        if self.root.exists():
            for p in self.root.glob("*/deck.json"):
                try:
                    d = json.loads(p.read_text(encoding="utf-8"))
                except ValueError:
                    continue
                out.append({"id": p.parent.name, "title": d.get("title", ""), "course": d.get("course"), "slides": len(d.get("slides") or []),
                            "updated": d.get("updated", 0), "minutes": d.get("minutes")})
        return sorted(out, key=lambda d: -d["updated"])


def set_path(spec: dict, path: str, value) -> None:
    """slides.3.points.1 = value (creates nothing new except list items one past the end)."""
    keys = path.split(".")
    cur = spec
    for k in keys[:-1]:
        cur = cur[int(k)] if isinstance(cur, list) else cur.setdefault(k, {})
    last = keys[-1]
    if isinstance(cur, list):
        i = int(last)
        if i == len(cur):
            cur.append(value)
        else:
            cur[i] = value
    else:
        cur[last] = value


def apply_ops(spec: dict, ops: dict) -> dict:
    slides = spec.setdefault("slides", [])
    for k in ("title", "author", "minutes", "theme", "date"):
        if k in ops:
            spec[k] = ops[k]
    for d in sorted({int(i) for i in ops.get("delete") or []}, reverse=True):
        if 1 <= d <= len(slides):
            slides.pop(d - 1)
    for r in ops.get("replace") or []:
        i = int(r["slide"])
        if 1 <= i <= len(slides):
            slides[i - 1] = r["content"]
    for m in ops.get("move") or []:
        a, b = int(m["from"]), int(m["to"])
        if 1 <= a <= len(slides):
            s = slides.pop(a - 1)
            slides.insert(max(0, min(len(slides), b - 1)), s)
    for ins in ops.get("insert") or []:
        at = int(ins.get("before", len(slides) + 1))
        slides.insert(max(0, min(len(slides), at - 1)), ins["content"])
    for e in ops.get("edit") or []:
        set_path(spec, e["path"], e["value"])
    return spec
