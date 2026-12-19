"""draw_optics: accurate paraxial ray diagrams for the tutor (lenses, mirrors, surfaces, stops, screens)."""

from __future__ import annotations

import base64
import io
import time

from . import Tool, ToolContext, ToolResult, obj


def t_optics(args: dict, ctx: ToolContext) -> ToolResult:
    from .. import optics

    try:
        fig, info = optics.draw(args)
    except (ValueError, KeyError, TypeError) as e:
        return ToolResult(f"Can't draw that setup: {e}", is_error=True)
    work = ctx.cfg.sessions_dir / f"{ctx.session.id}_files"
    work.mkdir(parents=True, exist_ok=True)
    name = f"optics_{int(time.time() * 1000) % 10**9}.png"
    fig.savefig(work / name, dpi=130)
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=80)
    import matplotlib.pyplot as plt

    plt.close(fig)
    hidden = "" if args.get("show_image", True) else " (the image is NOT drawn: the learner can't see these answers)"
    text = f"Ray diagram shown to the learner{hidden}. Computed (paraxial):\n{info}"
    blocks = [{"type": "text", "text": text},
              {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": base64.b64encode(buf.getvalue()).decode()}}]
    return ToolResult(blocks, summary=(args.get("title") or "ray diagram")[:60], images=[f"/files/{ctx.session.id}/{name}"])


ELEMENT = {
    "type": "object",
    "properties": {
        "type": {"type": "string", "enum": ["lens", "mirror", "interface", "aperture", "screen"]},
        "x": {"type": "number"},
        "f": {"type": "number", "description": "lens: >0 converging, <0 diverging. mirror: R/2, >0 concave, <0 convex, omit = plane"},
        "R": {"type": "number", "description": "interface radius (>0 centre to the right; omit = flat); or mirror radius"},
        "n1": {"type": "number"},
        "n2": {"type": "number"},
        "h": {"type": "number", "description": "half-height / aperture radius (rays beyond it are blocked)"},
        "label": {"type": "string"},
    },
    "required": ["type", "x"],
}

TOOLS = [
    Tool(
        "draw_optics",
        "Draw an ACCURATE ray diagram (paraxial ray tracing, not a sketch) and get the computed image positions back. "
        "Light starts travelling in +x. Elements: thin lens (f), mirror (f = R/2, concave > 0; light reverses), refracting "
        "surface 'interface' (n1 left, n2 right, R), 'aperture' (stop of half-height h), 'screen'. Object: {x, h} (an arrow), or "
        "{at_infinity: true, angle_deg} (a beam). rays: 'principal' (parallel, chief, focal: the textbook three), 'fan', "
        "'marginal', 'all' or 'none'. Images (intermediate and final, real solid / virtual dashed with back-extended rays) and "
        "F, F′, C are marked. Single lenses and mirrors also show u and v as unsigned distances; explain the course's sign convention. Set show_image false to ask the learner to predict where the image forms first; you still get "
        "the numbers. notes: [{x, y, text}] for callouts. Use it whenever you would otherwise describe a ray diagram in words.",
        obj(
            {
                "elements": {"type": "array", "items": ELEMENT},
                "object": {"type": "object", "properties": {"x": {"type": "number"}, "h": {"type": "number"}, "at_infinity": {"type": "boolean"},
                                                             "angle_deg": {"type": "number"}, "label": {"type": "string"}}},
                "rays": {"type": "string", "enum": ["principal", "fan", "marginal", "all", "none"], "default": "principal"},
                "n_rays": {"type": "integer", "default": 5},
                "show_image": {"type": "boolean", "default": True},
                "show_focal_points": {"type": "boolean", "default": True},
                "show_virtual": {"type": "boolean", "default": True},
                "title": {"type": "string"},
                "units": {"type": "string"},
                "x_range": {"type": "array", "items": {"type": "number"}},
                "notes": {"type": "array", "items": {"type": "object"}},
            },
            ["elements", "object"],
        ),
        t_optics,
        label="Ray diagram",
    )
]
