"""Optics: a paraxial ray tracer that draws textbook ray diagrams, plus helpers for optics calculations.

Used by the tutor's `draw_optics` tool, and importable inside run_python as `optics`
(e.g. `optics.thin_lens(f=10, do=30)`, `optics.gaussian_w(z, w0, wl)`, `optics.draw({...})`).

Conventions (paraxial, light starts travelling in +x):
- Thin lens: focal length f (> 0 converging, < 0 diverging).
- Mirror: focal length f = R/2 (> 0 concave, i.e. converging; < 0 convex; omit or None for plane). Light reverses.
- Refracting surface ("interface"): n1 on the left, n2 on the right, radius R (> 0: centre of curvature to the right;
  omit for flat).
- Aperture: an opening of half-height h. Screen: absorbs rays (and shows where they land).
A ray is (x, y, u, d): position, height, slope dy/ds along its own direction of travel, and direction d = ±1 along x.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

INF = float("inf")
POWER = ("lens", "mirror", "interface")
EPS = 1e-9


# --------------------------------------------------------------------------- tracing
@dataclass
class Ray:
    x: float
    y: float
    u: float
    d: int = 1
    pts: list = field(default_factory=list)  # (x, y) points of the real path
    blocked: bool = False
    hits: list = field(default_factory=list)  # (element index, x, y)


def _norm_elements(elements: list[dict]) -> list[dict]:
    out = []
    for i, e in enumerate(elements or []):
        e = dict(e)
        t = e.get("type", "lens")
        if t not in ("lens", "mirror", "interface", "aperture", "screen"):
            raise ValueError(f"element {i}: unknown type {t!r} (lens, mirror, interface, aperture, screen)")
        e["type"] = t
        e["x"] = float(e.get("x", 0.0))
        if t == "lens":
            if e.get("f") in (None, 0):
                raise ValueError(f"element {i}: a lens needs a non-zero focal length f")
            e["f"] = float(e["f"])
        if t == "mirror":
            f = e.get("f")
            if f is None and e.get("R") not in (None, 0):
                f = float(e["R"]) / 2
            e["f"] = INF if f in (None, 0) else float(f)
        if t == "interface":
            e["n1"], e["n2"] = float(e.get("n1", 1.0)), float(e.get("n2", 1.5))
            R = e.get("R")
            e["R"] = INF if R in (None, 0) else float(R)
        e["h"] = float(e["h"]) if e.get("h") not in (None, 0) else None
        e["_i"] = i
        out.append(e)
    return sorted(out, key=lambda e: e["x"])


def _apply(e: dict, r: Ray, ideal: bool) -> bool:
    """Apply element e to ray r at the element. Returns False if the ray stops there."""
    t, y = e["type"], r.y
    h = e.get("h")
    if not ideal and h is not None and abs(y) > h + EPS and t != "screen":
        return False
    if t == "lens":
        r.u -= y / e["f"]
    elif t == "mirror":
        if e["f"] != INF:
            r.u -= y / e["f"]
        r.d = -r.d
    elif t == "interface":
        n1, n2, R = e["n1"], e["n2"], e["R"]
        P = 0.0 if R == INF else (n2 - n1) / R
        if r.d > 0:
            r.u = (n1 * r.u - y * P) / n2
        else:
            r.u = (n2 * r.u - y * P) / n1
    elif t == "screen":
        return ideal
    return True


def trace(ray: Ray, elems: list[dict], ideal: bool = False, max_hits: int = 40, on_hit=None) -> Ray:
    """Trace a ray through the sorted elements. ideal=True ignores apertures, rims and screens (for imaging)."""
    ray.pts.append((ray.x, ray.y))
    for _ in range(max_hits):
        ahead = [e for e in elems if (e["x"] - ray.x) * ray.d > EPS]
        if not ahead:
            break
        e = min(ahead, key=lambda e: abs(e["x"] - ray.x))
        if ideal and e["type"] in ("aperture", "screen"):  # transparent when finding images
            ray.y += ray.u * abs(e["x"] - ray.x)
            ray.x = e["x"]
            continue
        ray.y += ray.u * abs(e["x"] - ray.x)
        ray.x = e["x"]
        ray.pts.append((ray.x, ray.y))
        ray.hits.append((e["_i"], ray.x, ray.y))
        if not _apply(e, ray, ideal):
            ray.blocked = True
            break
        if on_hit:
            on_hit(e, ray)
    return ray


def _intersect(r1: Ray, r2: Ray):
    """Where the two (infinite) lines of the rays' current segments cross: (X, Y), or None if parallel."""
    m1, m2 = r1.u * r1.d, r2.u * r2.d  # dy/dx
    if abs(m1 - m2) < 1e-12:
        return None
    X = (r2.y - r1.y + m1 * r1.x - m2 * r2.x) / (m1 - m2)
    return X, r1.y + m1 * (X - r1.x)


