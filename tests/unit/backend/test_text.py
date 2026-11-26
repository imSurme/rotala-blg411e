"""WBS-6.1 (#56, #57 review): one fold for names, shared by the edit parser and the place search
(FR-52: ignoring case and Turkish letters).
"""

import pytest

from app.core.text import fold


@pytest.mark.parametrize(
    ("text", "folded"),
    [
        ("Süleymaniye Camii", "suleymaniye camii"),
        ("suleymaniye camii", "suleymaniye camii"),
        ("İSTANBUL ARKEOLOJİ MÜZELERİ", "istanbul arkeoloji muzeleri"),
        ("Dolmabahçe Sarayı", "dolmabahce sarayi"),
        ("Kâğıthane Çeşme", "kagithane cesme"),
        ("Galata   Kulesi ", "galata kulesi"),
    ],
)
def test_fold_ignores_case_turkish_letters_and_extra_spaces(text: str, folded: str) -> None:
    assert fold(text) == folded


@pytest.mark.parametrize(
    ("text", "folded"),
    [
        ("İstanbul", "istanbul"),  # "I" + combining dot above, pasted for "İ" (#57 comment)
        ("Süleymaniye", "suleymaniye"),  # "u" + combining diaeresis for "ü"
        ("Dolmabahçe", "dolmabahce"),  # "c" + combining cedilla for "ç"
    ],
)
def test_fold_composes_combining_marks_first(text: str, folded: str) -> None:
    assert fold(text) == folded
