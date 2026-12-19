import re

from uniharness.profile import render_profile
from uniharness.tools.materials import Materials, fix_hebrew

LOGICAL = ["המעגל כולל נגד של 10 kΩ ושני קבלים מקבילים", "התדר הקובע הוא f = 1/(2πRC) בהרצאה הקודמת", "שאלה 3: חשבו את הזרם במעגל"]


def visual(line):
    rev = line[::-1]
    rev = re.sub(r"[A-Za-z0-9][A-Za-z0-9 .,=+\-*/^_()%Ω]*[A-Za-z0-9)%Ω]|[A-Za-z0-9]", lambda m: m.group(0)[::-1], rev)
    return rev.translate(str.maketrans("()[]{}", ")(][}{"))


def test_reversed_pdf_hebrew_is_fixed_and_correct_text_untouched():
    assert fix_hebrew("\n".join(visual(x) for x in LOGICAL)) == "\n".join(LOGICAL)
    assert fix_hebrew("\n".join(LOGICAL)) == "\n".join(LOGICAL)
    assert fix_hebrew("English only, f = 1/(2πRC)") == "English only, f = 1/(2πRC)"


def test_glossary(tmp_path):
    m = Materials(tmp_path)
    slug = m.create("Signals")
    added, g = m.add_terms(slug, [{"he": "התנגדות", "en": "resistance"}, {"he": "קבל", "en": "capacitor"}, {"he": "", "en": "x"}])
    assert added == 2 and len(g) == 2
    added, g = m.add_terms(slug, [{"he": "נגד", "en": "Resistance", "note": "the lecturer's word"}])
    assert added == 0 and g[0]["he"] == "נגד" and g[0]["note"]
    assert [t["en"] for t in m.remove_term(slug, "capacitor")] == ["resistance"]


def test_language_setting():
    auto = render_profile({"language": "auto"})
    assert "language the learner writes in" in auto and "never Hebrew inside LaTeX" in auto
    heb = render_profile({"language": "Hebrew"})
    assert "Reply in Hebrew" in heb and "glossary" in heb
    en = render_profile({"language": "English"})
    assert "Reply in English" in en and "never Hebrew inside LaTeX" not in en


def test_glossary_reaches_the_tutor(tmp_path, monkeypatch):
    from uniharness.agent import Agent
    from uniharness.config import Config
    from uniharness.llm import FakeLLM

    monkeypatch.setenv("UNIHARNESS_DATA", str(tmp_path / "data"))
    cfg = Config()
    cfg.ensure_dirs()
    llm = FakeLLM([[{"type": "tool_use", "name": "glossary_add", "input": {"terms": [{"he": "פונקציית תמסורת", "en": "transfer function"}]}}],
                   [{"type": "text", "text": "ok"}], [{"type": "text", "text": "ok"}]])
    a = Agent(cfg, llm)
    list(a.send("/course Control"))
    list(a.send("מה זה transfer function?"))
    list(a.send("ועוד שאלה"))
    assert "פונקציית תמסורת = transfer function" in llm.calls[-1]["system"][1]["text"]
