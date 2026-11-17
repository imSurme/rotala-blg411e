"""WBS-5.2d: daily load and day window of a route (no database).

FR-36 (daily load and day window), FR-42 (a warning with its day and stop), BR-11 (day window
09:00-22:00; load limits relaxed 300, normal 420, intensive 480 minutes of visits and travel).
"""

import pytest

from app.core.config import Settings
from app.route_engine.load import (
    DAY_END_MINUTE,
    check_day_load,
    daily_load_limit,
    day_load_minutes,
)
from app.route_engine.timeline import DAY_START_MINUTE
from app.route_engine.warning_codes import DAY_OVERLOADED, DAY_WINDOW_EXCEEDED
from app.schemas.route import Route, RouteDay, RouteStop, RouteWarning


def visit(
    position: int, place_id: int, arrival: int, departure: int, leg: int | None = None
) -> RouteStop:
    return RouteStop(
        position=position,
        kind="visit",
        place_id=place_id,
        arrival_minute=arrival,
        departure_minute=departure,
        travel_minutes_from_previous=leg,
        travel_mode=None if leg is None else "walking",
    )


def meal(position: int, start: int, label: str = "Lunch") -> RouteStop:
    return RouteStop(
        position=position,
        kind="meal",
        label=label,
        arrival_minute=start,
        departure_minute=start + 60,
    )


def route_of(*days: list[RouteStop]) -> Route:
    return Route(
        days=[RouteDay(day_number=i + 1, stops=stops) for i, stops in enumerate(days)],
        total_cost_try=0,
        total_travel_minutes=0,
    )


def codes(warnings: list[RouteWarning]) -> list[tuple[str, int | None, int | None]]:
    return [(w.code, w.day, w.position) for w in warnings]


def day_with_load(minutes: int, first_place: int = 1) -> list[RouteStop]:
    """One day whose load (visits and travel) is exactly `minutes`, inside the day window.

    `first_place` keeps the place ids of different days apart (a place appears once per route).
    """
    return [
        visit(1, first_place, 540, 540 + minutes - 10),
        visit(2, first_place + 1, 540 + minutes, 540 + minutes, 10),
    ]


# --- BR-11 limits from the settings ---------------------------------------------------------


@pytest.mark.parametrize(("pace", "limit"), [("relaxed", 300), ("normal", 420), ("intensive", 480)])
def test_the_load_limits_have_the_br_11_defaults(pace: str, limit: int) -> None:
    assert daily_load_limit(Settings(_env_file=None), pace) == limit  # type: ignore[arg-type]


def test_the_load_limits_come_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DAILY_LOAD_MINUTES_RELAXED", "240")
    assert daily_load_limit(Settings(_env_file=None), "relaxed") == 240


@pytest.mark.parametrize("value", ["0", "-5"])
def test_a_load_limit_must_be_positive(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("DAILY_LOAD_MINUTES_NORMAL", value)
    with pytest.raises(ValueError, match="daily_load_minutes_normal"):
        Settings(_env_file=None)


def test_the_day_window_is_nine_to_ten() -> None:
    assert (DAY_START_MINUTE, DAY_END_MINUTE) == (9 * 60, 22 * 60)


# --- FR-36 what the load counts ----------------------------------------------------------------


def test_the_load_counts_visits_and_travel() -> None:
    day = RouteDay(
        day_number=1,
        stops=[
            visit(1, 1, 560, 650, leg=20),  # 20 travel from the accommodation + 90 visit
            visit(2, 2, 665, 725, leg=15),  # 15 + 60
        ],
    )
    assert day_load_minutes(day) == 20 + 90 + 15 + 60


def test_meals_and_waiting_are_not_counted() -> None:
    day = RouteDay(
        day_number=1,
        stops=[
            visit(1, 1, 540, 700),  # 160
            meal(2, 720),  # 60-minute lunch: not counted; 20 minutes of waiting before it
            visit(3, 2, 800, 860, leg=10),  # leg from visit 1 (BR-04) + waiting until 14:00
            meal(4, 1080, "Dinner"),
        ],
    )
    assert day_load_minutes(day) == 160 + 10 + 60


# --- FR-36 daily load: at, below and above each limit -----------------------------------------


@pytest.mark.parametrize("limit", [300, 420, 480])
@pytest.mark.parametrize(("offset", "warned"), [(-1, False), (0, False), (1, True)])
def test_a_day_above_the_limit_gets_day_overloaded(limit: int, offset: int, warned: bool) -> None:
    route = route_of(day_with_load(limit + offset))
    assert day_load_minutes(route.days[0]) == limit + offset
    expected = [(DAY_OVERLOADED, 1, None)] if warned else []
    assert codes(check_day_load(route, limit)) == expected


def test_each_overloaded_day_gets_its_own_warning() -> None:
    route = route_of(day_with_load(301), day_with_load(300, 3), day_with_load(400, 5))
    assert codes(check_day_load(route, 300)) == [
        (DAY_OVERLOADED, 1, None),
        (DAY_OVERLOADED, 3, None),
    ]


# --- FR-36 day window ---------------------------------------------------------------------------


def test_a_day_ending_at_ten_is_inside_the_window() -> None:
    route = route_of([visit(1, 1, 1200, DAY_END_MINUTE)])
    assert check_day_load(route, 480) == []


def test_the_first_stop_ending_after_ten_gets_day_window_exceeded() -> None:
    route = route_of(
        [
            visit(1, 1, 1200, 1290),
            visit(2, 2, 1300, DAY_END_MINUTE + 1, leg=10),
            visit(3, 3, 1330, 1350, leg=8),
        ]
    )
    assert codes(check_day_load(route, 480)) == [(DAY_WINDOW_EXCEEDED, 1, 2)]


def test_a_meal_after_ten_also_exceeds_the_window() -> None:
    route = route_of([visit(1, 1, 1200, 1290), meal(2, 1290, "Dinner")])
    assert codes(check_day_load(route, 480)) == [(DAY_WINDOW_EXCEEDED, 1, 2)]


def test_a_stop_after_midnight_exceeds_the_window() -> None:
    route = route_of([visit(1, 1, 1450, 1500)])
    assert codes(check_day_load(route, 480)) == [(DAY_WINDOW_EXCEEDED, 1, 1)]


def test_a_day_can_get_both_warnings_in_day_order() -> None:
    route = route_of(
        [visit(1, 1, 540, 900), visit(2, 2, 1100, 1340, leg=30)],  # 360 + 30 + 240 = 630
        day_with_load(100, 3),
    )
    assert codes(check_day_load(route, 420)) == [
        (DAY_OVERLOADED, 1, None),
        (DAY_WINDOW_EXCEEDED, 1, 2),
    ]


def test_the_warnings_fit_the_route() -> None:
    route = route_of([visit(1, 1, 540, 1000), visit(2, 2, 1300, 1400, leg=5)])
    warnings = check_day_load(route, 300)
    checked = route.model_copy(update={"warnings": warnings})
    assert Route.model_validate(checked.model_dump()) == checked
