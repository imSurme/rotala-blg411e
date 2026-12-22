"""Issue #189 (WBS-4.3): what the code computes for the route prompt from our data.

The entry budget, the visit minutes of a day and each candidate's fee and area. No raw field of
the visitor type or the accommodation (location, distance) and no score reaches the prompt
(NFR-15); the candidates' order still depends a little on the accommodation (PO 16 Dec, Q-94).
"""

import json
from dataclasses import replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest

from app.core.clock import ISTANBUL
from app.core.config import Settings
from app.generation.route_inputs import (
    TRAVEL_SHARE,
    day_visit_minutes,
    engine_fees,
    entry_budget_try,
    prompt_candidate,
    trip_preferences,
)
from app.llm.prompts import build_route_messages
from app.route_engine.admission_catalog import (
    MUSEUMPASS_VALIDITY,
    AdmissionCatalog,
    CardPolicy,
    Coverage,
    ValidityPolicy,
)
from app.route_engine.admissions import card_quote
from app.route_engine.costs import FeeRow, PlaceFees, day_plan_costs
from app.route_engine.load import daily_load_limit
from app.route_engine.timeline import TravelTimes, day_plan_times
from app.route_engine.validate import PlaceData, TripRules
from app.schemas.admission_pricing import (
    AdditionalCharge,
    CardPurchase,
    FeeQuote,
    SourceEvidence,
)
from app.schemas.candidate import CandidatePlace

SETTINGS = Settings(_env_file=None)


def plan(level: str) -> Any:
    return day_plan_costs(SETTINGS, level)  # type: ignore[arg-type]


# Entry budget: the budget minus the meal and transport estimates of all days (BR-11)


@pytest.mark.parametrize(
    ("level", "days", "budget", "expected"),
    [
        # economy: 350 + 500 meals + 200 transport = 1,050 a day
        pytest.param("economy", 3, "6000.00", 2850, id="economy-3-days-the-15-dec-trip"),
        pytest.param("economy", 1, "1050.00", 0, id="economy-exactly-the-estimates"),
        # mid_range: 800 + 1,200 + 500 = 2,500 a day
        pytest.param("mid_range", 1, "5000.00", 2500, id="mid-range-1-day"),
        pytest.param("mid_range", 3, "15000.00", 7500, id="mid-range-3-days"),
        # high: 1,800 + 3,000 + 1,000 = 5,800 a day
        pytest.param("high", 7, "50000.00", 9400, id="high-7-days"),
        pytest.param("high", 2, "20000.00", 8400, id="high-2-days"),
    ],
)
def test_entry_budget_is_what_the_meals_and_transport_leave(
    level: str, days: int, budget: str, expected: int
) -> None:
    assert entry_budget_try(Decimal(budget), plan(level), days) == expected


@pytest.mark.parametrize("level", ["economy", "mid_range", "high"])
def test_entry_budget_is_never_below_zero(level: str) -> None:
    # BR-05: a budget below the estimates is allowed (the route gets BUDGET_BELOW_ESTIMATES).
    assert entry_budget_try(Decimal("1000.00"), plan(level), 7) == 0


def test_entry_budget_is_rounded_down_to_whole_lira() -> None:
    assert entry_budget_try(Decimal("6000.99"), plan("economy"), 3) == 2850


# Visit minutes of a day: the pace's daily load minus an allowance for travel (BR-11, FR-36)


@pytest.mark.parametrize(
    ("pace", "expected"),
    [("relaxed", 240), ("normal", 335), ("intensive", 380)],
)
def test_day_visit_minutes_leave_room_for_travel(pace: str, expected: int) -> None:
    load = daily_load_limit(SETTINGS, pace)  # type: ignore[arg-type]

    minutes = day_visit_minutes(load)

    assert minutes == expected
    assert minutes <= load * (1 - TRAVEL_SHARE)
    assert minutes % 5 == 0


def test_day_visit_minutes_are_at_least_five() -> None:
    assert day_visit_minutes(1) == 5


# Candidates: fee for the traveler and area, nothing else from the candidate data