@dataclass
class Imaging:
    images: list = field(default_factory=list)  # dicts: x, y, real, after (element index), m
    final: dict | None = None
    at_infinity: bool = False


def find_images(elems: list[dict], obj: dict) -> Imaging:
    """Images (intermediate and final) of the object's tip, found by tracing two ideal rays through the power elements."""
    power = [e for e in elems if e["type"] in POWER]
    res = Imaging()
    if not power:
        return res
    if obj.get("at_infinity"):
        a = math.radians(float(obj.get("angle_deg", 0.0)))
        x0 = power[0]["x"] - 1.0
        r1, r2 = Ray(x0, 0.0, math.tan(a)), Ray(x0, 1.0, math.tan(a))
        h_obj = None
    else:
        x0, h_obj = float(obj.get("x", -1.0)), float(obj.get("h", 1.0))
        r1, r2 = Ray(x0, h_obj, 0.0), Ray(x0, h_obj, -h_obj / (power[0]["x"] - x0) if power[0]["x"] != x0 else 0.1)
        if abs(r2.u - r1.u) < 1e-12:
            r2.u = 0.1
    states = []

    def grab(states):
        def cb(e, r):
            if e["type"] in POWER:
                states.append((e, Ray(r.x, r.y, r.u, r.d)))
        return cb

    s1, s2 = [], []
    trace(r1, elems, ideal=True, on_hit=grab(s1))
    trace(r2, elems, ideal=True, on_hit=grab(s2))
    seq = [(a[0], a[1], b[1]) for a, b in zip(s1, s2)]
    for k, (e, a, b) in enumerate(seq):
        p = _intersect(a, b)
        last = k == len(seq) - 1
        if p is None:
            if last:
                res.at_infinity = True
            continue
        X, Y = p
        ahead = (X - a.x) * a.d > EPS
        if not last:
            nxt = seq[k + 1][0]["x"]
            # a real intermediate image sits between this element and the next one the light meets
            if not (ahead and (nxt - X) * a.d > 0):
                continue
        im = {"x": X, "y": Y, "real": bool(ahead), "after": e["_i"], "final": last}
        if h_obj:
            im["m"] = Y / h_obj
        res.images.append(im)
        if last:
            res.final = im
    return res


# --------------------------------------------------------------------------- rays to draw
def _first_power(elems, x0):
    for e in elems:
        if e["type"] in POWER and e["x"] > x0:
            return e
    return None


def make_rays(elems: list[dict], obj: dict, mode: str = "principal", n: int = 5) -> list[tuple[Ray, str, str]]:
    """Rays to draw: list of (ray, colour, name)."""
    out = []
    if obj.get("at_infinity"):
        a = math.tan(math.radians(float(obj.get("angle_deg", 0.0))))
        e = _first_power(elems, -INF)
        if e is None:
            return out
        h = e.get("h") or 1.0
        x0 = e["x"] - max(abs(e.get("f", 1.0)) if e.get("f") not in (None, INF) else 1.0, 1.0) * 1.2
        k = max(n, 3)
        for j in range(k):
            yl = -0.85 * h + 1.7 * h * j / (k - 1)  # height at the element
            out.append((Ray(x0, yl - a * (e["x"] - x0), a), _ramp(j, k), "beam"))
        return out
    x0, h0 = float(obj.get("x", -1.0)), float(obj.get("h", 1.0))
    e = _first_power(elems, x0)
    if e is None:
        return [(Ray(x0, h0, 0.0), "#dc2626", "ray")]
    xe, he = e["x"], (e.get("h") or max(abs(h0) * 1.6, 1.0))
    if mode in ("principal", "all"):
        out.append((Ray(x0, h0, 0.0), "#dc2626", "parallel ray"))
        if e["type"] == "lens":
            out.append((Ray(x0, h0, -h0 / (xe - x0)), "#16a34a", "chief ray (through centre)"))
            xf = xe - e["f"]
            if abs(xf - x0) > 1e-9:
                out.append((Ray(x0, h0, -h0 / (xf - x0)), "#2563eb", "focal ray"))
        elif e["type"] == "mirror":
            out.append((Ray(x0, h0, -h0 / (xe - x0)), "#16a34a", "ray to the vertex"))
            if e["f"] != INF:
                xf, xc = xe - e["f"], xe - 2 * e["f"]
                if abs(xf - x0) > 1e-9:
                    out.append((Ray(x0, h0, -h0 / (xf - x0)), "#2563eb", "focal ray"))
                if abs(xc - x0) > 1e-9 and mode == "all":
                    out.append((Ray(x0, h0, -h0 / (xc - x0)), "#9333ea", "ray through C"))
        else:
            out.append((Ray(x0, h0, -h0 / (xe - x0)), "#16a34a", "ray to the vertex"))
    if mode in ("fan", "all", "marginal"):
        k = max(n, 2) if mode != "marginal" else 2
        ys = np.linspace(-0.9 * he, 0.9 * he, k) if mode != "marginal" else [0.95 * he, -0.95 * he]
        src = h0 if mode != "marginal" else 0.0
        for j, yl in enumerate(ys):
            out.append((Ray(x0, src, (yl - src) / (xe - x0)), "#ea580c" if mode == "marginal" else _ramp(j, k, alt=True), "fan ray"))
    return out


