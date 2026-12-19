"""Checks for circuits the tutor builds for the circuit lab (the simulator itself runs in the browser: web/circuit/).

Same conventions as web/circuit/engine.js: grid units, two-terminal parts from (x1,y1) to (x2,y2), three-terminal parts at
(x1,y1) with rot/flip, wires join at endpoints, and a terminal that lands on a wire's middle joins that wire.
"""

from __future__ import annotations

import re

TWO = {"wire", "resistor", "capacitor", "inductor", "vsource", "acsource", "isource", "switch", "diode", "led", "probe"}
THREE = {"npn": [(0, 0), (2, -2), (2, 2)], "pnp": [(0, 0), (2, -2), (2, 2)], "nmos": [(0, 0), (2, -2), (2, 2)],
         "pmos": [(0, 0), (2, -2), (2, 2)], "opamp": [(0, -1), (0, 1), (4, 0)]}
TYPES = TWO | set(THREE) | {"ground"}
ALIASES = {"r": "resistor", "c": "capacitor", "l": "inductor", "battery": "vsource", "dc": "vsource", "voltage": "vsource",
           "ac": "acsource", "sine": "acsource", "current": "isource", "gnd": "ground", "bjt": "npn", "transistor": "npn",
           "mosfet": "nmos", "op-amp": "opamp", "voltmeter": "probe"}
VALUE_KEYS = {"resistor": "r", "capacitor": "c", "inductor": "l", "vsource": "v", "isource": "i", "acsource": "amp"}
PREFIX = {"f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "μ": 1e-6, "m": 1e-3, "k": 1e3, "K": 1e3, "M": 1e6, "G": 1e9, "T": 1e12}


def parse_value(v) -> float:
    if isinstance(v, (int, float)):
        return float(v)
    s = re.sub(r"\s*(ohms?|Ohms?|Ω|Hz|[VAFHs])$", "", str(v).strip())
    m = re.match(r"^([-+]?\d*\.?\d+(?:e[-+]?\d+)?)\s*meg", s, re.I)
    if m:
        return float(m.group(1)) * 1e6
    m = re.match(r"^([-+]?\d*\.?\d+(?:e[-+]?\d+)?)\s*([fpnuµμmkKMGT]?)", s)
    if not m:
        raise ValueError(f"can't read the value '{v}'")
    return float(m.group(1)) * (PREFIX[m.group(2)] if m.group(2) else 1.0)


def _rot(dx, dy, rot, flip):
    if flip:
        dy = -dy
    for _ in range(int(rot or 0) % 4):
        dx, dy = -dy, dx
    return dx, dy


def terminals(e: dict) -> list[tuple[int, int]]:
    if e["type"] == "ground":
        return [(e["x1"], e["y1"])]
    if e["type"] in THREE:
        return [(e["x1"] + a, e["y1"] + b) for a, b in (_rot(dx, dy, e.get("rot"), e.get("flip")) for dx, dy in THREE[e["type"]])]
    return [(e["x1"], e["y1"]), (e["x2"], e["y2"])]


def _on_segment(p, a, b) -> bool:
    if p in (a, b):
        return False
    cross = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
    if cross:
        return False
    dot = (p[0] - a[0]) * (b[0] - a[0]) + (p[1] - a[1]) * (b[1] - a[1])
    return 0 < dot < (b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2


def normalise(spec: dict) -> tuple[dict, list[str]]:
    """Validate a circuit from the tutor. Returns (clean circuit, problems). Raises ValueError for unusable input."""
    els, problems = [], []
    for i, raw in enumerate(spec.get("elements") or []):
        t = str(raw.get("type", "")).lower().strip()
        t = ALIASES.get(t, t)
        if t not in TYPES:
            raise ValueError(f"element {i}: unknown type '{raw.get('type')}'. Use one of: {', '.join(sorted(TYPES))}")
        e = {"type": t}
        try:
            e["x1"], e["y1"] = int(round(float(raw["x1"]))), int(round(float(raw["y1"])))
            if t in TWO:
                e["x2"], e["y2"] = int(round(float(raw["x2"]))), int(round(float(raw["y2"])))
                if (e["x1"], e["y1"]) == (e["x2"], e["y2"]):
                    raise ValueError(f"element {i} ({t}) has zero length")
        except KeyError as k:
            raise ValueError(f"element {i} ({t}) is missing {k}: two-terminal parts need x1,y1,x2,y2; others need x1,y1")
        if t in THREE:
            e["rot"], e["flip"] = int(raw.get("rot", 0)) % 4, bool(raw.get("flip", False))
        p = dict(raw.get("p") or {})
        for k in ("r", "c", "l", "v", "i", "amp", "freq", "offset", "value", "label", "wave", "beta", "vt", "k", "color", "closed", "gain", "vmax", "vmin"):
            if k in raw and k not in p:
                p[k] = raw[k]
        if "value" in p and t in VALUE_KEYS:
            p[VALUE_KEYS[t]] = p.pop("value")
        for k, v in list(p.items()):
            if k in ("label", "wave", "color", "closed"):
                continue
            try:
                p[k] = parse_value(v)
            except ValueError as ex:
                raise ValueError(f"element {i} ({t}): {ex}")
        e["p"] = p
        els.append(e)
    if not els:
        raise ValueError("the circuit has no elements")
    # connectivity, same rules as the engine
    pts = [pt for e in els for pt in terminals(e)]
    parent = {pt: pt for pt in pts}

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a, b):
        parent.setdefault(a, a)
        parent.setdefault(b, b)
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    for e in els:
        if e["type"] == "wire":
            union((e["x1"], e["y1"]), (e["x2"], e["y2"]))
    for e in els:
        if e["type"] == "wire":
            for pt in pts:
                if _on_segment(pt, (e["x1"], e["y1"]), (e["x2"], e["y2"])):
                    union(pt, (e["x1"], e["y1"]))
    count: dict = {}
    for e in els:
        for pt in terminals(e):
            r = find(pt)
            count[r] = count.get(r, 0) + 1
    grounds = {find((e["x1"], e["y1"])) for e in els if e["type"] == "ground"}
    if not grounds:
        problems.append("no ground: add {type: ground, x1, y1} on the reference node")
    for i, e in enumerate(els):
        if e["type"] in ("ground", "probe", "wire"):
            continue
        for k, pt in enumerate(terminals(e)):
            if count[find(pt)] < 2:
                problems.append(f"element {i} ({e['type']}) terminal {k + 1} at {pt} connects to nothing")
    roots = sorted({find(pt) for pt in pts})
    names = {r: ("0" if r in grounds else f"n{j}") for j, r in enumerate(roots, 1)}
    nodes = []
    for i, e in enumerate(els):
        nodes.append(f"{i}:{e['type']}" + "(" + ",".join(names[find(pt)] for pt in terminals(e)) + ")")
    out = {"title": spec.get("title") or "Circuit", "elements": els}
    for k in ("scope", "dt", "speed", "start", "analysis", "ac", "run"):
        if spec.get(k) is not None:
            out[k] = spec[k]
    if "dt" in out:
        out["dt"] = parse_value(out["dt"])
    out["_nodes"] = " ".join(nodes)
    return out, problems
