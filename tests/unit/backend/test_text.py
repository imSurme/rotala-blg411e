"""WBS-6.1 (#56, #57 review): one fold for names, shared by the edit parser and the place search
(FR-52: ignoring case, Turkish letters and punctuation, Q-71).
"""

import pytest

from app.core.text import fold, joined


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


@pytest.mark.parametrize(
    ("text", "folded"),
    [
        ("St. Antoine", "st antoine"),
        ("St.Antoine", "st antoine"),
        ("Galata-Kulesi", "galata kulesi"),
        ("Galata \u2013 Kulesi", "galata kulesi"),  # an en dash between spaces
        ("Rüstem Paşa (Camii)", "rustem pasa camii"),
        ("\u201cPera\u201d Müzesi!", "pera muzesi"),  # typographic quotes
        ("...", ""),
    ],
)
def test_fold_turns_punctuation_into_one_space(text: str, folded: str) -> None:
    """Q-71 (b), PO 5 Dec: punctuation becomes a space and repeated spaces become one, so the
    search and the edit parser both find "St. Antoine" for "St Antoine"."""
    assert fold(text) == folded


@pytest.mark.parametrize(
    ("text", "folded"),
    [
        ("Galata Kulesi'ni", "galata kulesini"),
        ("Galata Kulesi\u2019ni", "galata kulesini"),  # a typographic apostrophe
        ("Hagia Sophia's", "hagia sophias"),
        ("Galata Kulesi\u2018ni", "galata kulesini"),  # a left quote typed as the apostrophe
        ("Ihlamur Kasrı (Merasim Köşkü)\u2019nü", "ihlamur kasri merasim koskunu"),
        ("\u2018Pera\u2019 Müzesi", "pera muzesi"),  # quotes around a word drop cleanly
        ("\u201cPera\u201d'yı", "perayi"),  # a closing quote before the suffix
        ('"Pera"\'yı', "perayi"),  # the straight double quote as well
        ("\u201cPera (Müze)\u201d\u2019yi", "pera muzeyi"),  # every closer before it
    ],
)
def test_fold_drops_apostrophes(text: str, folded: str) -> None:
    """Q-71: an apostrophe joins a Turkish suffix to the name, so it is dropped instead of becoming
    a space, with a closing bracket or quote right before it ("...Köşkü)'nü"); "Galata Kulesi'ni"
    stays the name with a suffix for the edit parser (#57)."""
    assert fold(text) == folded


@pytest.mark.parametrize(
    ("text", "folded"),
    [
        ("Galata-'Kulesi'", "galata kulesi"),
        ("Galata('Kulesi')", "galata kulesi"),
        ("St.'Antoine'", "st antoine"),
        ("A+'yı", "a+yi"),  # a symbol is no punctuation: kept, as in "A+"
    ],
)
def test_other_characters_before_an_apostrophe_are_not_dropped(text: str, folded: str) -> None:
    """#84 review: only a closing bracket or quote goes with the apostrophe; other punctuation
    still separates words and a symbol stays."""
    assert fold(text) == folded


@pytest.mark.parametrize(
    ("folded", "word"),
    [
        ("kapali carsi", "kapalicarsi"),
        ("kapalicarsi", "kapalicarsi"),
        ("eyup sultan camii", "eyupsultancamii"),
        ("", ""),
    ],
)
def test_joined_writes_a_folded_name_as_one_word(folded: str, word: str) -> None:
    """Q-99: two names that differ only in their spaces are equal as one word."""
    assert joined(folded) == word
