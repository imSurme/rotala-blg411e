"""SC-09: route validation uses verified tickets and prices the cheaper card."""

from datetime import date
from decimal import Decimal

from app.route_engine.admission_catalog import (
    AdmissionCatalog,
    CardPolicy,
    Coverage,
    ValidityPolicy,
)
from app.route_engine.costs import DayPlanCosts, FeeRow, PlaceFees
from app.route_engine.distance import TravelEstimate
from app.route_engine.hours import OpeningInterval, PlaceHours
from app.route_engine.timeline import TravelTimes
from app.route_engine.validate import PlaceData, TripRules, validate_route
from app.schemas.admission_pricing import SourceEvidence


def test_SC09_a_museum_card_is_chosen_when_it_is_cheaper() -> None:
    day = date(2026, 12, 20)
    source = SourceEvidence(source_url="https://example.test/prices", checked_at=day)
    tariff = CardPolicy(
        "museum_pass",
        Decimal("2000"),
        "TRY",
        source,
        ValidityPolicy("calendar_days", 5),
        {("node", i): Coverage(source=source) for i in (1, 2, 3)},
    )
    fees = {
        i: PlaceFees(
            (FeeRow("foreign", Decimal(amount), "TRY", False, source.source_url, day),),
            None,
            "synthetic",
            identity=("node", i),
        )
        for i, amount in enumerate(("900", "800", "700"), start=1)
    }
    legs = {(a, b): TravelEstimate(60, 50, "ors") for a in fees for b in fees}
    data = PlaceData(
        hours=dict.fromkeys(fees, PlaceHours("verified", "museum", (OpeningInterval(6, 0, 1440),))),
        fees=fees,
        visit_minutes=dict.fromkeys(fees, 45),
        travel=TravelTimes(legs, legs),
    )
    rules = TripRules(
        day,
        "foreign",
        Decimal("2000"),
        DayPlanCosts(Decimal(0), Decimal(0), Decimal(0)),
        Decimal(40),
        480,
        admission_catalog=AdmissionCatalog(cards={"foreign": tariff}),
    )
    checked = validate_route([[1, 2, 3]], data, rules)
    assert checked == validate_route([[1, 2, 3]], data, rules)
    assert checked.total_try == Decimal("2000")
    assert checked.violations == 0
    assert checked.route is not None
    assert checked.route.admission_pricing is not None
    assert checked.route.admission_pricing.comparison.verified_saving_try == Decimal("400")
    assert [s.cost_try for s in checked.route.days[0].stops if s.kind == "visit"] == [
        Decimal("900"),
        Decimal("800"),
        Decimal("700"),
    ]
