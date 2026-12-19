"""run_python: the agent's lab bench. Every computable claim gets checked here before it reaches you.

Each call runs in a fresh Python process (no state carries over between calls) with a timeout.
Figures are saved automatically and shown both to you and to the model, so it can look at
its own Bode plot before telling you what it shows.
"""

from __future__ import annotations

import subprocess
import sys
import textwrap
import time

from . import Tool, ToolContext, ToolResult, obj

PRELUDE = '''
import os, sys, math, cmath, warnings
warnings.filterwarnings("ignore")
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
try:
    import scipy
    from scipy import signal, integrate, linalg, optimize
except Exception:
    pass
try:
    import sympy as sp
except Exception:
    pass
try:
    import control as ct
except Exception:
    pass
try:
    from uniharness import optics  # ray tracing, ABCD, Gaussian beams, diffraction: see optics.__all__
except Exception:
    pass

_fig_counter = [0]
def _save_all_figures():
    for num in plt.get_fignums():
        fig = plt.figure(num)
        _fig_counter[0] += 1
        fig.savefig(f"__FIGPREFIX__{_fig_counter[0]}.png", dpi=110, bbox_inches="tight")
    plt.close("all")
plt.show = lambda *a, **k: _save_all_figures()
import atexit
atexit.register(_save_all_figures)
'''

MAX_OUT = 8000
MAX_IMAGES_TO_MODEL = 3


def _env():
    import os
    from pathlib import Path

    env = dict(os.environ)
    root = str(Path(__file__).resolve().parents[2])  # so `from uniharness import optics` works even uninstalled
    env["PYTHONPATH"] = root + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    return env


def run_python(args: dict, ctx: ToolContext) -> ToolResult:
    code = args.get("code", "")
    if not code.strip():
        return ToolResult("No code given.", is_error=True, summary="empty code")
    work = ctx.cfg.sessions_dir / f"{ctx.session.id}_files"
    work.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%H%M%S") + f"{time.time_ns() % 1000000:06d}"
    prefix = f"fig_{stamp}_"
    script = work / f"run_{stamp}.py"
    script.write_text(PRELUDE.replace("__FIGPREFIX__", prefix) + "\n" + textwrap.dedent(code), encoding="utf-8")
    before = set(work.glob("*.png"))
    try:
        proc = subprocess.run(
            [sys.executable, script.name],
            cwd=work,
            capture_output=True,
            env=_env(),
            text=True,
            timeout=ctx.cfg.python_timeout,
        )
        out, err, rc = proc.stdout, proc.stderr, proc.returncode
    except subprocess.TimeoutExpired:
        return ToolResult(
            f"Timed out after {ctx.cfg.python_timeout}s. Simplify the computation or reduce sizes.",
            is_error=True,
            summary="timed out",
        )
    new_imgs = sorted(set(work.glob("*.png")) - before)

    text = ""
    if out:
        text += out[-MAX_OUT:] if len(out) > MAX_OUT else out
    if rc != 0:
        # Only the tail of the traceback matters; the prelude line numbers would confuse.
        text += "\n[stderr]\n" + err[-3000:]
    if not text.strip():
        text = "(ran OK, no output — print() what you want to see)"
    if new_imgs:
        text += f"\n[{len(new_imgs)} figure(s) saved]"

    blocks: list = [{"type": "text", "text": text}]
    from ..images import for_model

    for p in new_imgs[:MAX_IMAGES_TO_MODEL]:
        data, mime = for_model(p.read_bytes(), "image/png")
        blocks.append({"type": "image", "source": {"type": "base64", "media_type": mime, "data": data}})
    urls = [f"/files/{ctx.session.id}/{p.name}" for p in new_imgs]
    summary = "error" if rc != 0 else ("ok" + (f", {len(new_imgs)} plot(s)" if new_imgs else ""))
    return ToolResult(blocks if new_imgs else text, is_error=rc != 0, summary=summary, images=urls)


TOOLS = [
    Tool(
        name="run_python",
        label="Checking with Python",
        description=(
            "Run a Python script to compute, verify or plot. Fresh process each call (no state kept), "
            "timeout ~60s. Pre-imported: numpy as np, scipy (signal, integrate, linalg, optimize), sympy as sp, "
            "`optics` (from uniharness): thin_lens, ABCD matrices (M_free, M_lens, M_mirror, M_interface, system, efl), snell, fresnel, brewster, "
            "thin_film_R, Gaussian beams (gaussian_w, q_param, q_through, q_to_w_R), single_slit, double_slit, grating, airy, propagate (angular spectrum), draw(spec). "
            "control as ct (python-control), matplotlib.pyplot as plt, math, cmath. print() results you need. "
            "Any matplotlib figure is saved and shown to both you and the learner; plot whenever a picture helps "
            "(functions, distributions, data, simulations, frequency responses, reaction curves, economic models…). "
            "Use it in any subject where something is computable: verify numerical answers, symbolic steps, statistics, "
            "code behaviour, and every practice-problem solution before you present it."
        ),
        schema=obj({"code": {"type": "string", "description": "Complete Python script."}}, ["code"]),
        fn=run_python,
    )
]
