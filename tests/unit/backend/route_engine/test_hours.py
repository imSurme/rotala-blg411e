"""WBS-5.2a: opening hours of a visit, open / closed / unknown, and their warnings (no database).

The cases are those of DatabaseSchema.md §3.7 (a); the integration test compares the same rules
with the SQL of that section.
"""

from datetime import date
from typing import Any

import pytest

from app.route_engine.hours import (
    OpeningInterval,
    PlaceHours,
    check_opening_hours,
    classify_visit,
)
from app.route_engine.warning_codes import (
    HOURS_UNKNOWN,
    HOURS_UNVERIFIED,
    PLACE_CLOSED,
    PRAYER_TIMES,
)
from app.schemas.route import Route, RouteWarning

WINTER_SATURDAY = date(2026, 12, 26)
TUESDAY = date(2026, 12, 29)
FRIDAY = date(2026, 12, 25)
OPEN_DAYS = (0, 2, 3, 4, 5, 6)  # Topkapı is closed on Tuesdays (weekday 1)


def every(
    days: tuple[int, ...],
    opens: int,
    closes: int,
    last_entry: int | None = None,
    valid_from: date | None = None,
    valid_to: date | None = None,
) -> list[OpeningInterval]:
    return [OpeningInterval(day, opens, closes, last_entry, valid_from, valid_to) for day in days]


TOPKAPI = PlaceHours(
    hours_status="verified",
    category_code="palace",
    intervals=(
        *every(OPEN_DAYS, 540, 1005, 960, date(2026, 10, 30), date(2027, 4, 14)),  # winter
        *every(OPEN_DAYS, 540, 1125, 1080, date(2027, 4, 15), date(2027, 10, 29)),  # summer
    ),
)
NIGHT_VIEWPOINT = PlaceHours("osm", "viewpoint", tuple(every((4,), 1200, 1560)))  # Fri 20-02
PARK_24_7 = PlaceHours("osm", "park", tuple(every(tuple(range(7)), 0, 1440)))
UNKNOWN_STATUS = PlaceHours("unknown", "museum", tuple(every(tuple(range(7)), 540, 1020)))
NO_ROWS = PlaceHours("unknown", "attraction", ())


@pytest.mark.parametrize(
    ("place", "day", "arrive", "leave", "expected"),
    [
        (TOPKAPI, WINTER_SATURDAY, 600, 750, "open"),
        (TOPKAPI, TUESDAY, 600, 660, "closed"),  # no rows for weekday 1
        (TOPKAPI, WINTER_SATURDAY, 930, 990, "open"),  # arrives before the last entry 16:00
        (TOPKAPI, WINTER_SATURDAY, 960, 1000, "open"),  # arrives exactly at the last entry
        (TOPKAPI, WINTER_SATURDAY, 970, 1000, "closed"),  # arrives after the last entry
        (TOPKAPI, WINTER_SATURDAY, 900, 1020, "closed"),  # leaves after 16:45
        (TOPKAPI, WINTER_SATURDAY, 540, 1005, "open"),  # exactly the interval
        (TOPKAPI, WINTER_SATURDAY, 530, 600, "closed"),  # arrives before opening
        (TOPKAPI, date(2027, 7, 10), 1020, 1110, "open"),  # summer rows
        (TOPKAPI, date(2027, 12, 4), 600, 700, "unknown"),  # no rows valid on that date
        (TOPKAPI, date(2027, 4, 14), 600, 700, "open"),  # last day of winter (both ends included)
        (TOPKAPI, date(2026, 10, 30), 600, 700, "open"),  # first day of winter
        (TOPKAPI, date(2026, 10, 29), 600, 700, "unknown"),  # the day before any season
        (NIGHT_VIEWPOINT, WINTER_SATURDAY, 60, 90, "open"),  # Friday's row past midnight
        (NIGHT_VIEWPOINT, WINTER_SATURDAY, 100, 130, "closed"),  # leaves after 02:00
        (NIGHT_VIEWPOINT, WINTER_SATURDAY, 180, 210, "closed"),
        (NIGHT_VIEWPOINT, FRIDAY, 1300, 1400, "open"),
        (NIGHT_VIEWPOINT, FRIDAY, 1500, 1530, "open"),  # same night, minutes above 1440
        (NIGHT_VIEWPOINT, date(2026, 12, 24), 1300, 1400, "closed"),  # Thursday
        (PARK_24_7, TUESDAY, 600, 700, "open"),
        (UNKNOWN_STATUS, WINTER_SATURDAY, 600, 700, "unknown"),  # status unknown wins
        (NO_ROWS, WINTER_SATURDAY, 600, 700, "unknown"),
    ],
)
def test_classify_visit_follows_the_rules_of_the_schema(
    place: PlaceHours, day: date, arrive: int, leave: int, expected: str
) -> None:
    assert classify_visit(place, day, arrive, leave) == expected


