"""CR-23, FR-69: which messages are about public transport, and which days they are about."""

import pytest

from app.core.text import fold
from app.text_edits.transit_lines import TRANSIT_RE, days_asked_about


@pytest.mark.parametrize(
    "text",
    [
        "Hangi tramvaya bineceğim?",
        "Galata'ya nasıl giderim?",
        "Kaçıncı durakta ineceğim?",
        "Vapur kaç dakika sürüyor?",
        "Toplu taşıma var mı?",
        "How do I get to Galata Tower?",
        "Which line do I take?",
        "Is there a ferry?",
    ],
)
def test_a_question_about_the_way_is_about_transport(text: str) -> None:
    assert TRANSIT_RE.search(fold(text))


@pytest.mark.parametrize(
    "text",
    [
        "Bugün hava nasıl?",
        "Bütçem ne kadar?",
        "Add a museum",
        "Bu bina kaç yılında yapıldı?",
        "Otelde ne kadar kalıyorum?",
        "Is it busy on Sunday?",
    ],
)
def test_other_questions_are_not(text: str) -> None:
    assert not TRANSIT_RE.search(fold(text))


@pytest.mark.parametrize(
    ("texts", "active_day", "expected"),
    [
        (["Which bus on day 2?"], 1, [2]),
        (["Buses on days 1 and 3?"], 2, [1, 3]),
        (["The 2nd day?"], 1, [2]),
        (["2. gün hangi hat?"], 1, [2]),
        (["1., 2. ve 4. gün?"], 3, [1, 2, 4]),
        (["Lines on days 1, 2, 3 and 4?"], 1, [1, 2, 3]),  # at most three, for the size
        (["Üçüncü günde vapur var mı?"], 1, [3]),
        (["Son gün metro var mı?"], 1, [4]),
        (["2 gün boyunca metro kullansam?"], 1, [1]),  # "for two days"
        (["Which bus on day 6?"], 3, [3]),  # the trip has four days
        (["Kaç durak?", "2. gün hangi hat?"], 1, [2]),  # the turn before names the day
        (["Kaç durak?"], None, []),
    ],
)
def test_the_days_of_the_question(
    texts: list[str], active_day: int | None, expected: list[int]
) -> None:
    assert days_asked_about(texts, active_day, 4) == expected


def test_a_one_day_trip_needs_no_open_day() -> None:
    assert days_asked_about(["Which bus?"], None, 1) == [1]
