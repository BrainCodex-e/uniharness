"""How well a step or a concept is understood, worked out from what the learner showed.

A proof records what the learner demonstrated in conversation or on a card.
A guess or a solution with hints gives limited evidence. Stronger evidence comes from independent reasoning.

    assisted reached the answer with help
    choice   picked the right option
    recall   brought it back from memory
    explain  put it in their own words, with every key point
    hard     solved a multi-step problem in a new context that combines it with another idea   (engineering, science, maths)
    say      built and said (or wrote) it from their own language, without a word bank         (languages)
    apply    applied it to a case they hadn't been shown                                       (anything else)

Mastered = recall + explain + the proof that fits the kind of course. The learner decides when to move on; the level only
tells them, honestly, where they stand.
"""

from __future__ import annotations

UNAIDED = ("recall", "explain", "hard", "say", "apply")
PROOFS = ("choice", "assisted", *UNAIDED)
FINAL = {"language": ("say",), "engineering": ("hard",), "other": ("apply", "hard")}
COURSE_KINDS = tuple(FINAL)
ANY_FINAL = ("hard", "say", "apply")
LEVELS = ("introduced", "recognises", "recalls", "explains", "mastered")
# How much of the gap to 1.0 a right answer closes. None: an answer whose kind isn't known.
GAIN = {None: 0.3, "choice": 0.15, "assisted": 0.15, "recall": 0.25, "explain": 0.3, "hard": 0.4, "say": 0.4, "apply": 0.35}


def finals(kind: str | None) -> tuple[str, ...]:
    """The proofs that show it in use, for this kind of course (not set yet: any of them)."""
    return FINAL.get(kind or "", ANY_FINAL)


def level(proofs, kind: str | None = None) -> str:
    p = set(proofs or ())
    if {"recall", "explain"} <= p and p & set(finals(kind)):
        return "mastered"
    if "explain" in p:
        return "explains"
    if p & set(UNAIDED):
        return "recalls"
    return "recognises" if p else "introduced"


def missing(proofs, kind: str | None = None) -> list[str]:
    """What is left to show before it counts as mastered."""
    p = set(proofs or ())
    return [x for x in ("recall", "explain") if x not in p] + ([] if p & set(finals(kind)) else [finals(kind)[0] if kind in FINAL else "hard/say/apply"])


def after(proofs, outcome: str, proof: str | None) -> list[str]:
    """The proofs that stand after one more answer. A wrong one takes back that proof, and the proof of use with it:
    what they can't bring back now isn't mastered any more."""
    p = list(proofs or ())
    if outcome == "correct" and proof and proof not in p:
        p.append(proof)
    elif outcome == "wrong":
        p = [x for x in p if x != proof and x not in ANY_FINAL]
    return p


def shown_by(session, claimed: str | None) -> str | None:
    """The kind of proof the learner's latest answer really is. The card decides, not the tutor: a pick stays a pick."""
    if claimed is not None and claimed not in PROOFS:
        raise ValueError(f"proof must be one of {PROOFS}")
    for m in reversed(session.messages):
        if m.get("role") != "user":
            continue
        c = m.get("content")
        texts = [str(b.get("text", "")) for b in c if b.get("type") == "text"] if isinstance(c, list) else [str(c)]
        texts = [t for t in texts if t and not t.startswith("[tutor-only]")]
        if not texts:
            continue  # tool results
        for t in texts:
            if t.startswith("[Answer to ") and "]" in t:
                q = session.questions.get(t[len("[Answer to "):t.index("]")]) or {}
                if q.get("hints_used"):
                    return "assisted"
                if q.get("kind") == "choice":
                    return "choice"
                return claimed or (q.get("role") if q.get("role") in UNAIDED else None)
        break
    return claimed
