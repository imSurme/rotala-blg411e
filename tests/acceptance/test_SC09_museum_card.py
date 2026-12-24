"""Acceptance tests: the @SC-09 scenarios of tests/acceptance/features/optional_extensions.feature.

Covered here (WBS-14.1, #176; CR-07, #231): the museum card, card-only museums and the palace
tickets of #167 (FR-70, FR-35). The whole route is validated with the scenario's own card and
tickets; `test_admission_catalog.py` checks the real prices. The meal and transport estimates are 0,
so the route's total is what the traveler pays for admissions. What "Elena sees" is checked in the
stored calculation, whose code and amounts the route page shows; the page's texts are the frontend's
(`cardLine.test.tsx`).
"""

from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal

import pytest

from app.route_engine.admission_catalog import (
    MUSEUMPASS_VALIDITY,
    MUZEKART_VALIDITY,
    SHARED_TICKETS,
    AdmissionCatalog,
    CardPolicy,
    Coverage,
    OsmIdentity,
    ValidityPolicy,
)
from app.route_engine.costs import DayPlanCosts, FeeRow, PlaceFees
from app.route_engine.distance import TravelEstimate
from app.route_engine.hours import OpeningInterval, PlaceHours
from app.route_engine.timeline import TravelTimes
from app.route_engine.validate import PlaceData, TripRules, Validation, validate_route
from app.route_engine.warning_codes import BUDGET_INCOMPLETE, FEE_UNKNOWN
from app.schemas.admission_pricing import (
    AdmissionPricingV1,
    PricingExplanation,
    SourceEvidence,
    VisitorType,
)

SUNDAY = date(2026, 12, 20)
SOURCE = SourceEvidence(source_url="https://example.test/prices", checked_at=SUNDAY)
D, E, F, G, H, J = range(1, 7)  # "Museum D" to "Museum J"
DOLMABAHCE, PAINTING_MUSEUM, BEYLERBEYI, TOPKAPI, HAGIA_IRENE = range(11, 16)
FREE_PLACE = 20  # and the ids after it
# The palaces and their second museums as the palace tickets of #167 name them.
IDENTITIES: dict[int, OsmIdentity] = {
    DOLMABAHCE: ("way", 24826707),
    PAINTING_MUSEUM: ("way", 175523076),
    TOPKAPI: ("way", 335415778),
    HAGIA_IRENE: ("relation", 4742554),
}


def identity(place: int) -> OsmIdentity:
    return IDENTITIES.get(place, ("node", place))


def catalog(visitor_type: VisitorType, card: CardPolicy | None = None) -> AdmissionCatalog:
    return AdmissionCatalog(SHARED_TICKETS, {visitor_type: card} if card else {})


def museumpass(price: str, covers: Sequence[int]) -> CardPolicy:
    return CardPolicy(
        "museum_pass_istanbul",
        Decimal(price),
        "TRY",
        SOURCE,
        MUSEUMPASS_VALIDITY,
        {identity(place): Coverage(source=SOURCE) for place in covers},
    )


def muzekart(
    price: str | None, covers: Sequence[int] = (), *, card_only: Sequence[int] = ()
) -> CardPolicy:
    """A MüzeKart that is optional for `covers` and the only way into `card_only`."""
    return CardPolicy(
        "muze_kart",
        None if price is None else Decimal(price),
        "TRY",
        SOURCE,
        MUZEKART_VALIDITY,
        {identity(place): Coverage(source=SOURCE) for place in covers}
        | {identity(place): Coverage("mandatory", source=SOURCE) for place in card_only},
    )


def validated(
    days: Sequence[Sequence[int]],
    tickets: Mapping[int, str],
    visitor_type: VisitorType,
    admissions: AdmissionCatalog,
    *,
    opens_at: Mapping[int, int] | None = None,
) -> tuple[Validation, AdmissionPricingV1]:
    """The checked route and its calculation. A place without a ticket in `tickets` has only an
    estimated fee of 100 TL, as the card-only museums in the place data."""
    places = [place for day in days for place in day]
    fees = {
        place: PlaceFees(
            (
                FeeRow(visitor_type, Decimal(tickets[place]), "TRY", False, SOURCE.source_url)
                if place in tickets
                else FeeRow(visitor_type, Decimal("100"), "TRY", is_synthetic=True),
            ),
            None,
            "verified" if place in tickets else "synthetic",
            identity=identity(place),
        )
        for place in places
    }
    hours = {
        place: PlaceHours(
            "verified",
            "museum",
            tuple(OpeningInterval(day, (opens_at or {}).get(place, 0), 1440) for day in range(7)),
        )
        for place in places
    }
    legs = {(a, b): TravelEstimate(60, 50, "ors") for a in places for b in places}
    result = validate_route(
        days,
        PlaceData(hours, fees, dict.fromkeys(places, 45), TravelTimes(legs, legs)),
        TripRules(
            SUNDAY,
            visitor_type,
            Decimal("100000"),
            DayPlanCosts(Decimal(0), Decimal(0), Decimal(0)),
            Decimal(40),
            480,
            admission_catalog=admissions,
        ),
    )
    assert result.route is not None
    assert result.route.admission_pricing is not None
    return result, result.route.admission_pricing


