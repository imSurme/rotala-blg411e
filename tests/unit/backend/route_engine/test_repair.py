"""WBS-5.3c: repairing a generated or text-edited route (FR-39, FR-40; no database).

The repair moves visits (within or between days), replaces a visit that is not required with an
unused candidate, or removes such a visit; it may ask the LLM for a correction, at most twice
(BR-12). Required places are never replaced or removed. The route kept is the best one found by
FR-40's order of goals.
"""

import math
import time
from collections.abc import Sequence
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from itertools import count
from typing import Any

import pytest

from app.route_engine import reorder as reorder_module
from app.route_engine import repair as repair_module
from app.route_engine.admission_catalog import (
    MUSEUMPASS_VALIDITY,
    SHARED_TICKETS,
    AdmissionCatalog,
    CardPolicy,
    Coverage,
    ValidityPolicy,
)
from app.route_engine.costs import DayPlanCosts, Fee, FeeRow, PlaceFees
from app.route_engine.distance import TravelEstimate
from app.route_engine.hours import OpeningInterval, PlaceHours
from app.route_engine.repair import Repair
from app.route_engine.timeline import TravelTimes
from app.route_engine.validate import PlaceData, TripRules, validate_route
from app.route_engine.warning_codes import (
    BUDGET_BELOW_ESTIMATES,
    BUDGET_EXCEEDED,
    BUDGET_INCOMPLETE,
    DAY_OVERLOADED,
    DAY_WINDOW_EXCEEDED,
    MEAL_OUTSIDE_WINDOW,
    PLACE_CLOSED,
)
from app.schemas.admission_pricing import AdditionalCharge, FeeQuote, SourceEvidence
from app.schemas.route import RouteWarning

SATURDAY = date(2026, 12, 26)  # day 1; day 2 is a Sunday
PLAN = DayPlanCosts(Decimal("800.00"), Decimal("1200.00"), Decimal("500.00"))  # 2500 per day

OPEN = PlaceHours("osm", "park", tuple(OpeningInterval(d, 0, 1440) for d in range(7)))
SUNDAY_ONLY = PlaceHours("verified", "museum", (OpeningInterval(6, 0, 1440),))
MONDAY_ONLY = PlaceHours("verified", "museum", (OpeningInterval(0, 0, 1440),))


def repair_route(*args: Any, deadline: float = math.inf, **kwargs: Any) -> Repair:
    """The repair with no time limit unless a test gives one; the caller's deadline is required
    (Q-77)."""
    return repair_module.repair_route(*args, deadline=deadline, **kwargs)


def leg(minutes: int) -> TravelEstimate:
    return TravelEstimate(minutes * 60, minutes * 80, "ors")


def fee(amount: str) -> PlaceFees:
    return PlaceFees((FeeRow("standard", Decimal(amount), "TRY"),), None)


def data(
    ids: Sequence[int],
    *,
    hours: dict[int, PlaceHours] | None = None,
    fees: dict[int, PlaceFees] | None = None,
    minutes: dict[int, int] | None = None,
    leg_minutes: int = 10,
) -> PlaceData:
    legs = {(a, b): leg(0 if a == b else leg_minutes) for a in ids for b in ids}
    return PlaceData(
        hours={p: (hours or {}).get(p, OPEN) for p in ids},
        fees={p: (fees or {}).get(p, fee("0.00")) for p in ids},
        visit_minutes={p: (minutes or {}).get(p, 60) for p in ids},
        travel=TravelTimes(walking=legs, driving=legs),
    )


def rules(budget: str = "100000.00", load_limit: int = 420) -> TripRules:
    return TripRules(
        start_date=SATURDAY,
        visitor_type="foreign",
        budget_try=Decimal(budget),
        plan=PLAN,
        eur_try_rate=Decimal("40.00"),
        load_limit=load_limit,
    )


def codes(result: Repair) -> set[str]:
    return {w.code for w in result.validation.warnings}


def places(result: Repair) -> list[int]:
    return sorted(p for day in result.visits_by_day for p in day)


def test_budget_repair_does_not_turn_a_known_card_cost_into_an_unpriced_visit():
    source = SourceEvidence(source_url="https://example.test", checked_at=SATURDAY)
    card = CardPolicy(
        "test",
        Decimal("300"),
        "TRY",
        source,
        ValidityPolicy("calendar_days", 5),
        {("node", 1): Coverage("mandatory", latest_entry_minute=540, source=source)},
    )
    d = data([1, 2], fees={1: replace(fee("100"), identity=("node", 1))})
    r = replace(rules("2500"), admission_catalog=AdmissionCatalog(cards={"foreign": card}))
    repaired = repair_route([[1, 2]], d, r, required={1, 2}, candidates=[])
    assert repaired.visits_by_day == [[1, 2]]
    assert repaired.validation.complete
    assert repaired.validation.total_try == Decimal("2800")


def test_budget_repair_can_remove_a_zero_charge_mandatory_visit() -> None:
    card = CardPolicy(
        "test",
        Decimal("300"),
        "TRY",
        SourceEvidence(source_url="https://example.test", checked_at=SATURDAY),
        ValidityPolicy("calendar_days", 7),
        {
            ("node", 2): Coverage(
                "mandatory",
                source=SourceEvidence(source_url="https://example.test/venue", checked_at=SATURDAY),
            )
        },
    )
    d = data(
        [1, 2],
        fees={
            1: fee("0"),
            2: replace(fee("0"), identity=("node", 2)),
        },
    )
    r = replace(rules("2500"), admission_catalog=AdmissionCatalog(cards={"foreign": card}))
    repaired = repair_route([[1, 2]], d, r, required={1}, candidates=[])
    assert repaired.visits_by_day == [[1]]
    assert repaired.validation.total_try == Decimal("2500")


def test_budget_repair_can_drop_a_purchase_after_equal_cost_removals() -> None:
    source = SourceEvidence(source_url="https://example.test", checked_at=SATURDAY)
    card = CardPolicy(
        "test",
        Decimal("300"),
        "TRY",
        source,
        ValidityPolicy("calendar_days", 7),
        {("node", n): Coverage("mandatory", source=source) for n in (2, 3)},
    )
    d = data([1, 2, 3], fees={p: replace(fee("0"), identity=("node", p)) for p in (2, 3)})
    r = replace(rules("2500"), admission_catalog=AdmissionCatalog(cards={"foreign": card}))
    repaired = repair_route([[1, 2, 3]], d, r, required={1}, candidates=[])
    assert repaired.visits_by_day == [[1]]
    assert repaired.validation.total_try == Decimal("2500")


def test_budget_repair_can_replace_a_visit_with_a_higher_quote_when_a_card_wins() -> None:
    source = SourceEvidence(source_url="https://example.test", checked_at=SATURDAY)
    card = CardPolicy(
        "test",
        Decimal("120"),
        "TRY",
        source,
        ValidityPolicy("calendar_days", 7),
        {("node", n): Coverage(source=source) for n in (1, 3)},
    )
    d = data(
        [1, 2, 3],
        fees={
            1: PlaceFees(
                (FeeRow("standard", Decimal("200"), "TRY", source_url=source.source_url),),
                None,
                identity=("node", 1),
            ),
            2: fee("60"),
            3: PlaceFees(
                (FeeRow("standard", Decimal("200"), "TRY", source_url=source.source_url),),
                None,
                identity=("node", 3),
            ),
        },
    )
    r = replace(rules("2620"), admission_catalog=AdmissionCatalog(cards={"foreign": card}))
    repaired = repair_route([[1, 2]], d, r, required={1}, candidates=[3])
    assert places(repaired) == [1, 3]
    assert repaired.validation.total_try == Decimal("2620")


def test_budget_repair_can_move_hagia_irene_to_the_paid_topkapi_day() -> None:
    shared = SHARED_TICKETS[0]
    d = data(
        [1, 2, 3],
        fees={
            1: replace(fee("800"), identity=shared.parent),
            2: replace(fee("500"), identity=shared.dependent),
        },
    )
    r = replace(rules("5800"), admission_catalog=AdmissionCatalog(shared_tickets=SHARED_TICKETS))
    repaired = repair_route([[1], [2, 3]], d, r, required={1, 2, 3}, candidates=[])
    assert set(repaired.visits_by_day[0]) == {1, 2}
    assert repaired.visits_by_day[1] == [3]
    assert repaired.validation.total_try == Decimal("5800")


def test_budget_repair_accounts_for_restoring_the_dependent_ticket() -> None:
    shared = SHARED_TICKETS[0]
    d = data(
        [1, 2, 3, 4],
        fees={
            1: replace(fee("800"), identity=shared.parent),
            2: replace(fee("1000"), identity=shared.dependent),
            3: fee("800"),
        },
    )
    r = replace(rules("3400"), admission_catalog=AdmissionCatalog(shared_tickets=SHARED_TICKETS))
    repaired = repair_route([[1, 2, 3, 4]], d, r, required={4}, candidates=[])
    assert places(repaired) == [1, 2, 4]
    assert repaired.validation.total_try == Decimal("3300")


def card_catalog(price: str, covered: Sequence[int], **coverage: Any) -> AdmissionCatalog:
    source = SourceEvidence(source_url="https://example.test", checked_at=SATURDAY)
    card = CardPolicy(
        "test",
        Decimal(price),
        "TRY",
        source,
        ValidityPolicy("calendar_days", 5),
        {("node", n): Coverage(source=source, **coverage) for n in covered},
    )
    return AdmissionCatalog(shared_tickets=SHARED_TICKETS, cards={"foreign": card})


def covered_fee(place_id: int, amount: str | None) -> PlaceFees:
    """A verified fee, or an unknown one, of a place a card may cover."""
    if amount is None:
        return PlaceFees((), None, "unknown", identity=("node", place_id))
    row = FeeRow("standard", Decimal(amount), "TRY", source_url="https://example.test")
    return PlaceFees((row,), None, identity=("node", place_id))


def test_repair_keeps_all_required_visits_when_a_later_museumpass_window_fits_the_budget():
    tariff = card_catalog("300", [2, 3], mode="mandatory")
    card = tariff.cards["foreign"]
    card = replace(
        card,
        code="museum_pass_istanbul",
        validity=MUSEUMPASS_VALIDITY,
        coverage={**card.coverage, ("node", 1): Coverage(source=card.source)},
    )
    d = data(
        [1, 2, 3, 4, 5, 6, 7],
        fees={p: covered_fee(p, "100") for p in (1, 2, 3)},
    )
    r = replace(rules("17900"), admission_catalog=replace(tariff, cards={"foreign": card}))
    visits = [[1], [4], [5], [2], [6], [7], [3]]
    repaired = repair_route(visits, d, r, required=set(range(1, 8)), candidates=[])
    assert repaired.visits_by_day == visits
    assert repaired.validation.complete
    assert repaired.validation.total_try == Decimal("17900")
    assert not {BUDGET_EXCEEDED, BUDGET_INCOMPLETE} & codes(repaired)
    assert repaired.validation.route.admission_pricing.purchase.charge_day == 4


def test_repair_keeps_a_budget_excess_visible_when_a_later_pass_would_unprice_a_shared_ticket():
    pair = SHARED_TICKETS[1]
    tariff = card_catalog("300", [2], mode="mandatory")
    card = tariff.cards["foreign"]
    card = replace(
        card,
        code="museum_pass_istanbul",
        validity=MUSEUMPASS_VALIDITY,
        coverage={
            **card.coverage,
            ("node", 1): Coverage(source=card.source),
            pair.parent: Coverage(source=card.source),
        },
    )
    d = data(
        list(range(1, 10)),
        fees={
            1: covered_fee(1, "10"),
            2: covered_fee(2, "100"),
            3: replace(covered_fee(3, "1200"), identity=pair.parent),
            4: replace(covered_fee(4, None), identity=pair.dependent),
        },
    )
    r = replace(rules("18000"), admission_catalog=replace(tariff, cards={"foreign": card}))
    visits = [[1], [5], [2], [6], [7], [3, 4], [8, 9]]
    repaired = repair_route(visits, d, r, required=set(range(1, 10)), candidates=[])
    assert places(repaired) == list(range(1, 10))
    assert repaired.validation.complete
    assert repaired.validation.total_try == Decimal("19000")
    assert BUDGET_EXCEEDED in codes(repaired)


