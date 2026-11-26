"""Acceptance tests: the @SC-05 scenarios of tests/acceptance/features/validation.feature.

Covered here (WBS-5.2, #36): "The fee for the traveler's visitor type is used" (FR-35, NFR-28).
The fee comes from the database (`load_place_fees`) and the route is priced by `check_costs`; the
euro rate is passed in, as the setting is agreed in #32. Completed later: "A route over budget is
repaired with free places" (FR-39) and "A budget that cannot be met gives a warning" (FR-40) need
the repair of WBS-5.3.
"""

from collections.abc import Callable
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from app.route_engine.costs import DayPlanCosts, check_costs, load_place_fees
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
