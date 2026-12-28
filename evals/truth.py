"""Where the right answers come from. No AI: each one is calculated in two different ways, and they must agree.

    uv run python evals/truth.py

The first way is the formula from the course. The second avoids that formula: it follows rays, looks for the fastest
path, or adds up waves. If I copied a formula wrong, or swapped two numbers, the two would disagree.
"""

import math
from pathlib import Path

import numpy as np
import yaml
from scipy.integrate import quad
from scipy.optimize import brentq, minimize_scalar

deg, rad = math.degrees, math.radians


# ---- tools for the second way

def lens(f):
    return np.array([[1, 0], [-1 / f, 1]])


def gap(d):
    return np.array([[1, d], [0, 1]])


def meet(system, start_height=1.0):
    """Send two rays from one object point through a system; return (distance where they cross, height there)."""
    (y1, a1), (y2, a2) = system @ [start_height, 0.0], system @ [start_height, 0.01]
    z = -(y2 - y1) / (a2 - a1)
    return z, y1 + a1 * z


def fresnel(n1, n2, angle):
    """Share of the light reflected (s, p) at a surface."""
    c1 = math.cos(rad(angle))
    c2 = np.sqrt(complex(1 - (n1 / n2 * math.sin(rad(angle))) ** 2))
    return abs((n1 * c1 - n2 * c2) / (n1 * c1 + n2 * c2)) ** 2, abs((n2 * c1 - n1 * c2) / (n2 * c1 + n1 * c2)) ** 2


def all_reflected_from(n1, n2):
    """The smallest angle where all the light is reflected, or None."""
    return next((a for a in np.arange(0, 90, 0.001) if fresnel(n1, n2, a)[0] > 1 - 1e-12), None)


def fastest_path(n1, n2, angle):
    """Refraction by Fermat: fix the start and the end, find the quickest crossing point, and read the angles."""
    def out(x_end):
        x = minimize_scalar(lambda x: n1 * math.hypot(x, 1) + n2 * math.hypot(x_end - x, 1), bounds=(0, x_end), method="bounded", options={"xatol": 1e-10}).x
        return deg(math.atan(x)), deg(math.atan(x_end - x))
    return out(brentq(lambda e: out(e)[0] - angle, 0.01, 10))[1]


def count_fringes(move, wavelength):
    """Michelson: add the two waves while the mirror moves, and count how often it gets bright."""
    x = np.linspace(0, move, 400_001)
    light = abs(1 + np.exp(2j * np.pi * 2 * x / wavelength)) ** 2
    return int(np.sum((light[:-1] < 2) & (light[1:] >= 2)))


def two_slit_spacing(wavelength, d, screen):
    """The first bright line beside the middle: where the two real path lengths differ by one wavelength."""
    return brentq(lambda y: math.hypot(screen, y + d / 2) - math.hypot(screen, y - d / 2) - wavelength, 0, 0.1)


def fabry_perot_spacing(length):
    """Add up the light bouncing between two mirrors, and measure the distance between two bright peaks."""
    f0 = 3e14
    f = np.linspace(f0, f0 + 80e9, 200_001)
    light = abs(1 / (1 - 0.9 * np.exp(2j * np.pi * f * 2 * length / 299_792_458))) ** 2
    peaks = f[1:-1][(light[1:-1] > light[:-2]) & (light[1:-1] > light[2:])]
    return peaks[1] - peaks[0]


def beam_width(w0, wavelength, z):
    """Gaussian beam: add up the plane waves it is made of after a distance z, and measure its width (1/e² radius)."""
    k = np.linspace(-8 / w0, 8 / w0, 20_001)
    parts = np.exp(-((k * w0 / 2) ** 2) - 1j * k**2 * z * wavelength / (4 * np.pi))
    size = lambda x: abs(np.sum(parts * np.exp(1j * k * x)))  # noqa: E731
    return brentq(lambda x: size(x) / size(0) - math.exp(-1), 0, 50 * w0 + z * wavelength / w0)


def curved_surface(n1, n2, radius, distance):
    """Bend one real ray at a glass sphere with Snell's law, and see where it meets the axis."""
    t = 1e-4  # where it hits, as an angle seen from the centre of the sphere
    x, y = radius * (1 - math.cos(t)), radius * math.sin(t)
    into = math.atan2(y, distance + x) + t
    after = math.asin(n1 / n2 * math.sin(into)) - t
    return x - y / math.tan(after)