def test_budget_repair_does_not_replace_a_known_fee_by_an_unknown_one() -> None:
    d = data([1, 2, 3], fees={2: covered_fee(2, "1000"), 3: covered_fee(3, None)})
    r = replace(rules("2600"), admission_catalog=card_catalog("5000", [3]))
    repaired = repair_route([[1, 2]], d, r, required={1}, candidates=[3])
    assert repaired.visits_by_day == [[1]]
    assert repaired.validation.complete


def test_budget_repair_does_not_uncover_an_unknown_fee() -> None:
    """Without place 2 the card loses, and place 4's unknown fee would hide the real total."""
    fees = {2: covered_fee(2, "900"), 3: covered_fee(3, "900"), 4: covered_fee(4, None)}
    d = data([1, 2, 3, 4], fees=fees)
    r = replace(rules("3450"), admission_catalog=card_catalog("1000", [2, 3, 4]))
    repaired = repair_route([[1, 2, 3, 4]], d, r, required={1, 3, 4}, candidates=[])
    assert places(repaired) == [1, 2, 3, 4]
    assert repaired.validation.complete
    assert BUDGET_EXCEEDED in codes(repaired)


def test_a_closed_visit_may_still_be_replaced_by_one_with_an_unknown_fee() -> None:
    """FR-39: the budget rule above does not limit the repair of a closed visit."""
    d = data([1, 2, 3], hours={2: MONDAY_ONLY}, fees={3: covered_fee(3, None)})
    r = replace(rules(), admission_catalog=card_catalog("5000", [3]))
    repaired = repair_route([[1, 2]], d, r, required={1}, candidates=[3])
    assert places(repaired) == [1, 3]


# Place 9 opens on Sundays 09:00-10:30 only; place 1 is card-only with its last entry at 10:00.
SUNDAY_MORNING = PlaceHours("verified", "museum", (OpeningInterval(6, 540, 630),))
LAST_ENTRY_10 = {"mode": "mandatory", "latest_entry_minute": 600}


def closed_or_late(budget: str = "100000.00", **kwargs: Any) -> tuple[PlaceData, TripRules]:
    """Place 9 can only come first on a Sunday, and place 1 is then too late for its card."""
    fees = {1: covered_fee(1, "100")} | kwargs.pop("fees", {})
    d = data([1, 2, 3, 9], hours={9: SUNDAY_MORNING}, fees=fees, **kwargs)
    return d, replace(rules(budget), admission_catalog=card_catalog("300", [1], **LAST_ENTRY_10))


def unpriced(result: Repair) -> set[int]:
    route = result.validation.route
    assert route is not None
    assert route.admission_pricing is not None
    visits = route.admission_pricing.visits
    return {v.place_id for v in visits if v.effective_admission_try is None}


def test_a_closed_visit_moves_to_its_open_day_although_a_card_only_visit_is_then_late() -> None:
    """FR-40 before FR-35 (Mustafa's review of #221): fewer violations win over a known price."""
    d, r = closed_or_late()
    repaired = repair_route([[2, 9], [1]], d, r, required={1, 2, 9}, candidates=[])
    assert repaired.visits_by_day == [[2], [9, 1]]
    assert repaired.validation.violations == 0
    assert unpriced(repaired) == {1}
    assert BUDGET_INCOMPLETE in codes(repaired)


def test_a_closed_visit_moves_inside_its_day_although_a_card_only_visit_is_then_late() -> None:
    """The same inside one day (Mustafa's second case): [1, 9] must become [9, 1] (FR-40)."""
    d, r = closed_or_late()
    r = replace(r, start_date=SATURDAY + timedelta(days=1))
    repaired = repair_route([[1, 9]], d, r, required={1, 9}, candidates=[])
    assert repaired.visits_by_day == [[9, 1]]
    assert repaired.validation.violations == 0
    assert unpriced(repaired) == {1}


def test_a_closed_visit_is_fixed_also_when_the_lost_price_hides_a_budget_excess() -> None:
    """Both violations go, but only one is hidden: the closed visit is really open now."""
    d, r = closed_or_late("5000")  # the estimates alone; the card costs 300
    repaired = repair_route([[2, 9], [1]], d, r, required={1, 2, 9}, candidates=[])
    assert repaired.visits_by_day == [[2], [9, 1]]
    assert repaired.validation.violations == 0
    assert BUDGET_INCOMPLETE in codes(repaired)


def test_a_step_for_a_closed_visit_does_not_only_hide_the_budget_excess() -> None:
    """Place 9 is closed on both days. Moving it before place 1 would make place 1 late and lose
    the card's price, so the budget excess would disappear although nothing is repaired (FR-35)."""
    d, r = closed_or_late("5000")
    d = replace(d, hours={**d.hours, 9: MONDAY_ONLY})
    repaired = repair_route([[2, 9], [1]], d, r, required={1, 2, 9}, candidates=[])
    assert codes(repaired) >= {PLACE_CLOSED, BUDGET_EXCEEDED}
    assert unpriced(repaired) == set()
    assert repaired.validation.complete


def with_legs(d: PlaceData, legs: dict[tuple[int, int], int]) -> PlaceData:
    changed = {pair: leg(minutes) for pair, minutes in legs.items()}
    travel = TravelTimes(
        walking={**d.travel.walking, **changed}, driving={**d.travel.driving, **changed}
    )
    return replace(d, travel=travel)


def test_a_closed_visit_is_fixed_without_losing_a_price_when_that_is_possible() -> None:
    """Place 9 also fits on Monday, where no card-only visit comes after it. Sunday has less
    travel, but travel alone does not pay for an unknown price."""
    d, r = closed_or_late()
    mornings = PlaceHours("verified", "museum", tuple(OpeningInterval(w, 540, 630) for w in (6, 0)))
    d = replace(with_legs(d, {(9, 1): 5, (9, 3): 15}), hours={**d.hours, 9: mornings})
    repaired = repair_route([[2, 9], [1], [3]], d, r, required={1, 2, 3, 9}, candidates=[])
    assert repaired.visits_by_day == [[2], [1], [9, 3]]
    assert repaired.validation.violations == 0
    assert repaired.validation.complete


def test_the_reordering_itself_fixes_a_closed_visit_although_a_card_only_visit_is_then_late() -> (
    None
):
    """The shorter order is taken before any repair step, so also when no time is left for one."""
    d, r = closed_or_late()
    r = replace(r, start_date=SATURDAY + timedelta(days=1))
    search = repair_module._Search(
        with_legs(d, {(9, 1): 5}), r, {1, 9}, [], math.inf, time.monotonic
    )
    assert search.evaluate([[1, 9]]).visits == [[9, 1]]


def test_the_reordering_does_not_lose_a_price_only_to_shorten_travel() -> None:
    d, r = closed_or_late()
    repaired = repair_route([[1, 2]], with_legs(d, {(2, 1): 5}), r, required={1, 2}, candidates=[])
    assert repaired.visits_by_day == [[1, 2]]
    assert repaired.validation.complete


def test_a_route_that_only_hides_the_budget_excess_is_not_kept_as_the_best() -> None:
    """The only move puts place 9, closed all day, before place 1 (FR-35, FR-40)."""
    d, r = closed_or_late("2500")
    d = replace(d, hours={**d.hours, 9: MONDAY_ONLY})
    r = replace(r, start_date=SATURDAY + timedelta(days=1))
    repaired = repair_route([[1, 9]], d, r, required={1, 9}, candidates=[])
    assert repaired.visits_by_day == [[1, 9]]
    assert codes(repaired) >= {PLACE_CLOSED, BUDGET_EXCEEDED}


@pytest.mark.parametrize("extra_unknown", [False, True])
def test_step_by_step_a_budget_repair_does_not_gain_from_a_lost_card_price(
    extra_unknown: bool,
) -> None:
    """Candidate 3 takes two hours, so place 1 would miss its last entry and the 3,000 TL card
    would leave the total: the largest saving of one step, but not a real one."""
    fees = {p: fee("600") for p in (2, 4, 6)} | {1: covered_fee(1, "100")}
    d = data(range(1, 9), fees=fees, minutes={3: 120})
    catalog = card_catalog("3000", [1], mode="mandatory", latest_entry_minute=630)
    if extra_unknown:
        catalog = with_unknown_boat(catalog, 1)
    r = replace(rules("2500"), admission_catalog=catalog)
    repaired = repair_route([[2, 1, 4, 6]], d, r, required=set(), candidates=[3, 5, 7, 8])
    assert repaired.validation.violations == 0
    assert 1 not in places(repaired)
    assert repaired.validation.complete


def test_step_by_step_a_budget_repair_does_not_uncover_an_unknown_fee() -> None:
    """Removing place 2 saves the most in one step, but then place 4's fee is unknown."""
    fees = {2: covered_fee(2, "900"), 3: covered_fee(3, "900"), 4: covered_fee(4, None)}
    d = data(range(1, 7), fees=fees | {5: fee("500"), 6: fee("500")})
    r = replace(rules("4200"), admission_catalog=card_catalog("1700", [2, 3, 4]))
    repaired = repair_route([[1, 2, 3, 4, 5, 6]], d, r, required={1, 3, 4}, candidates=[])
    assert places(repaired) == [1, 2, 3, 4]
    assert repaired.validation.violations == 0
    assert repaired.validation.complete


def with_unknown_boat(catalog: AdmissionCatalog, place_id: int) -> AdmissionCatalog:
    """The catalog with an extra charge without a price, so the place has an unknown cost anyway."""
    boat = AdditionalCharge(code="boat", quote=FeeQuote(amount_try=None, status="unknown"))
    return replace(catalog, additional_charges={"foreign": {("node", place_id): (boat,)}})


def test_an_unknown_extra_charge_does_not_mask_a_lost_card_price() -> None:
    """Place 1's boat has no price, so its cost is incomplete from the start; losing the card's
    price as well still only hides the excess (Codex's review)."""
    d, r = closed_or_late("5000")
    assert r.admission_catalog is not None
    r = replace(r, admission_catalog=with_unknown_boat(r.admission_catalog, 1))
    d = replace(d, hours={**d.hours, 9: MONDAY_ONLY})
    repaired = repair_route([[2, 9], [1]], d, r, required={1, 2, 9}, candidates=[])
    assert codes(repaired) >= {PLACE_CLOSED, BUDGET_EXCEEDED}
    assert unpriced(repaired) == set()


def test_a_real_saving_is_not_taken_for_a_hidden_excess() -> None:
    """Place 2 (900 TL) is replaced by the longer, free place 3, so place 1 is late. The card is
    still bought for places 4 and 5, so no known payment is lost and the budget is really met."""
    fees = {1: covered_fee(1, "100"), 2: fee("900")} | {p: covered_fee(p, "900") for p in (4, 5)}
    d = data(range(1, 6), fees=fees, minutes={3: 120})
    card = card_catalog("300", [1, 4, 5]).cards["foreign"]
    late = replace(card.coverage[("node", 1)], mode="mandatory", latest_entry_minute=630)
    catalog = AdmissionCatalog(
        cards={"foreign": replace(card, coverage={**card.coverage, ("node", 1): late})}
    )
    r = replace(rules("3000"), admission_catalog=catalog)
    search = repair_module._Search(d, r, set(), [], math.inf, time.monotonic)
    before, after = search.state([[2, 1, 4, 5]]), search.state([[3, 1, 4, 5]])
    assert before.validation.total_try == Decimal("3700")
    assert after.validation.total_try == Decimal("2800")
    assert search._rank(before, after)[:3] == (False, 0, 0)


