"""Lexical search shared by course materials and the brain.

BM25 over words, plus character trigrams for fuzzy matching (plurals, Hebrew prefixes, typos).
No embeddings needed: fast, offline, and good enough for a personal knowledge base.
"""

from __future__ import annotations

import math
import re
from collections import Counter

TOKEN = re.compile(r"\w+", re.UNICODE)
# Very common words that carry no topical meaning.
STOP = set(
    "the a an of to in on for and or is are be by with as at that this it its from into than then if so we you "
    "can not no do does what why how which when where there their these those has have had was were will would "
    "של את על עם זה זו כי גם או אם לא".split()
)


# Hebrew writes "the", "and", "in", "to", "from", "that" and "like" as one letter glued to the next word: הקריטית is
# ה + קריטית. A word that starts with one (or a common pair, וה) is also indexed without it, if three letters are left.
HEB_PREFIX = re.compile(r"^(?:וה|שה|בה|לה|מה|כה|וב|ול|ומ|וש|[הובלמשכ])(?=[\u05d0-\u05ea]{3,}$)")


def tokenize(text: str) -> list[str]:
    out = []
    for t in TOKEN.findall(text.lower()):
        if len(t) > 1 and t not in STOP:
            out.append(t)
            if m := HEB_PREFIX.match(t):
                out.append(t[m.end():])
    return out


def trigrams(text: str) -> set[str]:
    s = " " + " ".join(TOKEN.findall(text.lower())) + " "
    return {s[i : i + 3] for i in range(len(s) - 2)}


def similarity(a: str, b: str) -> float:
    """Trigram Jaccard similarity in [0, 1]. ~0.8+ means 'the same statement, reworded slightly'."""
    ta, tb = trigrams(a), trigrams(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


class BM25:
    def __init__(self, docs: list[str], k1: float = 1.2, b: float = 0.75):
        self.docs = [Counter(tokenize(d)) for d in docs]
        self.n = len(docs)
        self.avg = (sum(sum(d.values()) for d in self.docs) / self.n) if self.n else 1.0
        self.df = Counter(t for d in self.docs for t in d)
        self.k1, self.b = k1, b

    def scores(self, query: str) -> list[float]:
        q = tokenize(query)
        out = []
        for d in self.docs:
            L = sum(d.values()) or 1
            s = 0.0
            for t in q:
                tf = d.get(t)
                if tf:
                    idf = math.log(1 + (self.n - self.df[t] + 0.5) / (self.df[t] + 0.5))
                    s += idf * tf * (self.k1 + 1) / (tf + self.k1 * (1 - self.b + self.b * L / (self.avg or 1)))
            out.append(s)
        return out
