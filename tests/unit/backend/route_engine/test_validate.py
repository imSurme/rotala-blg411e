"""WBS-5.3a: one entry point that builds and checks a route (no database).

`validate_route` runs the timeline (FR-30, FR-33, FR-37), the opening hours (FR-34), the costs
(FR-35) and the daily load (FR-36), and counts the violations that the repair (FR-39) and the
choice of the best route (FR-40) work on.
"""

from datetime import date
from decimal import Decimal

import pytest

from app.route_engine.costs import DayPlanCosts, FeeRow, PlaceFees
from app.route_engine.distance import TravelEstimate
from app.route_engine.hours import OpeningInterval, PlaceHours
from app.route_engine.timeline import DayPlanTimes, MealWindow, TravelTimes
from app.route_engine.validate import (
    VIOLATIONS,
    PlaceData,
    TripRules,
    revalidate_route,
    validate_route,
    visits_of,
)
from app.route_engine.warning_codes import (
    BUDGET_EXCEEDED,
    BUDGET_INCOMPLETE,
    DAY_DOES_NOT_FIT,
    DAY_OVERLOADED,
    DAY_WINDOW_EXCEEDED,
    FEE_UNKNOWN,
    HOURS_UNKNOWN,
    MEAL_OUTSIDE_WINDOW,
    PLACE_CLOSED,
    TRAVEL_ESTIMATED,
)
from app.schemas.route import Route, RouteWarning

SATURDAY = date(2026, 12, 26)
PLAN = DayPlanCosts(Decimal("800.00"), Decimal("1200.00"), Decimal("500.00"))  # 2500 per day

OPEN = PlaceHours("osm", "park", tuple(OpeningInterval(d, 0, 1440) for d in range(7)))
# Open on Mondays only, so closed on the Saturday and Sunday of the tests.
CLOSED = PlaceHours("verified", "museum", (OpeningInterval(0, 540, 1080),))
UNKNOWN_HOURS = PlaceHours("unknown", "museum", ())


def walk(minutes: int, estimated: bool = False) -> TravelEstimate:
    return TravelEstimate(minutes * 60, minutes * 80, "straight_line" if estimated else "ors")


def drive(minutes: int) -> TravelEstimate:
    return TravelEstimate(minutes * 60, minutes * 400, "ors")


def fee(amount: str) -> PlaceFees:
    return PlaceFees((FeeRow("standard", Decimal(amount), "TRY"),), None)


UNKNOWN_FEE = PlaceFees((), None, fee_status="unknown")


def travel(ids: list[int], minutes: int = 10, estimated: bool = False) -> TravelTimes:
    pairs = [(a, b) for a in ids for b in ids if a != b]
    return TravelTimes(
        walking={p: walk(minutes, estimated) for p in pairs},
        driving={p: drive(minutes) for p in pairs},
    )


def data(
    ids: list[int],
    *,
    hours: dict[int, PlaceHours] | None = None,
    fees: dict[int, PlaceFees] | None = None,
    minutes: dict[int, int] | None = None,
    leg_minutes: int = 10,
    estimated: bool = False,
) -> PlaceData:
    return PlaceData(
        hours={p: (hours or {}).get(p, OPEN) for p in ids},
        fees={p: (fees or {}).get(p, fee("100.00")) for p in ids},
        visit_minutes={p: (minutes or {}).get(p, 60) for p in ids},
        travel=travel(ids, leg_minutes, estimated),
    )


def rules(
    budget: str = "10000.00",
    load_limit: int = 420,
    visitor_type: str = "foreign",
    **kwargs: object,
) -> TripRules:
    return TripRules(
        start_date=SATURDAY,
        visitor_type=visitor_type,  # type: ignore[arg-type]
        budget_try=Decimal(budget),
        plan=PLAN,
        eur_try_rate=Decimal("40.00"),
        load_limit=load_limit,
        **kwargs,  # type: ignore[arg-type]
    )


def codes(warnings: list[RouteWarning]) -> list[tuple[str, int | None, int | None]]:
    return [(w.code, w.day, w.position) for w in warnings]


def test_a_feasible_route_is_timed_priced_and_has_no_violation() -> None:
    result = validate_route([[1, 2, 3]], data([1, 2, 3]), rules())

    assert result.route is not None
    assert result.violations == 0
    assert result.warnings == []
    assert result.route.warnings == []
    visits = [s for s in result.route.days[0].stops if s.kind == "visit"]
    assert [s.place_id for s in visits] == [1, 2, 3]
    assert [s.cost_try for s in visits] == [Decimal("100.00")] * 3
    # 3 fees + lunch + dinner + transport (FR-35)
    assert result.total_try == Decimal("2800.00")
    assert result.route.total_cost_try == Decimal("2800.00")
    assert result.complete


