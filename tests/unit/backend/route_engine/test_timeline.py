"""WBS-5.2c: timeline, travel mode per leg and meal breaks (no database).

FR-30 (timeline), FR-33 (travel mode), FR-37 (meal breaks), BR-04 (route shape), BR-11 (day window
09:00, meal windows, 20-minute walking limit).
"""

from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from app.route_engine.costs import DayPlanCosts
from app.route_engine.distance import TravelEstimate
from app.route_engine.hours import OpeningInterval, PlaceHours, earliest_open_start
from app.route_engine.load import day_load_minutes
from app.route_engine.timeline import (
    DayCache,
    DayPlanTimes,
    MealWindow,
    TravelTimes,
    build_timeline,
    choose_leg,
    walking_limit,
)
from app.route_engine.warning_codes import (
    DAY_DOES_NOT_FIT,
    MEAL_OUTSIDE_WINDOW,
    TRAVEL_ESTIMATED,
)
from app.schemas.route import Route, RouteStop, RouteWarning

SATURDAY = date(2026, 12, 26)
PLAN = DayPlanCosts(Decimal("800.00"), Decimal("1200.00"), Decimal("500.00"))  # mid-range


def walk(minutes: int, estimated: bool = False) -> TravelEstimate:
    return TravelEstimate(minutes * 60, minutes * 80, "straight_line" if estimated else "ors")


def drive(minutes: int, estimated: bool = False) -> TravelEstimate:
    return TravelEstimate(minutes * 60, minutes * 400, "straight_line" if estimated else "ors")


ALWAYS_OPEN = PlaceHours("osm", "park", tuple(OpeningInterval(d, 0, 1440) for d in range(7)))


def museum(opens: int, closes: int, last_entry: int | None = None) -> PlaceHours:
    return PlaceHours(
        "verified", "museum", tuple(OpeningInterval(d, opens, closes, last_entry) for d in range(7))
    )


def symmetric(
    walking: dict[tuple[int, int], int], driving: dict[tuple[int, int], int]
) -> TravelTimes:
    w = {
        **{k: walk(v) for k, v in walking.items()},
        **{(b, a): walk(v) for (a, b), v in walking.items()},
    }
    d = {
        **{k: drive(v) for k, v in driving.items()},
        **{(b, a): drive(v) for (a, b), v in driving.items()},
    }
    return TravelTimes(walking=w, driving=d)


def stops_of(
    route: Route, day: int = 1
) -> list[tuple[str, int | None, int, int, int | None, str | None]]:
    return [
        (
            s.kind,
            s.place_id,
            s.arrival_minute,
            s.departure_minute,
            s.travel_minutes_from_previous,
            s.travel_mode,
        )
        for s in route.days[day - 1].stops
    ]


def codes(warnings: list[RouteWarning]) -> list[tuple[str, int | None, int | None]]:
    return [(w.code, w.day, w.position) for w in warnings]


# --- FR-33 travel mode ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("walking_minutes", "limit", "mode", "minutes"),
    [
        (19, 20, "walking", 19),  # below the limit: walk
        (20, 20, "walking", 20),  # at the limit: walk
        (21, 20, "driving", 6),  # above: drive
        (5, 20, "walking", 5),
        (15, 10, "driving", 6),  # the traveler lowered the limit ("less walking")
        (10, 10, "walking", 10),
    ],
)
def test_choose_leg_walks_up_to_the_limit_and_drives_above_it(
    walking_minutes: int, limit: int, mode: str, minutes: int
) -> None:
    chosen_mode, leg = choose_leg(walk(walking_minutes), drive(6), limit)
    assert chosen_mode == mode
    assert leg.minutes == minutes


@pytest.mark.parametrize(("setting", "limit"), [(None, 20), (15, 15), (0, 0), (20, 20), (40, 20)])
def test_the_walking_limit_is_20_or_the_travelers_lower_one(
    setting: int | None, limit: int
) -> None:
    assert walking_limit(setting) == limit


# --- Waiting for the opening ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("hours", "arrive", "minutes", "expected"),
    [
        (museum(600, 1020), 540, 90, 600),  # waits until 10:00
        (museum(600, 1020), 700, 90, 700),  # already open
        (museum(600, 1020, 960), 970, 30, 970),  # after the last entry: cannot open, no change
        (museum(600, 1020), 1000, 90, 1000),  # would not fit before 17:00: no change
        (
            PlaceHours(
                "verified", "museum", (OpeningInterval(5, 540, 720), OpeningInterval(5, 780, 1020))
            ),
            700,
            90,
            780,  # does not fit before the lunch closure: waits for the afternoon interval
        ),
        (PlaceHours("unknown", "attraction", ()), 540, 60, 540),  # unknown hours: no waiting
    ],
)
def test_earliest_open_start(hours: PlaceHours, arrive: int, minutes: int, expected: int) -> None:
    assert earliest_open_start(hours, SATURDAY, arrive, minutes) == expected


# --- FR-30 timeline ---------------------------------------------------------------------------


