import math

import numpy as np
import pytest

from uniharness import optics as o


def final(spec):
    elems = o._norm_elements(spec["elements"])
    return o.find_images(elems, spec["object"])


def test_converging_lens_real_image():
    im = final({"elements": [{"type": "lens", "x": 0, "f": 10}], "object": {"x": -30, "h": 3}}).final
    assert im["real"] and im["x"] == pytest.approx(15) and im["m"] == pytest.approx(-0.5)


def test_magnifier_virtual_image():
    im = final({"elements": [{"type": "lens", "x": 0, "f": 10}], "object": {"x": -6, "h": 2}}).final
    assert not im["real"] and im["x"] == pytest.approx(-15) and im["m"] == pytest.approx(2.5)


def test_diverging_lens():
    im = final({"elements": [{"type": "lens", "x": 0, "f": -10}], "object": {"x": -20, "h": 3}}).final
    assert not im["real"] and im["x"] == pytest.approx(-20 / 3) and im["m"] == pytest.approx(1 / 3)


def test_concave_mirror_reflects():
    im = final({"elements": [{"type": "mirror", "x": 0, "R": 20}], "object": {"x": -30, "h": 3}}).final
    assert im["real"] and im["x"] == pytest.approx(-15) and im["m"] == pytest.approx(-0.5)


def test_convex_mirror_virtual_behind():
    im = final({"elements": [{"type": "mirror", "x": 0, "f": -10}], "object": {"x": -30, "h": 3}}).final
    assert not im["real"] and im["x"] == pytest.approx(7.5) and im["m"] == pytest.approx(0.25)


def test_refracting_surface_matches_formula():
    # n1/s + n2/s' = (n2-n1)/R  ->  1/40 + 1.5/s' = 0.5/8  ->  s' = 40
    im = final({"elements": [{"type": "interface", "x": 0, "n1": 1, "n2": 1.5, "R": 8}], "object": {"x": -40, "h": 2}}).final
    assert im["x"] == pytest.approx(40) and im["m"] == pytest.approx(-40 / (1.5 * 40))


def test_two_lens_intermediate_image_and_matrices():
    # lens 1 (f=10) images the object at 15 to x=30, a real intermediate image; lens 2 (f=5, at 40) re-images it to x=50
    res = final({"elements": [{"type": "lens", "x": 0, "f": 10}, {"type": "lens", "x": 40, "f": 5}], "object": {"x": -15, "h": 1}})
    assert [i["final"] for i in res.images] == [False, True]
    assert res.images[0]["x"] == pytest.approx(30) and res.images[0]["m"] == pytest.approx(-2)
    assert res.final["x"] == pytest.approx(50) and res.final["m"] == pytest.approx(2) and res.final["real"]
    # same system with ABCD matrices: object -> image plane has B = 0 and A = m
    M = o.system(o.M_free(15), o.M_lens(10), o.M_free(40), o.M_lens(5), o.M_free(10))
    assert M[0][1] == pytest.approx(0, abs=1e-12) and M[0][0] == pytest.approx(2)
    assert o.efl(o.system(o.M_lens(10), o.M_free(25), o.M_lens(10))) == pytest.approx(1 / (0.1 + 0.1 - 25 / 100))


def test_apertures_block_rays_but_not_imaging():
    elems = o._norm_elements([{"type": "aperture", "x": -5, "h": 1}, {"type": "lens", "x": 0, "f": 10}])
    r = o.trace(o.Ray(-30, 3, 0.0), elems)
    assert r.blocked and r.pts[-1][0] == -5
    assert final({"elements": [{"type": "aperture", "x": -5, "h": 1}, {"type": "lens", "x": 0, "f": 10}], "object": {"x": -30, "h": 3}}).final["x"] == pytest.approx(15)


