"""The opening hours the assistant sees for a visit of the route (CR-16, #229).

NFR-27: only hours from the database, and hours that are unknown or only the category's default
never look certain. BR-02 and DatabaseSchema.md §3.1 give the meaning of the rows.
"""

from datetime import date

import pytest

from app.route_engine.hours import OpeningInterval, PlaceHours
from app.text_edits.service import _closed_weekdays, _hours_on_visit_day

SATURDAY = date(2026, 12, 26)
TUESDAY = date(2026, 12, 29)
EVERY_DAY_BUT_TUESDAY = (0, 2, 3, 4, 5, 6)
WINTER = (date(2026, 10, 25), date(2027, 4, 14))
SUMMER = (date(2027, 4, 15), date(2027, 10, 24))
# Plain orders, because the models filled a bare "unknown" from their own knowledge (22 Dec).
UNKNOWN = "not in Rotala's data, do not state any hours"


def hours(status: str, *intervals: OpeningInterval) -> PlaceHours:
    return PlaceHours(status, "museum", intervals)


def daily(
    opens: int,
    closes: int,
    last_entry: int | None = None,
    valid: tuple[date | None, date | None] = (None, None),
) -> tuple[OpeningInterval, ...]:
    return tuple(
        OpeningInterval(weekday, opens, closes, last_entry, *valid)
        for weekday in EVERY_DAY_BUT_TUESDAY
    )


@pytest.mark.parametrize("status", ["verified", "osm"])
def test_published_hours_of_the_visit_day_are_given_as_they_are(status: str) -> None:
    place = hours(status, *daily(540, 1080))

    assert _hours_on_visit_day(place, SATURDAY) == "09:00-18:00"
    assert _hours_on_visit_day(place, TUESDAY) == "closed"


def test_the_last_entry_is_named() -> None:
    place = hours("verified", *daily(540, 1080, 1020))

    assert _hours_on_visit_day(place, SATURDAY) == "09:00-18:00 (last entry 17:00)"


def test_category_default_hours_are_marked_as_unverified() -> None:
    # NFR-27, FR-42: most places have only their category's default hours.
    place = hours("default", *daily(540, 1020))

    assert _hours_on_visit_day(place, SATURDAY) == "usually 09:00-17:00, NOT VERIFIED, say so"
    assert _hours_on_visit_day(place, TUESDAY) == "usually closed, NOT VERIFIED, say so"


def test_unknown_hours_are_unknown_even_when_rows_are_left_over() -> None:
    # FR-34: unknown is never closed, and left-over rows are not trusted.
    assert _hours_on_visit_day(hours("unknown"), SATURDAY) == UNKNOWN
    assert _hours_on_visit_day(hours("unknown", *daily(540, 1080)), SATURDAY) == UNKNOWN
    assert _hours_on_visit_day(hours("verified"), SATURDAY) == UNKNOWN


def test_only_the_season_of_the_visit_date_counts() -> None:
    winter = daily(540, 1005, 960, WINTER)
    summer = daily(540, 1125, 1080, SUMMER)

    place = hours("verified", *summer, *winter)
    assert _hours_on_visit_day(place, SATURDAY) == "09:00-16:45 (last entry 16:00)"
    # A season that is not entered yet is unknown, not closed (FR-34).
    assert _hours_on_visit_day(hours("verified", *summer), SATURDAY) == UNKNOWN


def test_several_intervals_come_in_opening_order() -> None:
    afternoon, morning = OpeningInterval(5, 840, 1080), OpeningInterval(5, 540, 720)

    assert _hours_on_visit_day(hours("osm", afternoon, morning), SATURDAY) == (
        "09:00-12:00, 14:00-18:00"
    )


@pytest.mark.parametrize(
    ("opens", "closes", "expected"),
    [
        (0, 1440, "00:00-24:00"),
        (600, 1440, "10:00-24:00"),
        (1080, 1560, "18:00-02:00 next day"),
    ],
)
def test_closing_at_or_after_midnight_is_clear(opens: int, closes: int, expected: str) -> None:
    place = hours("osm", OpeningInterval(5, opens, closes))

    assert _hours_on_visit_day(place, SATURDAY) == expected


@pytest.mark.parametrize("status", ["verified", "osm"])
def test_the_closed_weekdays_come_from_published_hours(status: str) -> None:
    # "Is it open on Tuesday?" is answered from the database, also for another day than the visit.
    assert _closed_weekdays(hours(status, *daily(540, 1080)), SATURDAY) == ["Tuesday"]


def test_untrusted_or_missing_hours_name_no_closed_weekday() -> None:
    summer = daily(540, 1125, None, SUMMER)

    assert _closed_weekdays(hours("default", *daily(540, 1020)), SATURDAY) == []
    assert _closed_weekdays(hours("unknown", *daily(540, 1020)), SATURDAY) == []
    assert _closed_weekdays(hours("verified"), SATURDAY) == []
    assert _closed_weekdays(hours("verified", *summer), SATURDAY) == []
