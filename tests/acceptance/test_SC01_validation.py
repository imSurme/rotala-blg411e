"""Acceptance tests: the @SC-01 scenarios of tests/acceptance/features/validation.feature.

Covered here (WBS-5.2, #36): the scenarios tagged FR-34 to FR-37 that the checks answer on their
own. The route is built the way the validator will build it: visits, hours and fees from the
database, travel times from `get_travel_matrix` without an ORS client (straight-line estimates),
then `build_timeline`, `check_opening_hours` and `check_costs`. The generation and edit endpoints
do not exist yet (WBS-4.4, WBS-7.1), so the visits are given directly where a scenario says "the
LLM plans" or "after a manual edit". Completed later:
- "No place is planned on a day it is closed" (FR-39) and "No day is planned beyond the daily load
  of the pace" (FR-36) need the repair of WBS-5.3; the checks they rely on are unit-tested in
  `test_hours.py` and `test_load.py`.
- "Reordering a day does not increase its travel time" (FR-38) is covered with the reordering of
  WBS-5.3b; the other repair scenarios belong to WBS-5.3c-d, and "Travel times are estimated when
  the routing service is down" (FR-32) to WBS-5.1.
"""

from collections.abc import Callable, Sequence
from datetime import date
from decimal import Decimal
from itertools import product

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.route_engine.costs import check_costs, day_plan_costs, load_place_fees
from app.route_engine.distance import get_travel_matrix
from app.route_engine.hours import check_opening_hours, classify_visit, load_place_hours
from app.route_engine.load import daily_load_limit
from app.route_engine.reorder import reorder_route
from app.route_engine.timeline import (
    TravelTimes,
    build_timeline,
    day_plan_times,
    load_visit_minutes,
)
from app.route_engine.validate import TripRules, load_place_data, revalidate_route, validate_route
from app.route_engine.warning_codes import (
    BUDGET_BELOW_ESTIMATES,
    BUDGET_EXCEEDED,
    BUDGET_INCOMPLETE,
    HOURS_UNKNOWN,
    PLACE_CLOSED,
)
from app.schemas.route import Route, RouteWarning

pytestmark = pytest.mark.integration

TUESDAY = date(2026, 12, 29)
WEDNESDAY = date(2026, 12, 30)
BUDGET_CODES = {BUDGET_INCOMPLETE, BUDGET_EXCEEDED, BUDGET_BELOW_ESTIMATES}


@pytest.fixture
def mid_range(monkeypatch: pytest.MonkeyPatch) -> Settings:
    # Given the meal estimates for "mid-range" are 800 TL for lunch and 1200 TL for dinner
    monkeypatch.setenv("LUNCH_TRY_MID_RANGE", "800")
    monkeypatch.setenv("DINNER_TRY_MID_RANGE", "1200")
    monkeypatch.setenv("TRANSPORT_TRY_MID_RANGE", "500")
    return Settings(_env_file=None)


def plan_route(
    db: Session, visits_by_day: Sequence[Sequence[int]], start: date, settings: Settings
) -> tuple[Route, list[RouteWarning]]:
    """Build the timeline of the given visits from the database (no ORS client)."""
    ids = [p for day in visits_by_day for p in day]
    route, warnings = build_timeline(
        visits_by_day,
        start_date=start,
        visit_minutes=load_visit_minutes(db, ids),
        travel=TravelTimes(
            walking=get_travel_matrix(db, ids, "walking", None),
            driving=get_travel_matrix(db, ids, "driving", None),
        ),
        hours=load_place_hours(db, ids),
        plan=day_plan_costs(settings, "mid_range"),
        times=day_plan_times(settings),
    )
    assert route is not None
    return route, warnings


def meals_of(route: Route, day: int) -> list[tuple[str | None, int, Decimal | None]]:
    stops = route.days[day - 1].stops
    return [(s.label, s.arrival_minute, s.cost_try) for s in stops if s.kind == "meal"]


# --- FR-34 opening hours ----------------------------------------------------------------------


def test_SC01_a_visit_must_fit_inside_one_opening_interval(
    db_session: Session, make_place: Callable[..., int]
) -> None:
    # Given "Museum C" is open 09:00-12:00 and 13:00-17:00 on Wednesdays and a visit takes 90
    # minutes
    museum_c = make_place(
        "Museum C",
        "museum",
        hours_status="osm",
        hours=[(2, 540, 720, None), (2, 780, 1020, None)],
        visit_minutes=90,
    )
    hours = load_place_hours(db_session, [museum_c])[museum_c]
    minutes = load_visit_minutes(db_session, [museum_c])[museum_c]

    # When a visit to "Museum C" on Wednesday 2026-12-30 is planned to arrive at 11:00
    result = classify_visit(hours, WEDNESDAY, 660, 660 + minutes)

    # Then the visit is classified as closed
    assert result == "closed"