def test_a_day_starts_at_nine_and_each_visit_follows_the_previous_one() -> None:
    travel = symmetric({(1, 2): 12, (2, 3): 30}, {(1, 2): 5, (2, 3): 9})
    route, warnings = build_timeline(
        [[1, 2, 3]],
        start_date=SATURDAY,
        visit_minutes={1: 60, 2: 30, 3: 45},
        travel=travel,
        hours={1: ALWAYS_OPEN, 2: ALWAYS_OPEN, 3: ALWAYS_OPEN},
        plan=PLAN,
    )

    assert DayPlanTimes().day_start == 540
    visits = [s for s in stops_of(route) if s[0] == "visit"]
    assert visits == [
        ("visit", 1, 540, 600, None, None),  # no accommodation: the first visit has no leg
        ("visit", 2, 612, 642, 12, "walking"),
        ("visit", 3, 651, 696, 9, "driving"),  # 30 min on foot is over 20: drive
    ]
    assert route.total_travel_minutes == 21
    assert warnings == []


def test_the_first_leg_starts_at_the_accommodation_when_there_is_one() -> None:
    travel = TravelTimes(
        walking={}, driving={}, walking_from_start={4: walk(8)}, driving_from_start={4: drive(4)}
    )
    route, _ = build_timeline(
        [[4]],
        start_date=SATURDAY,
        visit_minutes={4: 60},
        travel=travel,
        hours={4: ALWAYS_OPEN},
        plan=PLAN,
    )
    assert stops_of(route)[0] == ("visit", 4, 548, 608, 8, "walking")


def test_a_visit_waits_for_the_opening() -> None:
    travel = symmetric({(1, 2): 10}, {(1, 2): 5})
    route, _ = build_timeline(
        [[2, 1]],
        start_date=SATURDAY,
        visit_minutes={1: 30, 2: 90},
        travel=travel,
        hours={1: ALWAYS_OPEN, 2: museum(600, 1020)},
        plan=PLAN,
    )
    assert stops_of(route)[0] == ("visit", 2, 600, 690, None, None)  # opens 10:00
    assert stops_of(route)[1] == ("visit", 1, 700, 730, 10, "walking")


def test_days_use_their_own_dates() -> None:
    # A museum closed on Sundays (weekday 6): on day 2 it cannot open, so there is no waiting.
    sunday_closed = PlaceHours(
        "verified", "museum", tuple(OpeningInterval(d, 600, 1020) for d in range(6))
    )
    route, _ = build_timeline(
        [[1], [2]],
        start_date=SATURDAY,
        visit_minutes={1: 60, 2: 60},
        travel=TravelTimes({}, {}),
        hours={1: sunday_closed, 2: sunday_closed},
        plan=PLAN,
    )
    assert stops_of(route, 1)[0][2] == 600  # Saturday: waits for 10:00
    assert stops_of(route, 2)[0][2] == 540  # Sunday: closed, the hours check will warn


def test_an_estimated_leg_gets_travel_estimated() -> None:
    travel = TravelTimes(
        walking={(1, 2): walk(10, estimated=True), (2, 1): walk(10, estimated=True)},
        driving={(1, 2): drive(4), (2, 1): drive(4)},
    )
    _, warnings = build_timeline(
        [[1, 2]],
        start_date=SATURDAY,
        visit_minutes={1: 30, 2: 30},
        travel=travel,
        hours={1: ALWAYS_OPEN, 2: ALWAYS_OPEN},
        plan=PLAN,
    )
    assert codes(warnings) == [(TRAVEL_ESTIMATED, 1, 2)]


def test_the_travelers_walking_limit_is_used() -> None:
    travel = symmetric({(1, 2): 15}, {(1, 2): 6})
    route, _ = build_timeline(
        [[1, 2]],
        start_date=SATURDAY,
        visit_minutes={1: 30, 2: 30},
        travel=travel,
        hours={1: ALWAYS_OPEN, 2: ALWAYS_OPEN},
        plan=PLAN,
        max_walking_minutes=10,
    )
    assert stops_of(route)[1][4:] == (6, "driving")


# --- FR-37 meal breaks ------------------------------------------------------------------------


def three_visits(minutes: dict[int, int]) -> tuple[Route, list[RouteWarning]]:
    travel = symmetric({(1, 2): 10, (2, 3): 10, (1, 3): 10}, {(1, 2): 5, (2, 3): 5, (1, 3): 5})
    return build_timeline(
        [[1, 2, 3]],
        start_date=SATURDAY,
        visit_minutes=minutes,
        travel=travel,
        hours={1: ALWAYS_OPEN, 2: ALWAYS_OPEN, 3: ALWAYS_OPEN},
        plan=PLAN,
    )


def test_lunch_follows_the_first_visit_that_ends_at_noon_or_later_and_dinner_at_six() -> None:
    route, warnings = three_visits({1: 120, 2: 90, 3: 60})  # 09:00-11:00, 11:10-12:40, ...

    assert stops_of(route) == [
        ("visit", 1, 540, 660, None, None),
        ("visit", 2, 670, 760, 10, "walking"),
        ("meal", None, 760, 820, None, None),  # lunch 12:40-13:40
        ("visit", 3, 830, 890, 10, "walking"),  # the leg after a meal starts at the last visit
        ("meal", None, 1080, 1140, None, None),  # dinner waits for 18:00
    ]
    meals = [s for s in route.days[0].stops if s.kind == "meal"]
    assert [(m.label, m.cost_try) for m in meals] == [
        ("Lunch", Decimal("800.00")),
        ("Dinner", Decimal("1200.00")),
    ]
    assert warnings == []