def paid(pricing: AdmissionPricingV1) -> dict[int, Decimal | None]:
    """What the traveler pays at each visit, without the card itself (None = unknown)."""
    return {visit.place_id: visit.effective_admission_try for visit in pricing.visits}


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


@pytest.mark.parametrize(
    ("first", "second", "total"), [("900", "800", 1700), ("1200", "800", 2000)]
)
def test_SC09_single_tickets_are_kept_when_the_card_is_not_cheaper(
    first: str, second: str, total: int
) -> None:
    # Given a museum card costs 2000 TL and covers "Museum D" and "Museum E"
    card = museumpass("2000", [D, E])

    # When Elena's route with both, at <first> and <second> TL, is validated
    result, pricing = validated(
        [[D, E]], {D: first, E: second}, "foreign", catalog("foreign", card)
    )

    # Then the budget uses the single tickets, <total> TL together, and no card
    assert result.total_try == total
    assert pricing.purchase is None
    assert paid(pricing) == {D: Decimal(first), E: Decimal(second)}
    # And Elena sees both prices and no saving
    assert pricing.explanation == PricingExplanation(
        code="single_tickets",
        card_code="museum_pass_istanbul",
        card_price_try=Decimal("2000"),
        verified_single_tickets_try=Decimal(total),
        verified_card_option_try=Decimal("2000"),
        verified_saving_try=None,
    )


@pytest.mark.parametrize(
    ("ticket", "cost", "saving"), [("2250", 300, 1950), ("300", 300, None), ("200", 200, None)]
)
def test_SC09_a_card_for_one_covered_museum_is_used_only_when_it_is_cheaper(
    ticket: str, cost: int, saving: int | None
) -> None:
    # Given the MüzeKart costs 300 TL and covers "Museum G"
    card = muzekart("300", [G])

    # When Caner's route with "Museum G", at <ticket> TL, and an uncovered place is validated
    result, pricing = validated(
        [[G, FREE_PLACE]], {G: ticket, FREE_PLACE: "0"}, "citizen", catalog("citizen", card)
    )

    # Then the budget uses <option> at <cost> TL
    assert result.total_try == cost
    assert (pricing.purchase is not None) is (saving is not None)
    # And Caner sees the saving, or no comparison at all
    if saving is None:
        assert (pricing.comparison, pricing.explanation) == (None, None)
    else:
        assert pricing.explanation is not None
        assert pricing.explanation.code == "card_cheaper"
        assert pricing.explanation.verified_saving_try == saving


def test_SC09_a_museum_that_opens_only_with_the_muzekart_adds_one_card() -> None:
    # Given the MüzeKart costs 300 TL and covers "Museum G", "Museum H" and "Museum J"
    # And "Museum G" and "Museum H" sell no single ticket to Turkish citizens
    card = muzekart("300", [J], card_only=[G, H])

    # When Caner's route with all three, "Museum J" at 200 TL, is validated
    result, pricing = validated([[G, H, J]], {J: "200"}, "citizen", catalog("citizen", card))

    # Then the budget uses the MüzeKart once, at 300 TL, for all three visits
    assert result.total_try == 300
    assert result.complete
    assert paid(pricing) == {G: 0, H: 0, J: 0}
    # And Caner sees that a part of his route needs the card, without a saving
    assert pricing.explanation == PricingExplanation(
        code="mandatory_card", card_code="muze_kart", card_price_try=Decimal("300")
    )


def test_SC09_a_palace_ticket_pays_for_its_second_museum_before_the_card_is_compared() -> None:
    # Given the ticket of "Dolmabahçe Palace" also pays for the "Painting Museum" (#167)
    # And the MüzeKart costs 300 TL and covers the "Painting Museum" and "Beylerbeyi Palace"
    card = muzekart("300", [PAINTING_MUSEUM, BEYLERBEYI])

    # When Caner's route with all three, at 250, 200 and 200 TL, is validated
    result, pricing = validated(
        [[DOLMABAHCE, PAINTING_MUSEUM, BEYLERBEYI]],
        {DOLMABAHCE: "250", PAINTING_MUSEUM: "200", BEYLERBEYI: "200"},
        "citizen",
        catalog("citizen", card),
    )

    # Then the budget uses the single tickets of the two palaces, 450 TL together, and no card
    assert result.total_try == 450
    assert pricing.purchase is None
    assert paid(pricing) == {DOLMABAHCE: 250, PAINTING_MUSEUM: 0, BEYLERBEYI: 200}
    # And Caner sees that the "Painting Museum" is included in the ticket of "Dolmabahçe Palace"
    painting_museum = pricing.visits[1]
    assert painting_museum.admission == "shared_ticket"
    assert painting_museum.shared_ticket_parent_place_id == DOLMABAHCE