def _ramp(j, k, alt=False):
    import matplotlib.cm as cm

    c = (cm.viridis if alt else cm.plasma)(0.1 + 0.75 * j / max(k - 1, 1))
    return "#%02x%02x%02x" % tuple(int(255 * v) for v in c[:3])


# --------------------------------------------------------------------------- drawing
def draw(spec: dict, path: str | None = None):
    """Draw a ray diagram from a spec; returns (fig, info). Saves a PNG when path is given.

    spec = {
      "elements": [{"type": "lens", "x": 0, "f": 10, "h": 4, "label": "L1"}, ...],
      "object": {"x": -25, "h": 2}  or  {"at_infinity": true, "angle_deg": 3},
      "rays": "principal" | "fan" | "marginal" | "all" | "none",  "n_rays": 5,
      "show_image": true, "show_focal_points": true, "show_virtual": true,
      "title": "...", "units": "cm", "x_range": [xmin, xmax], "notes": [{"x":..,"y":..,"text":..}]
    }
    """
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    elems = _norm_elements(spec.get("elements"))
    obj = dict(spec.get("object") or {"x": (elems[0]["x"] if elems else 0) - 20, "h": 2})
    mode = spec.get("rays", "principal")
    units = (" " + spec["units"]) if spec.get("units") else ""
    imaging = find_images(elems, obj)
    rays = make_rays(elems, obj, mode, int(spec.get("n_rays", 5))) if mode != "none" else []

    # extent
    xs = [e["x"] for e in elems] + ([obj["x"]] if not obj.get("at_infinity") else [])
    for e in elems:
        f = e.get("f")
        if e["type"] in ("lens", "mirror") and f not in (None, INF):
            xs += [e["x"] - f, e["x"] + f] if e["type"] == "lens" else [e["x"] - f]
    span = (max(xs) - min(xs)) if len(xs) > 1 else 20.0
    span = max(span, 1.0)
    far = []
    for im in imaging.images:
        if abs(im["x"] - np.mean(xs)) < 3 * span:
            xs.append(im["x"])
        else:
            far.append(im)
    if spec.get("x_range"):
        xmin, xmax = map(float, spec["x_range"])
    else:
        pad = 0.12 * (max(xs) - min(xs) + 1e-9) + 0.02 * span
        xmin, xmax = min(xs) - pad, max(xs) + pad
        if obj.get("at_infinity"):
            xmin = min(xmin, elems[0]["x"] - 0.35 * span)
        if mode != "none" and not any(e["type"] == "screen" for e in elems):
            xmax += 0.08 * span
            xmin -= 0.02 * span
    hs = [abs(e["h"]) for e in elems if e.get("h")] + [abs(obj.get("h", 0) or 0)]
    hs += [abs(im["y"]) for im in imaging.images if im not in far]
    ymax = max(hs + [1.0]) * 1.35

    fig, ax = plt.subplots(figsize=(11, 4.9))
    fig.patch.set_facecolor("white")
    ax.axhline(0, color="#9ca3af", lw=0.9, ls=(0, (6, 4)), zorder=0)

    # media shading for refracting surfaces
    ifs = [e for e in elems if e["type"] == "interface"]
    for k, e in enumerate(ifs):
        x_end = ifs[k + 1]["x"] if k + 1 < len(ifs) else xmax
        if e["n2"] > 1.0001:
            ax.axvspan(e["x"], x_end, color="#bae6fd", alpha=min(0.15 + 0.25 * (e["n2"] - 1), 0.55), lw=0, zorder=0)
            ax.text((e["x"] + x_end) / 2, -ymax * 0.93, f"n = {e['n2']:g}", ha="center", fontsize=9, color="#0369a1")
    # rays
    for r0, col, name in rays:
        r = trace(Ray(r0.x, r0.y, r0.u, r0.d), elems)
        pts = list(r.pts)
        if not r.blocked:
            end = xmax if r.d > 0 else xmin
            pts.append((end, r.y + r.u * abs(end - r.x)))
        P = np.array(pts)
        ax.plot(P[:, 0], P[:, 1], color=col, lw=1.6, zorder=3, solid_capstyle="round")
        for (xa, ya), (xb, yb) in zip(pts[:-1], pts[1:]):
            if abs(xb - xa) > 0.04 * (xmax - xmin):
                xm, ym = (xa + xb) / 2, (ya + yb) / 2
                ax.annotate("", xy=(xm + (xb - xa) * 0.01, ym + (yb - ya) * 0.01), xytext=(xm, ym),
                            arrowprops=dict(arrowstyle="-|>", color=col, lw=0, mutation_scale=13), zorder=4)
        # virtual extension back to a virtual final image
        fi = imaging.final
        if spec.get("show_virtual", True) and fi and not fi["real"] and not r.blocked and fi not in far:
            ax.plot([r.x, fi["x"]], [r.y, r.y + r.u * r.d * (fi["x"] - r.x)], color=col, lw=1.1, ls=(0, (4, 3)), alpha=0.75, zorder=2)

    # elements
    for e in elems:
        x, h, t = e["x"], e.get("h") or ymax / 1.5, e["type"]
        lab = e.get("label")
        if t == "lens":
            conv = e["f"] > 0
            ax.plot([x, x], [-h, h], color="#0f172a", lw=2.2, zorder=5)
            dl = ymax * 0.05
            for sg in (1, -1):  # converging: heads point out; diverging: heads point in
                tip, tail = (sg * h, sg * (h - dl)) if conv else (sg * (h - dl), sg * h)
                ax.annotate("", xy=(x, tip), xytext=(x, tail),
                            arrowprops=dict(arrowstyle="-|>", color="#0f172a", lw=2, mutation_scale=18), zorder=5)
            lab = lab or f"f = {e['f']:g}{units}"
        elif t == "mirror":
            yy = np.linspace(-h, h, 60)
            # schematic curvature; concave (f > 0) has its edges toward the incoming light (smaller x)
            sag = 0.0 if e["f"] == INF else 0.02 * (xmax - xmin) * np.sign(e["f"])
            ax.plot(x - sag * (yy / h) ** 2, yy, color="#0f172a", lw=2.4, zorder=5)
            for yv in np.linspace(-h, h, 11):
                xv = x - sag * (yv / h) ** 2
                ax.plot([xv, xv + 0.018 * (xmax - xmin)], [yv, yv - 0.05 * ymax], color="#64748b", lw=1, zorder=4)
            lab = lab or ("plane mirror" if e["f"] == INF else f"{'concave' if e['f'] > 0 else 'convex'} mirror, f = {e['f']:g}{units}")
        elif t == "interface":
            yy = np.linspace(-h, h, 60)
            sag = 0.0 if e["R"] == INF else float(np.clip(h * h / (2 * e["R"]), -0.15 * span, 0.15 * span))
            ax.plot(x + sag * (yy / h) ** 2, yy, color="#0369a1", lw=2, zorder=5)
            lab = lab or (f"n {e['n1']:g}→{e['n2']:g}" + ("" if e["R"] == INF else f", R = {e['R']:g}{units}"))
        elif t == "aperture":
            for s in (1, -1):
                ax.plot([x, x], [s * h, s * ymax * 0.97], color="#0f172a", lw=4, zorder=5, solid_capstyle="butt")
            lab = lab or "stop"
        elif t == "screen":
            ax.plot([x, x], [-ymax * 0.9, ymax * 0.9], color="#475569", lw=5, alpha=0.7, zorder=5)
            lab = lab or "screen"
        ax.text(x, (h if t not in ("screen", "aperture") else ymax * 0.9) + ymax * 0.07, lab, ha="center", fontsize=9.5, color="#0f172a", zorder=6,
                bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="none", alpha=0.8))
        if spec.get("show_focal_points", True) and t in ("lens", "mirror") and e["f"] != INF:
            f = e["f"]
            pts = [(x - f, "F"), (x + f, "F′")] if t == "lens" else [(x - f, "F"), (x - 2 * f, "C")]
            for xp, nm in pts:
                if xmin <= xp <= xmax:
                    ax.plot([xp], [0], "o", ms=5, color="#0f172a", zorder=6)
                    ax.text(xp, -ymax * 0.1, nm, ha="center", va="top", fontsize=10, zorder=6)

    # object
    def arrow(xa, ha, col, ls="-", txt=None):
        ax.annotate("", xy=(xa, ha), xytext=(xa, 0), arrowprops=dict(arrowstyle="-|>", color=col, lw=2.6, ls=ls, mutation_scale=16), zorder=7)
        if txt:
            ax.text(xa, ha + np.sign(ha or 1) * ymax * 0.05, txt, ha="center", va="bottom" if ha >= 0 else "top", fontsize=9.5, color=col, zorder=7)

    if obj.get("at_infinity"):
        ax.text(xmin + 0.02 * (xmax - xmin), ymax * 0.85, f"object at ∞ ({float(obj.get('angle_deg', 0)):g}°)", fontsize=9.5, color="#334155")
    else:
        arrow(obj["x"], float(obj.get("h", 1)), "#0f172a", txt=obj.get("label", "object"))
    if spec.get("show_image", True):
        for k, im in enumerate(imaging.images):
            if im in far:
                continue
            col = "#7c3aed" if im["final"] else "#94a3b8"
            name = ("image" if im["final"] else f"intermediate image {k + 1}") + ("" if im["real"] else " (virtual)")
            if obj.get("at_infinity"):
                ax.plot([im["x"]], [im["y"]], "o", color=col, ms=7, zorder=7)
                ax.text(im["x"], im["y"] + ymax * 0.06, name, ha="center", fontsize=9.5, color=col)
            else:
                arrow(im["x"], im["y"], col, ls="-" if im["real"] else "--", txt=name)
    # Distances are geometric lengths; signed conventions differ between courses.
    if len(elems) == 1 and elems[0]["type"] in ("lens", "mirror") and not obj.get("at_infinity"):
        x = elems[0]["x"]
        distances = [("u", obj["x"], -0.72)]
        if spec.get("show_image", True) and imaging.final and imaging.final not in far:
            distances.append(("v", imaging.final["x"], -0.87))
        for label, end, level in distances:
            y = ymax * level
            ax.annotate("", xy=(x, y), xytext=(end, y),
                        arrowprops=dict(arrowstyle="<->", color="#475569", lw=1))
            ax.text((x + end) / 2, y, f"{label} = {abs(x - end):.3g}{units}",
                    ha="center", va="bottom", fontsize=9, color="#334155")
    for nt in spec.get("notes") or []:
        ax.text(float(nt["x"]), float(nt["y"]), nt["text"], fontsize=9.5, color="#b91c1c",
                bbox=dict(boxstyle="round,pad=0.25", fc="#fff7ed", ec="#fdba74"))
    if far and spec.get("show_image", True):
        ax.text(xmax, -ymax * 0.97, "image off the page at x = " + ", ".join(f"{im['x']:.3g}" for im in far) + units, ha="right", fontsize=9, color="#7c3aed")
    if imaging.at_infinity and spec.get("show_image", True):
        ax.text(xmax, -ymax * 0.97, "final image at infinity (rays leave parallel)", ha="right", fontsize=9, color="#7c3aed")

    # legend for principal rays
    names = {}
    for _, col, name in rays:
        if name not in ("fan ray", "beam"):
            names.setdefault(name, col)
    if names:
        from matplotlib.lines import Line2D

        ax.legend([Line2D([0], [0], color=c, lw=2) for c in names.values()], list(names), loc="upper right", fontsize=8.5, framealpha=0.85)
    ax.set_xlim(xmin, xmax)
    ax.set_ylim(-ymax, ymax)
    ax.set_xlabel(f"x{f' ({units.strip()})' if units else ''}  →  light travels left to right", fontsize=9, color="#475569")
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.tick_params(labelsize=8, colors="#64748b")
    if spec.get("title"):
        ax.set_title(spec["title"], fontsize=12.5, loc="left")
    fig.tight_layout()
    if path:
        fig.savefig(path, dpi=130)
    info = describe(elems, obj, imaging, units)
    return fig, info