def candidate_place(**overrides: Any) -> CandidatePlace:
    data: dict[str, Any] = {
        "id": 744,
        "name": "Topkapı Sarayı",
        "name_en": "Topkapı Palace",
        "category_code": "palace",
        "extra_categories": ["museum"],
        "district": "Fatih",
        "closed_weekdays": ["Tuesday"],
        "lat": 41.0128,
        "lon": 28.9840,
        "visit_minutes": 120,
        "estimated_fee_try": Decimal("2750.00"),
        "fee_status": "verified",
        "hours_status": "verified",
        "popularity_score": 0.83,
        "distance_meters": 1234.5,
        "score": 0.8,
    }
    data.update(overrides)
    return CandidatePlace(**data)


def test_prompt_candidate_gets_the_fee_and_the_area() -> None:
    c = prompt_candidate(candidate_place())

    assert c.place_id == 744
    assert c.fee_try == 2750
    assert c.area == "Historic Peninsula"
    assert c.closed_weekdays == ["Tuesday"]
    assert c.main_category == "palace"


@pytest.mark.parametrize(
    ("fee", "expected"),
    [
        pytest.param(Decimal("0.00"), 0, id="free"),
        pytest.param(None, None, id="unknown"),
        pytest.param(Decimal("1140.01"), 1141, id="rounded-up"),
        pytest.param(Decimal("250.00"), 250, id="whole"),
    ],
)
def test_prompt_candidate_fee_is_whole_lira_rounded_up(
    fee: Decimal | None, expected: int | None
) -> None:
    # Rounded up, so the fees the LLM adds up are never below the real ones (BR-01).
    assert prompt_candidate(candidate_place(estimated_fee_try=fee)).fee_try == expected


def test_prompt_candidate_area_follows_the_location_not_the_district() -> None:
    # Yoros Castle is on the Asian shore, though our district says Sarıyer.
    c = prompt_candidate(candidate_place(district="Sarıyer", lat=41.1785, lon=29.0948))

    assert c.district == "Sarıyer"
    assert c.area == "Asian Bosphorus"


# Trip preferences from the trip's rules


def rules(**overrides: Any) -> TripRules:
    data: dict[str, Any] = {
        "start_date": date(2026, 12, 21),
        "visitor_type": "citizen",
        "budget_try": Decimal("6000.00"),
        "plan": plan("economy"),
        "eur_try_rate": Decimal("38.00"),
        "load_limit": daily_load_limit(SETTINGS, "intensive"),
        "times": day_plan_times(SETTINGS),
    }
    data.update(overrides)
    return TripRules(**data)


def test_trip_preferences_take_the_budgets_from_the_rules() -> None:
    trip = trip_preferences(
        day_count=3,
        interests=["museum", "palace", "historic"],
        pace="intensive",
        budget_level="economy",
        rules=rules(),
    )

    assert trip.start_date == date(2026, 12, 21)
    assert trip.entry_budget_try == 2850
    assert trip.day_visit_minutes == 380
    assert trip.required_ids == frozenset()


def test_trip_preferences_keep_the_required_places() -> None:
    trip = trip_preferences(
        day_count=1,
        interests=["museum"],
        pace="normal",
        budget_level="economy",
        rules=rules(),
        required_ids=frozenset({744}),
    )

    assert trip.required_ids == frozenset({744})


# NFR-15 (Q-94's privacy boundary, PO 16 Dec): no raw field of the visitor type or the
# accommodation (location, distance) and no score reaches the prompt


def test_visitor_type_location_and_distance_never_reach_the_prompt() -> None:
    trip = trip_preferences(
        day_count=1,
        interests=["palace"],
        pace="normal",
        budget_level="economy",
        rules=rules(visitor_type="citizen"),
    )
    place = candidate_place(distance_meters=1234.5, popularity_score=0.83, score=0.8)

    messages = build_route_messages(trip, [prompt_candidate(place)])
    sent = json.dumps(messages, ensure_ascii=False)

    for fragment in (
        "citizen",
        "foreign",
        "visitor",
        "1234",
        "distance",
        "41.0128",
        "28.984",
        "0.83",
        "accommodation",
        "hotel",
    ):
        assert fragment not in sent.lower(), fragment
    [sent_candidate] = json.loads(messages[1]["content"])["candidates"]
    assert set(sent_candidate) == {
        "id",
        "name",
        "name_en",
        "category",
        "extra_categories",
        "district",
        "area",
        "visit_minutes",
        "fee_try",
    }


