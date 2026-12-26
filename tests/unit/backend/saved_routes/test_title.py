"""A route title needs at least one visible character (BR-09, FR-59, FR-61; #72 review).

BR-09: a required title must not be empty. `strip_whitespace` removes spaces, but a title of only
zero-width or other invisible characters passed and showed as an empty title in "My routes".
"""

import pytest
from pydantic import ValidationError

from app.schemas.stored_route import TitleChange

INVISIBLE = [
    "\u200b",  # zero-width space
    "\ufeff",  # byte order mark / zero-width no-break space
    "\u200b\ufeff\u200b",
    " \u200b  \ufeff ",  # mixed with spaces
    "\u200b \u00a0\u3000\u200b",  # with a no-break and an ideographic space inside
    "\u200c\u200d\u2060",  # zero-width non-joiner, joiner, word joiner
    "\u00ad",  # soft hyphen
    "\u2063\u2064\u206f",  # invisible separator, invisible plus, nominal digit shapes
    "\u180e",  # Mongolian vowel separator
    "\u3164",  # Hangul filler: a letter that shows nothing
    "\u115f\u1160\uffa0",  # Hangul choseong and jungseong fillers, halfwidth filler
    "\ufe0f\ufe0e",  # variation selectors
    "\U000e0100",  # variation selector supplement
    "\u034f",  # combining grapheme joiner
    "\U000e0041\U000e007f",  # tag characters
    "\u202e\u2066\u2069",  # bidirectional controls
    "\x7f\x1b",  # control characters
]


@pytest.mark.parametrize("title", INVISIBLE)
def test_a_title_of_only_invisible_characters_is_refused(title: str) -> None:
    with pytest.raises(ValidationError) as caught:
        TitleChange(version=1, title=title)

    [error] = caught.value.errors()
    assert error["loc"] == ("title",)
    assert error["type"] == "title_not_visible"
    assert error["msg"] == "The title needs at least one visible character"


@pytest.mark.parametrize(
    "title",
    [
        "A",
        "Istanbul\u200b",  # a visible character with an invisible one stays as typed
        "\ufeffKültür rotası",
        "🕌",
        "\u0301",  # a combining accent on its own: the accent itself can show
        "e\u0301",
        "٣ أيام",
        "\u0601",  # ARABIC SIGN SANAH: a format character with a visible display
        "\u06dd",  # ARABIC END OF AYAH, another prepended concatenation mark
        "\U000110bd",  # KAITHI NUMBER SIGN, one outside the BMP
        "\u2764\ufe0f",  # emoji with a variation selector
        "\U0001f468\u200d\U0001f469\u200d\U0001f467",  # family: joined emoji
        "\U0001f1f9\U0001f1f7",  # flag of Türkiye: regional indicators
        # flag of England: a tag sequence
        "\U0001f3f4\U000e0067\U000e0062\U000e0065\U000e006e\U000e0067\U000e007f",
        "1",
        ".",
    ],
)
def test_a_title_with_a_visible_character_is_accepted(title: str) -> None:
    assert TitleChange(version=1, title=title).title == title.strip()


@pytest.mark.parametrize("length", [1, 2, 199, 200])
def test_a_title_of_1_to_200_characters_is_accepted(length: int) -> None:
    title = "x" * length

    assert TitleChange(version=1, title=title).title == title


def test_a_title_of_201_characters_is_refused() -> None:
    with pytest.raises(ValidationError) as caught:
        TitleChange(version=1, title="x" * 201)

    assert [e["type"] for e in caught.value.errors()] == ["string_too_long"]


def test_spaces_only_still_fail_as_too_short() -> None:
    with pytest.raises(ValidationError) as caught:
        TitleChange(version=1, title=" \u00a0\u3000\n")

    assert [e["type"] for e in caught.value.errors()] == ["string_too_short"]


def test_a_nul_is_reported_as_nul_even_without_a_visible_character() -> None:
    with pytest.raises(ValidationError) as caught:
        TitleChange(version=1, title="\x00\u200b")

    assert [e["type"] for e in caught.value.errors()] == ["string_contains_nul"]


# The first and the last code point of each Default_Ignorable_Code_Point range (Unicode
# DerivedCoreProperties.txt), written out here so that dropping a range fails a test.
DEFAULT_IGNORABLE_EDGES = [
    "\u00ad",
    "\u034f",
    "\u061c",
    "\u115f",
    "\u1160",
    "\u17b4",
    "\u17b5",
    "\u180b",
    "\u180f",
    "\u200b",
    "\u200f",
    "\u202a",
    "\u202e",
    "\u2060",
    "\u206f",
    "\u3164",
    "\ufe00",
    "\ufe0f",
    "\ufeff",
    "\uffa0",
    "\ufff0",
    "\ufff8",
    "\U0001bca0",
    "\U0001bca3",
    "\U0001d173",
    "\U0001d17a",
    "\U000e0000",
    "\U000e0fff",
]


@pytest.mark.parametrize("char", DEFAULT_IGNORABLE_EDGES)
def test_each_default_ignorable_range_counts_as_invisible(char: str) -> None:
    with pytest.raises(ValidationError) as caught:
        TitleChange(version=1, title=char + " " + char)

    assert [e["type"] for e in caught.value.errors()] == ["title_not_visible"]


@pytest.mark.parametrize(
    "title",
    [
        "\u2800",  # BRAILLE PATTERN BLANK
        "\U00013441\U00013442",  # EGYPTIAN HIEROGLYPH FULL BLANK, HALF BLANK
        "\u2800 \u200b",
    ],
)
def test_blank_glyphs_count_as_invisible(title: str) -> None:
    with pytest.raises(ValidationError) as caught:
        TitleChange(version=1, title=title)

    assert [e["type"] for e in caught.value.errors()] == ["title_not_visible"]


@pytest.mark.parametrize(
    "title",
    [
        "\ufff9\ufffa\ufffb",  # interlinear annotation characters (Cf)
        "\U00013430\U0001343f",  # Egyptian hieroglyph layout controls (Cf)
        "\U00013440",  # EGYPTIAN HIEROGLYPH MIRROR HORIZONTALLY
        "\U00016fe4",  # KHITAN SMALL SCRIPT FILLER
        "\U0001d159",  # MUSICAL SYMBOL NULL NOTEHEAD
        "\ufffc",  # OBJECT REPLACEMENT CHARACTER
    ],
)
def test_layout_controls_and_other_blanks_count_as_invisible(title: str) -> None:
    with pytest.raises(ValidationError) as caught:
        TitleChange(version=1, title=title)

    assert [e["type"] for e in caught.value.errors()] == ["title_not_visible"]


def test_a_too_long_invisible_title_is_reported_as_too_long() -> None:
    with pytest.raises(ValidationError) as caught:
        TitleChange(version=1, title="\u200b" * 201)

    assert [e["type"] for e in caught.value.errors()] == ["string_too_long"]


# Unicode's Prepended_Concatenation_Mark (PropList.txt): format characters with a visible display.
PREPENDED_CONCATENATION_MARKS = [
    "\u0600",
    "\u0601",
    "\u0602",
    "\u0603",
    "\u0604",
    "\u0605",
    "\u06dd",
    "\u070f",
    "\u0890",
    "\u0891",
    "\u08e2",
    "\U000110bd",
    "\U000110cd",
]


@pytest.mark.parametrize("mark", PREPENDED_CONCATENATION_MARKS)
def test_each_prepended_concatenation_mark_counts_as_visible(mark: str) -> None:
    assert TitleChange(version=1, title=mark).title == mark
