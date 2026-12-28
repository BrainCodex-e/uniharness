"""The Hebrew interface: runs the real i18n.js in Node with a minimal page."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

SRC = Path(__file__).parent.parent / "uniharness" / "web" / "i18n.js"


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_translations():
    js = """
    globalThis.window = globalThis; globalThis.localStorage = { getItem: () => null, setItem(){} };
    Object.defineProperty(globalThis, "navigator", { value: { language: "he-IL" }, configurable: true });
    globalThis.document = { documentElement: {}, addEventListener(){} }; globalThis.MutationObserver = class { observe(){} };
    """ + SRC.read_text(encoding="utf-8") + """
    const eq = (a, b) => { if (a !== b) { console.error("got", a, "wanted", b); process.exitCode = 1; } };
    eq(document.documentElement.dir, "rtl");
    eq(UI.t(" Save "), " שמירה "); eq(UI.t("3 files"), "3 קבצים"); eq(UI.t("← Back to chat"), "→ חזרה לצ'אט");
    eq(UI.t("0 files · 2 facts"), "0 קבצים · 2 עובדות");
    eq(UI.t("Save · No subject"), "Save · ללא נושא");           // a session called "Save" keeps its name
    eq(UI.t("Delete “Goal”?"), "למחוק את „Goal”?");             // so does a subject called "Goal"
    eq(UI.t("Something nobody translated"), "Something nobody translated");
    eq(UI.say('Let\\'s work on "Ohm" next.'), 'בוא נעבוד עכשיו על "Ohm".'); eq(UI.say("/practice Ohm"), "/practice Ohm");
    """
    p = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=30)
    assert p.returncode == 0, p.stderr


def test_dictionary_is_consistent():
    pairs = re.findall(r'"((?:[^"\\]|\\.)*)":"((?:[^"\\]|\\.)*)"', SRC.read_text(encoding="utf-8"))
    keys = [k for k, _ in pairs]
    assert len(pairs) > 700 and len(keys) == len(set(keys))
    for en, he in pairs:
        assert he.count("{}") <= len(re.findall(r"\{n?\}", en)), en