# The fees the route engine checks (engine_fees) and a prompt candidate built from them (Deniz's
# review of #194: until now only covered by the PostGIS tests of the regeneration)


def place_data(fees: dict[int, PlaceFees]) -> PlaceData:
    return PlaceData(hours={}, fees=fees, visit_minutes={}, travel=TravelTimes({}, {}, {}, {}))


def test_engine_fees_follow_the_route_engine_fee_lookup() -> None:
    fees = engine_fees(
        place_data(
            {
                1: PlaceFees(  # the visitor type's row wins over the standard one (BR-01)
                    (
                        FeeRow("standard", Decimal("2750.00"), "TRY"),
                        FeeRow("citizen", Decimal("500.00"), "TRY"),
                    ),
                    None,
                ),
                2: PlaceFees((FeeRow("standard", Decimal("30.00"), "EUR"),), None),  # x rate
                3: PlaceFees((), Decimal("0.00"), "default"),  # category default: free
                4: PlaceFees((), Decimal("0.00"), "unknown"),  # unknown never takes the default
                5: PlaceFees((), None, "default"),  # CR-14 gateless monument: free (0.00)
                6: PlaceFees((), None, "unknown"),  # no default and unknown: None
            }
        ),
        rules(visitor_type="citizen", eur_try_rate=Decimal("38.00")),
    )

    assert fees == {
        1: Decimal("500.00"),
        2: Decimal("1140.00"),
        3: Decimal("0.00"),
        4: None,
        5: Decimal("0.00"),
        6: None,
    }


def test_engine_fees_of_a_foreign_visitor_use_the_standard_row() -> None:
    fees = engine_fees(
        place_data({1: PlaceFees((FeeRow("standard", Decimal("2750.00"), "TRY"),), None)}),
        rules(visitor_type="foreign"),
    )

    assert fees == {1: Decimal("2750.00")}


# With the museum cards on, a covered place costs the LLM at most the card's price (#176, CR-07)

SOURCE = SourceEvidence(source_url="https://example.test/card", checked_at=date(2026, 12, 22))


def ticket(amount: str, place: int, currency: str = "TRY", **overrides: Any) -> PlaceFees:
    row = FeeRow(
        "standard",
        Decimal(amount),
        currency,
        source_url=SOURCE.source_url,
        checked_at=SOURCE.checked_at,
    )
    return PlaceFees((row,), None, identity=("way", place), **overrides)


def card_catalog(coverage: dict[int, Coverage], *, amount: str | None = "300") -> AdmissionCatalog:
    return AdmissionCatalog(
        cards={
            "citizen": CardPolicy(
                "fixture",
                None if amount is None else Decimal(amount),
                "TRY",
                SOURCE,
                ValidityPolicy("calendar_days", 365),
                {("way", place): rule for place, rule in coverage.items()},
            )
        }
    )


FULL = Coverage(source=SOURCE)


def test_engine_fees_cap_a_covered_place_at_the_card_price() -> None:
    fees = engine_fees(
        place_data(
            {
                1: ticket("2250", 1),  # dearer than the card
                2: ticket("200", 2),  # cheaper than the card: its own ticket
                3: ticket("500", 3),  # not in the card's list
                4: PlaceFees((), None, "unknown", identity=("way", 4)),  # unknown stays unknown
                5: ticket("0", 5),  # free stays free
                6: ticket("900", 6),  # card-only place
            }
        ),
        rules(
            visitor_type="citizen",
            admission_catalog=card_catalog(
                {1: FULL, 2: FULL, 4: FULL, 5: FULL, 6: Coverage("mandatory", source=SOURCE)}
            ),
        ),
    )

    assert fees == {
        1: Decimal("300.00"),
        2: Decimal("200.00"),
        3: Decimal("500.00"),
        4: None,
        5: Decimal("0.00"),
        6: Decimal("300.00"),
    }


