"""Text helpers shared by subsystems.

`fold` is the one meaning of "ignoring case, Turkish letters and punctuation" (FR-52), used by the
edit parser (WBS-6.1) and the place search (WBS-7.1), so that both agree on which names match
(#56, Q-71).
"""

import unicodedata

_TURKISH_LETTERS = str.maketrans("ıİşŞğĞüÜöÖçÇâÂîÎûÛ", "iIsSgGuUoOcCaAiIuU")
# An apostrophe joins a Turkish suffix to a name ("Galata Kulesi'ni"): the straight one and the
# typographic right and left single quotes (the left one is often typed for it).
_APOSTROPHES = "'" + chr(0x2018) + chr(0x2019)


def _closes(char: str) -> bool:
    """A closing bracket or quote (Unicode Pe or Pf, or the straight double quote), which a
    suffix follows the way it follows a word: "Köşkü)'nü"."""
    return char == '"' or unicodedata.category(char) in ("Pe", "Pf")


def _without_punctuation(text: str) -> str:
    """Apostrophes dropped together with the closing brackets and quotes right before them, and
    every other Unicode punctuation character (category P*) as a space (Q-71). Other punctuation
    before an apostrophe still separates words: "Galata-'Kulesi'" is "Galata Kulesi"."""
    kept: list[str] = []
    for char in text:
        if char in _APOSTROPHES:
            while kept and _closes(kept[-1]):
                kept.pop()
        else:
            kept.append(char)
    return "".join(" " if unicodedata.category(c).startswith("P") else c for c in kept)


def fold(text: str) -> str:
    """Compare names ignoring case, Turkish letters, punctuation and extra spaces: "suleymaniye"
    matches "Süleymaniye" and "St Antoine" matches "St. Antoine". Implements the name comparison
    of FR-52 (Q-71: punctuation becomes a space, repeated spaces become one; an apostrophe is
    dropped, so "Galata Kulesi'ni" keeps its suffix attached for the edit parser).

    The text is composed (NFC) first, so a pasted "I" with a combining dot above is "İ" (#57).
    """
    composed = unicodedata.normalize("NFC", text)
    return " ".join(_without_punctuation(composed.translate(_TURKISH_LETTERS).casefold()).split())


def joined(folded: str) -> str:
    """A folded name as one word, to compare names that people write both ways: "Kapalıçarşı" and
    "Kapalı Çarşı". Implements the name comparison of FR-52 with `fold` (Q-99).
    """
    return folded.replace(" ", "")