def draw_snell(spec: dict):
    """Light hitting a flat surface, with exact angles (no small-angle approximation); returns (fig, info).

    spec = {"n1": 1.5, "n2": 1.0, "angles_deg": [30, 41.8, 50], "show_outcome": true, "title": "..."}
    One panel per angle (up to 4): incident, reflected and refracted rays, or total internal reflection.
    show_outcome false draws only the incident ray, for the learner to predict the rest.
    """
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Arc

    n1, n2 = float(spec["n1"]), float(spec["n2"])
    angles = [float(a) for a in spec["angles_deg"]]
    if min(n1, n2) < 1:
        raise ValueError("n1 and n2 must be at least 1")
    if not 1 <= len(angles) <= 4 or not all(0 <= a < 90 for a in angles):
        raise ValueError("give 1 to 4 angles, each from 0 up to (not including) 90 degrees from the normal")
    shown = spec.get("show_outcome", True)
    crit = math.degrees(math.asin(n2 / n1)) if n1 > n2 else None
    fig, axes = plt.subplots(1, len(angles), figsize=(max(5.2, 4.1 * len(angles)), 4.7), squeeze=False)
    fig.patch.set_facecolor("white")
    info = [f"critical angle = {crit:.2f} deg" if crit is not None else "no critical angle (n1 <= n2)"]

    def ray(ax, a, b, col, alpha=1.0):
        ax.plot([a[0], b[0]], [a[1], b[1]], color=col, lw=2.4, alpha=alpha, zorder=4, solid_capstyle="round")
        m, d = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), (b[0] - a[0], b[1] - a[1])
        ax.annotate("", xy=(m[0] + 0.05 * d[0], m[1] + 0.05 * d[1]), xytext=m,
                    arrowprops=dict(arrowstyle="-|>", color=col, alpha=alpha, lw=0, mutation_scale=18), zorder=5)

    def angle(ax, start, end, text, col, r=0.32):
        if end - start < 1:
            return
        ax.add_patch(Arc((0, 0), 2 * r, 2 * r, theta1=start, theta2=end, color=col, lw=1.4, zorder=5))
        mid = math.radians((start + end) / 2)
        ax.text((r + 0.17) * math.cos(mid), (r + 0.17) * math.sin(mid), text, color=col, ha="center", va="center", fontsize=10, zorder=6,
                bbox=dict(boxstyle="round,pad=0.1", fc="white", ec="none", alpha=0.75))

    for ax, a in zip(axes[0], angles):
        t, s = math.radians(a), n1 / n2 * math.sin(math.radians(a))
        for y, n in ((0, n1), (-1.15, n2)):
            ax.axhspan(y, y + 1.15, color="#bae6fd", alpha=min(0.08 + 0.55 * (n - 1), 0.7), lw=0, zorder=0)
        ax.axhline(0, color="#0369a1", lw=2, zorder=2)
        ax.plot([0, 0], [-1.05, 1.05], color="#64748b", lw=1, ls=(0, (5, 4)), zorder=1)
        ax.text(-1.1, 1.03, f"$n_1$ = {n1:g}", va="top", fontsize=11, color="#0369a1")
        ax.text(-1.1, -1.06, f"$n_2$ = {n2:g}", va="bottom", fontsize=11, color="#0369a1")
        ray(ax, (-math.sin(t), math.cos(t)), (0, 0), "#dc2626")
        angle(ax, 90, 90 + a, f"{a:g}°", "#dc2626")
        tir = s > 1 + EPS
        t2 = None if tir else math.asin(min(s, 1.0))
        if tir:
            info.append(f"theta1 = {a:g} deg: total internal reflection, no refracted ray")
            name = "total internal reflection"
        else:
            info.append(f"theta1 = {a:g} deg: theta2 = {math.degrees(t2):.2f} deg")
            name = f"$\\theta_2$ = {math.degrees(t2):.1f}°"
        if shown:
            # with a refracted ray, the reflected one is usually weak: draw it faint
            ray(ax, (0, 0), (math.sin(t), math.cos(t)), "#d97706", 1.0 if tir else 0.35)
            if tir:
                angle(ax, 90 - a, 90, f"{a:g}°", "#d97706")
            else:
                ray(ax, (0, 0), (math.sin(t2), -math.cos(t2)), "#2563eb")
                angle(ax, 270, 270 + math.degrees(t2), f"{math.degrees(t2):.1f}°", "#2563eb")
        ax.set_title(f"$\\theta_1$ = {a:g}°" + (f"  →  {name}" if shown else "  →  ?"), fontsize=11)
        ax.set(xlim=(-1.15, 1.15), ylim=(-1.15, 1.15), aspect="equal", xticks=[], yticks=[])
        for sp in ax.spines.values():
            sp.set_visible(False)
    if spec.get("title"):
        fig.suptitle(spec["title"], fontsize=12.5)
    fig.tight_layout()
    return fig, "\n".join(info)