@pytest.mark.parametrize(
    "rule",
    [
        pytest.param(Coverage("excluded", source=SOURCE), id="excluded"),
        pytest.param(Coverage("unresolved", source=SOURCE), id="unresolved"),
        pytest.param(Coverage("partial", source=SOURCE), id="partial-leaves-a-ticket-to-pay"),
        pytest.param(Coverage("full"), id="no-source"),
    ],
)
def test_engine_fees_keep_the_ticket_without_confirmed_full_coverage(rule: Coverage) -> None:
    fees = engine_fees(
        place_data({1: ticket("2250", 1), 2: ticket("200", 2), 3: ticket("400", 3)}),
        rules(
            visitor_type="citizen",
            admission_catalog=card_catalog({1: rule, 2: FULL, 3: FULL}),
        ),
    )

    assert fees == {1: Decimal("2250.00"), 2: Decimal("200.00"), 3: Decimal("300.00")}


def test_engine_fees_keep_the_ticket_when_the_card_cannot_be_compared() -> None:
    """The engine compares a card only with two covered visits (FR-70), so one is not capped."""
    data = place_data({1: ticket("2250", 1), 2: ticket("200", 2), 3: ticket("0", 3)})

    for coverage in ({1: FULL}, {1: FULL, 3: FULL}):  # a free place does not count (FR-70)
        fees = engine_fees(
            data, rules(visitor_type="citizen", admission_catalog=card_catalog(coverage))
        )
        assert fees[1] == Decimal("2250.00")


def test_engine_fees_cap_a_card_only_place_without_a_second_museum() -> None:
    fees = engine_fees(
        place_data({1: ticket("900", 1), 2: ticket("400", 2)}),
        rules(
            visitor_type="citizen",
            admission_catalog=card_catalog({1: Coverage("mandatory", source=SOURCE)}),
        ),
    )

    assert fees == {1: Decimal("300.00"), 2: Decimal("400.00")}


@pytest.mark.parametrize(
    "row",
    [
        pytest.param(FeeRow("standard", Decimal("2250"), "TRY"), id="unverified"),
        pytest.param(FeeRow("standard", Decimal("2250"), "TRY", is_synthetic=True), id="synthetic"),
    ],
)
def test_engine_fees_keep_a_ticket_price_that_is_not_verified(row: FeeRow) -> None:
    """The engine compares verified tickets only (FR-70), so it would not buy the card for it."""
    fees = engine_fees(
        place_data({1: PlaceFees((row,), None, identity=("way", 1)), 2: ticket("400", 2)}),
        rules(visitor_type="citizen", admission_catalog=card_catalog({1: FULL, 2: FULL})),
    )

    assert fees == {1: Decimal("2250.00"), 2: Decimal("300.00")}


def test_engine_fees_use_the_price_of_the_card_the_route_already_has() -> None:
    catalog = card_catalog({1: FULL, 2: FULL})
    old = card_quote(
        replace(catalog.cards["citizen"], amount=Decimal("250")), "citizen", None, Decimal("38.00")
    )
    assert old is not None
    start = datetime(2026, 12, 21, 10, tzinfo=ISTANBUL)
    purchase = CardPurchase(
        quote=old,
        valid_from=start,
        valid_until=start + timedelta(days=365),
        inclusive_end=False,
        charge_day=1,
        covered_place_ids=(1, 2),
    )
    fees = engine_fees(
        place_data({1: ticket("2250", 1), 2: ticket("200", 2)}),
        rules(visitor_type="citizen", admission_catalog=catalog, previous_purchase=purchase),
    )

    assert fees == {1: Decimal("250.00"), 2: Decimal("200.00")}


