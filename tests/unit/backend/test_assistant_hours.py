"""The opening hours the assistant sees for the route's visits and for candidates (CR-16, #229).

NFR-27: only hours from the database, and hours that are unknown or only the category's default
never look certain. BR-02 and DatabaseSchema.md §3.1 give the meaning of the rows.
"""

from datetime import date, timedelta

import pytest

from app.route_engine.hours import OpeningInterval, PlaceHours
from app.text_edits.service import (
    _closed_weekdays,
    _hours_on_trip_days,
    _hours_on_visit_day,
    _other_hours,
)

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


def late_friday(
    status: str = "verified", valid: tuple[date | None, date | None] = (None, None)
) -> PlaceHours:
    """Like İstanbul Modern: 10:00-18:00, Fridays until 20:00, closed on Mondays."""
    usual = [OpeningInterval(day, 600, 1080, 1050, *valid) for day in (1, 2, 3, 5, 6)]
    return hours(status, *usual, OpeningInterval(4, 600, 1200, 1170, *valid))


@pytest.mark.parametrize("status", ["verified", "osm"])
def test_the_days_with_other_hours_than_the_visit_day_are_named(status: str) -> None:
    # Celil, review of #230: "How late is it open on Friday?" about a visit on Saturday.
    assert _other_hours(late_friday(status), SATURDAY) == {
        "Friday": "10:00-20:00 (last entry 19:30)"
    }


def test_a_visit_on_the_day_that_differs_names_every_other_open_day() -> None:
    usual = "10:00-18:00 (last entry 17:30)"

    assert _other_hours(late_friday(), date(2026, 12, 25)) == {
        "Tuesday": usual,
        "Wednesday": usual,
        "Thursday": usual,
        "Saturday": usual,
        "Sunday": usual,
    }


def test_a_visit_on_a_closed_day_names_the_open_days_when_they_differ() -> None:
    named = _other_hours(late_friday(), date(2026, 12, 28))  # a Monday

    assert list(named) == ["Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    assert named["Friday"] == "10:00-20:00 (last entry 19:30)"


def test_the_same_hours_on_every_open_day_name_no_other_day() -> None:
    # A closed day is no other hours; `closed_weekdays` has it already.
    assert _other_hours(hours("verified", *daily(540, 1080)), SATURDAY) == {}
    assert _other_hours(hours("verified", *daily(540, 1080)), TUESDAY) == {}


def test_untrusted_or_missing_hours_name_no_other_day() -> None:
    # NFR-27: a category's default hours are not the place's own.
    assert _other_hours(late_friday("default"), SATURDAY) == {}
    assert _other_hours(late_friday("unknown"), SATURDAY) == {}
    assert _other_hours(hours("verified"), SATURDAY) == {}
    assert _other_hours(late_friday(valid=SUMMER), SATURDAY) == {}


def test_other_hours_come_from_the_season_of_the_visit() -> None:
    summer = late_friday(valid=SUMMER).intervals
    winter = daily(540, 1005, 960, WINTER)

    assert _other_hours(hours("verified", *summer, *winter), SATURDAY) == {}


# --- Candidates: places outside the route have no visit day, so every trip day counts -----------


def trip(start: date, days: int) -> list[date]:
    return [start + timedelta(days=n) for n in range(days)]


def test_a_candidate_with_the_same_hours_on_every_trip_day_has_one_value() -> None:
    place = hours("verified", *daily(540, 1080, 1020))

    expected = "09:00-18:00 (last entry 17:00)"
    assert _hours_on_trip_days(place, trip(SATURDAY, 1)) == expected
    assert _hours_on_trip_days(place, trip(SATURDAY, 3)) == expected  # until Monday


def test_a_candidate_with_different_hours_names_the_trip_days_of_each() -> None:
    # Saturday to Friday: closed on Monday, longer on Friday.
    usual = "10:00-18:00 (last entry 17:30)"

    assert _hours_on_trip_days(late_friday(), trip(SATURDAY, 7)) == {
        "Saturday, Sunday, Tuesday, Wednesday, Thursday": usual,
        "Monday": "closed",
        "Friday": "10:00-20:00 (last entry 19:30)",
    }
    # Only the trip's days: nothing about Friday on a trip from Saturday to Monday.
    assert _hours_on_trip_days(late_friday(), trip(SATURDAY, 3)) == {
        "Saturday, Sunday": usual,
        "Monday": "closed",
    }


def test_unverified_and_unknown_hours_of_a_candidate_have_the_same_notes_as_a_visit() -> None:
    default = hours("default", *daily(540, 1020))

    assert _hours_on_trip_days(default, trip(SATURDAY, 2)) == (
        "usually 09:00-17:00, NOT VERIFIED, say so"
    )
    assert _hours_on_trip_days(default, trip(SATURDAY, 4)) == {
        "Saturday, Sunday, Monday": "usually 09:00-17:00, NOT VERIFIED, say so",
        "Tuesday": "usually closed, NOT VERIFIED, say so",
    }
    assert _hours_on_trip_days(hours("unknown"), trip(SATURDAY, 7)) == UNKNOWN


def test_a_trip_over_a_change_of_season_uses_the_hours_of_each_day() -> None:
    place = hours("verified", *daily(540, 1005, None, WINTER), *daily(540, 1125, None, SUMMER))

    assert _hours_on_trip_days(place, trip(date(2027, 4, 14), 2)) == {
        "Wednesday": "09:00-16:45",
        "Thursday": "09:00-18:45",
    }
