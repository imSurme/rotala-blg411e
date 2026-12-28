"""WBS-5.2d: daily load and day window of a route (no database).

FR-36 (daily load and day window), FR-42 (a warning with its day and stop), BR-11 (day window
09:00-22:00; load limits relaxed 300, normal 420, intensive 480 minutes of visits and travel).
"""

import pytest

from app.core.config import Settings
from app.route_engine.load import check_day_load, daily_load_limit, day_load_minutes
from app.route_engine.timeline import DayPlanTimes, day_plan_times
from app.route_engine.warning_codes import DAY_OVERLOADED, DAY_WINDOW_EXCEEDED
from app.schemas.route import Route, RouteDay, RouteStop, RouteWarning

DAY_END_MINUTE = DayPlanTimes().day_end
BR_11_SETTINGS = (
    "DAILY_LOAD_MINUTES_RELAXED",
    "DAILY_LOAD_MINUTES_NORMAL",
    "DAILY_LOAD_MINUTES_INTENSIVE",
    "DAY_WINDOW_START",
    "DAY_WINDOW_END",
    "LUNCH_EARLIEST_START",
    "LUNCH_LATEST_START",
    "DINNER_EARLIEST_START",
    "DINNER_LATEST_START",
    "MEAL_MINUTES",
    "WALKING_LIMIT_MINUTES",
    "CAR_RIDE_EXTRA_MINUTES",  # CR-08
)


@pytest.fixture(autouse=True)
def _br_11_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    """`_env_file=None` skips only `.env`; a value in the shell would change the defaults."""
    for name in BR_11_SETTINGS:
        monkeypatch.delenv(name, raising=False)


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


@pytest.mark.parametrize("pace", ["relaxed", "normal", "intensive"])
def test_each_load_limit_comes_from_the_environment(
    monkeypatch: pytest.MonkeyPatch, pace: str
) -> None:
    monkeypatch.setenv(f"DAILY_LOAD_MINUTES_{pace.upper()}", "240")
    assert daily_load_limit(Settings(_env_file=None), pace) == 240  # type: ignore[arg-type]


@pytest.mark.parametrize("value", ["0", "-5"])
def test_a_load_limit_must_be_positive(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("DAILY_LOAD_MINUTES_NORMAL", value)
    with pytest.raises(ValueError, match="daily_load_minutes_normal"):
        Settings(_env_file=None)


def test_the_day_plan_times_have_the_br_11_defaults() -> None:
    times = day_plan_times(Settings(_env_file=None))
    assert times == DayPlanTimes()
    assert (times.day_start, times.day_end) == (9 * 60, 22 * 60)
    assert (times.lunch.earliest_start, times.lunch.latest_start) == (12 * 60, 14 * 60)
    assert (times.dinner.earliest_start, times.dinner.latest_start) == (18 * 60, 20 * 60)
    assert (times.meal_minutes, times.walking_limit) == (60, 20)
    assert times.car_ride_minutes == 0  # CR-08: merged with 0, set after the staging test


def test_the_day_plan_times_come_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in {
        "DAY_WINDOW_START": "08:30",
        "DAY_WINDOW_END": "21:00",
        "LUNCH_EARLIEST_START": "11:30",
        "LUNCH_LATEST_START": "13:30",
        "DINNER_EARLIEST_START": "18:30",
        "DINNER_LATEST_START": "19:45",
        "MEAL_MINUTES": "45",
        "WALKING_LIMIT_MINUTES": "15",
        "CAR_RIDE_EXTRA_MINUTES": "10",
    }.items():
        monkeypatch.setenv(name, value)
    times = day_plan_times(Settings(_env_file=None))
    assert (times.day_start, times.day_end) == (510, 1260)
    assert (times.lunch.earliest_start, times.lunch.latest_start) == (690, 810)
    assert (times.dinner.earliest_start, times.dinner.latest_start) == (1110, 1185)
    assert (times.meal_minutes, times.walking_limit) == (45, 15)
    assert times.car_ride_minutes == 10


@pytest.mark.parametrize(
    ("name", "value", "error"),
    [
        ("DAY_WINDOW_END", "09:00", "day window"),  # not after the start
        ("LUNCH_LATEST_START", "11:59", "lunch"),  # before its earliest start
        ("LUNCH_EARLIEST_START", "08:59", "lunch"),  # before the day starts
        ("DINNER_EARLIEST_START", "14:00", "dinner"),  # not after lunch's latest start
        ("DINNER_LATEST_START", "22:00", "dinner"),  # dinner would end after the day window
        ("DAY_WINDOW_START", "09:00:30", "whole minute"),
        ("MEAL_MINUTES", "0", "meal_minutes"),
        ("CAR_RIDE_EXTRA_MINUTES", "-1", "car_ride_extra_minutes"),  # CR-08: not below 0
        ("WALKING_LIMIT_MINUTES", "0", "walking_limit_minutes"),
        (
            "WALKING_LIMIT_MINUTES",
            "21",
            "walking_limit_minutes",
        ),  # BR-13: a traveler only lowers 20
        ("MEAL_MINUTES", "10000000000", "dinner"),  # far too long: a clear error, not an overflow
    ],
)
def test_inconsistent_day_plan_times_are_rejected(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str, error: str
) -> None:
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError, match=error):
        Settings(_env_file=None)