def test_a_short_morning_waits_for_lunch_at_noon() -> None:
    travel = TravelTimes({}, {})
    route, _ = build_timeline(
        [[1]],
        start_date=SATURDAY,
        visit_minutes={1: 60},
        travel=travel,
        hours={1: ALWAYS_OPEN},
        plan=PLAN,
    )
    assert [(s.kind, s.arrival_minute) for s in route.days[0].stops] == [
        ("visit", 540),
        ("meal", 720),
        ("meal", 1080),
    ]


def test_a_meal_that_cannot_start_in_its_window_gets_a_warning() -> None:
    # The first visit fills 09:00-14:40, so lunch can only start at 14:40, after 14:00.
    route, warnings = three_visits({1: 340, 2: 30, 3: 30})
    lunch = next(s for s in route.days[0].stops if s.label == "Lunch")
    assert (lunch.position, lunch.arrival_minute) == (2, 880)
    assert codes(warnings) == [(MEAL_OUTSIDE_WINDOW, 1, 2)]


@pytest.mark.parametrize(
    ("label", "start", "in_window"),
    [
        ("Lunch", 839, True),  # 13:59
        ("Lunch", 840, True),  # 14:00, the latest start
        ("Lunch", 841, False),
        ("Dinner", 1199, True),  # 19:59
        ("Dinner", 1200, True),  # 20:00, the latest start
        ("Dinner", 1201, False),
    ],
)
def test_a_meal_may_start_up_to_the_latest_start_of_its_window(
    label: str, start: int, in_window: bool
) -> None:
    # FR-37, BR-11. Lunch follows visit 1 (from 09:00). Dinner follows visit 2, which starts at
    # 13:00 after lunch at noon; its last entry is 13:00, so dinner cannot go before it.
    lunch = label == "Lunch"
    route, warnings = build_timeline(
        [[1] if lunch else [1, 2]],
        start_date=SATURDAY,
        visit_minutes={1: start - 540} if lunch else {1: 180, 2: start - 780},
        travel=symmetric({(1, 2): 0}, {(1, 2): 0}),
        hours={1: ALWAYS_OPEN, 2: museum(780, 1260, 780)},
        plan=PLAN,
    )

    assert route is not None
    meal = next(s for s in route.days[0].stops if s.label == label)
    assert meal.arrival_minute == start
    assert codes(warnings) == ([] if in_window else [(MEAL_OUTSIDE_WINDOW, 1, meal.position)])


def test_a_short_wait_for_noon_avoids_a_late_lunch() -> None:
    # 09:00-11:50, then a visit of 150 minutes: lunch waits ten minutes for 12:00 instead of
    # starting at 14:30 after the visit (third review of #46). Before, this day got the warning.
    route, warnings = three_visits({1: 170, 2: 150, 3: 30})
    assert stops_of(route)[1:3] == [
        ("meal", None, 720, 780, None, None),
        ("visit", 2, 790, 940, 10, "walking"),
    ]
    assert warnings == []


def wait_for(
    second: PlaceHours, second_minutes: int, first_minutes: int = 60
) -> tuple[Route, list[RouteWarning]]:
    """Visit 1 from 09:00 (60 minutes by default), a 10-minute walk, then visit 2."""
    return build_timeline(
        [[1, 2]],
        start_date=SATURDAY,
        visit_minutes={1: first_minutes, 2: second_minutes},
        travel=symmetric({(1, 2): 10}, {(1, 2): 5}),
        hours={1: ALWAYS_OPEN, 2: second},
        plan=PLAN,
    )


def test_lunch_uses_the_wait_for_an_opening() -> None:
    # Review of #46: visit 2 opens at 14:00; lunch 12:00-13:00 fits in the wait (FR-37).
    route, warnings = wait_for(museum(840, 1020), 60)
    assert stops_of(route) == [
        ("visit", 1, 540, 600, None, None),
        ("meal", None, 720, 780, None, None),
        ("visit", 2, 840, 900, 10, "walking"),  # the leg starts after the meal (BR-04)
        ("meal", None, 1080, 1140, None, None),
    ]
    assert warnings == []


def test_both_meals_use_a_long_wait() -> None:
    # Review of #46: visit 2 opens at 20:00; lunch and dinner both fit in the wait.
    route, warnings = wait_for(museum(1200, 1380), 60)
    assert stops_of(route) == [
        ("visit", 1, 540, 600, None, None),
        ("meal", None, 720, 780, None, None),
        ("meal", None, 1080, 1140, None, None),
        ("visit", 2, 1200, 1260, 10, "walking"),
    ]
    assert warnings == []


def test_a_wait_that_ends_inside_the_lunch_window_still_takes_lunch() -> None:
    # Visit 2 opens 12:30 and lasts 3 hours: lunch after it would start at 15:30, outside its
    # window. Lunch at 12:00 in the wait moves visit 2 to 13:10, still open.
    route, warnings = wait_for(museum(750, 1020), 180)
    assert stops_of(route)[1:3] == [
        ("meal", None, 720, 780, None, None),
        ("visit", 2, 790, 970, 10, "walking"),
    ]
    assert warnings == []


