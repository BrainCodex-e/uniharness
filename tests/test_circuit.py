import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from uniharness.circuit import normalise, parse_value

ROOT = Path(__file__).resolve().parents[1]
DIVIDER = {"title": "Divider", "elements": [
    {"type": "vsource", "x1": 2, "y1": 10, "x2": 2, "y2": 2, "v": 10}, {"type": "wire", "x1": 2, "y1": 2, "x2": 10, "y2": 2},
    {"type": "resistor", "x1": 10, "y1": 2, "x2": 10, "y2": 6, "value": "1k"}, {"type": "resistor", "x1": 10, "y1": 6, "x2": 10, "y2": 10, "r": "2k"},
    {"type": "wire", "x1": 10, "y1": 10, "x2": 2, "y2": 10}, {"type": "gnd", "x1": 2, "y1": 10}], "scope": [{"node": [10, 6]}]}


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
@pytest.mark.parametrize("script", ["circuit_engine_test.js", "circuit_examples_test.js"])
def test_engine_in_node(script):
    r = subprocess.run(["node", str(ROOT / "tests" / "js" / script)], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr


def test_values():
    assert parse_value("4.7k") == 4700 and parse_value("10uF") == pytest.approx(1e-5) and parse_value("1meg") == 1e6
    assert parse_value("2.2mH") == pytest.approx(2.2e-3) and parse_value(5) == 5.0
    with pytest.raises(ValueError):
        parse_value("lots")


def test_normalise_divider_and_aliases():
    c, problems = normalise(DIVIDER)
    assert problems == []
    assert c["elements"][2]["p"]["r"] == 1000 and c["elements"][3]["p"]["r"] == 2000 and c["elements"][5]["type"] == "ground"
    assert "2:resistor(n" in c["_nodes"] and ",0)" in c["_nodes"]


def test_problems_are_reported():
    bad = {"elements": [{"type": "vsource", "x1": 0, "y1": 4, "x2": 0, "y2": 0}, {"type": "resistor", "x1": 0, "y1": 0, "x2": 4, "y2": 0}]}
    c, problems = normalise(bad)
    assert any("no ground" in p for p in problems) and any("connects to nothing" in p for p in problems)
    with pytest.raises(ValueError, match="unknown type"):
        normalise({"elements": [{"type": "flux capacitor", "x1": 0, "y1": 0}]})
    with pytest.raises(ValueError, match="missing"):
        normalise({"elements": [{"type": "resistor", "x1": 0, "y1": 0}]})


def test_t_junction_and_transistor_terminals():
    ce = {"elements": [{"type": "npn", "x1": 6, "y1": 6}, {"type": "wire", "x1": 8, "y1": 0, "x2": 8, "y2": 12},
                       {"type": "resistor", "x1": 0, "y1": 6, "x2": 6, "y2": 6}, {"type": "ground", "x1": 0, "y1": 6}]}
    c, problems = normalise(ce)
    # collector (8,4) and emitter (8,8) both land on the wire's middle: joined (a shorted transistor, but connected)
    assert not any("terminal 2" in p or "terminal 3" in p for p in problems if "element 0" in p)


def test_show_circuit_tool(tmp_path):
    from uniharness.tools.interaction_tools import t_circuit

    ctx = SimpleNamespace(cfg=SimpleNamespace(sessions_dir=tmp_path), session=SimpleNamespace(id="s1"))
    r = t_circuit(DIVIDER, ctx)
    assert not r.is_error and r.circuit["url"].startswith("/circuit/?embed=1&src=/files/s1/circuit_1.json")
    saved = json.loads((tmp_path / "s1_files" / "circuit_1.json").read_text())
    assert saved["title"] == "Divider" and "_nodes" not in saved and saved["scope"] == [{"node": [10, 6]}]
    assert "Wiring checks out" in r.content
    assert t_circuit({"title": "x", "elements": []}, ctx).is_error
