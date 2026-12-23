"""Unit tests for end-of-day and mid-day accommodation stops (CR-16, FR-30, FR-33, FR-36)."""

from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.route_engine.costs import DayPlanCosts, PlaceFees, check_costs
from app.route_engine.distance import TravelEstimate
from app.route_engine.hours import OpeningInterval, PlaceHours
from app.route_engine.load import day_load_minutes
from app.route_engine.timeline import (
    DayAccommodationPlan,
    TravelTimes,
    build_timeline,
)
from app.route_engine.warning_codes import TRAVEL_ESTIMATED
from app.schemas.candidate import AccommodationStop, RouteConstraints
from app.schemas.route import Route, RouteDay, RouteStop

SATURDAY = date(2026, 12, 26)
PLAN = DayPlanCosts(Decimal("800.00"), Decimal("1200.00"), Decimal("500.00"))
ALWAYS_OPEN = PlaceHours("osm", "park", tuple(OpeningInterval(d, 0, 1440) for d in range(7)))


def walk(minutes: int, estimated: bool = False) -> TravelEstimate:
    return TravelEstimate(minutes * 60, minutes * 80, "straight_line" if estimated else "ors")


def drive(minutes: int, estimated: bool = False) -> TravelEstimate:
    return TravelEstimate(minutes * 60, minutes * 400, "straight_line" if estimated else "ors")


def test_accommodation_stop_schema_and_constraints_validation() -> None:
    constraints = RouteConstraints(
        accommodation_stops=[
            AccommodationStop(day=1, when="end"),
            AccommodationStop(day=1, when="midday", minutes=60),
            AccommodationStop(day=2, when="end"),
        ]
    )
    assert len(constraints.accommodation_stops) == 3
    assert constraints.accommodation_stops[0].minutes == 0
    assert constraints.accommodation_stops[1].minutes == 60

    with pytest.raises(ValidationError):
        RouteConstraints(
            accommodation_stops=[
                AccommodationStop(day=1, when="end"),
                AccommodationStop(day=1, when="end"),
            ]
        )


def test_route_stop_allows_accommodation_without_place_id() -> None:
    stop = RouteStop(
        position=2,
        kind="accommodation",
        place_id=None,
        label="Return to accommodation",
        arrival_minute=1200,
        departure_minute=1200,
        travel_minutes_from_previous=15,
        travel_mode="walking",
        cost_try=Decimal("0.00"),
    )
    assert stop.kind == "accommodation"

    with pytest.raises(ValidationError, match="has no place_id"):
        RouteStop(
            position=2,
            kind="accommodation",
            place_id=10,
            arrival_minute=1200,
            departure_minute=1200,
        )


def test_timeline_adds_end_of_day_return_to_accommodation() -> None:
    travel = TravelTimes(
        walking={(1, 2): walk(10), (2, 1): walk(10)},
        driving={(1, 2): drive(5), (2, 1): drive(5)},
        walking_from_start={1: walk(12), 2: walk(18)},
        driving_from_start={1: drive(5), 2: drive(7)},
        walking_to_start={1: walk(12), 2: walk(25, estimated=True)},
        driving_to_start={1: drive(5), 2: drive(9, estimated=True)},
    )
    route, warnings = build_timeline(
        [[1, 2]],
        start_date=SATURDAY,
        visit_minutes={1: 60, 2: 90},
        travel=travel,
        hours={1: ALWAYS_OPEN, 2: ALWAYS_OPEN},
        plan=PLAN,
        accommodation_days={1: DayAccommodationPlan(return_end=True)},
    )

    assert route is not None
    stops = route.days[0].stops
    last = stops[-1]
    assert last.kind == "accommodation"
    assert last.label == "Return to accommodation"
    assert last.travel_mode == "driving"  # walking 25 > 20 -> driving 9
    assert last.travel_minutes_from_previous == 9
    assert last.arrival_minute == last.departure_minute
    assert any(w.code == TRAVEL_ESTIMATED and w.position == last.position for w in warnings)
    assert route.total_travel_minutes == 12 + 10 + 9