def test_the_route_carries_its_warnings() -> None:
    result = validate_route([[1, 2]], data([1, 2], hours={2: UNKNOWN_HOURS}), rules())

    assert result.route is not None
    assert result.route.warnings == result.warnings
    assert codes(result.warnings) == [(HOURS_UNKNOWN, 1, 2)]


def test_a_closed_visit_is_a_violation() -> None:
    result = validate_route([[1, 2]], data([1, 2], hours={2: CLOSED}), rules())

    assert (PLACE_CLOSED, 1, 2) in codes(result.warnings)
    assert result.violations == 1


def test_unknown_hours_and_an_unknown_fee_are_warnings_not_violations() -> None:
    result = validate_route(
        [[1, 2]],
        data([1, 2], hours={1: UNKNOWN_HOURS}, fees={2: UNKNOWN_FEE}),
        rules(),
    )

    assert {HOURS_UNKNOWN, FEE_UNKNOWN, BUDGET_INCOMPLETE} <= {w.code for w in result.warnings}
    assert result.violations == 0
    assert not result.complete


def test_a_route_over_budget_is_a_violation() -> None:
    """FR-35: 2 fees + 2500 of meals and transport = 2700 > 2600."""
    result = validate_route([[1, 2]], data([1, 2]), rules(budget="2600.00"))

    assert codes(result.warnings) == [(BUDGET_EXCEEDED, None, None)]
    assert result.violations == 1


def test_an_overloaded_day_is_a_violation() -> None:
    """FR-36: 3 visits of 100 minutes and 2 legs of 10 minutes = 320 > 300 (relaxed)."""
    result = validate_route(
        [[1, 2, 3]], data([1, 2, 3], minutes={1: 100, 2: 100, 3: 100}), rules(load_limit=300)
    )

    assert codes(result.warnings) == [(DAY_OVERLOADED, 1, None)]
    assert result.violations == 1


def test_a_day_past_the_day_window_is_a_violation() -> None:
    """FR-36: 09:00 + 4 visits of 180 minutes, legs and meals end after 22:00."""
    ids = [1, 2, 3, 4]
    result = validate_route(
        [ids], data(ids, minutes=dict.fromkeys(ids, 180)), rules(load_limit=2000)
    )

    assert DAY_WINDOW_EXCEEDED in {w.code for w in result.warnings}
    assert result.violations >= 1


def test_a_day_that_does_not_fit_gives_no_route() -> None:
    """FR-36: a day past 48:00 cannot be a Route; the repair gets the warning (FR-39)."""
    ids = [1, 2, 3, 4]
    result = validate_route([ids], data(ids, minutes=dict.fromkeys(ids, 600)), rules())

    assert result.route is None
    assert codes(result.warnings) == [(DAY_DOES_NOT_FIT, 1, None)]
    assert result.violations == 1
    assert result.total_try is None
    assert not result.complete


def test_timeline_warnings_are_kept() -> None:
    result = validate_route([[1, 2]], data([1, 2], estimated=True), rules())

    assert (TRAVEL_ESTIMATED, 1, 2) in codes(result.warnings)
    assert result.violations == 0


def test_a_meal_outside_its_window_is_a_warning_not_a_violation() -> None:
    """FR-37 asks for a warning; FR-39 repairs the checks of FR-34 to FR-36."""
    ids = [1, 2]
    times = DayPlanTimes(day_end=48 * 60)
    result = validate_route(
        [ids], data(ids, minutes={1: 360, 2: 300}), rules(load_limit=2000, times=times)
    )

    assert MEAL_OUTSIDE_WINDOW in {w.code for w in result.warnings}
    assert result.violations == 0


def test_warnings_are_in_route_order_with_route_warnings_last() -> None:
    result = validate_route(
        [[1, 2], [3, 4]],
        data(
            [1, 2, 3, 4],
            hours={4: CLOSED, 1: UNKNOWN_HOURS},
            fees={3: UNKNOWN_FEE},
        ),
        rules(budget="5000.00"),
    )

    found = codes(result.warnings)
    assert found == sorted(
        found, key=lambda w: (w[1] is None, w[1] or 0, w[2] is not None, w[2] or 0)
    )
    assert found[-1][1] is None