def test_lunch_uses_a_wait_that_ends_exactly_when_its_window_opens() -> None:
    # Second review of #46: visit 2 opens at 12:00 and lasts 3 hours. Lunch after it would start
    # at 15:00, outside its window; lunch 12:00-13:00 first keeps visit 2 open (FR-37).
    route, warnings = wait_for(museum(720, 1200), 180)
    assert stops_of(route)[1:3] == [
        ("meal", None, 720, 780, None, None),
        ("visit", 2, 790, 970, 10, "walking"),
    ]
    assert warnings == []


def test_dinner_uses_a_wait_that_ends_exactly_when_its_window_opens() -> None:
    # Second review of #46: visit 1 09:00-12:00, lunch 12:00-13:00, visit 2 opens at 18:00 and
    # lasts 3 hours. Dinner 18:00-19:00 first keeps visit 2 open (FR-37).
    route, warnings = wait_for(museum(1080, 1380), 180, first_minutes=180)
    assert stops_of(route) == [
        ("visit", 1, 540, 720, None, None),
        ("meal", None, 720, 780, None, None),
        ("meal", None, 1080, 1140, None, None),
        ("visit", 2, 1150, 1330, 10, "walking"),
    ]
    assert warnings == []


def test_a_dinner_that_cannot_start_in_its_window_gets_a_warning() -> None:
    # Second review of #46: visit 2 opens 18:30 with last entry 18:40, so dinner cannot go into
    # the wait (visit 2 would arrive at 19:10). Dinner follows it at 21:30, after 20:00.
    route, warnings = wait_for(museum(1110, 1380, 1120), 180, first_minutes=180)
    assert stops_of(route)[2:] == [
        ("visit", 2, 1110, 1290, 10, "walking"),
        ("meal", None, 1290, 1350, None, None),
    ]
    assert codes(warnings) == [(MEAL_OUTSIDE_WINDOW, 1, 4)]


def test_a_meal_in_the_wait_never_makes_the_next_visit_closed() -> None:
    # Visit 2 opens 13:00 with last entry 13:00: lunch at 12:00 would make it arrive at 13:10,
    # after the last entry. So lunch follows visit 2 (14:00, still in its window).
    route, warnings = wait_for(museum(780, 1020, 780), 60)
    assert stops_of(route)[1:3] == [
        ("visit", 2, 780, 840, 10, "walking"),
        ("meal", None, 840, 900, None, None),
    ]
    assert warnings == []


def test_a_day_always_gets_exactly_one_lunch_and_one_dinner() -> None:
    route, _ = three_visits({1: 60, 2: 60, 3: 60})
    assert [s.label for s in route.days[0].stops if s.kind == "meal"] == ["Lunch", "Dinner"]


def test_building_again_gives_the_same_route() -> None:
    first, _ = three_visits({1: 120, 2: 90, 3: 60})
    visits = [[s.place_id for s in day.stops if s.kind == "visit"] for day in first.days]
    again, _ = three_visits({1: 120, 2: 90, 3: 60})
    assert [[s.place_id for s in day.stops if s.kind == "visit"] for day in again.days] == visits
    assert again == first


def test_the_result_is_a_valid_route_with_its_warnings() -> None:
    route, warnings = three_visits({1: 170, 2: 150, 3: 30})
    Route.model_validate(route.model_dump() | {"warnings": [w.model_dump() for w in warnings]})
    assert all(isinstance(s, RouteStop) for s in route.days[0].stops)


def test_a_day_without_visits_is_rejected() -> None:
    with pytest.raises(ValueError, match="visit"):
        build_timeline(
            [[]],
            start_date=SATURDAY,
            visit_minutes={},
            travel=TravelTimes({}, {}),
            hours={},
            plan=PLAN,
        )


# --- A day that does not fit (review of #46; FR-36, FR-39) ----------------------------------


def overloaded(
    days: list[list[int]], minutes: dict[int, int]
) -> tuple[Route | None, list[RouteWarning]]:
    ids = sorted({p for day in days for p in day})
    walking = {(a, b): walk(100) for a in ids for b in ids if a != b}
    driving = {(a, b): drive(60) for a in ids for b in ids if a != b}
    return build_timeline(
        days,
        start_date=SATURDAY,
        visit_minutes=minutes,
        travel=TravelTimes(walking, driving),
        hours=dict.fromkeys(ids, ALWAYS_OPEN),
        plan=PLAN,
    )


def test_a_day_past_the_last_minute_gives_no_route_and_a_day_warning() -> None:
    # Review of #46: 13 visits of 120 minutes with 60-minute drives end at minute 2940 (> 2880).
    visits = list(range(1, 14))
    route, warnings = overloaded([visits], dict.fromkeys(visits, 120))
    assert route is None
    assert codes(warnings) == [(DAY_DOES_NOT_FIT, 1, None)]


def test_only_the_days_that_do_not_fit_are_named() -> None:
    visits = list(range(1, 14))
    route, warnings = overloaded([[20], visits, [21]], dict.fromkeys([*visits, 20, 21], 120))
    assert route is None
    assert codes(warnings) == [(DAY_DOES_NOT_FIT, 2, None)]