def test_timeline_adds_midday_accommodation_break_and_resumes_from_accommodation() -> None:
    travel = TravelTimes(
        walking={(1, 2): walk(15), (2, 1): walk(15)},
        driving={(1, 2): drive(6), (2, 1): drive(6)},
        walking_from_start={1: walk(10), 2: walk(14)},
        driving_from_start={1: drive(4), 2: drive(5)},
        walking_to_start={1: walk(11), 2: walk(14)},
        driving_to_start={1: drive(4), 2: drive(5)},
    )
    route, _ = build_timeline(
        [[1, 2]],
        start_date=SATURDAY,
        visit_minutes={1: 90, 2: 90},
        travel=travel,
        hours={1: ALWAYS_OPEN, 2: ALWAYS_OPEN},
        plan=PLAN,
        accommodation_days={1: DayAccommodationPlan(midday_minutes=60)},
    )

    assert route is not None
    stops = route.days[0].stops
    kinds = [s.kind for s in stops]
    assert kinds.count("accommodation") == 1
    break_idx = kinds.index("accommodation")
    hotel = stops[break_idx]
    assert hotel.label == "Accommodation break"
    assert hotel.departure_minute - hotel.arrival_minute == 60
    assert hotel.travel_minutes_from_previous == 11  # visit 1 -> accommodation
    # Visit 2 comes after the break and leaves from the accommodation (14 min walk).
    visit2 = next(s for s in stops if s.place_id == 2)
    assert stops.index(visit2) > break_idx
    assert visit2.travel_minutes_from_previous == 14
    assert visit2.travel_mode == "walking"
    # Hotel rest (60 min) is NOT counted in visit load; travel (10 + 11 + 14 = 35) IS counted.
    assert day_load_minutes(route.days[0]) == 90 + 90 + (10 + 11 + 14)


def test_timeline_supports_both_midday_break_and_end_of_day_return() -> None:
    travel = TravelTimes(
        walking={(1, 2): walk(10), (2, 1): walk(10)},
        driving={(1, 2): drive(5), (2, 1): drive(5)},
        walking_from_start={1: walk(10), 2: walk(12)},
        driving_from_start={1: drive(4), 2: drive(5)},
        walking_to_start={1: walk(10), 2: walk(13)},
        driving_to_start={1: drive(4), 2: drive(5)},
    )
    route, _ = build_timeline(
        [[1, 2]],
        start_date=SATURDAY,
        visit_minutes={1: 60, 2: 60},
        travel=travel,
        hours={1: ALWAYS_OPEN, 2: ALWAYS_OPEN},
        plan=PLAN,
        accommodation_days={1: DayAccommodationPlan(midday_minutes=45, return_end=True)},
    )

    assert route is not None
    acc_stops = [s for s in route.days[0].stops if s.kind == "accommodation"]
    assert len(acc_stops) == 2
    assert acc_stops[0].label == "Accommodation break"
    assert acc_stops[0].departure_minute - acc_stops[0].arrival_minute == 45
    assert acc_stops[1].label == "Return to accommodation"
    assert acc_stops[1].position == len(route.days[0].stops)
    assert acc_stops[1].travel_minutes_from_previous == 13


def test_check_costs_keeps_accommodation_stop_free() -> None:
    route = Route(
        days=[
            RouteDay(
                day_number=1,
                stops=[
                    RouteStop(
                        position=1,
                        kind="visit",
                        place_id=1,
                        arrival_minute=540,
                        departure_minute=600,
                    ),
                    RouteStop(
                        position=2,
                        kind="meal",
                        label="Lunch",
                        arrival_minute=720,
                        departure_minute=780,
                        cost_try=Decimal("800.00"),
                    ),
                    RouteStop(
                        position=3,
                        kind="meal",
                        label="Dinner",
                        arrival_minute=1080,
                        departure_minute=1140,
                        cost_try=Decimal("1200.00"),
                    ),
                    RouteStop(
                        position=4,
                        kind="accommodation",
                        label="Return to accommodation",
                        arrival_minute=1155,
                        departure_minute=1155,
                        travel_minutes_from_previous=15,
                        travel_mode="walking",
                        cost_try=Decimal("0.00"),
                    ),
                ],
            )
        ],
        total_cost_try=Decimal("0.00"),
        total_travel_minutes=15,
    )
    checked = check_costs(
        route,
        places={1: PlaceFees(rows=(), default_fee_try=Decimal("0.00"), fee_status="default")},
        visitor_type="foreign",
        budget_try=Decimal("5000.00"),
        plan=PLAN,
        eur_try_rate=Decimal("38.00"),
    )
    assert checked.route.days[0].stops[3].cost_try == Decimal("0.00")
    assert checked.total_try == Decimal("2500.00")