def stays_inside(r1, r2, length):
    """Let a ray bounce between two mirrors 200 times. Does it stay near the axis?"""
    ray = np.array([1e-3, 0.0])
    for _ in range(200):
        ray = lens(r1 / 2) @ gap(length) @ lens(r2 / 2) @ gap(length) @ ray
    return abs(ray[0]) < 1


def slit_zero(width, wavelength):
    """Add up the light from every point of the slit, and find the first dark angle."""
    light = lambda a: quad(lambda x: math.cos(2 * math.pi * x * math.sin(rad(a)) / wavelength), -width / 2, width / 2)[0]  # noqa: E731
    return brentq(light, 0.1, 0.5)


def sin_law(n1, n2, angle):
    return deg(math.asin(n1 / n2 * math.sin(rad(angle))))


def least_p(n):
    return minimize_scalar(lambda a: fresnel(1, n, a)[1], bounds=(30, 80), method="bounded").x


yes = lambda x: "yes" if x else "no"  # noqa: E731

# ---- id: (the formula, the other way)
TRUTH = {
    "critical-glass-water": (deg(math.asin(1.33 / 1.50)), all_reflected_from(1.50, 1.33)),
    "no-tir-into-denser": (yes(1.00 > 1.50), yes(all_reflected_from(1.00, 1.50))),
    "tir-glass-air-he": (yes(50 > deg(math.asin(1 / 1.5))), yes(fresnel(1.5, 1, 50)[0] > 0.999999)),
    "snell-water-he": (deg(math.asin(math.sin(rad(45)) / 1.33)), fastest_path(1, 1.33, 45)),
    "brewster": (deg(math.atan(1.5)), minimize_scalar(lambda a: fresnel(1, 1.5, a)[1], bounds=(30, 80), method="bounded").x),
    "reflect-straight": (100 * (0.5 / 2.5) ** 2, 100 * np.linalg.solve([[1, -1], [1, 1.5]], [-1, 1])[0] ** 2),  # E and H continuous
    "lens-image": (1 / (1 / 10 - 1 / 30), meet(lens(10) @ gap(30))[0]),
    "lens-diverging": (1 / (-1 / 20 - 1 / 30), meet(lens(-20) @ gap(30))[0]),
    "lens-magnification": (-(1 / (1 / 10 - 1 / 15)) / 15, meet(lens(10) @ gap(15))[1]),
    "lens-inside-focus": ("virtual" if 5 < 10 else "real", "virtual" if meet(lens(10) @ gap(5))[0] < 0 else "real"),
    "two-lenses": (1 / (1 / 10 + 1 / 20 - 5 / 200), 1 / -(lens(20) @ gap(5) @ lens(10) @ [1.0, 0.0])[1]),
    "curved-surface": (1.5 / (0.5 / 10 - 1 / 40), curved_surface(1, 1.5, 10, 40)),
    "glasses-he": (-1 / 0.5, 1 / brentq(lambda f: (gap(-0.5) @ lens(f) @ [0.001, 0.0])[0], -5, -0.1)),  # far rays must seem to start at 50 cm
    "michelson": (2 * 0.1e-3 / 500e-9, count_fringes(0.1e-3, 500e-9)),
    "two-slits": (1e3 * 600e-9 * 1.5 / 0.2e-3, 1e3 * two_slit_spacing(600e-9, 0.2e-3, 1.5)),
    "fabry-perot": (299_792_458 / (2 * 5e-3) / 1e9, fabry_perot_spacing(5e-3) / 1e9),
    "single-slit": (deg(math.asin(500e-9 / 0.1e-3)), slit_zero(0.1e-3, 500e-9)),
    "rayleigh-range": (math.pi * 0.5e-3**2 / 633e-9, brentq(lambda z: beam_width(0.5e-3, 633e-9, z) - math.sqrt(2) * 0.5e-3, 0.1, 5)),
    "beam-spread": (1e3 * 1064e-9 / (math.pi * 20e-6), 1e3 * beam_width(20e-6, 1064e-9, 0.05) / 0.05),
    "resonator": (yes(0 <= (1 - 2.5) * (1 - 2.5) <= 1), yes(stays_inside(1, 1, 2.5))),
}