def describe(elems, obj, imaging: Imaging, units="") -> str:
    lines = []
    for im in imaging.images:
        kind = "Final image" if im["final"] else "Intermediate image"
        s = f"{kind}: x = {im['x']:.4g}{units}, {'real' if im['real'] else 'virtual'}"
        if "m" in im:
            s += f", height {im['y']:.4g}{units} (m = {im['m']:.4g}, {'inverted' if im['m'] < 0 else 'upright'}, {'magnified' if abs(im['m']) > 1 else 'reduced'})"
        else:
            s += f", {im['y']:.4g}{units} off axis (for the given field angle)"
        lines.append(s)
    if imaging.at_infinity:
        lines.append("Final image at infinity (rays leave parallel).")
    if not lines:
        lines.append("No image formed (no lenses/mirrors/surfaces).")
    return "\n".join(lines)


# --------------------------------------------------------------------------- calculation helpers
def thin_lens(f: float, do: float) -> dict:
    """Thin lens / mirror equation with real-is-positive distances: 1/do + 1/di = 1/f. Returns di, m."""
    if abs(do - f) < 1e-15:
        return {"di": INF, "m": INF}
    di = 1 / (1 / f - 1 / do)
    return {"di": di, "m": -di / do}


def M_free(d: float, n: float = 1.0) -> np.ndarray:
    """Ray-transfer matrix for propagation over distance d (reduced: d/n)."""
    return np.array([[1.0, d / n], [0.0, 1.0]])