def test_physics_helpers():
    assert o.snell(1.5, 1.0, math.radians(60)) is None
    assert math.degrees(o.critical_angle(1.5, 1.0)) == pytest.approx(41.81, abs=0.01)
    f = o.fresnel(1.0, 1.5, o.brewster(1.0, 1.5))
    assert f["Rp"] == pytest.approx(0, abs=1e-12)
    assert o.fresnel(1.0, 1.5, 0.0)["Rs"] == pytest.approx(0.04)
    q = o.q_through(o.q_param(0, 1e-3, 633e-9), o.M_free(o.rayleigh_range(1e-3, 633e-9)))
    assert o.q_to_w_R(q, 633e-9)[0] == pytest.approx(math.sqrt(2) * 1e-3)
    th = np.linspace(-0.01, 0.01, 2001)
    I = o.single_slit(th, 1e-4, 500e-9)
    assert I[1000] == pytest.approx(1) and o.single_slit(math.asin(500e-9 / 1e-4), 1e-4, 500e-9) == pytest.approx(0, abs=1e-12)
    # quarter-wave AR coating on glass: zero reflectance at design wavelength
    assert o.thin_film_R(1.0, math.sqrt(1.5), 1.5, 550e-9 / (4 * math.sqrt(1.5)), 550e-9) == pytest.approx(0, abs=1e-12)


def test_draw_optics_tool(tmp_path):
    from uniharness.tools.optics_tools import t_optics
    from types import SimpleNamespace

    cfg = SimpleNamespace(sessions_dir=tmp_path)
    ctx = SimpleNamespace(cfg=cfg, session=SimpleNamespace(id="s1"))
    r = t_optics({"elements": [{"type": "lens", "x": 0, "f": 10, "h": 5}], "object": {"x": -30, "h": 3}, "show_image": False}, ctx)
    assert not r.is_error and r.images and (tmp_path / "s1_files").exists()
    assert "x = 15" in r.content[0]["text"] and "NOT drawn" in r.content[0]["text"]
    bad = t_optics({"elements": [{"type": "lens", "x": 0}], "object": {"x": -3, "h": 1}}, ctx)
    assert bad.is_error


def test_distance_labels_and_hidden_image():
    import matplotlib.pyplot as plt

    spec = {"elements": [{"type": "lens", "x": 0, "f": 10}], "object": {"x": -30, "h": 3}, "units": "cm"}
    fig, _ = o.draw(spec)
    labels = [t.get_text() for t in fig.axes[0].texts]
    assert "u = 30 cm" in labels and "v = 15 cm" in labels
    plt.close(fig)
    fig, _ = o.draw({**spec, "show_image": False})
    labels = [t.get_text() for t in fig.axes[0].texts]
    assert "u = 30 cm" in labels and not any(t.startswith("v =") for t in labels)
    plt.close(fig)


def test_optics_importable_in_run_python(tmp_path):
    from types import SimpleNamespace

    from uniharness.tools.python_exec import run_python

    ctx = SimpleNamespace(cfg=SimpleNamespace(sessions_dir=tmp_path, python_timeout=60), session=SimpleNamespace(id="s2"))
    r = run_python({"code": "print(round(optics.thin_lens(10, 30)['di'], 6))"}, ctx)
    assert not r.is_error and "15" in (r.content if isinstance(r.content, str) else r.content[0]["text"])


def test_snell_diagram_is_exact_and_can_hide_the_outcome():
    import matplotlib.pyplot as plt

    fig, info = o.draw_snell({"n1": 1.5, "n2": 1.0, "angles_deg": [30, 50]})
    assert "critical angle = 41.81" in info and "theta2 = 48.59" in info and "50 deg: total internal reflection" in info
    assert "48.6" in fig.axes[0].get_title() and "total internal reflection" in fig.axes[1].get_title()
    plt.close(fig)
    fig, info = o.draw_snell({"n1": 1.5, "n2": 1.0, "angles_deg": [30], "show_outcome": False})
    drawn = fig.axes[0].get_title() + " ".join(t.get_text() for t in fig.axes[0].texts)
    assert "theta2 = 48.59" in info and "48.6" not in drawn  # the tutor knows, the learner doesn't see it
    plt.close(fig)
    assert "no critical angle" in o.draw_snell({"n1": 1.0, "n2": 1.5, "angles_deg": [89]})[1]
    plt.close("all")
    for bad in ([], [90], [-5], [10] * 5):
        with pytest.raises(ValueError):
            o.draw_snell({"n1": 1.5, "n2": 1.0, "angles_deg": bad})