def test_SC01_unknown_opening_hours_give_a_warning_not_a_closed_visit(
    db_session: Session, make_place: Callable[..., int], mid_range: Settings
) -> None:
    # Given the place "Small Gallery" has no opening hours and its category has no default
    gallery = make_place("Small Gallery", "attraction", hours_status="unknown")
    hours = load_place_hours(db_session, [gallery])

    # When a route that visits "Small Gallery" is validated
    route, _ = plan_route(db_session, [[gallery]], TUESDAY, mid_range)
    warnings = check_opening_hours(route, TUESDAY, hours)

    # Then the visit is classified as unknown, not closed
    visit = route.days[0].stops[0]
    assert visit.place_id == gallery
    result = classify_visit(hours[gallery], TUESDAY, visit.arrival_minute, visit.departure_minute)
    assert result == "unknown"
    assert all(w.code != PLACE_CLOSED for w in warnings)
    # And the stop has the warning for unknown opening hours
    assert RouteWarning(code=HOURS_UNKNOWN, day=1, position=visit.position) in warnings


# --- FR-35 budget -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("known", "fee", "warning"),
    [
        (Decimal("2800.00"), "300.00", BUDGET_INCOMPLETE),  # "budget check incomplete"
        (Decimal("3200.00"), "700.00", BUDGET_EXCEEDED),  # "budget exceeded"
    ],
)
def test_SC01_an_unknown_fee_makes_the_total_a_lower_bound(
    db_session: Session,
    make_place: Callable[..., int],
    mid_range: Settings,
    known: Decimal,
    fee: str,
    warning: str,
) -> None:
    # Given Elena's 1-day route has a budget of 3000 TL
    budget = Decimal("3000.00")
    # And its known costs add up to <known> TL and one visit has an unknown fee: meals 800 + 1200,
    # transport 500 and the fee of "Paid Museum"; "Mystery Spot" has no fee and its category no
    # default
    paid = make_place("Paid Museum", "museum", fees=[("standard", fee, "TRY")], visit_minutes=60)
    mystery = make_place("Mystery Spot", "attraction", visit_minutes=60)
    route, _ = plan_route(db_session, [[paid, mystery]], TUESDAY, mid_range)

    # When the route is recalculated after a manual edit
    check = check_costs(
        route,
        places=load_place_fees(db_session, [paid, mystery]),
        visitor_type="foreign",
        budget_try=budget,
        plan=day_plan_costs(mid_range, "mid_range"),
        eur_try_rate=Decimal("40.00"),
    )

    # Then the total cost is shown as "at least <known> TL"
    assert check.total_try == known
    assert check.route.total_cost_try == known
    assert check.complete is False
    # And the route has only the budget warning "<warning>", for the whole route (no day, no stop)
    assert [w for w in check.warnings if w.code in BUDGET_CODES] == [RouteWarning(code=warning)]
    # And the route is not shown as within budget: how the route view shows the total and the
    # warning is checked with the frontend (WBS-8.1); here the warning above is what it shows.


# --- FR-37 meal breaks ------------------------------------------------------------------------


def test_SC01_every_day_has_a_lunch_and_a_dinner_break_with_the_estimates_of_the_budget_level(
    db_session: Session, make_place: Callable[..., int], mid_range: Settings
) -> None:
    places = [make_place(f"Place {n}", "museum", visit_minutes=90) for n in range(6)]

    # When a 3-day route at the "mid-range" level is generated
    route, _ = plan_route(db_session, [places[0:2], places[2:4], places[4:6]], TUESDAY, mid_range)

    assert len(route.days) == 3
    for day in (1, 2, 3):
        (lunch_label, lunch_start, lunch_cost), (dinner_label, dinner_start, dinner_cost) = (
            meals_of(route, day)
        )
        # Then each day has a lunch break starting between 12:00 and 14:00 and a dinner break
        # starting between 18:00 and 20:00
        assert (lunch_label, dinner_label) == ("Lunch", "Dinner")
        assert 720 <= lunch_start <= 840
        assert 1080 <= dinner_start <= 1200
        # And each lunch break costs 800 TL and each dinner break 1200 TL
        assert (lunch_cost, dinner_cost) == (Decimal("800.00"), Decimal("1200.00"))