def M_lens(f: float) -> np.ndarray:
    return np.array([[1.0, 0.0], [-1.0 / f, 1.0]])


def M_mirror(R: float) -> np.ndarray:
    """Unfolded mirror (R > 0 concave)."""
    return np.array([[1.0, 0.0], [-2.0 / R, 1.0]])


def M_interface(n1: float, n2: float, R: float = INF) -> np.ndarray:
    """Refraction at a surface, for (y, angle) rays (not reduced angles)."""
    P = 0.0 if R == INF else (n2 - n1) / R
    return np.array([[1.0, 0.0], [-P / n2, n1 / n2]])


def system(*mats) -> np.ndarray:
    """Combine matrices given in the order the light meets them."""
    M = np.eye(2)
    for m in mats:
        M = np.asarray(m) @ M
    return M


def efl(M) -> float:
    """Effective focal length of a system matrix (-1/C)."""
    C = M[1][0]
    return INF if abs(C) < 1e-15 else -1.0 / C


def snell(n1: float, n2: float, theta1: float) -> float | None:
    """Refraction angle (radians), or None for total internal reflection."""
    s = n1 / n2 * math.sin(theta1)
    return None if abs(s) > 1 else math.asin(s)


def critical_angle(n1: float, n2: float) -> float | None:
    return math.asin(n2 / n1) if n1 > n2 else None


