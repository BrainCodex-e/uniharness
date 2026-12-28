"""The page's scripts share one global space: a name used in two files silently replaces the first one."""
import re
from collections import defaultdict
from pathlib import Path

WEB = Path(__file__).parent.parent / "uniharness" / "web"


def test_no_name_is_defined_in_two_scripts():
    seen = defaultdict(set)
    for f in ("index.html", "library.js", "hubmap.js", "coursemap.js", "setup.js", "voice.js", "i18n.js"):
        for m in re.finditer(r"^(?:async )?(?:function\*?|const|let|var|class) +([\w$]+)", (WEB / f).read_text(encoding="utf-8"), re.M):
            seen[m[1]].add(f)
    assert {k: v for k, v in seen.items() if len(v) > 1} == {}