@pytest.mark.parametrize(("fee", "cistern"), [("500.00", "300.00"), ("110.00", "2250.00")])
@pytest.mark.parametrize(
    ("listed", "kept"),
    [
        pytest.param(True, None, id="in-the-catalog"),
        pytest.param(False, "boat", id="only-on-the-kept-visit"),
        pytest.param(True, "none", id="listed-after-the-visit-was-planned"),
    ],
)
def test_engine_fees_keep_the_ticket_of_a_place_with_a_separate_charge(
    fee: str, cistern: str, listed: bool, kept: str | None
) -> None:
    """The card does not pay the boat to Maiden's Tower, so its price is not all there is to pay.

    The tower still counts as the second museum, unless the boat is its whole fee.
    """
    boat = AdditionalCharge(
        code="boat_transfer",
        quote=FeeQuote(
            amount=Decimal("110"),
            currency="TRY",
            amount_try=Decimal("110"),
            status="verified",
            source=SOURCE,
        ),
        included_in_original_fee=True,
    )
    tower = ticket(fee, 2, retained_additional={"boat": (boat,), "none": ()}.get(kept or ""))
    fees = engine_fees(
        place_data({1: ticket("2250", 1), 2: tower}),
        rules(
            visitor_type="citizen",
            admission_catalog=replace(
                card_catalog({1: FULL, 2: FULL}),
                additional_charges={"citizen": {("way", 2): (boat,)}} if listed else {},
            ),
        ),
    )

    assert fees == {1: Decimal(cistern), 2: Decimal(fee)}


@pytest.mark.parametrize(
    ("visitor_type", "catalog"),
    [
        pytest.param("citizen", None, id="cards-off"),
        pytest.param("citizen", AdmissionCatalog(), id="no-card"),
        pytest.param("citizen", card_catalog({1: FULL, 2: FULL}, amount=None), id="no-price"),
        pytest.param("foreign", card_catalog({1: FULL, 2: FULL}), id="other-visitor-type"),
    ],
)
def test_engine_fees_are_the_tickets_without_a_priced_card(
    visitor_type: str, catalog: AdmissionCatalog | None
) -> None:
    fees = engine_fees(
        place_data({1: ticket("2250", 1), 2: ticket("400", 2)}),
        rules(visitor_type=visitor_type, admission_catalog=catalog),
    )

    assert fees == {1: Decimal("2250.00"), 2: Decimal("400.00")}


def test_engine_fees_convert_a_card_priced_in_euro() -> None:
    card = CardPolicy(
        "museum_pass_istanbul",
        Decimal("105"),
        "EUR",
        SOURCE,
        MUSEUMPASS_VALIDITY,
        {("way", 1): FULL, ("way", 2): FULL},
    )
    fees = engine_fees(
        place_data({1: ticket("150", 1, "EUR"), 2: ticket("30", 2, "EUR")}),
        rules(
            visitor_type="foreign",
            eur_try_rate=Decimal("40.00"),
            admission_catalog=AdmissionCatalog(cards={"foreign": card}),
        ),
    )

    assert fees == {1: Decimal("4200.00"), 2: Decimal("1200.00")}


@pytest.mark.parametrize(
    ("fee", "expected"),
    [
        pytest.param(Decimal("500.00"), 500, id="engine-fee-wins"),
        pytest.param(Decimal("0.00"), 0, id="free"),  # a planned 0 is free, not unknown
        pytest.param(None, None, id="unknown-not-the-estimate"),
        pytest.param(Decimal("1140.01"), 1141, id="rounded-up"),
    ],
)
def test_prompt_candidate_takes_the_fee_from_the_given_fees(
    fee: Decimal | None, expected: int | None
) -> None:
    # The candidate's own estimate is 2,750 TL; the given fee replaces it, also when it is None.
    c = prompt_candidate(candidate_place(), {744: fee})

    assert c.fee_try == expected


def test_prompt_candidate_missing_from_the_fees_keeps_its_estimate() -> None:
    assert prompt_candidate(candidate_place(), {1: Decimal("0.00")}).fee_try == 2750
    assert prompt_candidate(candidate_place(), {}).fee_try == 2750
