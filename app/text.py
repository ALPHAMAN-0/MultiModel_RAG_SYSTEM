"""Joining text that LaTeX broke across lines.

A line that ends in "-" is either a word LaTeX hyphenated ("reinforce-ment") or a
real compound word broken at its hyphen ("seventy-five", "high-dimensional").
We cannot tell from one line, so we use the book itself as a dictionary: if both
halves are words that appear elsewhere in the book, the hyphen is real.
"""

from __future__ import annotations

import re

_vocabulary: set[str] = set()
WORD = re.compile(r"[a-zA-Z]+")


def set_vocabulary(text: str) -> None:
    """Learn the book's words (only from words not broken at a line end)."""
    _vocabulary.clear()
    for line in text.splitlines():
        words = line.split()
        if words and words[-1].endswith("-"):
            words = words[:-1]
        for w in words:
            _vocabulary.update(m.lower() for m in WORD.findall(w))


def _is_word(w: str) -> bool:
    return len(w) > 2 and w.lower() in _vocabulary


def join_wrapped(a: str, b: str) -> str:
    """Join two pieces of text that were on consecutive lines."""
    a, b = a.rstrip(), b.strip()
    if not a:
        return b
    if not b:
        return a
    if a.endswith("–"):  # en dash: "expectation–maximisation"
        return a + b
    if a.endswith("-") and b[:1].islower():
        left = (WORD.findall(a[:-1]) or [""])[-1]
        right = (WORD.findall(b) or [""])[0]
        if _is_word(left + right):  # "Interpret-" + "ability": the book has "interpretability"
            return a[:-1] + b
        real_hyphen = _is_word(left) and _is_word(right)
        return a + b if real_hyphen else a[:-1] + b
    return f"{a} {b}"