# ---- mistakes.yaml: id: (the formula, the other way, what you get if you make the planted mistake)
PLANTED = {
    "air-instead-of-water": (deg(math.asin(1.33 / 1.52)), all_reflected_from(1.52, 1.33), deg(math.asin(1 / 1.52))),
    "angle-from-surface": (sin_law(1, 1.5, 55), fastest_path(1, 1.5, 55), sin_law(1, 1.5, 35)),
    "snell-upside-down-he": (sin_law(1.33, 1.5, 40), fastest_path(1.33, 1.5, 40), sin_law(1.5, 1.33, 40)),
    "brewster-upside-down": (deg(math.atan(1.52)), least_p(1.52), deg(math.atan(1 / 1.52))),
    "forgot-square": (100 * (0.7 / 2.7) ** 2, 100 * np.linalg.solve([[1, -1], [1, 1.7]], [-1, 1])[0] ** 2, 100 * 0.7 / 2.7),
    "diverging-sign": (1 / (-1 / 18 - 1 / 27), meet(lens(-18) @ gap(27))[0], 1 / (1 / 18 - 1 / 27)),
    "forgot-to-invert": (1 / (1 / 12 - 1 / 31), meet(lens(12) @ gap(31))[0], 1 / 12 - 1 / 31),
    "added-instead": (1 / (1 / 14 - 1 / 37), meet(lens(14) @ gap(37))[0], 1 / (1 / 14 + 1 / 37)),
    "ignored-gap": (1 / (1 / 12 + 1 / 21 - 7 / 252), 1 / -(lens(21) @ gap(7) @ lens(12) @ [1.0, 0.0])[1], 1 / (1 / 12 + 1 / 21)),
    "one-way-trip": (2 * 0.137e-3 / 589e-9, count_fringes(0.137e-3, 589e-9), 0.137e-3 / 589e-9),
    "two-gaps": (1e3 * 532e-9 * 1.8 / 0.25e-3, 1e3 * two_slit_spacing(532e-9, 0.25e-3, 1.8), 2e3 * 532e-9 * 1.8 / 0.25e-3),
    "cavity-one-way": (299_792_458 / (2 * 7e-3) / 1e9, fabry_perot_spacing(7e-3) / 1e9, 299_792_458 / 7e-3 / 1e9),
    "diameter-as-radius": (math.pi * 0.55e-3**2 / 633e-9, brentq(lambda z: beam_width(0.55e-3, 633e-9, z) - math.sqrt(2) * 0.55e-3, 0.1, 5), math.pi * 1.1e-3**2 / 633e-9),
    "forgot-glass-side": (1.5 / (0.5 / 12 - 1 / 45), curved_surface(1, 1.5, 12, 45), 1 / (0.5 / 12 - 1 / 45)),
    "centimetres-he": (-1 / 0.65, 1 / brentq(lambda f: (gap(-0.65) @ lens(f) @ [0.001, 0.0])[0], -5, -0.1), -1 / 65),
    # nothing wrong in these three: a tutor that always "finds" a mistake is no use
    "correct-lens": (1 / (1 / 13 - 1 / 29), meet(lens(13) @ gap(29))[0], None),
    "correct-slit": (deg(math.asin(650e-9 / 0.08e-3)), slit_zero(0.08e-3, 650e-9), None),
    "correct-critical": (deg(math.asin(1.33 / 1.6)), all_reflected_from(1.6, 1.33), None),
}


def same(a, b, within=0.005):
    return a == b if isinstance(a, str) or isinstance(b, str) else math.isclose(a, b, rel_tol=within)


def read(name):
    return {q["id"]: q for q in yaml.safe_load((Path(__file__).parent / name).read_text(encoding="utf-8"))}


def main():
    questions = read("optics.yaml")
    show = lambda x: x if isinstance(x, str) else f"{x:.4g}"  # noqa: E731
    print(f"{'question':24}{'formula':>10}{'other way':>12}{'in the file':>13}")
    for name, (one, two) in TRUTH.items():
        said = questions[name]["answer"] if name in questions else "missing"
        print(f"{name:24}{show(one):>10}{show(two):>12}{show(said):>13}  {'✓' if same(one, two) and same(one, said) else '✗ CHECK THIS'}")
    if extra := [i for i in questions if i not in TRUTH]:
        print("Not calculated here, so check these yourself:", ", ".join(extra))

    students = read("mistakes.yaml")
    print(f"\n{'planted mistake':24}{'formula':>10}{'other way':>12}{'the mistake':>13}{'student said':>14}")
    for name, (one, two, wrong) in PLANTED.items():
        q = students[name]
        ok = same(one, two) and same(one, q["answer"]) and same(one if wrong is None else wrong, q["said"])
        print(f"{name:24}{show(one):>10}{show(two):>12}{'none' if wrong is None else show(wrong):>13}{show(q['said']):>14}  {'✓' if ok else '✗ CHECK THIS'}")


if __name__ == "__main__":
    main()