def brewster(n1: float, n2: float) -> float:
    return math.atan2(n2, n1)


def fresnel(n1: float, n2: float, theta1: float) -> dict:
    """Fresnel amplitude coefficients and power reflectance/transmittance for s and p polarisation."""
    t2 = snell(n1, n2, theta1)
    if t2 is None:
        return {"rs": 1.0, "rp": 1.0, "Rs": 1.0, "Rp": 1.0, "Ts": 0.0, "Tp": 0.0, "tir": True}
    c1, c2 = math.cos(theta1), math.cos(t2)
    rs = (n1 * c1 - n2 * c2) / (n1 * c1 + n2 * c2)
    rp = (n2 * c1 - n1 * c2) / (n2 * c1 + n1 * c2)
    ts, tp = 2 * n1 * c1 / (n1 * c1 + n2 * c2), 2 * n1 * c1 / (n2 * c1 + n1 * c2)
    return {"rs": rs, "rp": rp, "ts": ts, "tp": tp, "Rs": rs**2, "Rp": rp**2, "Ts": 1 - rs**2, "Tp": 1 - rp**2, "tir": False}


def thin_film_R(n0: float, n1: float, n2: float, d, wl) -> np.ndarray:
    """Normal-incidence reflectance of a single film (index n1, thickness d) between n0 and the substrate n2."""
    r01, r12 = (n0 - n1) / (n0 + n1), (n1 - n2) / (n1 + n2)
    delta = 2 * np.pi * n1 * np.asarray(d) / np.asarray(wl)
    r = (r01 + r12 * np.exp(2j * delta)) / (1 + r01 * r12 * np.exp(2j * delta))
    return np.abs(r) ** 2