@pytest.mark.parametrize(
    ("arrive", "leave", "expected"),
    [
        (539, 600, "closed"),  # a minute before opening at 09:00
        (540, 600, "open"),
        (541, 600, "open"),
        (959, 1000, "open"),
        (960, 1000, "open"),  # the last entry at 16:00
        (961, 1000, "closed"),
        (900, 1004, "open"),
        (900, 1005, "open"),  # closing at 16:45
        (900, 1006, "closed"),
    ],
)
def test_a_visit_is_open_from_opening_to_the_last_entry_and_closing(
    arrive: int, leave: int, expected: str
) -> None:
    """FR-34, BR-02: a minute before, on and after each limit of Topkapı's winter hours."""
    assert classify_visit(TOPKAPI, WINTER_SATURDAY, arrive, leave) == expected


def test_a_row_past_midnight_counts_only_when_valid_on_the_previous_day() -> None:
    # Friday 20:00-02:00, valid only from Saturday 26 Dec: the night of Friday 25 Dec is not open.
    place = PlaceHours("osm", "viewpoint", tuple(every((4,), 1200, 1560, None, WINTER_SATURDAY)))
    # A row is valid on Saturday (Friday's row), so the answer is closed, not unknown.
    assert classify_visit(place, WINTER_SATURDAY, 60, 90) == "closed"


def test_the_last_entry_of_a_row_past_midnight_is_shifted_too() -> None:
    place = PlaceHours("osm", "viewpoint", tuple(every((4,), 1200, 1560, 1500)))  # last entry 01:00
    assert classify_visit(place, WINTER_SATURDAY, 50, 70) == "open"
    assert classify_visit(place, WINTER_SATURDAY, 70, 90) == "closed"


def test_a_visit_must_fit_inside_one_interval() -> None:
    # validation.feature @FR-34: open 09:00-12:00 and 13:00-17:00, a 90-minute visit from 11:00.
    place = PlaceHours("verified", "museum", (*every((2,), 540, 720), *every((2,), 780, 1020)))
    wednesday = date(2026, 12, 30)
    assert classify_visit(place, wednesday, 660, 750) == "closed"
    assert classify_visit(place, wednesday, 780, 870) == "open"


def test_a_visit_cannot_leave_before_it_arrives() -> None:
    with pytest.raises(ValueError, match="before"):
        classify_visit(TOPKAPI, WINTER_SATURDAY, 700, 600)


# --- Warnings for a route -------------------------------------------------------------------


def visit(position: int, place_id: int, arrive: int, leave: int) -> dict[str, Any]:
    return {
        "position": position,
        "kind": "visit",
        "place_id": place_id,
        "arrival_minute": arrive,
        "departure_minute": leave,
    }


def meal(position: int, arrive: int, leave: int) -> dict[str, Any]:
    return {
        "position": position,
        "kind": "meal",
        "label": "Lunch",
        "arrival_minute": arrive,
        "departure_minute": leave,
    }


def route(*days: list[dict[str, Any]]) -> Route:
    return Route.model_validate(
        {
            "days": [{"day_number": n, "stops": stops} for n, stops in enumerate(days, start=1)],
            "total_cost_try": "0",
            "total_travel_minutes": 0,
        }
    )


def codes(warnings: list[RouteWarning]) -> list[tuple[str, int | None, int | None]]:
    return [(w.code, w.day, w.position) for w in warnings]