def test_the_days_that_fit_keep_their_warnings() -> None:
    # Review of #46 (point 3): a day that does not fit no longer drops the warnings of the other
    # days. Every leg is a straight-line estimate; the long day's own warnings point at stops that
    # are not built, so it gets only DAY_DOES_NOT_FIT. Warnings stay in route order.
    long_day = list(range(1, 14))
    ids = [*long_day, 20, 21, 22, 23]
    walking = {(a, b): walk(100, estimated=True) for a in ids for b in ids if a != b}
    driving = {(a, b): drive(60, estimated=True) for a in ids for b in ids if a != b}
    route, warnings = build_timeline(
        [[20, 22], long_day, [21, 23]],
        start_date=SATURDAY,
        visit_minutes=dict.fromkeys(ids, 120),
        travel=TravelTimes(walking, driving),
        hours=dict.fromkeys(ids, ALWAYS_OPEN),
        plan=PLAN,
    )
    assert route is None
    assert codes(warnings) == [
        (TRAVEL_ESTIMATED, 1, 2),
        (DAY_DOES_NOT_FIT, 2, None),
        (TRAVEL_ESTIMATED, 3, 2),
    ]


@pytest.mark.parametrize(("last_minutes", "fits"), [(1739, True), (1740, True), (1741, False)])
def test_a_day_may_end_exactly_at_the_last_minute(last_minutes: int, fits: bool) -> None:
    # 09:00-12:00, lunch, 13:00-18:00, dinner, then visit 3 from 19:00 ends at 2879, 2880 or 2881.
    route, warnings = build_timeline(
        [[1, 2, 3]],
        start_date=SATURDAY,
        visit_minutes={1: 180, 2: 300, 3: last_minutes},
        travel=symmetric({(1, 2): 0, (2, 3): 0}, {(1, 2): 0, (2, 3): 0}),
        hours={1: ALWAYS_OPEN, 2: ALWAYS_OPEN, 3: ALWAYS_OPEN},
        plan=PLAN,
    )
    if fits:
        assert route is not None
        assert route.days[0].stops[-1].departure_minute == 19 * 60 + last_minutes
        assert warnings == []
    else:
        assert route is None
        assert codes(warnings) == [(DAY_DOES_NOT_FIT, 1, None)]


# --- A meal now or after the next visit (third review of #46; FR-30, FR-34, FR-36, FR-37) -----


def plan_day(
    places: list[tuple[PlaceHours, int]], walking: int = 10, driving: int = 5
) -> tuple[Route | None, list[RouteWarning]]:
    """Visits 1, 2, ... with the given hours and minutes; every leg is the same."""
    ids = list(range(1, len(places) + 1))
    pairs = {(a, b): 0 for a in ids for b in ids if a < b}
    return build_timeline(
        [ids],
        start_date=SATURDAY,
        visit_minutes={i: minutes for i, (_, minutes) in zip(ids, places, strict=True)},
        travel=symmetric(dict.fromkeys(pairs, walking), dict.fromkeys(pairs, driving)),
        hours={i: hours for i, (hours, _) in zip(ids, places, strict=True)},
        plan=PLAN,
    )


def test_lunch_in_a_wait_never_closes_a_later_visit() -> None:
    # Third review of #46, case 1: lunch at 12:00 would move visit 3 past its last entry (14:10).
    route, warnings = plan_day(
        [(ALWAYS_OPEN, 30), (museum(720, 1020), 60), (museum(540, 1260, 850), 350)]
    )
    assert route is not None
    assert stops_of(route) == [
        ("visit", 1, 540, 570, None, None),
        ("visit", 2, 720, 780, 10, "walking"),
        ("meal", None, 780, 840, None, None),
        ("visit", 3, 850, 1200, 10, "walking"),
        ("meal", None, 1200, 1260, None, None),
    ]
    assert warnings == []


def test_dinner_in_a_wait_never_moves_a_visit_to_a_later_interval() -> None:
    # Case 2: visit 2 is open 18:00-19:00 and 21:40-22:50; dinner first would end the day at 22:40.
    two_intervals = PlaceHours(
        "verified",
        "museum",
        tuple(OpeningInterval(d, o, c) for d in range(7) for o, c in ((1080, 1140), (1300, 1370))),
    )
    route, warnings = plan_day([(ALWAYS_OPEN, 180), (two_intervals, 60)])
    assert route is not None
    assert stops_of(route) == [
        ("visit", 1, 540, 720, None, None),
        ("meal", None, 720, 780, None, None),
        ("visit", 2, 1080, 1140, 10, "walking"),
        ("meal", None, 1140, 1200, None, None),
    ]
    assert warnings == []


def test_a_meal_due_at_noon_never_closes_the_next_visit() -> None:
    # Case 3: visit 2 opens 12:30 with last entry 12:30; lunch at 12:00 would make it closed.
    route, warnings = plan_day([(ALWAYS_OPEN, 180), (museum(750, 840, 750), 30)])
    assert route is not None
    assert stops_of(route)[:3] == [
        ("visit", 1, 540, 720, None, None),
        ("visit", 2, 750, 780, 10, "walking"),
        ("meal", None, 780, 840, None, None),
    ]
    assert warnings == []


@pytest.mark.parametrize(
    ("first_minutes", "opens", "second_minutes", "second"),
    [
        (60, 719, 180, (790, 970)),  # case 4: visit 2 opens a minute before 12:00
        (170, 720, 150, (790, 940)),  # case 4: the walk arrives exactly at the opening, 12:00
    ],
)
def test_lunch_waits_for_noon_when_that_keeps_it_in_its_window(
    first_minutes: int, opens: int, second_minutes: int, second: tuple[int, int]
) -> None:
    route, warnings = plan_day(
        [(ALWAYS_OPEN, first_minutes), (museum(opens, 1200), second_minutes)]
    )
    assert route is not None
    assert stops_of(route)[1:3] == [
        ("meal", None, 720, 780, None, None),
        ("visit", 2, *second, 10, "walking"),
    ]
    assert warnings == []