# Gaussian beams (all lengths in the same unit)
def rayleigh_range(w0: float, wl: float, n: float = 1.0) -> float:
    return math.pi * w0**2 * n / wl


def gaussian_w(z, w0: float, wl: float, n: float = 1.0):
    zr = rayleigh_range(w0, wl, n)
    return w0 * np.sqrt(1 + (np.asarray(z) / zr) ** 2)


def gaussian_R(z, w0: float, wl: float, n: float = 1.0):
    zr = rayleigh_range(w0, wl, n)
    z = np.asarray(z, dtype=float)
    with np.errstate(divide="ignore"):
        return np.where(z == 0, np.inf, z * (1 + (zr / z) ** 2))


def q_param(z: float, w0: float, wl: float, n: float = 1.0) -> complex:
    return z + 1j * rayleigh_range(w0, wl, n)


def q_through(q: complex, M) -> complex:
    (A, B), (C, D) = M
    return (A * q + B) / (C * q + D)


def q_to_w_R(q: complex, wl: float, n: float = 1.0) -> tuple[float, float]:
    inv = 1 / q
    w = math.sqrt(-wl / (math.pi * n * inv.imag))
    R = INF if abs(inv.real) < 1e-15 else 1 / inv.real
    return w, R


# Diffraction & interference (Fraunhofer, intensities normalised to 1 on axis)
def single_slit(theta, a: float, wl: float):
    beta = np.pi * a * np.sin(theta) / wl
    return np.sinc(beta / np.pi) ** 2


def double_slit(theta, a: float, d: float, wl: float):
    return single_slit(theta, a, wl) * np.cos(np.pi * d * np.sin(theta) / wl) ** 2


def grating(theta, N: int, d: float, wl: float, a: float | None = None):
    phi = np.pi * d * np.sin(theta) / wl
    num, den = np.sin(N * phi), N * np.sin(phi)
    with np.errstate(divide="ignore", invalid="ignore"):
        I = np.where(np.abs(den) < 1e-12, 1.0, (num / np.where(den == 0, 1, den)) ** 2)
    return I * (single_slit(theta, a, wl) if a else 1.0)


def airy(theta, D: float, wl: float):
    from scipy.special import j1

    x = np.pi * D * np.sin(np.asarray(theta, dtype=float)) / wl
    with np.errstate(divide="ignore", invalid="ignore"):
        I = np.where(np.abs(x) < 1e-9, 1.0, (2 * j1(x) / np.where(x == 0, 1, x)) ** 2)
    return I


def fresnel_number(a: float, L: float, wl: float) -> float:
    return a**2 / (L * wl)


def propagate(field, dx: float, wl: float, z: float):
    """Angular-spectrum propagation of a sampled 1-D or 2-D complex field over distance z."""
    U = np.asarray(field, dtype=complex)
    k = 2 * np.pi / wl
    if U.ndim == 1:
        fx = np.fft.fftfreq(U.size, dx)
        kz = np.sqrt((k**2 - (2 * np.pi * fx) ** 2).astype(complex))
        return np.fft.ifft(np.fft.fft(U) * np.exp(1j * kz * z))
    fx, fy = np.fft.fftfreq(U.shape[1], dx), np.fft.fftfreq(U.shape[0], dx)
    FX, FY = np.meshgrid(fx, fy)
    kz = np.sqrt((k**2 - (2 * np.pi * FX) ** 2 - (2 * np.pi * FY) ** 2).astype(complex))
    return np.fft.ifft2(np.fft.fft2(U) * np.exp(1j * kz * z))


__all__ = [
    "draw", "thin_lens", "M_free", "M_lens", "M_mirror", "M_interface", "system", "efl", "snell", "critical_angle",
    "brewster", "fresnel", "thin_film_R", "rayleigh_range", "gaussian_w", "gaussian_R", "q_param", "q_through", "q_to_w_R",
    "single_slit", "double_slit", "grating", "airy", "fresnel_number", "propagate",
]
