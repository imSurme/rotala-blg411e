"""Text helpers shared by subsystems.

`fold` is the one meaning of "ignoring case and Turkish letters" (FR-52), used by the edit parser
(WBS-6.1) and the place search (WBS-7.1), so that both agree on which names match (#56).
"""

import unicodedata

_TURKISH_LETTERS = str.maketrans("ıİşŞğĞüÜöÖçÇâÂîÎûÛ", "iIsSgGuUoOcCaAiIuU")


def fold(text: str) -> str:
    """Compare names ignoring case, Turkish letters and extra spaces: "suleymaniye" matches
    "Süleymaniye". Implements the name comparison of FR-52.

    The text is composed (NFC) first, so a pasted "I" with a combining dot above is "İ" (#57).
    """
    composed = unicodedata.normalize("NFC", text)
    return " ".join(composed.translate(_TURKISH_LETTERS).casefold().split())