def test_a_long_leg_after_noon_takes_lunch_before_it() -> None:
    # Case 5: a 240-minute drive would arrive at 14:00, after the lunch window. A meal has no
    # place, so the leg after it starts at the last visit (BR-04): lunch is before the drive.
    route, warnings = plan_day([(ALWAYS_OPEN, 60), (museum(540, 1200), 60)], 300, 240)
    assert route is not None
    assert stops_of(route) == [
        ("visit", 1, 540, 600, None, None),
        ("meal", None, 720, 780, None, None),
        ("visit", 2, 1020, 1080, 240, "driving"),
        ("meal", None, 1080, 1140, None, None),
    ]
    assert warnings == []


def test_a_meal_never_pushes_a_day_past_the_last_minute_when_it_can_go_later() -> None:
    # Case 6: dinner before visit 2 would end visit 3 at 2881; after visit 2 it ends at 2871.
    all_saturday = PlaceHours("verified", "attraction", (OpeningInterval(5, 0, 2880),))
    route, warnings = plan_day([(ALWAYS_OPEN, 180), (museum(1080, 1210), 60), (all_saturday, 1661)])
    assert route is not None
    assert stops_of(route)[2:] == [
        ("visit", 2, 1080, 1140, 10, "walking"),
        ("meal", None, 1140, 1200, None, None),
        ("visit", 3, 1210, 2871, 10, "walking"),
    ]
    assert warnings == []


def test_the_day_that_ends_earlier_wins_when_both_keep_their_meals_in_their_windows() -> None:
    # Dinner right after visit 2 (18:20, no wait) would move visit 3 to its 21:40 interval and end
    # the day at 22:40; after visit 3 it starts at 19:30, still in its window, and the day ends at
    # 20:30. The end decides, not the earlier dinner.
    two_intervals = PlaceHours(
        "verified",
        "museum",
        tuple(OpeningInterval(d, o, c) for d in range(7) for o, c in ((1080, 1180), (1300, 1400))),
    )
    route, warnings = plan_day([(ALWAYS_OPEN, 180), (ALWAYS_OPEN, 310), (two_intervals, 60)])
    assert route is not None
    assert stops_of(route)[3:] == [
        ("visit", 3, 1110, 1170, 10, "walking"),
        ("meal", None, 1170, 1230, None, None),
    ]
    assert warnings == []


# --- BR-11 values as settings (review of #51) ----------------------------------------------------


def test_the_timeline_uses_the_given_day_plan_times() -> None:
    # Day from 10:00, lunch 12:30-13:00 for 45 minutes, dinner 19:00-19:30, walking up to 10 min.
    times = DayPlanTimes(
        day_start=600,
        day_end=1320,
        lunch=MealWindow("Lunch", 750, 780),
        dinner=MealWindow("Dinner", 1140, 1170),
        meal_minutes=45,
        walking_limit=10,
    )
    route, warnings = build_timeline(
        [[1, 2]],
        start_date=SATURDAY,
        visit_minutes={1: 120, 2: 60},
        travel=symmetric({(1, 2): 15}, {(1, 2): 6}),
        hours={1: ALWAYS_OPEN, 2: ALWAYS_OPEN},
        plan=PLAN,
        times=times,
    )
    assert route is not None
    assert stops_of(route) == [
        ("visit", 1, 600, 720, None, None),
        ("meal", None, 750, 795, None, None),
        ("visit", 2, 801, 861, 6, "driving"),  # 15 minutes on foot is over the limit of 10
        ("meal", None, 1140, 1185, None, None),
    ]
    assert warnings == []


def test_a_meal_past_a_given_latest_start_gets_the_warning() -> None:
    times = DayPlanTimes(lunch=MealWindow("Lunch", 720, 730))
    route, warnings = build_timeline(
        [[1, 2]],
        start_date=SATURDAY,
        visit_minutes={1: 200, 2: 30},
        travel=symmetric({(1, 2): 10}, {(1, 2): 5}),
        hours={1: ALWAYS_OPEN, 2: ALWAYS_OPEN},
        plan=PLAN,
        times=times,
    )
    assert route is not None
    assert codes(warnings) == [(MEAL_OUTSIDE_WINDOW, 1, 2)]  # lunch at 12:20, after 12:10


def test_a_dinner_past_a_given_latest_start_gets_the_warning() -> None:
    """Review of #51: the dinner boundary follows the setting too (latest start 19:30)."""
    times = DayPlanTimes(dinner=MealWindow("Dinner", 1080, 1170))
    route, warnings = build_timeline(
        [[1, 2]],
        start_date=SATURDAY,
        visit_minutes={1: 600, 2: 45},  # 09:00-19:00, then 19:00-19:45 after a 0-minute leg
        travel=symmetric({(1, 2): 0}, {(1, 2): 0}),
        hours={1: ALWAYS_OPEN, 2: ALWAYS_OPEN},
        plan=PLAN,
        times=times,
    )
    assert route is not None
    dinner = next(s for s in route.days[0].stops if s.label == "Dinner")
    assert dinner.arrival_minute > 1170
    assert (MEAL_OUTSIDE_WINDOW, 1, dinner.position) in codes(warnings)


