import base64
import io

from PIL import Image

from uniharness.images import MAX_BYTES, MAX_SIDE, for_model


def _png(w, h, mode="RGB"):
    buf = io.BytesIO()
    Image.effect_noise((w, h), 80).convert(mode).save(buf, "PNG")
    return buf.getvalue()


def test_big_photo_is_shrunk_under_a_megabyte():
    big = _png(4032, 3024)  # a phone photo's size, noisy so it compresses badly
    assert len(big) > 3_000_000
    b64, mime = for_model(big, "image/png")
    raw = base64.b64decode(b64)
    img = Image.open(io.BytesIO(raw))
    assert max(img.size) <= MAX_SIDE and len(raw) <= MAX_BYTES and mime == "image/jpeg"


def test_small_images_and_transparency_kept():
    small = _png(400, 300)
    assert base64.b64decode(for_model(small, "image/png")[0]) == small
    clear = _png(3000, 2000, "RGBA")
    b64, mime = for_model(clear, "image/png")
    assert mime == "image/png" and max(Image.open(io.BytesIO(base64.b64decode(b64))).size) <= MAX_SIDE


def test_garbage_passes_through():
    assert for_model(b"not an image", "image/png") == (base64.b64encode(b"not an image").decode(), "image/png")


def test_claude_code_buffer_is_large():
    from uniharness.subscription import SubscriptionBackend

    o = SubscriptionBackend.__new__(SubscriptionBackend)
    o.cli_path = None
    assert o._base_options().max_buffer_size >= 32 * 1024 * 1024