def test_a_closed_visit_gets_place_closed_with_day_and_position() -> None:
    # Day 1 is Saturday 26 Dec, day 2 Sunday, day 4 Tuesday 29 Dec.
    trip = route(
        [visit(1, 1, 600, 700)],
        [visit(1, 2, 600, 700)],
        [visit(1, 3, 600, 700)],
        [visit(1, 4, 600, 650), meal(2, 720, 780), visit(3, 1_000, 800, 850)],
    )
    places = {1: PARK_24_7, 2: PARK_24_7, 3: PARK_24_7, 4: PARK_24_7, 1_000: TOPKAPI}

    assert codes(check_opening_hours(trip, WINTER_SATURDAY, places)) == [(PLACE_CLOSED, 4, 3)]


def test_verified_and_osm_hours_give_no_warning_when_open() -> None:
    trip = route([visit(1, 1, 600, 700), visit(2, 2, 720, 800)])
    assert check_opening_hours(trip, WINTER_SATURDAY, {1: TOPKAPI, 2: PARK_24_7}) == []


def test_default_hours_give_hours_unverified() -> None:
    museum_default = PlaceHours("default", "museum", tuple(every((1, 2, 3, 4, 5, 6), 600, 1020)))
    trip = route([visit(1, 7, 600, 690)])

    assert codes(check_opening_hours(trip, WINTER_SATURDAY, {7: museum_default})) == [
        (HOURS_UNVERIFIED, 1, 1)
    ]


def test_default_hours_that_are_closed_give_both_warnings() -> None:
    museum_default = PlaceHours("default", "museum", tuple(every((1, 2, 3, 4, 5, 6), 600, 1020)))
    monday = route([visit(1, 7, 600, 690)])

    assert codes(check_opening_hours(monday, date(2026, 12, 28), {7: museum_default})) == [
        (PLACE_CLOSED, 1, 1),
        (HOURS_UNVERIFIED, 1, 1),
    ]


def test_unknown_hours_give_hours_unknown_and_are_not_closed() -> None:
    trip = route([visit(1, 8, 600, 660), visit(2, 9, 700, 760)])
    places = {8: NO_ROWS, 9: TOPKAPI}

    assert codes(check_opening_hours(trip, date(2027, 12, 4), places)) == [
        (HOURS_UNKNOWN, 1, 1),
        (HOURS_UNKNOWN, 1, 2),  # Topkapı has no rows for winter 2027
    ]


def test_a_place_of_worship_gets_the_prayer_times_warning() -> None:
    mosque = PlaceHours("default", "place_of_worship", tuple(every(tuple(range(7)), 540, 1020)))
    trip = route([visit(1, 5, 600, 630)])

    assert codes(check_opening_hours(trip, WINTER_SATURDAY, {5: mosque})) == [
        (HOURS_UNVERIFIED, 1, 1),
        (PRAYER_TIMES, 1, 1),
    ]


def test_meal_breaks_are_not_checked() -> None:
    trip = route([visit(1, 1, 600, 650), meal(2, 1300, 1360)])
    assert check_opening_hours(trip, TUESDAY, {1: PARK_24_7}) == []


def test_a_visit_to_a_place_without_loaded_hours_is_an_error() -> None:
    trip = route([visit(1, 42, 600, 650)])
    with pytest.raises(KeyError, match="42"):
        check_opening_hours(trip, WINTER_SATURDAY, {})


def test_the_warnings_fit_the_route() -> None:
    trip = route([visit(1, 1_000, 600, 650)], [visit(1, 1, 600, 650)], [visit(1, 2, 600, 650)])
    warnings = check_opening_hours(
        trip, date(2026, 12, 27), {1_000: TOPKAPI, 1: NO_ROWS, 2: TOPKAPI}
    )

    # Day 3 is Tuesday 29 Dec: Topkapı closed. Route accepts every warning it points to.
    Route.model_validate(trip.model_dump() | {"warnings": [w.model_dump() for w in warnings]})
    assert codes(warnings) == [(HOURS_UNKNOWN, 2, 1), (PLACE_CLOSED, 3, 1)]