@pytest.mark.parametrize(("budget", "hidden"), [("5300", 0), ("5299", 1)])
def test_a_lost_card_price_hides_an_excess_only_when_it_would_break_the_budget(
    budget: str, hidden: int
) -> None:
    """Place 2 (900 TL) goes too, so the total is 5,000 TL, and 5,300 TL with the lost card."""
    d, r = closed_or_late(budget, fees={2: fee("900")})
    search = repair_module._Search(d, r, set(), [3], math.inf, time.monotonic)
    before, after = search.state([[2, 9], [1]]), search.state([[3], [9, 1]])
    assert before.validation.total_try == Decimal("6200")
    assert after.validation.total_try == Decimal("5000")
    assert after.validation.violations == 0
    assert search._rank(before, after)[2] == hidden


def test_shorter_travel_does_not_pay_for_a_hidden_budget_excess() -> None:
    """Candidate 4 is as closed as place 9 and its fee is unknown: nothing is repaired, so the
    five minutes less travel do not count (Gemini's review)."""
    fees = {1: fee("2000"), 9: fee("1000"), 4: covered_fee(4, None)}
    d = data([1, 2, 4, 9], hours={4: MONDAY_ONLY, 9: MONDAY_ONLY}, fees=fees)
    r = replace(rules("7500"), admission_catalog=card_catalog("300", []))
    search = repair_module._Search(
        with_legs(d, {(2, 4): 5}), r, {1, 2}, [4], math.inf, time.monotonic
    )
    before, after = search.state([[1], [2, 9]]), search.state([[1], [2, 4]])
    assert after.key < before.key  # one violation fewer, but only because the fee is unknown
    assert search._rank(before, before) < search._rank(before, after)


def test_an_llm_correction_that_only_hides_the_budget_excess_is_not_kept() -> None:
    d, r = closed_or_late("2500")
    d = replace(d, hours={**d.hours, 9: MONDAY_ONLY})
    r = replace(r, start_date=SATURDAY + timedelta(days=1))
    repaired = repair_route(
        [[1, 9]], d, r, required={1, 9}, candidates=[], correct=lambda *_: [[9, 1]]
    )
    assert repaired.llm_calls == 2
    assert repaired.visits_by_day == [[1, 9]]


def test_an_llm_correction_cannot_hide_an_excess_with_a_new_unpriced_card_visit() -> None:
    """FR-35: a card bought for another visit does not pay for an unpriced new visit."""
    late_opening = PlaceHours("verified", "museum", (OpeningInterval(5, 660, 1080),))
    d = data(
        [1, 3, 4],
        fees={1: covered_fee(1, "0"), 3: fee("500"), 4: covered_fee(4, "0")},
        hours={4: late_opening},
    )
    r = replace(rules("5500"), admission_catalog=card_catalog("300", [1, 4], **LAST_ENTRY_10))
    initial, correction = [[3], [1]], [[4], [1]]
    before = validate_route(initial, d, r)
    proposed = validate_route(correction, d, r)
    assert before.violations == 1
    assert proposed.violations == 0
    assert not proposed.complete
    assert proposed.total_try == Decimal("5300")

    result = repair_route(
        initial, d, r, required={1}, candidates=[4], correct=lambda *_: correction
    )

    assert result.llm_calls == 2
    assert result.visits_by_day == initial
    assert BUDGET_EXCEEDED in codes(result)


def repair_work(
    monkeypatch: pytest.MonkeyPatch, catalog: AdmissionCatalog | None, fees: dict[int, PlaceFees]
) -> tuple[list[list[list[int]]], int, Repair]:
    """The routes a budget repair checks, the fee quotes it builds, and its result."""
    checked: list[list[list[int]]] = []
    quotes = 0
    validate, quote = repair_module.validate_route, Fee.quote

    def counted_validate(visits: Any, *args: Any, **kwargs: Any) -> Any:
        checked.append([list(day) for day in visits])
        return validate(visits, *args, **kwargs)

    def counted_quote(self: Fee, rate: Decimal) -> Any:
        nonlocal quotes
        quotes += 1
        return quote(self, rate)

    with monkeypatch.context() as patch:
        patch.setattr(repair_module, "validate_route", counted_validate)
        patch.setattr(Fee, "quote", counted_quote)
        ids = list(range(1, 13))
        result = repair_route(
            [[1, 2, 3], [4, 5, 6]],
            data(ids, fees=fees),
            replace(rules("5100"), admission_catalog=catalog),
            required=set(),
            candidates=ids,
        )
    return checked, quotes, result


