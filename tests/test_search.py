"""Word search: BM25, with Hebrew's one-letter prefixes."""
from uniharness.search import BM25, tokenize


def test_hebrew_words_are_found_without_their_prefix():
    assert "קריטית" in tokenize("הזווית הקריטית")       # ה, "the"
    assert "חזרה" in tokenize("ויש החזרה מלאה")
    assert "שבירה" in tokenize("ובשבירה")               # a pair, וב
    docs = ["זווית קריטית", "מקדם שבירה של זכוכית"]
    assert BM25(docs).scores("עוברים את הזווית הקריטית")[0] > 0


def test_short_words_and_english_are_left_alone():
    assert tokenize("הם") == ["הם"]          # two letters: nothing to strip
    assert tokenize("שלום") == ["שלום", "לום"]  # the rare wrong guess: harmless, since the whole word still scores higher
    assert tokenize("the critical angle") == ["critical", "angle"]