# --- Lunch at the accommodation (fourth review of #46) --------------------------------------


def only_museum_at_three(*, accommodation: bool) -> tuple[Route | None, list[RouteWarning]]:
    """One museum, open 15:00-18:00 for 60 minutes, ten minutes from the accommodation."""
    start = {"walking_from_start": {1: walk(10)}, "driving_from_start": {1: drive(4)}}
    travel = TravelTimes(walking={}, driving={}, **(start if accommodation else {}))
    return build_timeline(
        [[1]],
        start_date=SATURDAY,
        visit_minutes={1: 60},
        travel=travel,
        hours={1: museum(900, 1080)},
        plan=PLAN,
    )


def test_lunch_at_the_accommodation_before_the_first_visit_avoids_a_late_lunch() -> None:
    route, warnings = only_museum_at_three(accommodation=True)

    assert route is not None
    assert [(s.kind, s.label, s.arrival_minute) for s in route.days[0].stops] == [
        ("meal", "Lunch", 720),  # 12:00-13:00 at the accommodation
        ("visit", None, 900),  # then the ten-minute leg, waiting for the 15:00 opening
        ("meal", "Dinner", 1080),
    ]
    assert route.days[0].stops[1].travel_minutes_from_previous == 10  # still from the accommodation
    assert warnings == []


def test_without_an_accommodation_the_day_does_not_start_with_lunch() -> None:
    # There is nowhere to have lunch before the first visit, so the late lunch keeps its warning.
    route, warnings = only_museum_at_three(accommodation=False)

    assert route is not None
    assert route.days[0].stops[0].kind == "visit"
    assert codes(warnings) == [(MEAL_OUTSIDE_WINDOW, 1, 2)]


def test_an_accommodation_zero_minutes_away_still_allows_lunch_before_the_first_visit() -> None:
    """A 0-minute leg is a leg from the accommodation, not "no accommodation" (review of #46)."""
    travel = TravelTimes(
        walking={}, driving={}, walking_from_start={1: walk(0)}, driving_from_start={1: drive(0)}
    )
    route, warnings = build_timeline(
        [[1]],
        start_date=SATURDAY,
        visit_minutes={1: 60},
        travel=travel,
        hours={1: museum(900, 1080)},
        plan=PLAN,
    )

    assert route is not None
    assert [(s.kind, s.label, s.arrival_minute) for s in route.days[0].stops] == [
        ("meal", "Lunch", 720),
        ("visit", None, 900),
        ("meal", "Dinner", 1080),
    ]
    assert warnings == []


def test_lunch_and_dinner_can_both_be_at_the_accommodation_before_an_evening_visit() -> None:
    """A place open 20:00-23:00: both meals come before the visit (review of #46)."""
    start = {"walking_from_start": {1: walk(10)}, "driving_from_start": {1: drive(4)}}
    route, warnings = build_timeline(
        [[1]],
        start_date=SATURDAY,
        visit_minutes={1: 90},
        travel=TravelTimes(walking={}, driving={}, **start),
        hours={1: museum(1200, 1380)},
        plan=PLAN,
    )

    assert route is not None
    assert [(s.kind, s.label, s.arrival_minute) for s in route.days[0].stops] == [
        ("meal", "Lunch", 720),
        ("meal", "Dinner", 1080),
        ("visit", None, 1200),
    ]
    assert warnings == []


def test_a_day_cache_gives_the_same_route_and_builds_a_day_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """WBS-5.3c: the repair builds many routes that share days; a day is built once per cache."""
    import app.route_engine.timeline as timeline_module

    built: list[tuple[int, ...]] = []
    original = timeline_module._build_day

    def counting(day_number: int, day: date, visits: Sequence[int], **kwargs: Any) -> Any:
        built.append(tuple(visits))
        return original(day_number, day, visits, **kwargs)

    monkeypatch.setattr(timeline_module, "_build_day", counting)
    ids = [1, 2, 3]
    kwargs: dict[str, Any] = {
        "start_date": date(2026, 12, 26),
        "visit_minutes": dict.fromkeys(ids, 60),
        "travel": TravelTimes(
            walking={(a, b): TravelEstimate(600, 800, "ors") for a in ids for b in ids},
            driving={(a, b): TravelEstimate(300, 800, "ors") for a in ids for b in ids},
        ),
        "hours": dict.fromkeys(
            ids, PlaceHours("osm", "park", tuple(OpeningInterval(d, 0, 1440) for d in range(7)))
        ),
        "plan": DayPlanCosts(Decimal("800.00"), Decimal("1200.00"), Decimal("500.00")),
    }
    plain = build_timeline([[1, 2], [3]], **kwargs)
    cache: DayCache = {}

    first = build_timeline([[1, 2], [3]], cache=cache, **kwargs)
    second = build_timeline([[1, 2], [3]], cache=cache, **kwargs)
    other_first_day = build_timeline([[2, 1], [3]], cache=cache, **kwargs)

    assert first == second == plain
    assert other_first_day[0] is not None
    assert built.count((3,)) == 2  # once without the cache, once with it
    assert built.count((1, 2)) == 2
    assert built.count((2, 1)) == 1