def test_SC01_validating_a_route_again_does_not_add_meal_breaks(
    db_session: Session, make_place: Callable[..., int], mid_range: Settings
) -> None:
    """`revalidate_route` takes the route with its meals (WBS-5.3a, review of #51)."""
    places = [make_place(f"Place {n}", "museum", visit_minutes=120) for n in range(3)]
    data = load_place_data(db_session, places, ors=None)
    rules = TripRules(
        start_date=TUESDAY,
        visitor_type="foreign",
        budget_try=Decimal("10000.00"),
        plan=day_plan_costs(mid_range, "mid_range"),
        eur_try_rate=mid_range.eur_try_rate,
        load_limit=daily_load_limit(mid_range, "normal"),
        times=day_plan_times(mid_range),
    )
    # Given day 1 of Elena's route has one lunch break and one dinner break
    route = validate_route([places], data, rules).route
    assert route is not None
    assert [label for label, _, _ in meals_of(route, 1)] == ["Lunch", "Dinner"]

    # When the route is validated again
    again = revalidate_route(route, data, rules).route

    # Then day 1 still has exactly one lunch break and one dinner break
    assert again is not None
    assert [label for label, _, _ in meals_of(again, 1)] == ["Lunch", "Dinner"]
    assert again == route


def test_SC01_the_helper_follows_the_configured_day_plan_times(
    db_session: Session,
    make_place: Callable[..., int],
    mid_range: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Review of #51: the meal length and windows come from the settings (BR-11), here 45 min."""
    monkeypatch.setenv("MEAL_MINUTES", "45")
    monkeypatch.setenv("LUNCH_EARLIEST_START", "12:30")
    settings = Settings(_env_file=None)
    places = [make_place(f"Place {n}", "museum", visit_minutes=90) for n in range(2)]

    route, _ = plan_route(db_session, [places], TUESDAY, settings)

    meals = [s for s in route.days[0].stops if s.kind == "meal"]
    assert [s.departure_minute - s.arrival_minute for s in meals] == [45, 45]
    assert meals[0].arrival_minute >= 12 * 60 + 30


# --- FR-38 reordering -------------------------------------------------------------------------


def test_SC01_reordering_a_day_does_not_increase_its_travel_time(
    db_session: Session, make_place: Callable[..., int], mid_range: Settings
) -> None:
    """The travel times are stored as routed (`travel_times`, source `ors`), so the matrix uses
    them as ORS answers; on a line at 0, 10, 25 and 45 minutes.
    """
    open_all_day = [(weekday, 540, 1080, None) for weekday in range(7)]
    places = [
        make_place(f"Place {n}", "museum", hours_status="osm", hours=open_all_day, visit_minutes=60)
        for n in range(4)
    ]
    at = dict(zip(places, (0, 10, 25, 45), strict=True))
    for (a, x), (b, y), mode in product(at.items(), at.items(), ("walking", "driving")):
        if a != b:
            db_session.execute(
                text(
                    "INSERT INTO travel_times (origin_place_id, destination_place_id, mode,"
                    " duration_seconds, distance_meters, source)"
                    " VALUES (:a, :b, :m, :s, :d, 'ors')"
                ),
                {"a": a, "b": b, "m": mode, "s": abs(x - y) * 60, "d": abs(x - y) * 80},
            )
    data = load_place_data(db_session, places, ors=None)
    rules = TripRules(
        start_date=TUESDAY,
        visitor_type="foreign",
        budget_try=Decimal("10000.00"),
        plan=day_plan_costs(mid_range, "mid_range"),
        eur_try_rate=mid_range.eur_try_rate,
        load_limit=daily_load_limit(mid_range, "normal"),
        times=day_plan_times(mid_range),
    )
    # Given the LLM ordered day 1 of Elena's route with a total travel time of 95 minutes
    llm_order = [places[0], places[3], places[1], places[2]]
    before = validate_route([llm_order], data, rules).route
    assert before is not None
    assert before.total_travel_minutes == 95

    # When the route is validated and optimized
    (day_1,) = reorder_route([llm_order], data, rules)
    after = validate_route([day_1], data, rules)

    # Then day 1 has the same visits
    assert sorted(day_1) == sorted(llm_order)
    # And its total travel time is at most 95 minutes
    assert after.route is not None
    assert after.route.total_travel_minutes <= 95
    # And no visit of day 1 is closed
    assert PLACE_CLOSED not in {w.code for w in after.warnings}