def test_a_days_own_warnings_come_before_its_stops_and_days_go_in_order() -> None:
    """Day 1's DAY_OVERLOADED, then its stop 3, then day 2's stop 1, then the route's warnings."""
    result = validate_route(
        [[1, 2, 3], [4]],
        data([1, 2, 3, 4], hours={3: CLOSED, 4: UNKNOWN_HOURS}, fees={4: UNKNOWN_FEE}),
        rules(load_limit=100),
    )

    assert codes(result.warnings) == [
        (DAY_OVERLOADED, 1, None),
        (PLACE_CLOSED, 1, 3),
        (HOURS_UNKNOWN, 2, 1),
        (FEE_UNKNOWN, 2, 1),
        (BUDGET_INCOMPLETE, None, None),
    ]


def test_the_visitor_types_fee_is_used() -> None:
    """FR-35, BR-01: a citizen pays the citizen fee, a foreign visitor the foreign fee."""
    fees = PlaceFees(
        (
            FeeRow("foreign", Decimal("500.00"), "TRY"),
            FeeRow("citizen", Decimal("50.00"), "TRY"),
        ),
        None,
    )
    d = data([1], fees={1: fees})

    citizen = validate_route([[1]], d, rules(visitor_type="citizen"))
    foreign = validate_route([[1]], d, rules(visitor_type="foreign"))

    assert citizen.route is not None
    assert foreign.route is not None
    assert citizen.route.days[0].stops[0].cost_try == Decimal("50.00")
    assert foreign.route.days[0].stops[0].cost_try == Decimal("500.00")


def test_the_trips_day_plan_times_are_used() -> None:
    """BR-11: a day that starts at 10:00 in the settings starts its first visit at 10:00."""
    times = DayPlanTimes(day_start=10 * 60)
    result = validate_route([[1, 2]], data([1, 2]), rules(times=times))

    assert result.route is not None
    assert result.route.days[0].stops[0].arrival_minute == 10 * 60


def test_the_travelers_walking_limit_is_used() -> None:
    """FR-33: 10-minute walks become drives with a 5-minute limit."""
    result = validate_route([[1, 2]], data([1, 2]), rules(max_walking_minutes=5))

    assert result.route is not None
    modes = [s.travel_mode for s in result.route.days[0].stops if s.travel_mode]
    assert modes == ["driving"]


def test_violations_are_the_failed_checks_of_fr_34_to_fr_36() -> None:
    assert {
        PLACE_CLOSED,
        BUDGET_EXCEEDED,
        DAY_OVERLOADED,
        DAY_WINDOW_EXCEEDED,
        DAY_DOES_NOT_FIT,
    } == VIOLATIONS


def test_an_unknown_place_raises() -> None:
    with pytest.raises(KeyError):
        validate_route([[1, 99]], data([1]), rules())


def test_visits_of_a_route_leave_out_its_meal_breaks() -> None:
    result = validate_route([[1, 2], [3]], data([1, 2, 3]), rules())

    assert result.route is not None
    assert visits_of(result.route) == [[1, 2], [3]]


def test_validating_a_route_again_replaces_its_meal_breaks() -> None:
    """FR-37: a route that already has its meals gets the same two meals, not two more."""
    d = data([1, 2, 3])
    first = validate_route([[1, 2, 3]], d, rules())
    assert first.route is not None

    again = revalidate_route(first.route, d, rules())

    assert again == first
    assert again.route is not None
    assert [s.label for s in again.route.days[0].stops if s.kind == "meal"] == ["Lunch", "Dinner"]


def test_validating_again_checks_the_route_with_the_new_rules() -> None:
    """FR-43: a lower budget after an edit gives BUDGET_EXCEEDED (2 fees + 2500 = 2700 > 2600)."""
    d = data([1, 2])
    first = validate_route([[1, 2]], d, rules())
    assert first.route is not None
    assert first.violations == 0

    again = revalidate_route(first.route, d, rules(budget="2600.00"))

    assert codes(again.warnings) == [(BUDGET_EXCEEDED, None, None)]
    assert again.violations == 1


def test_validating_again_places_the_meals_by_the_new_meal_times() -> None:
    """FR-37: the old meal breaks are dropped and the new lunch window is used."""
    d = data([1, 2, 3, 4], minutes=dict.fromkeys([1, 2, 3, 4], 90))
    first = validate_route([[1, 2, 3, 4]], d, rules())
    assert first.route is not None
    late = DayPlanTimes(lunch=MealWindow("Lunch", 15 * 60, 16 * 60))

    again = revalidate_route(first.route, d, rules(times=late))

    assert again.route is not None

    def lunch(route: Route) -> int:
        return next(s.arrival_minute for s in route.days[0].stops if s.label == "Lunch")

    assert lunch(first.route) < 15 * 60 <= lunch(again.route)
    assert [s.label for s in again.route.days[0].stops if s.kind == "meal"] == ["Lunch", "Dinner"]
