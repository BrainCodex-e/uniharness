"""Images sent to a model: small enough to be useful and cheap, never megabytes of base64.

Models downscale anything larger than about 1568 px on the long side anyway, so sending more only costs tokens and can
overflow transport limits (Claude Code's SDK refuses single messages over its buffer size). Originals stay on disk.
"""

from __future__ import annotations

import base64
import io

MAX_SIDE = 1568
MAX_BYTES = 900_000  # keep one image comfortably under a 1 MB message


def for_model(data: bytes, mime: str) -> tuple[str, str]:
    """(base64, mime) of an image fit for a model: at most MAX_SIDE px and roughly MAX_BYTES. Unreadable or already
    small images are passed through unchanged."""
    try:
        from PIL import Image, ImageOps

        img = Image.open(io.BytesIO(data))
        img = ImageOps.exif_transpose(img)  # phone photos: honour the rotation flag before resizing
        if max(img.size) <= MAX_SIDE and len(data) <= MAX_BYTES:
            return base64.b64encode(data).decode(), mime
        img.thumbnail((MAX_SIDE, MAX_SIDE))
        has_alpha = img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info)
        buf = io.BytesIO()
        if has_alpha:  # diagrams and plots with transparency stay PNG
            img.save(buf, "PNG")
            out_mime = "image/png"
        else:
            img.convert("RGB").save(buf, "JPEG", quality=85)
            out_mime = "image/jpeg"
        q = 85
        while buf.tell() > MAX_BYTES and out_mime == "image/jpeg" and q > 45:
            q -= 15
            buf = io.BytesIO()
            img.convert("RGB").save(buf, "JPEG", quality=q)
        return base64.b64encode(buf.getvalue()).decode(), out_mime
    except Exception:
        return base64.b64encode(data).decode(), mime