# --- CR-08 (#166): extra minutes for every car ride -----------------------------------------


def test_a_car_ride_counts_the_extra_minutes_and_a_walk_does_not() -> None:
    """CR-08: a driven leg of 12 minutes takes 22 with 10 extra minutes; a walk stays as it is."""
    mode, leg = choose_leg(walk(25), drive(12), 20, car_ride_minutes=10)
    assert (mode, leg.minutes) == ("driving", 22)
    assert leg.source == "ors"

    mode, leg = choose_leg(walk(15), drive(12), 20, car_ride_minutes=10)
    assert (mode, leg.minutes) == ("walking", 15)


def test_the_timeline_uses_the_extra_minutes_of_a_car_ride() -> None:
    """CR-08: the leg, the day's travel total and so the daily load (FR-36) count them."""
    hours = dict.fromkeys(
        [1, 2], PlaceHours("osm", "park", tuple(OpeningInterval(d, 0, 1440) for d in range(7)))
    )
    travel = TravelTimes(
        walking={(1, 2): walk(25), (2, 1): walk(25), (1, 1): walk(0), (2, 2): walk(0)},
        driving={(1, 2): drive(12), (2, 1): drive(12), (1, 1): drive(0), (2, 2): drive(0)},
    )
    kwargs = {
        "start_date": SATURDAY,
        "visit_minutes": {1: 60, 2: 60},
        "travel": travel,
        "hours": hours,
        "plan": PLAN,
    }

    plain, _ = build_timeline([[1, 2]], **kwargs)
    extra, _ = build_timeline([[1, 2]], times=DayPlanTimes(car_ride_minutes=10), **kwargs)

    assert plain is not None
    assert extra is not None
    second = next(s for s in extra.days[0].stops if s.place_id == 2)
    assert (second.travel_mode, second.travel_minutes_from_previous) == ("driving", 22)
    assert extra.total_travel_minutes == plain.total_travel_minutes + 10
    assert day_load_minutes(extra.days[0]) == day_load_minutes(plain.days[0]) + 10


def test_an_estimated_car_ride_from_the_accommodation_keeps_travel_estimated() -> None:
    """CR-08 (review of #208): the extra minutes do not hide that the leg is an estimate."""
    travel = TravelTimes(
        walking={},
        driving={},
        walking_from_start={4: walk(30, estimated=True)},
        driving_from_start={4: drive(12, estimated=True)},
    )
    route, warnings = build_timeline(
        [[4]],
        start_date=SATURDAY,
        visit_minutes={4: 60},
        travel=travel,
        hours={4: ALWAYS_OPEN},
        plan=PLAN,
        times=DayPlanTimes(car_ride_minutes=10),
    )
    assert stops_of(route)[0] == ("visit", 4, 562, 622, 22, "driving")  # 09:00 + 12 + 10
    assert codes(warnings) == [(TRAVEL_ESTIMATED, 1, 1)]


def test_with_transit_travel_times_keeps_walks_scales_driving_and_applies_actual_minutes() -> None:
    """CR-16: Stage-1 transit planning scales non-walking legs with Istanbul overhead while
    leaving walking legs unchanged; Stage-2 replaces legs with real Google Transit durations
    and does not double-add car-ride boarding overhead (CR-08)."""
    from app.route_engine.timeline import estimate_transit_minutes, with_transit_travel_times

    assert estimate_transit_minutes(0) == 0
    assert estimate_transit_minutes(15) == 37  # round(15 * 1.8) + 10

    raw = TravelTimes(
        walking={
            (1, 2): TravelEstimate(900, 1100, "ors"),
            (2, 1): TravelEstimate(2400, 3000, "ors"),
        },
        driving={
            (1, 2): TravelEstimate(300, 1200, "ors"),
            (2, 1): TravelEstimate(900, 3200, "ors"),
        },
        walking_from_start={1: TravelEstimate(2100, 2600, "ors")},
        driving_from_start={1: TravelEstimate(600, 2700, "ors")},
    )
    stage1 = with_transit_travel_times(raw)
    assert stage1.transit is True
    # Walking legs stay untouched (still 15 min -> walked under 20-min limit).
    assert stage1.walking[(1, 2)].minutes == 15
    # Non-walking driving leg (15 min -> 37 min calibrated transit).
    assert stage1.driving[(2, 1)].minutes == 37
    assert stage1.driving_from_start[1].minutes == 28

    # Stage-2: exact Google Transit durations override the calibrated estimate.
    stage2 = with_transit_travel_times(raw, actual_transit={(2, 1): 46}, actual_from_start={1: 31})
    assert stage2.driving[(2, 1)].minutes == 46
    assert stage2.driving[(2, 1)].estimated is False
    assert stage2.driving_from_start[1].minutes == 31
    assert stage2.driving[(1, 2)].minutes == 19  # unrefined leg keeps calibrated estimate

    # CR-08 car_ride_minutes must not be added on top of transit durations.
    route, _ = build_timeline(
        [[1]],
        start_date=SATURDAY,
        visit_minutes={1: 60},
        travel=stage2,
        hours={1: ALWAYS_OPEN},
        plan=PLAN,
        times=DayPlanTimes(car_ride_minutes=10),
    )
    assert stops_of(route)[0] == ("visit", 1, 571, 631, 31, "driving")  # 09:00 + 31 (no +10)