def test_the_day_window_end_is_a_parameter() -> None:
    route = route_of([visit(1, 1, 1200, 1250)])  # ends 20:50
    assert check_day_load(route, 480) == []
    assert codes(check_day_load(route, 480, day_end=20 * 60 + 30)) == [(DAY_WINDOW_EXCEEDED, 1, 1)]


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


@pytest.mark.parametrize(("ends", "inside"), [(1319, True), (1320, True), (1321, False)])
def test_the_day_window_ends_at_ten(ends: int, inside: bool) -> None:
    # FR-36, BR-11: 21:59, 22:00 and 22:01.
    route = route_of([visit(1, 1, 1200, ends)])

    expected = [] if inside else [(DAY_WINDOW_EXCEEDED, 1, 1)]
    assert codes(check_day_load(route, 480)) == expected


def test_the_first_stop_ending_after_ten_gets_day_window_exceeded() -> None:
    route = route_of(
        [
            visit(1, 1, 1200, 1290),
            visit(2, 2, 1300, DAY_END_MINUTE + 1, leg=10),
            visit(3, 3, 1330, 1350, leg=8),
        ]
    )
    assert codes(check_day_load(route, 480)) == [(DAY_WINDOW_EXCEEDED, 1, 2)]


def test_a_late_stop_on_a_later_day_names_that_day() -> None:
    # Review of #51: a warning must carry its own day, not always day 1 (FR-42).
    route = route_of(
        day_with_load(200),
        [visit(1, 3, 1200, 1290), visit(2, 4, 1300, DAY_END_MINUTE + 1, leg=10)],
        day_with_load(200, 5),
    )
    assert check_day_load(route, 480) == [RouteWarning(code=DAY_WINDOW_EXCEEDED, day=2, position=2)]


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


def test_lunch_at_its_latest_start_must_end_by_dinners_earliest_start(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Review of #51: lunch 12:00 at the latest and dinner from 12:30 cannot both be met."""
    monkeypatch.setenv("LUNCH_EARLIEST_START", "12:00")
    monkeypatch.setenv("LUNCH_LATEST_START", "12:00")
    monkeypatch.setenv("DINNER_EARLIEST_START", "12:30")
    with pytest.raises(ValueError, match="dinner"):
        Settings(_env_file=None)

    monkeypatch.setenv("DINNER_EARLIEST_START", "13:00")  # lunch 12:00-13:00, then dinner: fits
    times = day_plan_times(Settings(_env_file=None))
    assert (times.lunch.latest_start, times.dinner.earliest_start) == (720, 780)


def test_a_dinner_at_its_latest_start_may_end_exactly_at_the_end_of_the_day(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Review of #51: dinner from 20:00 for 70 minutes ends at 21:10, the end of the day window."""
    monkeypatch.setenv("DINNER_LATEST_START", "20:00")
    monkeypatch.setenv("MEAL_MINUTES", "70")
    monkeypatch.setenv("DAY_WINDOW_END", "21:10")
    times = day_plan_times(Settings(_env_file=None))
    assert (times.dinner.latest_start, times.meal_minutes, times.day_end) == (1200, 70, 1270)

    monkeypatch.setenv("DAY_WINDOW_END", "21:09")  # one minute earlier: dinner would not fit
    with pytest.raises(ValueError, match="dinner"):
        Settings(_env_file=None)


def test_the_walking_limit_setting_may_be_20_at_most(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WALKING_LIMIT_MINUTES", "20")
    assert day_plan_times(Settings(_env_file=None)).walking_limit == 20
