"""A text edit keeps the planned costs of the visits that stay (FR-43), except where a palace
ticket may pay for a visit (Q-54, #167): that one is priced again, so it is free only beside its
palace (`check_costs`)."""

from decimal import Decimal

from app.manual_edits.service import PlannedVisit
from app.route_engine.costs import FeeRow, PlaceFees
from app.route_engine.validate import PlaceData
from app.text_edits.apply import with_planned_fees

TOPKAPI = PlaceFees(
    (FeeRow("standard", Decimal("2750"), "TRY"),), None, "verified", ("way", 335415778)
)
IRENE = PlaceFees(
    (FeeRow("standard", Decimal("1050"), "TRY"),), None, "verified", ("relation", 4742554)
)


def data(fees: dict[int, PlaceFees]) -> PlaceData:
    return PlaceData(hours={}, fees=fees, visit_minutes={}, travel={})  # type: ignore[arg-type]


def test_a_kept_visit_keeps_its_planned_cost_and_its_identity() -> None:
    """Planned before admission pricing (no snapshot): its amount and flags (FR-43)."""
    kept = [PlannedVisit(1, cost_try=Decimal("1500.00"))]

    fees = with_planned_fees(data({1: TOPKAPI}), kept).fees

    assert fees[1].rows == (FeeRow("standard", Decimal("1500.00"), "TRY", False),)
    assert fees[1].identity == ("way", 335415778)


def test_a_kept_visit_a_palace_ticket_may_pay_for_keeps_its_current_fee() -> None:
    kept = [PlannedVisit(11, cost_try=Decimal("0.00"))]

    assert with_planned_fees(data({11: IRENE}), kept).fees[11] is IRENE


def test_a_kept_visit_without_loaded_fees_gets_its_planned_cost() -> None:
    kept = [PlannedVisit(7, cost_try=None)]

    fees = with_planned_fees(data({}), kept).fees

    assert (fees[7].rows, fees[7].fee_status, fees[7].identity) == ((), "unknown", None)
