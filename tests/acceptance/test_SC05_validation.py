"""Acceptance tests: the @SC-05 scenarios of tests/acceptance/features/validation.feature.

Covered here: "The fee for the traveler's visitor type is used" (FR-35, NFR-28; WBS-5.2, #36),
"A route over budget is repaired with free places" (FR-39) and "A budget that cannot be met gives
a warning" (FR-40; WBS-5.3, #52). Fees come from the database (`load_place_fees`). The text the
traveler sees for a warning code is the frontend's (WBS-8.x); here the code is checked.
"""

import time
from collections.abc import Callable
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.route_engine.costs import DayPlanCosts, check_costs, day_plan_costs, load_place_fees
from app.route_engine.distance import BR_11_STRAIGHT_LINE
from app.route_engine.repair import repair_route
from app.route_engine.validate import TripRules, load_place_data, validate_route
from app.route_engine.warning_codes import BUDGET_BELOW_ESTIMATES, BUDGET_EXCEEDED
from app.schemas.route import Route

pytestmark = pytest.mark.integration

VISITOR_TYPES = {"foreign visitor": "foreign", "Turkish citizen": "citizen"}


def one_visit(place_id: int) -> Route:
    return Route.model_validate(
        {
            "days": [
                {
                    "day_number": 1,
                    "stops": [
                        {
                            "position": 1,
                            "kind": "visit",
                            "place_id": place_id,
                            "arrival_minute": 540,
                            "departure_minute": 630,
                        }
                    ],
                }
            ],
            "total_cost_try": "0.00",
            "total_travel_minutes": 0,
        }
    )


@pytest.mark.parametrize(
    ("visitor_type", "cost"),
    [("foreign visitor", Decimal("800.00")), ("Turkish citizen", Decimal("300.00"))],
)
def test_SC05_the_fee_for_the_travelers_visitor_type_is_used(
    db_session: Session, make_place: Callable[..., int], visitor_type: str, cost: Decimal
) -> None:
    # Given the test museum "Museum A" charges 20.00 EUR to foreign visitors and 300.00 TL to
    # Turkish citizens
    museum_a = make_place(
        "Museum A", "museum", fees=[("foreign", "20.00", "EUR"), ("citizen", "300.00", "TRY")]
    )
    # And the euro rate is set to 40.00 TL
    rate = Decimal("40.00")

    # When a route for a "<visitor type>" visits "Museum A"
    check = check_costs(
        one_visit(museum_a),
        places=load_place_fees(db_session, [museum_a]),
        visitor_type=VISITOR_TYPES[visitor_type],  # type: ignore[arg-type]
        budget_try=Decimal("10000.00"),
        plan=DayPlanCosts(Decimal("0.00"), Decimal("0.00"), Decimal("0.00")),
        eur_try_rate=rate,
    )

    # Then the cost of that visit is <cost> TL
    visit = check.route.days[0].stops[0]
    assert visit.place_id == museum_a
    assert visit.cost_try == cost
    assert isinstance(visit.cost_try, Decimal)


# --- FR-39, FR-40: budget repair ---------------------------------------------------------------

SATURDAY = date(2026, 12, 26)
OPEN_ALL_DAY = [(weekday, 540, 1080, None) for weekday in range(7)]


def caners_rules(budget: str) -> TripRules:
    settings = Settings(_env_file=None)
    # Given the economy estimates for meals and transport add up to 1050 TL per day
    plan = day_plan_costs(settings, "economy")
    assert sum(plan.__dict__.values()) == Decimal("1050.00")
    return TripRules(
        start_date=SATURDAY,
        visitor_type="foreign",
        budget_try=Decimal(budget),
        plan=plan,
        eur_try_rate=settings.eur_try_rate,
        load_limit=420,
    )


def free(make_place: Callable[..., int], name: str) -> int:
    return make_place(
        name, "park", hours_status="osm", hours=OPEN_ALL_DAY, fees=[("standard", "0.00", "TRY")]
    )


def test_SC05_a_route_over_budget_is_repaired_with_free_places(
    db_session: Session, make_place: Callable[..., int]
) -> None:
    # And Caner's 2-day trip at the economy level has a budget of 3000 TL
    rules = caners_rules("3000.00")
    # And his generated route costs 3250 TL because of a paid tower
    tower = make_place(
        "Paid Tower",
        "attraction",
        hours_status="osm",
        hours=OPEN_ALL_DAY,
        fees=[("standard", "1150.00", "TRY")],
    )
    planned = [[tower, free(make_place, "Park 1")], [free(make_place, "Park 2")]]
    # And free candidates that pass all checks are available
    candidates = [free(make_place, "Park 3")]
    data = load_place_data(
        db_session,
        [p for d in planned for p in d] + candidates,
        ors=None,
        straight_line=BR_11_STRAIGHT_LINE,
    )
    assert validate_route(planned, data, rules).total_try == Decimal("3250.00")

    # When the route is validated and repaired
    result = repair_route(
        planned, data, rules, required=set(), candidates=candidates, deadline=_deadline()
    )

    # Then the total cost is at most 3000 TL
    assert result.validation.total_try is not None
    assert result.validation.total_try <= Decimal("3000.00")
    # And the route has no "budget exceeded" warning
    assert BUDGET_EXCEEDED not in {w.code for w in result.validation.warnings}
    assert tower not in {p for day in result.visits_by_day for p in day}


def test_SC05_a_budget_that_cannot_be_met_gives_a_warning(
    db_session: Session, make_place: Callable[..., int]
) -> None:
    # And Caner's 2-day trip at the economy level has a budget of 1500 TL
    rules = caners_rules("1500.00")
    planned = [[free(make_place, "Park 1")], [free(make_place, "Park 2")]]
    data = load_place_data(
        db_session, [p for d in planned for p in d], ors=None, straight_line=BR_11_STRAIGHT_LINE
    )

    # When the route is validated and repaired
    result = repair_route(planned, data, rules, required=set(), candidates=[], deadline=_deadline())

    # Then the route keeps its meal breaks
    route = result.validation.route
    assert route is not None
    for day in route.days:
        assert [s.label for s in day.stops if s.kind == "meal"] == ["Lunch", "Dinner"]
    # And it shows "Your budget does not cover the meal and transport estimates"
    assert BUDGET_BELOW_ESTIMATES in {w.code for w in result.validation.warnings}


def _deadline() -> float:
    """The caller's deadline, as the generation endpoint gives it (BR-12, Q-77)."""
    return time.monotonic() + 25