@pytest.mark.parametrize(("day", "cost"), [(1, 2750), (2, 3800)])
def test_SC09_the_ticket_of_topkapi_palace_pays_for_hagia_irene_on_the_same_day_only(
    day: int, cost: int
) -> None:
    # Given Elena's route visits "Topkapı Palace" on day 1 and "Hagia Irene" on day <day>
    # And their single tickets cost 2750 and 1050 TL for a foreign visitor
    days = [[TOPKAPI, HAGIA_IRENE]] if day == 1 else [[TOPKAPI], [HAGIA_IRENE]]

    # When the route is validated
    result, _ = validated(
        days, {TOPKAPI: "2750", HAGIA_IRENE: "1050"}, "foreign", catalog("foreign")
    )

    # Then the admissions in the budget are <cost> TL
    assert result.total_try == cost


@pytest.mark.parametrize(
    ("price", "opens_at"), [("300", 19 * 60), (None, 0)], ids=["at 19:00", "no official price"]
)
def test_SC09_a_card_only_visit_without_a_price_makes_the_total_a_lower_bound(
    price: str | None, opens_at: int
) -> None:
    # Given "Museum G" opens for Turkish citizens only with the MüzeKart
    # And the visit starts at 19:00, or the MüzeKart has no official price
    card = muzekart(price, card_only=[G])

    # When Caner's route is validated
    result, pricing = validated(
        [[G]], {}, "citizen", catalog("citizen", card), opens_at={G: opens_at}
    )

    # Then the admission of "Museum G" is unknown and the budget has no MüzeKart
    assert paid(pricing) == {G: None}
    assert pricing.purchase is None
    assert result.total_try == 0
    # And Caner sees "at least" before the total and that the cost of this visit is not known
    assert not result.complete
    assert {FEE_UNKNOWN, BUDGET_INCOMPLETE} <= {warning.code for warning in result.warnings}
    assert pricing.explanation == PricingExplanation(
        code="mandatory_card_unpriced", card_code="muze_kart"
    )


def test_SC09_a_late_card_only_visit_does_not_hide_the_comparison_of_the_other_museums() -> None:
    # Given the MüzeKart costs 300 TL and covers "Museum G", "Museum H" and "Museum J"
    # And "Museum G" opens for Turkish citizens only with the MüzeKart
    card = muzekart("300", [H, J], card_only=[G])

    # When Caner's route with "Museum H" and "Museum J" by day, at 1100 and 1000 TL, and
    # "Museum G" at 19:00 is validated
    result, pricing = validated(
        [[H, J, G]],
        {H: "1100", J: "1000"},
        "citizen",
        catalog("citizen", card),
        opens_at={G: 19 * 60},
    )

    # Then the budget uses the MüzeKart at 300 TL for "Museum H" and "Museum J"
    assert result.total_try == 300
    assert paid(pricing) == {H: 0, J: 0, G: None}
    # And Caner sees that the card saves him 1800 TL, and "at least" before the total
    assert pricing.explanation is not None
    assert pricing.explanation.code == "card_cheaper"
    assert pricing.explanation.verified_saving_try == 1800
    assert not result.complete


def test_SC09_the_museumpass_starts_on_its_best_day_on_a_seven_day_trip() -> None:
    # Given the MuseumPass İstanbul costs 2000 TL, is valid for 5 calendar days and covers
    # "Museum D", "Museum E" and "Museum F"
    card = museumpass("2000", [D, E, F])
    # And Elena visits "Museum D" on day 1, "Museum E" and "Museum F" on day 7 and free places
    # on the other days, with single tickets of 100, 1500 and 1200 TL
    free = [FREE_PLACE + day for day in range(2, 7)]
    tickets = {D: "100", E: "1500", F: "1200"} | dict.fromkeys(free, "0")

    # When the route is validated
    result, pricing = validated(
        [[D], *([place] for place in free), [E, F]], tickets, "foreign", catalog("foreign", card)
    )

    # Then the budget uses the single ticket of "Museum D" and the card, 2100 TL together
    assert result.total_try == 2100
    assert {place: paid(pricing)[place] for place in (D, E, F)} == {D: 100, E: 0, F: 0}
    # And Elena sees that she buys the card on day 7
    assert pricing.purchase is not None
    assert pricing.purchase.charge_day == 7