def test_shared_tickets_cost_no_extra_checks_when_no_pair_is_in_the_route(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """BR-12: the repair has seconds, so pricing must not add routes that cannot cost less."""
    fees = {n: fee("300") for n in (2, 3, 4, 5)}
    fees[2] = replace(fees[2], identity=SHARED_TICKETS[0].parent)
    fees[12] = replace(fee("500"), identity=SHARED_TICKETS[1].parent)
    plain, _, without = repair_work(monkeypatch, None, fees)
    shared, quotes, result = repair_work(
        monkeypatch, AdmissionCatalog(shared_tickets=SHARED_TICKETS), fees
    )
    assert shared == plain
    assert result.visits_by_day == without.visits_by_day
    assert quotes <= 12  # each place is priced once, not once per checked route


def test_free_visits_are_left_alone_when_no_card_visit_is_late(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The card covers 2 and 3, and 4 is paid: changing 1, 5 or 6 cannot lower the total."""
    fees = {2: covered_fee(2, "900"), 3: covered_fee(3, "900"), 4: fee("300")}
    checked, _, _ = repair_work(monkeypatch, card_catalog("400", [2, 3]), fees)
    assert len(checked) > 1
    assert all({1, 5, 6} <= {p for day in days for p in day} for days in checked)


def test_budget_repair_moves_a_late_card_visit_before_its_cutoff() -> None:
    """Place 3 comes after the last entry, so it needs its ticket next to the card for place 2."""
    fees = {2: covered_fee(2, "900"), 3: covered_fee(3, "900")}
    d = data([1, 2, 3], fees=fees, minutes={1: 120})
    r = replace(
        rules("3100"), admission_catalog=card_catalog("500", [2, 3], latest_entry_minute=690)
    )
    start = validate_route([[2, 1, 3]], d, r)
    assert start.route is not None
    assert start.route.admission_pricing is not None
    assert start.route.admission_pricing.purchase is not None
    assert start.route.admission_pricing.purchase.covered_place_ids == (2,)
    assert start.violations == 1
    repaired = repair_route([[2, 1, 3]], d, r, required={1, 2, 3}, candidates=[])
    route = repaired.validation.route
    assert route is not None
    assert route.admission_pricing is not None
    assert route.admission_pricing.purchase is not None
    assert set(route.admission_pricing.purchase.covered_place_ids) == {2, 3}
    assert places(repaired) == [1, 2, 3]
    assert repaired.validation.violations == 0


def test_budget_repair_moves_a_covered_visit_into_the_cards_days() -> None:
    """The card's 5 days start at place 2; place 7 on day 6 is outside them."""
    ids = list(range(1, 9))
    fees = {2: covered_fee(2, "900"), 7: covered_fee(7, "900")}
    d = data(ids, fees=fees)
    days = [[1, 2], [3], [4], [5], [6], [7, 8]]
    plain = validate_route(days, d, rules("100000"))
    estimates = plain.total_try - Decimal("1800")
    r = replace(
        rules(str(estimates + Decimal("600"))), admission_catalog=card_catalog("500", [2, 7])
    )
    repaired = repair_route(days, d, r, required=set(ids), candidates=[])
    assert places(repaired) == ids
    assert repaired.validation.violations == 0


# --- no violation ------------------------------------------------------------------------------


def test_a_route_without_violations_is_only_reordered() -> None:
    def never(visits: list[list[int]], warnings: list[RouteWarning], seconds_left: float) -> None:
        raise AssertionError("the LLM is asked only when a violation remains")

    result = repair_route(
        [[1, 2, 3]], data([1, 2, 3, 4]), rules(), required=set(), candidates=[4], correct=never
    )

    assert result.validation.violations == 0
    assert places(result) == [1, 2, 3]
    assert result.llm_calls == 0


def test_the_days_are_reordered_to_shorten_travel() -> None:
    """FR-38 comes first: places at 0, 10 and 1 minutes on a line; 1-3-2 travels 10, 1-2-3 19."""
    at = {1: 0, 2: 10, 3: 1}
    legs = {(a, b): leg(abs(x - y)) for a, x in at.items() for b, y in at.items()}
    d = PlaceData(
        hours=dict.fromkeys(at, OPEN),
        fees=dict.fromkeys(at, fee("0.00")),
        visit_minutes=dict.fromkeys(at, 60),
        travel=TravelTimes(walking=legs, driving=legs),
    )

    result = repair_route([[1, 2, 3]], d, rules(), required=set(), candidates=[])

    assert result.validation.route is not None
    assert result.validation.route.total_travel_minutes == 10


# --- FR-34: closed visits ----------------------------------------------------------------------


def test_a_visit_closed_on_its_day_moves_to_a_day_it_is_open() -> None:
    """@SC-01 "No place is planned on a day it is closed": place 9 opens on Sundays only."""
    d = data([1, 2, 9], hours={9: SUNDAY_ONLY})

    result = repair_route([[1, 9], [2]], d, rules(), required=set(), candidates=[])

    assert PLACE_CLOSED not in codes(result)
    assert 9 in result.visits_by_day[1]
    assert places(result) == [1, 2, 9]


def test_a_required_place_is_moved_but_never_replaced_or_removed() -> None:
    d = data([1, 2, 9, 5], hours={9: SUNDAY_ONLY})

    result = repair_route([[1, 9], [2]], d, rules(), required={9}, candidates=[5])

    assert 9 in result.visits_by_day[1]
    assert result.validation.violations == 0


def test_a_visit_closed_on_every_trip_day_is_replaced_by_a_candidate() -> None:
    """FR-39: replacing comes before removing."""
    d = data([1, 9, 5], hours={9: MONDAY_ONLY})

    result = repair_route([[1, 9]], d, rules(), required=set(), candidates=[5])

    assert places(result) == [1, 5]
    assert result.validation.violations == 0


def test_a_candidate_that_does_not_pass_the_checks_is_not_used() -> None:
    d = data([1, 9, 5, 6], hours={9: MONDAY_ONLY, 5: MONDAY_ONLY})

    result = repair_route([[1, 9]], d, rules(), required=set(), candidates=[5, 6])

    assert places(result) == [1, 6]


def test_without_a_candidate_the_closed_visit_is_removed() -> None:
    d = data([1, 9], hours={9: MONDAY_ONLY})

    result = repair_route([[1, 9]], d, rules(), required=set(), candidates=[])

    assert places(result) == [1]
    assert result.validation.violations == 0


def test_a_day_keeps_at_least_one_visit() -> None:
    """BR-04: a lone closed visit is replaced if it can be, never removed."""
    d = data([9], hours={9: MONDAY_ONLY})

    result = repair_route([[9]], d, rules(), required=set(), candidates=[])

    assert result.visits_by_day == [[9]]
    assert PLACE_CLOSED in codes(result)


def test_a_required_place_closed_on_every_trip_day_keeps_its_warning() -> None:
    """FR-40: the violation cannot be repaired, so the route keeps it with its warning."""
    d = data([1, 9, 5], hours={9: MONDAY_ONLY})

    result = repair_route([[1, 9]], d, rules(), required={9}, candidates=[5])

    assert 9 in result.visits_by_day[0]
    assert PLACE_CLOSED in codes(result)


def test_a_visit_is_moved_inside_its_day_to_an_open_time() -> None:
    """Place 9 is open 09:00-10:00 only; after place 1 it would arrive at 10:10."""
    early = PlaceHours("verified", "museum", tuple(OpeningInterval(w, 540, 600) for w in range(7)))
    d = data([1, 9], hours={9: early})

    result = repair_route([[1, 9]], d, rules(), required={9}, candidates=[])

    assert result.visits_by_day == [[9, 1]]
    assert result.validation.violations == 0


# --- FR-35: budget ----------------------------------------------------------------------------


def test_a_paid_visit_over_budget_is_replaced_by_a_free_candidate() -> None:
    """@SC-05 "A route over budget is repaired with free places": 2500 + 300 > 2600."""
    d = data([1, 2, 3], fees={2: fee("300.00")})

    result = repair_route([[1, 2]], d, rules(budget="2600.00"), required=set(), candidates=[3])

    assert places(result) == [1, 3]
    assert BUDGET_EXCEEDED not in codes(result)
    assert result.validation.total_try is not None
    assert result.validation.total_try <= Decimal("2600.00")


def test_several_paid_visits_are_replaced_when_one_is_not_enough() -> None:
    """2500 + 300 + 300 = 3100 > 2700: both paid visits must go."""
    d = data([1, 2, 3, 4, 5], fees={1: fee("300.00"), 2: fee("300.00")})

    result = repair_route(
        [[1, 2, 3]], d, rules(budget="2700.00"), required=set(), candidates=[4, 5]
    )

    assert places(result) == [3, 4, 5]
    assert BUDGET_EXCEEDED not in codes(result)


# --- cheaper replacements near the day's other visits (#52, asked by İbrahim on 18 Dec) ---------


def with_catalog(r: TripRules, pricing_enabled: bool) -> TripRules:
    return replace(r, admission_catalog=AdmissionCatalog(cards={}) if pricing_enabled else None)


def near_day(
    candidates: Sequence[int], minutes: dict[int, int], day: Sequence[int] = (1, 2)
) -> PlaceData:
    """Place 1 is paid; each candidate is `minutes` away from every visit of the day."""
    d = data([*day, *candidates], fees={1: fee("500.00")})
    legs = {(a, b): m for c, m in minutes.items() for p in day for a, b in ((p, c), (c, p))}
    return with_legs(d, legs)


@pytest.mark.parametrize("pricing_enabled", [False, True])
def test_a_cheaper_candidate_near_the_day_comes_before_better_ranked_far_ones(
    pricing_enabled: bool,
) -> None:
    far, near = [11, 12, 13, 14, 15], 16  # five better ones: `near` was never tried before
    d = near_day([*far, near], {**dict.fromkeys(far, 45), near: 10})
    r = with_catalog(rules("2500.00"), pricing_enabled)

    repaired = repair_route([[1, 2]], d, r, required={2}, candidates=[*far, near])

    assert places(repaired) == [2, near]
    assert codes(repaired) == set()


@pytest.mark.parametrize("pricing_enabled", [False, True])
def test_candidates_in_walking_distance_keep_their_ranking(pricing_enabled: bool) -> None:
    walkable, nearest = [11, 12, 13, 14, 15], 16
    d = near_day([*walkable, nearest], {**dict.fromkeys(walkable, 15), nearest: 5})
    r = with_catalog(rules("2500.00"), pricing_enabled)

    repaired = repair_route([[1, 2]], d, r, required={2}, candidates=[*walkable, nearest])

    assert places(repaired) == [2, 11]  # FR-22's order decides, not a few minutes of walking


@pytest.mark.parametrize("pricing_enabled", [False, True])
def test_without_a_walkable_candidate_the_nearest_ones_are_tried(pricing_enabled: bool) -> None:
    far, nearer = [11, 12, 13, 14, 15], 16
    d = near_day([*far, nearer], {**dict.fromkeys(far, 60), nearer: 30})
    r = with_catalog(rules("2500.00"), pricing_enabled)

    repaired = repair_route([[1, 2]], d, r, required={2}, candidates=[*far, nearer])

    assert places(repaired) == [2, nearer]


@pytest.mark.parametrize("pricing_enabled", [False, True])
def test_a_far_candidate_still_repairs_the_budget_when_no_near_one_does(
    pricing_enabled: bool,
) -> None:
    near, far = 11, 12  # a preference, not a new limit: the near one is still too expensive
    d = near_day([near, far], {near: 5, far: 60})
    d = replace(d, fees={**d.fees, near: fee("400.00")})
    r = with_catalog(rules("2500.00"), pricing_enabled)

    repaired = repair_route([[1, 2]], d, r, required={2}, candidates=[near, far])

    assert places(repaired) == [2, far]
    assert codes(repaired) == set()


@pytest.mark.parametrize("pricing_enabled", [False, True])
def test_the_only_visit_of_a_day_is_replaced_in_ranking_order(pricing_enabled: bool) -> None:
    d = near_day([11, 12], {11: 60, 12: 5}, day=(1,))
    r = with_catalog(rules("2500.00"), pricing_enabled)

    repaired = repair_route([[1]], d, r, required=set(), candidates=[11, 12])

    assert places(repaired) == [11]


def test_a_required_paid_place_is_kept_over_budget() -> None:
    d = data([1, 2, 3], fees={2: fee("300.00")})

    result = repair_route([[1, 2]], d, rules(budget="2600.00"), required={2}, candidates=[3])

    assert places(result) == [1, 2]
    assert BUDGET_EXCEEDED in codes(result)


def test_a_budget_below_the_estimates_keeps_the_visits_and_warns() -> None:
    """@SC-05 "A budget that cannot be met gives a warning" (FR-40): no fee change helps, so the
    paid visits are not swapped for nothing.
    """
    d = data([1, 2, 3, 4], fees={1: fee("300.00"), 2: fee("300.00")})

    result = repair_route([[1, 2]], d, rules(budget="2000.00"), required=set(), candidates=[3, 4])

    assert places(result) == [1, 2]
    assert {BUDGET_BELOW_ESTIMATES, BUDGET_EXCEEDED} <= codes(result)
    assert result.validation.route is not None
    assert [s.label for s in result.validation.route.days[0].stops if s.kind == "meal"] == [
        "Lunch",
        "Dinner",
    ]


def test_a_replacement_that_only_saves_travel_is_kept_when_the_budget_cannot_be_met() -> None:
    """FR-40's last goal (review of #95): the budget is below the meal and transport estimates,
    so no fee change ends BUDGET_EXCEEDED. Replacing the paid place 2 (20 minutes away) with the
    free place 3 (1 minute away) leaves the same violations and cuts the travel."""
    at = {1: 0, 2: 20, 3: 1}
    legs = {(a, b): leg(abs(x - y)) for a, x in at.items() for b, y in at.items()}
    d = PlaceData(
        hours=dict.fromkeys(at, OPEN),
        fees={1: fee("0.00"), 2: fee("300.00"), 3: fee("0.00")},
        visit_minutes=dict.fromkeys(at, 60),
        travel=TravelTimes(walking=legs, driving=legs),
    )

    result = repair_route([[1, 2]], d, rules(budget="2000.00"), required=set(), candidates=[3])

    assert places(result) == [1, 3]
    assert result.validation.route is not None
    assert result.validation.route.total_travel_minutes == 1


def test_a_visit_is_not_removed_only_to_save_travel() -> None:
    """The budget cannot be met and removing place 2 would save 10 minutes, but a removal is
    taken only when it ends a violation."""
    d = data([1, 2], fees={2: fee("300.00")})

    result = repair_route([[1, 2]], d, rules(budget="2000.00"), required=set(), candidates=[])

    assert places(result) == [1, 2]


# --- FR-36: daily load and day window ----------------------------------------------------------


def test_an_overloaded_day_gives_a_visit_to_another_day() -> None:
    """Day 1: 4 visits of 90 minutes and 3 legs of 10 = 390 > 300; day 2 has room."""
    ids = [1, 2, 3, 4, 5]
    d = data(ids, minutes={1: 90, 2: 90, 3: 90, 4: 90})

    result = repair_route(
        [[1, 2, 3, 4], [5]], d, rules(load_limit=300), required=set(), candidates=[]
    )

    assert DAY_OVERLOADED not in codes(result)
    assert places(result) == ids


def test_no_visit_is_moved_to_a_day_that_has_13() -> None:
    """BR-04: day 2 is full (13 short visits), so day 1's overload is repaired on day 1."""
    full = list(range(10, 23))
    ids = [1, 2, 3, 4, *full]
    d = data(ids, minutes={1: 90, 2: 90, 3: 90, 4: 90, **dict.fromkeys(full, 5)}, leg_minutes=1)

    result = repair_route(
        [[1, 2, 3, 4], full], d, rules(load_limit=300), required=set(full), candidates=[]
    )

    assert result.visits_by_day[1] == full
    assert DAY_OVERLOADED not in codes(result)


def test_an_overloaded_day_gets_a_shorter_candidate() -> None:
    """@SC-01 "No day is planned beyond the daily load of the pace": 3 x 100 + 2 x 10 = 320 > 300;
    with the 60-minute candidate it is 280.
    """
    d = data([1, 2, 3, 4], minutes={1: 100, 2: 100, 3: 100, 4: 60})

    result = repair_route([[1, 2, 3]], d, rules(load_limit=300), required=set(), candidates=[4])

    assert DAY_OVERLOADED not in codes(result)
    assert len(places(result)) == 3
    assert 4 in places(result)


def test_a_day_past_the_day_window_gets_shorter_candidates_step_by_step() -> None:
    """09:00 + 5 visits of 140 minutes, 4 legs and 2 meals ends at 23:20, 80 minutes late. One
    100-minute candidate saves 40, so two are needed; replacing comes before removing a visit,
    which would also do it in one step.
    """
    ids = [1, 2, 3, 4, 5, 6, 7]
    d = data(ids, minutes={**dict.fromkeys([1, 2, 3, 4, 5], 140), 6: 100, 7: 100})

    result = repair_route(
        [[1, 2, 3, 4, 5]], d, rules(load_limit=2000), required=set(), candidates=[6, 7]
    )

    assert DAY_WINDOW_EXCEEDED not in codes(result)
    assert len(places(result)) == 5
    assert {6, 7} <= set(places(result))


def test_a_shorter_candidate_that_breaks_the_budget_is_not_used() -> None:
    """3 x 100 + 2 x 10 = 320 > 300; the 60-minute candidate 4 costs 500 and the budget is 2600,
    so it would trade the overload for BUDGET_EXCEEDED. Removing a visit is taken instead.
    """
    d = data([1, 2, 3, 4], minutes={1: 100, 2: 100, 3: 100, 4: 60}, fees={4: fee("500.00")})

    result = repair_route(
        [[1, 2, 3]], d, rules(budget="2600.00", load_limit=300), required=set(), candidates=[4]
    )

    assert 4 not in places(result)
    assert len(places(result)) == 2
    assert result.validation.violations == 0


def test_step_by_step_a_candidate_that_breaks_the_budget_is_not_used() -> None:
    """3 x 100 + 2 x 10 = 320 > 300. Candidate 4 (60 minutes) would end the overload at once but
    costs 500 and breaks the 2600 budget; the free 90-minute candidates 5 and 6 end it in two
    steps (310, then 300), so all three visits stay.
    """
    d = data(
        [1, 2, 3, 4, 5, 6],
        minutes={1: 100, 2: 100, 3: 100, 4: 60, 5: 90, 6: 90},
        fees={4: fee("500.00")},
    )

    result = repair_route(
        [[1, 2, 3]],
        d,
        rules(budget="2600.00", load_limit=300),
        required=set(),
        candidates=[4, 5, 6],
    )

    assert len(places(result)) == 3
    assert {5, 6} <= set(places(result))
    assert result.validation.violations == 0


def test_a_day_that_does_not_fit_becomes_a_route() -> None:
    """Day 1 of four 600-minute visits ends after 48:00; a route with warnings is better."""
    ids = [1, 2, 3, 4, 5]
    d = data(ids, minutes={1: 600, 2: 600, 3: 600, 4: 600})

    result = repair_route([[1, 2, 3, 4], [5]], d, rules(), required=set(), candidates=[])

    assert result.validation.route is not None


# --- LLM corrections (FR-39, BR-12) and FR-40's order of goals ----------------------------------

# Two full days of 13 required visits (BR-04): place 1 on Saturday opens on Sundays only, place 14
# on Sunday on Saturdays only. Neither can move to the other day, which is full, and required
# places are never replaced or removed, so the repair alone keeps two closed visits; swapping the
# two places fixes both.
SATURDAY_ONLY = PlaceHours("verified", "museum", (OpeningInterval(5, 0, 1440),))
FULL = [list(range(1, 14)), list(range(14, 27))]
ALL = set(range(1, 27))
SWAPPED = [[14, *range(2, 14)], [1, *range(15, 27)]]


def stuck() -> PlaceData:
    return data(
        sorted(ALL),
        hours={1: SUNDAY_ONLY, 14: SATURDAY_ONLY},
        minutes=dict.fromkeys(ALL, 10),
        leg_minutes=0,
    )


def test_without_the_llm_the_stuck_route_keeps_its_violations() -> None:
    result = repair_route(FULL, stuck(), rules(), required=ALL, candidates=[])

    assert result.validation.violations == 2
    assert result.llm_calls == 0


def test_a_better_llm_correction_is_kept() -> None:
    asked: list[tuple[list[list[int]], set[str]]] = []

    def correct(
        visits: list[list[int]], warnings: list[RouteWarning], seconds_left: float
    ) -> list[list[int]]:
        asked.append((visits, {w.code for w in warnings}))
        return SWAPPED

    result = repair_route(FULL, stuck(), rules(), required=ALL, candidates=[], correct=correct)

    assert result.validation.violations == 0
    assert 14 in result.visits_by_day[0]
    assert 1 in result.visits_by_day[1]
    assert result.llm_calls == 1
    assert asked[0][1] == {PLACE_CLOSED}


def test_the_llm_is_asked_at_most_twice_and_bad_answers_are_ignored() -> None:
    """BR-12: an unknown place and a repeated place are not usable; no third call."""
    answers = iter([[[99, *range(2, 14)], SWAPPED[1]], [[14, 14, *range(3, 14)], SWAPPED[1]]])

    def correct(
        visits: list[list[int]], warnings: list[RouteWarning], seconds_left: float
    ) -> list[list[int]]:
        return next(answers)

    result = repair_route(FULL, stuck(), rules(), required=ALL, candidates=[], correct=correct)

    assert result.llm_calls == 2
    assert result.validation.violations == 2
    assert places(result) == sorted(ALL)


def test_an_answer_with_another_number_of_days_is_ignored() -> None:
    """BR-04, FR-25: three days for a 2-day trip, each of 1-13 visits and with no closed visit, so
    only the number of days makes it unusable (review of #95)."""
    three_days = [[14, *range(2, 8)], [1, *range(8, 14)], list(range(15, 27))]

    def correct(
        visits: list[list[int]], warnings: list[RouteWarning], seconds_left: float
    ) -> list[list[int]]:
        return three_days

    result = repair_route(FULL, stuck(), rules(), required=ALL, candidates=[], correct=correct)

    assert result.llm_calls == 2
    assert result.validation.violations == 2
    assert len(result.visits_by_day) == 2


def test_an_answer_with_an_empty_day_or_no_answer_is_ignored() -> None:
    """BR-04: every day has at least one visit."""
    answers = iter([[SWAPPED[0], []], None])

    def correct(
        visits: list[list[int]], warnings: list[RouteWarning], seconds_left: float
    ) -> list[list[int]] | None:
        return next(answers)

    result = repair_route(FULL, stuck(), rules(), required=ALL, candidates=[], correct=correct)

    assert result.llm_calls == 2
    assert result.validation.violations == 2


def test_an_answer_that_gives_no_route_never_beats_one_that_does() -> None:
    """FR-40 (review of #95): required places count only when the route can be built. The route
    has two of the four required places, and place 3 (1,600 minutes) is closed on both days. The
    answer has all four, but 2,400 minutes of visits on day 1 end after 48:00, and no move helps:
    any of them on day 2 ends after 48:00 there (`DAY_DOES_NOT_FIT`)."""
    d = data([1, 2, 3, 4], hours={3: MONDAY_ONLY}, minutes={1: 800, 2: 800, 3: 1600, 4: 800})

    def correct(
        visits: list[list[int]], warnings: list[RouteWarning], seconds_left: float
    ) -> list[list[int]]:
        return [[1, 2, 4], [3]]

    result = repair_route(
        [[1], [3]], d, rules(), required={1, 2, 3, 4}, candidates=[2, 4], correct=correct
    )

    assert result.validation.route is not None
    assert result.visits_by_day == [[1], [3]]
    assert result.llm_calls == 2


def test_a_correction_that_comes_after_the_deadline_is_not_used() -> None:
    """BR-12 (review of #95): the answer is better, but it comes back after the deadline. The
    callback is told how many seconds are left."""
    now = [0.0]
    asked: list[float] = []

    def clock() -> float:
        return now[0]

    def correct(
        visits: list[list[int]], warnings: list[RouteWarning], seconds_left: float
    ) -> list[list[int]]:
        asked.append(seconds_left)
        now[0] = 31.0  # the LLM answers after the deadline
        return SWAPPED

    result = repair_route(
        FULL,
        stuck(),
        rules(),
        required=ALL,
        candidates=[],
        correct=correct,
        deadline=30.0,
        clock=clock,
    )

    assert asked == [30.0]
    assert result.llm_calls == 1
    assert result.validation.violations == 2
    assert result.visits_by_day == FULL


def test_a_route_with_more_required_places_beats_one_with_fewer_violations() -> None:
    """FR-40: most required places first, then fewest violations."""

    def correct(
        visits: list[list[int]], warnings: list[RouteWarning], seconds_left: float
    ) -> list[list[int]]:
        return [list(range(2, 14)), list(range(15, 27))]  # no violation, 1 and 14 gone

    result = repair_route(FULL, stuck(), rules(), required=ALL, candidates=[], correct=correct)

    assert places(result) == sorted(ALL)
    assert result.validation.violations == 2


def test_after_the_deadline_nothing_is_repaired_and_the_llm_is_not_asked() -> None:
    """BR-12: after the caller's deadline Rotala keeps its own ordering (Q-77)."""

    def correct(
        visits: list[list[int]], warnings: list[RouteWarning], seconds_left: float
    ) -> list[list[int]]:
        raise AssertionError("no LLM call after the deadline")

    d = data([1, 9, 5], hours={9: MONDAY_ONLY})

    result = repair_route(
        [[1, 9]],
        d,
        rules(),
        required=set(),
        candidates=[5],
        correct=correct,
        deadline=0.0,
        clock=lambda: 1.0,
    )

    assert places(result) == [1, 9]
    assert result.llm_calls == 0


@pytest.mark.parametrize("checks", range(1, 16))
def test_the_search_stops_whenever_the_time_runs_out_and_keeps_the_best_so_far(
    checks: int,
) -> None:
    """R-04: the clock passes the deadline after `checks` readings, at any point of the search."""
    ticks = count()

    def correct(
        visits: list[list[int]], warnings: list[RouteWarning], seconds_left: float
    ) -> list[list[int]]:
        raise AssertionError("no LLM call after the deadline")

    d = data([1, 2, 9, 5], hours={9: MONDAY_ONLY})

    result = repair_route(
        [[1, 9, 2]],
        d,
        rules(),
        required=set(),
        candidates=[5],
        correct=correct,
        deadline=float(checks),
        clock=lambda: float(next(ticks)),
    )

    assert places(result) in ([1, 2, 9], [1, 2, 5])
    assert result.llm_calls == 0


def test_the_caller_must_give_the_deadline() -> None:
    """Q-77 (a): the LLM calls and the whole repair end at the caller's deadline; there is no
    default of the repair's own."""
    d = data([1, 9, 5], hours={9: MONDAY_ONLY})

    with pytest.raises(TypeError, match="deadline"):
        repair_module.repair_route([[1, 9]], d, rules(), required=set(), candidates=[5])  # type: ignore[call-arg]


def test_the_repaired_route_uses_each_place_once_and_only_known_places() -> None:
    """BR-04: candidates replace visits; a place never appears twice."""
    ids = [1, 2, 3, 4, 5, 6]
    d = data(ids, hours={2: MONDAY_ONLY, 3: MONDAY_ONLY}, fees={4: fee("900.00")})

    result = repair_route(
        [[1, 2], [3, 4]], d, rules(budget="5300.00"), required=set(), candidates=[5, 6]
    )

    found = places(result)
    assert len(found) == len(set(found))
    assert set(found) <= set(ids)
    assert all(day for day in result.visits_by_day)


# --- the deadline at every point of the search (BR-12, R-04; second review of #95) -------------


class LateClock:
    """Reads 0 for the first `early` readings and 100 afterwards; `peek` reads without counting."""

    def __init__(self, early: int) -> None:
        self.early = early
        self.reads = 0

    def __call__(self) -> float:
        self.reads += 1
        return self.peek()

    def peek(self) -> float:
        return 0.0 if self.reads <= self.early else 100.0


@pytest.mark.parametrize("early", range(1, 60))
def test_the_llm_is_never_asked_with_no_time_left(early: int) -> None:
    """The seconds left are read once, right before the call, and a call with none is skipped."""
    clock = LateClock(early)
    asked: list[float] = []

    def correct(
        visits: list[list[int]], warnings: list[RouteWarning], seconds_left: float
    ) -> list[list[int]]:
        asked.append(seconds_left)
        return SWAPPED

    repair_route(
        FULL, stuck(), rules(), required=ALL, candidates=[], correct=correct,
        deadline=50.0, clock=clock,
    )  # fmt: skip

    assert all(seconds > 0 for seconds in asked)


@pytest.mark.parametrize("early", range(1, 120))
def test_no_route_is_checked_after_the_deadline_but_the_first(
    early: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only the given route is always checked; after the deadline no other check and no day's
    reordering starts. Each check and each day's reordering takes time (second review of #95),
    and the route has two days, so a reordering that runs out during day 1 must not start day 2."""
    clock = LateClock(early)
    started: list[float] = []
    original = repair_module.validate_route

    def counting(*args: object, **kwargs: object) -> object:
        started.append(clock.peek())
        clock.reads += 1  # a check takes time
        return original(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(repair_module, "validate_route", counting)
    reorder_one_day = reorder_module.reorder_day
    reordered: list[float] = []

    def timed_day(*args: object, **kwargs: object) -> object:
        reordered.append(clock.peek())
        clock.reads += 1  # reordering a day takes time
        return reorder_one_day(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(reorder_module, "reorder_day", timed_day)
    monkeypatch.setattr(repair_module, "reorder_day", timed_day, raising=False)
    d = data([1, 2, 3, 4, 9, 5, 6], hours={9: MONDAY_ONLY})

    repair_route(
        [[1, 9], [2, 3, 4]], d, rules(), required=set(), candidates=[5, 6], deadline=50.0,
        clock=clock,
    )  # fmt: skip

    assert all(time < 50.0 for time in started[1:])
    assert all(time < 50.0 for time in reordered)  # no day's reordering starts after it either


@pytest.mark.parametrize("early", range(1, 60))
def test_a_shorter_route_checked_before_the_deadline_is_not_lost(
    early: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """FR-40 at the cutoff (second review of #95): the budget cannot be met, and replacing the
    paid place 2 (20 minutes away) with the free place 3 (1 minute away) keeps the violations and
    cuts the travel. Once that route is checked, the result never travels longer, wherever the
    deadline falls. A route with a visit removed does not count: a visit is never removed only
    to save travel."""
    clock = LateClock(early)
    checked: list[tuple[int, int, int]] = []  # (visits, violations, travel) of each built route
    original = repair_module.validate_route

    def recording(*args: object, **kwargs: object) -> object:
        result = original(*args, **kwargs)  # type: ignore[arg-type]
        clock.reads += 1  # a check takes time
        if result.route is not None:
            visits = sum(s.kind == "visit" for day in result.route.days for s in day.stops)
            checked.append((visits, result.violations, result.route.total_travel_minutes))
        return result

    monkeypatch.setattr(repair_module, "validate_route", recording)
    at = {1: 0, 2: 20, 3: 1}
    legs = {(a, b): leg(abs(x - y)) for a, x in at.items() for b, y in at.items()}
    d = PlaceData(
        hours=dict.fromkeys(at, OPEN),
        fees={1: fee("0.00"), 2: fee("300.00"), 3: fee("0.00")},
        visit_minutes=dict.fromkeys(at, 60),
        travel=TravelTimes(walking=legs, driving=legs),
    )

    result = repair_route(
        [[1, 2]], d, rules(budget="2000.00"), required=set(), candidates=[3], deadline=50.0,
        clock=clock,
    )  # fmt: skip

    assert result.validation.route is not None
    assert len(places(result)) == 2  # never shorter because a visit was removed
    shortest = min(
        (travel for visits, violations, travel in checked
         if visits == 2 and violations == result.validation.violations),
        default=None,
    )  # fmt: skip
    if shortest is not None:
        assert result.validation.route.total_travel_minutes <= shortest


@pytest.mark.parametrize("early", range(1, 120))
def test_a_budget_repair_found_before_the_deadline_is_kept(
    early: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two paid visits must both be replaced (2,500 + 600 > 2,700). Once a checked route without
    BUDGET_EXCEEDED is found, the result has none, wherever the deadline falls."""
    clock = LateClock(early)
    found: list[bool] = []
    original = repair_module.validate_route

    def recording(*args: object, **kwargs: object) -> object:
        result = original(*args, **kwargs)  # type: ignore[arg-type]
        clock.reads += 1  # a check takes time
        found.append(
            result.route is not None and BUDGET_EXCEEDED not in {w.code for w in result.warnings}
        )
        return result

    monkeypatch.setattr(repair_module, "validate_route", recording)
    d = data([1, 2, 3, 4, 5], fees={1: fee("300.00"), 2: fee("300.00")})

    result = repair_route(
        [[1, 2, 3]], d, rules(budget="2700.00"), required=set(), candidates=[4, 5],
        deadline=50.0, clock=clock,
    )  # fmt: skip

    if any(found):
        assert BUDGET_EXCEEDED not in codes(result)


# --- the best checked route (FR-38, FR-40; last review of #95) ---------------------------------


def data_with_legs(
    legs: dict[tuple[int, int], int],
    *,
    hours: dict[int, PlaceHours] | None = None,
    fees: dict[int, PlaceFees] | None = None,
) -> PlaceData:
    """Places with the given minutes between each pair, on foot and by car; the same both ways
    unless the other way is given too."""
    ids = sorted({p for pair in legs for p in pair})
    both = {(a, a): leg(0) for a in ids}
    for (a, b), minutes in legs.items():
        both[(a, b)] = leg(minutes)
        both.setdefault((b, a), leg(minutes))
    return PlaceData(
        hours={p: (hours or {}).get(p, OPEN) for p in ids},
        fees={p: (fees or {}).get(p, fee("0.00")) for p in ids},
        visit_minutes=dict.fromkeys(ids, 60),
        travel=TravelTimes(walking=both, driving=both),
    )


def test_reordering_keeps_a_known_price_at_an_optional_card_venue() -> None:
    """FR-35: travel alone does not uncover an unknown single-ticket cost."""
    d = data_with_legs(
        {(1, 2): 40, (1, 3): 40, (2, 3): 5, (3, 1): 5},
        fees={1: covered_fee(1, None), 2: covered_fee(2, "1000")},
    )
    catalog = card_catalog("300", [1, 2])
    card = catalog.cards["foreign"]
    card = replace(
        card,
        coverage={
            **card.coverage,
            ("node", 1): replace(card.coverage[("node", 1)], latest_entry_minute=600),
        },
    )
    r = replace(rules(), admission_catalog=replace(catalog, cards={"foreign": card}))
    before = validate_route([[1, 2, 3]], d, r)
    shorter = validate_route([[2, 3, 1]], d, r)
    assert before.violations == shorter.violations == 0
    assert before.complete
    assert not shorter.complete

    result = repair_route([[1, 2, 3]], d, r, required={1, 2, 3}, candidates=[])

    assert result.visits_by_day == [[1, 2, 3]]
    assert result.validation.complete


@pytest.mark.parametrize("pricing_enabled", [False, True])
@pytest.mark.parametrize("first_day_overloaded", [False, True])
def test_joint_reordering_only_loses_prices_needed_to_fix_violations(
    pricing_enabled: bool, first_day_overloaded: bool
) -> None:
    """FR-40: fix the overloaded day without losing a price for travel on the other day."""
    covered = (1, 3) if first_day_overloaded else (1,)
    d = data_with_legs(
        {
            (1, 2): 40 if first_day_overloaded else 25,
            (3, 4): 25 if first_day_overloaded else 40,
            (2, 1): 5,
            (4, 3): 5,
        },
        fees={p: covered_fee(p, "0") for p in covered},
    )
    r = replace(
        rules("5200", load_limit=150),
        admission_catalog=card_catalog("300", covered, **LAST_ENTRY_10)
        if pricing_enabled
        else None,
    )
    search = repair_module._Search(d, r, {1, 2, 3, 4}, [], math.inf, time.monotonic)
    initial, joint = [[1, 2], [3, 4]], [[2, 1], [4, 3]]
    preferred = [[2, 1], [3, 4]] if first_day_overloaded else [[1, 2], [4, 3]]
    before = search.state(initial)
    assert (DAY_OVERLOADED, 1 if first_day_overloaded else 2) in repair_module._violations(before)
    assert search.state(joint).validation.complete is not pricing_enabled

    result = search.evaluate(initial)

    assert result.visits == (preferred if pricing_enabled else joint)
    assert repair_module._violations(result) == (
        {(BUDGET_EXCEEDED, None)} if pricing_enabled else set()
    )


@pytest.mark.parametrize("pricing_enabled", [False, True])
def test_two_closure_fixes_favor_fewer_new_unknown_prices_over_travel(
    pricing_enabled: bool,
) -> None:
    """FR-35 and FR-40: choosing a closure repair preserves each price it can."""
    d = data_with_legs(
        {(1, 2): 5, (2, 1): 7, (1, 9): 10, (9, 1): 20, (2, 9): 11, (9, 2): 20},
        hours={9: PlaceHours("verified", "museum", (OpeningInterval(5, 570, 630),))},
        fees={p: covered_fee(p, "0") for p in (1, 2)},
    )
    d = replace(d, visit_minutes={1: 20, 2: 20, 9: 60})
    catalog = card_catalog("300", [1, 2], **LAST_ENTRY_10) if pricing_enabled else None
    r = replace(rules(), admission_catalog=catalog)
    assert validate_route([[1, 2, 9]], d, r).violations == 1
    assert validate_route([[1, 9, 2]], d, r).violations == 0
    assert validate_route([[9, 1, 2]], d, r).violations == 0

    result = repair_route([[1, 2, 9]], d, r, required={1, 2, 9}, candidates=[])

    assert result.validation.violations == 0
    if pricing_enabled:
        assert result.visits_by_day == [[1, 9, 2]]
        assert unpriced(result) == {2}
    else:
        assert result.visits_by_day[0][0] == 9
        assert travel_minutes(result) == 25


def travel_minutes(result: Repair) -> int:
    assert result.validation.route is not None
    return result.validation.route.total_travel_minutes


def test_a_kept_route_whose_step_was_not_taken_is_reordered_too() -> None:
    """FR-38: replacing the paid place 3 with 5 ends no violation, so the step is not taken, but
    it is the shortest route checked (1-2-5, 20 minutes). It is reordered like every other route:
    1-5-2 takes 19 minutes, with the same violations."""
    sunday_morning = PlaceHours("osm", "park", (OpeningInterval(6, 540, 600),))
    legs = {
        (1, 2): 15, (1, 3): 16, (1, 4): 30, (1, 5): 14, (2, 3): 14,
        (2, 4): 12, (2, 5): 5, (3, 4): 30, (3, 5): 30, (4, 5): 30,
    }  # fmt: skip
    d = data_with_legs(legs, hours={2: sunday_morning, 4: sunday_morning}, fees={3: fee("300.00")})

    result = repair_route(
        [[1, 2, 3], [4]], d, rules(budget="4000.00"), required={2, 4}, candidates=[5]
    )

    assert result.visits_by_day == [[1, 5, 2], [4]]
    assert travel_minutes(result) == 19


def test_a_route_checked_while_replacing_step_by_step_counts() -> None:
    """FR-40: the budget (2,000) is below the meals and transport, so no replacement meets it, and
    one replacement alone makes the day longer. Replacing both paid places, 10 minutes apart, with
    3 and 4, one minute apart, keeps the visits and the violations and cuts the travel."""
    far = dict.fromkeys([(1, 3), (1, 4), (2, 3), (2, 4)], 60)
    d = data_with_legs({(1, 2): 10, (3, 4): 1, **far}, fees={1: fee("300.00"), 2: fee("300.00")})

    result = repair_route([[1, 2]], d, rules(budget="2000.00"), required=set(), candidates=[3, 4])

    assert places(result) == [3, 4]
    assert travel_minutes(result) == 1


def test_a_route_checked_while_removing_step_by_step_does_not_count() -> None:
    """The same budget with no candidate: removing a paid visit shortens the day, but ends no
    violation, so no visit is lost."""
    d = data([1, 2, 3], fees={1: fee("300.00"), 2: fee("300.00"), 3: fee("300.00")})

    result = repair_route([[1, 2, 3]], d, rules(budget="2000.00"), required=set(), candidates=[])

    assert places(result) == [1, 2, 3]


def one_way() -> PlaceData:
    """1-2 takes 10 minutes; 1-3 takes 15, but 3-1 only 5; 1-4 takes 20. Place 2 costs 300 TL."""
    far = dict.fromkeys([(2, 3), (2, 4), (3, 4)], 60)
    return data_with_legs(
        {(1, 2): 10, (1, 3): 15, (3, 1): 5, (1, 4): 20, **far}, fees={2: fee("300.00")}
    )


def test_the_kept_route_is_compared_after_its_reordering() -> None:
    """FR-38, FR-40: the budget cannot be met. Replacing 2 with 3 gives 1-3 (15 minutes, longer
    than 1-2), but reordered it is 3-1, which takes only 5."""
    result = repair_route(
        [[1, 2]], one_way(), rules(budget="2000.00"), required=set(), candidates=[3, 4]
    )

    assert result.visits_by_day == [[3, 1]]
    assert travel_minutes(result) == 5


def test_a_kept_route_is_not_reordered_again_after_a_correction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """BR-12: the repair of an LLM correction spends no time on the routes checked before it."""
    asked: list[bool] = []
    again: list[list[int]] = []
    original = repair_module.reorder_day

    def recording(visits: list[int], *args: object, **kwargs: object) -> list[int]:
        if asked:
            again.append(list(visits))
        return original(visits, *args, **kwargs)  # type: ignore[arg-type]

    def correct(
        visits: list[list[int]], warnings: list[RouteWarning], seconds_left: float
    ) -> list[list[int]]:
        asked.append(True)
        return [[1, 4]]

    monkeypatch.setattr(repair_module, "reorder_day", recording)

    result = repair_route(
        [[1, 2]], one_way(), rules(budget="2000.00"), required=set(), candidates=[3, 4],
        correct=correct,
    )  # fmt: skip

    assert result.llm_calls == 2
    assert again
    assert all(set(visits) == {1, 4} for visits in again)
    assert result.visits_by_day == [[3, 1]]


# --- CR-12 (#185): meal breaks outside their windows ------------------------------------------

# Sunday (day 2): place 3 is open 09:00-14:40 only and takes 180 minutes. After place 2
# (09:00-11:30) it runs 11:40-14:40, so lunch can only start at 14:40, after its window
# (12:00-14:00): lunch before place 3 would close it. Alone on its day, place 3 runs
# 09:00-12:00 and lunch is at 12:00. Place 1 is far from 2 (30 minutes), so moving 2 to day 1
# makes the travel longer.
UNTIL_1440_ON_SUNDAY = PlaceHours("verified", "museum", (OpeningInterval(6, 540, 880),))
UNTIL_1440 = PlaceHours("verified", "museum", tuple(OpeningInterval(d, 540, 880) for d in range(7)))


def late_lunch(
    *, place_2: PlaceHours = OPEN, place_3: PlaceHours = UNTIL_1440_ON_SUNDAY
) -> PlaceData:
    minutes = {(1, 2): 30, (1, 3): 30, (2, 3): 10, (1, 4): 10, (2, 4): 10, (3, 4): 10}
    legs = {
        (a, b): leg(0 if a == b else minutes[min(a, b), max(a, b)])
        for a in (1, 2, 3, 4)
        for b in (1, 2, 3, 4)
    }
    return PlaceData(
        hours={1: OPEN, 2: place_2, 3: place_3, 4: OPEN},
        fees=dict.fromkeys((1, 2, 3, 4), fee("0.00")),
        visit_minutes={1: 60, 2: 150, 3: 180, 4: 60},
        travel=TravelTimes(walking=legs, driving=legs),
    )


def meals_outside(result: Repair) -> int:
    return sum(w.code == MEAL_OUTSIDE_WINDOW for w in result.validation.warnings)


@pytest.mark.parametrize("pricing_enabled", [False, True])
def test_meal_move_does_not_hide_an_over_budget_card_purchase(pricing_enabled: bool) -> None:
    """CR-07 and CR-12: improving lunch may not hide the price of the card."""
    d = late_lunch()
    d = replace(d, fees={**d.fees, 1: covered_fee(1, "0")})
    d = with_legs(d, {(2, 1): 25})
    r = replace(
        rules("5000"),
        admission_catalog=card_catalog("300", [1], **LAST_ENTRY_10) if pricing_enabled else None,
    )
    initial = [[1], [2, 3]]
    before = validate_route(initial, d, r)
    tempting = validate_route([[2, 1], [3]], d, r)
    assert any(w.code == MEAL_OUTSIDE_WINDOW for w in before.warnings)
    assert not any(w.code == MEAL_OUTSIDE_WINDOW for w in tempting.warnings)
    assert before.violations == int(pricing_enabled)
    assert tempting.violations == 0
    assert tempting.complete is not pricing_enabled

    result = repair_route(initial, d, r, required={1, 2, 3}, candidates=[])

    assert places(result) == [1, 2, 3]
    assert result.validation.complete
    if pricing_enabled:
        # Place 1 opens day 2, in time for its card, so the price stays known (#185).
        assert result.visits_by_day == [[2], [1, 3]]
        assert BUDGET_EXCEEDED in codes(result)
        assert meals_outside(result) == 0
    else:
        assert result.visits_by_day == [[2, 1], [3]]
        assert result.validation.violations == meals_outside(result) == 0


@pytest.mark.parametrize("pricing_enabled", [False, True])
def test_reordering_for_lunch_does_not_hide_a_budget_excess(pricing_enabled: bool) -> None:
    """FR-35 and CR-12: a shorter order can fix lunch while putting a card visit past cutoff."""
    d = late_lunch()
    d = replace(d, fees={**d.fees, 2: covered_fee(2, "0")})
    d = with_legs(d, {(3, 2): 5})
    r = replace(
        rules("5000"),
        admission_catalog=card_catalog("300", [2], **LAST_ENTRY_10) if pricing_enabled else None,
    )
    search = repair_module._Search(d, r, {1, 2, 3}, [], math.inf, time.monotonic)
    planned = [[1], [2, 3]]
    reordered = [[1], [3, 2]]
    assert search.state(planned).key[3] == 1
    assert search.state(reordered).key[3] == 0

    result = search.evaluate(planned)

    assert result.visits == (planned if pricing_enabled else reordered)
    assert result.validation.complete


@pytest.mark.parametrize("pricing_enabled", [False, True])
def test_meal_move_keeps_its_order_if_reordering_would_lose_a_card_price(
    pricing_enabled: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CR-07 and CR-12: check pricing again after a shorter order of the moved visits."""
    d = late_lunch()
    d = replace(d, fees={**d.fees, 1: covered_fee(1, "0")})
    d = with_legs(d, {(2, 1): 25})
    r = replace(
        rules("5000"),
        admission_catalog=card_catalog("300", [1], **LAST_ENTRY_10) if pricing_enabled else None,
    )
    search = repair_module._Search(d, r, {1, 2, 3}, [], math.inf, time.monotonic)
    start = search.state([[1], [2, 3]])
    plain = search.state([[1, 2], [3]])
    reordered = search.state([[2, 1], [3]])
    assert plain.key[3] == reordered.key[3] == 0
    assert reordered.key[4] < plain.key[4]
    assert reordered.validation.complete is not pricing_enabled

    def proposed_move(state: Any, place: int) -> list[list[list[int]]]:
        return [plain.visits] if place == 2 else []

    monkeypatch.setattr(search, "_move_to_other_days", proposed_move)
    monkeypatch.setattr(search, "_reordered", lambda state: reordered)

    result = search._meals(start)

    assert result.visits == (plain.visits if pricing_enabled else reordered.visits)
    assert result.validation.complete
    assert result.key[3] == 0


def test_the_late_lunch_example_has_no_violation_but_a_meal_outside_its_window() -> None:
    """The starting point of CR-12: without the meal step the repair would not start at all."""
    route = repair_module.validate_route([[1], [2, 3]], late_lunch(), rules())

    assert route.violations == 0
    assert [(w.code, w.day) for w in route.warnings] == [(MEAL_OUTSIDE_WINDOW, 2)]


def test_a_meal_outside_its_window_moves_a_visit_to_a_day_with_room() -> None:
    """@SC-01 "A full day gives a visit to a day with room so that lunch is in its window"
    (CR-12): FR-40 puts fewer meals outside their windows before a shorter travel."""
    result = repair_route([[1], [2, 3]], late_lunch(), rules(), required=set(), candidates=[4])

    assert meals_outside(result) == 0
    assert result.validation.violations == 0
    assert 2 in result.visits_by_day[0]
    assert result.visits_by_day[1] == [3]
    assert places(result) == [1, 2, 3]  # no visit removed or replaced
    assert result.validation.route is not None
    assert result.validation.route.total_travel_minutes == 30  # longer than the 10 before


def test_the_meal_step_never_adds_a_violation() -> None:
    """Place 2 is open on Sundays only: on day 1 it would be closed, so it stays (CR-12)."""
    d = late_lunch(place_2=SUNDAY_ONLY)

    result = repair_route([[1], [2, 3]], d, rules(), required=set(), candidates=[4])

    assert result.validation.violations == 0
    assert result.visits_by_day == [[1], [2, 3]]
    assert meals_outside(result) == 1


def test_the_meal_step_never_removes_or_replaces_a_visit() -> None:
    """One day only: no move can help, and removing or replacing place 2 would. Both stay."""
    d = late_lunch(place_3=UNTIL_1440)

    result = repair_route([[2, 3]], d, rules(), required=set(), candidates=[1, 4])

    assert places(result) == [2, 3]
    assert meals_outside(result) == 1


def test_the_meal_step_keeps_the_required_places_scheduled() -> None:
    """A move for a meal may not leave a required place out of the timeline (CR-12)."""
    result = repair_route([[1], [2, 3]], late_lunch(), rules(), required={2, 3}, candidates=[])

    assert result.validation.route is not None
    planned = {s.place_id for day in result.validation.route.days for s in day.stops}
    assert {2, 3} <= planned
    assert meals_outside(result) == 0


def test_the_meal_step_ends_by_the_deadline() -> None:
    """BR-12, Q-77: after the deadline no move for a meal is checked."""
    ticks = count()

    result = repair_route(
        [[1], [2, 3]],
        late_lunch(),
        rules(),
        required=set(),
        candidates=[],
        deadline=1,
        clock=lambda: next(ticks),
    )

    assert result.visits_by_day == [[1], [2, 3]]
    assert meals_outside(result) == 1


def test_a_meal_move_never_trades_one_violation_for_another() -> None:
    """Review of #226: day 2 is 20 minutes over its load either way. Moving place 2 to day 1
    would bring lunch into its window but close place 2 (Sundays only): the overload would only
    be traded for a closed visit, so the move is not taken (CR-12)."""
    d = late_lunch(place_2=SUNDAY_ONLY)

    result = repair_route(
        [[1], [2, 3]], d, rules(load_limit=320), required={1, 2, 3}, candidates=[]
    )

    assert PLACE_CLOSED not in codes(result)
    assert result.visits_by_day == [[1], [2, 3]]
    assert DAY_OVERLOADED in codes(result)


def two_full_days(*, place_2: PlaceHours = OPEN) -> PlaceData:
    """`late_lunch` with a full day 1: places 1 and 4 take 310 of the 420 minutes, so place 2 (150
    minutes) fits there only instead of one of them."""
    d = late_lunch(place_2=place_2)
    return replace(d, visit_minutes={**d.visit_minutes, 4: 240})


@pytest.mark.parametrize("required", [set(), {1, 2, 3, 4}])
def test_two_full_days_exchange_a_visit_for_a_late_lunch(required: set[int]) -> None:
    """FR-39 (#185): no visit fits on day 1, but place 2 and place 1 can change days. All four
    places stay, and lunch after place 3 starts at 13:10 or before."""
    before = repair_module.validate_route([[1, 4], [2, 3]], two_full_days(), rules())
    assert before.violations == 0
    assert [(w.code, w.day) for w in before.warnings] == [(MEAL_OUTSIDE_WINDOW, 2)]

    result = repair_route(
        [[1, 4], [2, 3]], two_full_days(), rules(), required=required, candidates=[]
    )

    assert meals_outside(result) == 0
    assert result.validation.violations == 0
    assert [sorted(day) for day in result.visits_by_day] == [[2, 4], [1, 3]]


def test_an_exchange_for_a_meal_never_adds_a_violation() -> None:
    """Place 2 is open on Sundays only, so it cannot change to day 1 (FR-39, #185)."""
    d = two_full_days(place_2=SUNDAY_ONLY)

    result = repair_route([[1, 4], [2, 3]], d, rules(), required=set(), candidates=[])

    assert result.validation.violations == 0
    assert result.visits_by_day == [[1, 4], [2, 3]]
    assert meals_outside(result) == 1


@pytest.mark.parametrize("fixed", [{1}, {2}], ids=["comes", "goes"])
def test_an_exchange_for_a_meal_leaves_the_fixed_places_on_their_days(fixed: set[int]) -> None:
    """Review of #310: a visit marked as visited (FR-81) stays on its day, so the meal step does
    not exchange it. Only places 1 and 2 could change days here, so lunch stays late."""
    result = repair_route(
        [[1, 4], [2, 3]], two_full_days(), rules(), required=set(), candidates=[], fixed=fixed
    )

    assert result.validation.violations == 0
    assert [sorted(day) for day in result.visits_by_day] == [[1, 4], [2, 3]]
    assert meals_outside(result) == 1


def test_a_move_for_a_meal_leaves_a_fixed_place_on_its_day() -> None:
    """The same for a move: day 1 has room for place 2, but the traveler was there on day 2."""
    result = repair_route(
        [[1], [2, 3]], late_lunch(), rules(), required=set(), candidates=[], fixed={2}
    )

    assert result.validation.violations == 0
    assert [sorted(day) for day in result.visits_by_day] == [[1], [2, 3]]
    assert meals_outside(result) == 1


def test_a_move_for_a_meal_comes_before_an_exchange(monkeypatch: pytest.MonkeyPatch) -> None:
    """With room on day 1 one visit moves, as before; no exchange is tried (FR-39)."""

    def no_exchange(*_: Any) -> Any:
        raise AssertionError("an exchange was tried although a move helps")

    monkeypatch.setattr(repair_module._Search, "_exchange_with_other_days", no_exchange)

    result = repair_route([[1], [2, 3]], late_lunch(), rules(), required=set(), candidates=[])

    assert meals_outside(result) == 0


def test_a_late_meal_on_one_day_does_not_stop_the_reordering_of_the_others() -> None:
    """Review of #226 (FR-38, FR-40): day 1's shorter orders make lunch late, so day 1 keeps its
    order (50 minutes); day 2 is still reordered, from 60 minutes to 35."""
    pairs = {
        (2, 3): 10, (2, 6): 40, (3, 6): 5,
        (7, 8): 30, (8, 9): 30, (7, 9): 5,
    }  # fmt: skip
    ids = (2, 3, 6, 7, 8, 9)
    legs = {
        (a, b): leg(0 if a == b else pairs.get((min(a, b), max(a, b)), 60))
        for a in ids
        for b in ids
    }
    d = PlaceData(
        hours={p: UNTIL_1440 if p == 3 else OPEN for p in ids},
        fees=dict.fromkeys(ids, fee("0.00")),
        visit_minutes={2: 150, 3: 180, 6: 150, 7: 60, 8: 60, 9: 60},
        travel=TravelTimes(walking=legs, driving=legs),
    )

    result = repair_route(
        [[3, 2, 6], [7, 8, 9]], d, rules(load_limit=600), required=set(), candidates=[]
    )

    assert meals_outside(result) == 0
    assert result.visits_by_day[0] == [3, 2, 6]
    assert result.visits_by_day[1] != [7, 8, 9]
    assert travel_minutes(result) == 50 + 35  # day 2: 60 minutes before


def test_a_meal_move_whose_reordering_trades_violations_keeps_the_unreordered_move() -> None:
    """Re-review of #226 (CR-12): reordering day 2 after moving place 2 to day 1 would turn
    DAY_OVERLOADED into DAY_WINDOW_EXCEEDED (same count 1, shorter travel), so `_meals` must
    reject the reordering and keep the unreordered move instead."""
    short = {(5, 4), (4, 3), (5, 3), (1, 2), (2, 1), (4, 2)}
    ids = (1, 2, 3, 4, 5)
    legs = {(a, b): leg(0 if a == b else 10 if (a, b) in short else 50) for a in ids for b in ids}
    d = PlaceData(
        hours={
            1: OPEN,
            2: PlaceHours(
                "verified",
                "museum",
                (OpeningInterval(5, 0, 1440), OpeningInterval(6, 1080, 1225)),
            ),
            3: SUNDAY_ONLY,
            4: PlaceHours("verified", "museum", (OpeningInterval(6, 780, 1410),)),
            5: SUNDAY_ONLY,
        },
        fees=dict.fromkeys(ids, fee("0.00")),
        visit_minutes={1: 30, 2: 70, 3: 180, 4: 270, 5: 30},
        travel=TravelTimes(walking=legs, driving=legs),
    )

    result = repair_route(
        [[1], [5, 3, 4, 2]], d, rules(load_limit=520), required={1, 2, 3, 4, 5}, candidates=[]
    )

    assert DAY_WINDOW_EXCEEDED not in codes(result)
    assert DAY_OVERLOADED in codes(result)
    assert meals_outside(result) == 0
    assert result.visits_by_day == [[2, 1], [5, 3, 4]]
    assert places(result) == [1, 2, 3, 4, 5]


def test_a_joint_reorder_does_not_keep_a_day_whose_shorter_order_makes_a_meal_late() -> None:
    """Re-review of #226 (FR-38, FR-40): day 1's shorter order adds a late meal while day 2's
    shorter order removes one. Accepting both together leaves 1 late meal; trying the days one
    by one keeps day 1's order and reorders day 2, leaving 0 late meals."""
    pairs = {
        (2, 3): 10, (2, 6): 40, (3, 6): 5,
        (7, 8): 30, (8, 9): 30, (7, 9): 5,
    }  # fmt: skip
    ids = (2, 3, 6, 7, 8, 9)
    legs = {
        (a, b): leg(0 if a == b else pairs.get((min(a, b), max(a, b)), 60))
        for a in ids
        for b in ids
    }
    d = PlaceData(
        hours={
            p: UNTIL_1440
            if p == 3
            else PlaceHours(
                "verified", "museum", tuple(OpeningInterval(x, 540, 900) for x in range(7))
            )
            if p == 8
            else OPEN
            for p in ids
        },
        fees=dict.fromkeys(ids, fee("0.00")),
        visit_minutes={2: 150, 3: 180, 6: 150, 7: 150, 8: 180, 9: 60},
        travel=TravelTimes(walking=legs, driving=legs),
    )
    search = repair_module._Search(d, rules(load_limit=600), set(), [], math.inf, lambda: 0.0)
    plain = search.state([[3, 2, 6], [7, 8, 9]])
    assert plain.key[3] == 1  # day 2's lunch is late before reordering

    reordered = search._reordered(plain)

    assert reordered.key[3] == 0
    assert reordered.visits[0] == [3, 2, 6]
    assert reordered.visits[1] != [7, 8, 9]


def test_a_shorter_spare_with_a_late_meal_does_not_hide_a_valid_shorter_spare(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Re-review of #226 (FR-40): a spare candidate with shorter travel and a worse meal must not
    overwrite a slightly slower spare that keeps meals within their windows."""
    d = late_lunch()
    r = rules(load_limit=600)
    search = repair_module._Search(d, r, set(), [], math.inf, lambda: 0.0)
    base_state = search.state([[1], [2, 3]])
    start = repair_module._State([[1], [2, 3]], base_state.validation, (False, 0, 1, 0, 100))
    good_spare = repair_module._State([[1], [2, 3]], base_state.validation, (False, 0, 1, 0, 85))
    bad_meal = repair_module._State([[1], [2, 3]], base_state.validation, (False, 0, 1, 1, 80))

    kept_once = False

    def fake_step(self: Any, *args: Any, **kwargs: Any) -> None:
        nonlocal kept_once
        if not kept_once:
            kept_once = True
            self._keep([good_spare, bad_meal])
        return None

    monkeypatch.setattr(repair_module._Search, "_step", fake_step)
    monkeypatch.setattr(repair_module._Search, "_shrink", lambda *a, **kw: None)
    monkeypatch.setattr(repair_module._Search, "_reordered", lambda self, s: s)
    # Trigger the loop once (violations > 0) without running real neighbor search.
    fake_validation = repair_module.Validation(
        base_state.validation.route,
        [RouteWarning(code=DAY_OVERLOADED, day=1)],
        base_state.validation.total_try,
        True,
    )
    loop_start = repair_module._State(start.visits, fake_validation, start.key)

    result = search.repair(loop_start)

    assert result.key == (False, 0, 1, 0, 85)


def test_a_shorter_unpriced_spare_does_not_hide_a_valid_shorter_spare(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """FR-35 and FR-40: keep a priced spare even when an unpriced one has shorter travel."""
    d = data_with_legs(
        {(1, 2): 20, (1, 3): 10, (2, 3): 15, (2, 1): 1},
        fees={1: covered_fee(1, "0")},
    )
    r = replace(rules("1000"), admission_catalog=card_catalog("300", [1], **LAST_ENTRY_10))
    search = repair_module._Search(d, r, {1, 2, 3}, [], math.inf, time.monotonic)
    start = search.state([[1, 2, 3]])
    known = search.state([[1, 3, 2]])
    unknown = search.state([[2, 1, 3]])
    assert start.key[:4] == known.key[:4] == unknown.key[:4]
    assert unknown.key[4] < known.key[4] < start.key[4]
    assert known.validation.complete
    assert not unknown.validation.complete

    def collect_spares(*args: object, **kwargs: object) -> None:
        search._keep([known, unknown])

    monkeypatch.setattr(search, "_step", collect_spares)
    monkeypatch.setattr(search, "_shrink", lambda *args: None)
    monkeypatch.setattr(search, "_reordered", lambda state: state)

    assert search.repair(start) == known


def test_a_spare_with_a_hidden_excess_does_not_hide_one_with_a_visible_excess(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """FR-35 and FR-40: equal raw violation counts can rank differently against the same route."""
    d = data_with_legs(
        {(1, 2): 20, (2, 3): 20, (2, 4): 3, (1, 4): 10, (3, 4): 15},
        hours={2: SUNDAY_ONLY},
        fees={3: fee("500"), 4: covered_fee(4, None)},
    )
    r = replace(rules("2500"), admission_catalog=AdmissionCatalog())
    search = repair_module._Search(d, r, {1}, [], math.inf, time.monotonic)
    start = search.state([[1, 2, 3]])
    hidden = search.state([[1, 2, 4]])
    visible = search.state([[1, 4, 3]])
    assert hidden.key[:4] == visible.key[:4]
    assert hidden.key[4] < visible.key[4] < start.key[4]
    assert repair_module._violations(hidden) == {(PLACE_CLOSED, 2)}
    assert repair_module._violations(visible) == {(BUDGET_EXCEEDED, None)}

    def collect_spares(*args: object, **kwargs: object) -> None:
        search._keep([visible, hidden])

    monkeypatch.setattr(search, "_step", collect_spares)
    monkeypatch.setattr(search, "_shrink", lambda *args: None)
    monkeypatch.setattr(search, "_reordered", lambda state: state)

    assert search.repair(start) == visible


# --- An LLM correction never trades visits for a shorter way (review of #230) ---------------------


def test_a_correction_that_only_drops_visits_is_not_taken() -> None:
    """The budget cannot be met whatever the answer, so a thinner route only travels less."""
    d = data([1, 2, 3, 4], fees={1: fee("300.00"), 2: fee("300.00")})

    result = repair_route(
        [[1, 2]],
        d,
        rules(budget="2000.00"),
        required=set(),
        candidates=[3, 4],
        correct=lambda visits, warnings, seconds: [day[:1] for day in visits],
    )

    assert places(result) == [1, 2]
    assert result.llm_calls == 2


def test_a_shorter_correction_that_fixes_a_violation_is_taken(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When dropping a visit actually removes a budget violation, the correction is accepted."""
    # Skip deterministic moves so the initial budget violation reaches the LLM correction step.
    monkeypatch.setattr(repair_module._Search, "repair", lambda self, state: state)
    d = data([1, 2, 3, 4], fees={1: fee("100.00"), 2: fee("500.00")})

    result = repair_route(
        [[1, 2]],
        d,
        rules(budget="3000.00"),
        required=set(),
        candidates=[],
        correct=lambda visits, warnings, seconds: [day[:1] for day in visits],
    )

    assert places(result) == [1]
    assert result.validation.violations == 0
