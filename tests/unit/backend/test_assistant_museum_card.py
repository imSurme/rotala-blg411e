"""The museum card figures the assistant sees (CR-07 #231, R16 #176; FR-70, NFR-27).

The figures come from the engine's own result for the route (`price_admissions` with the production
catalog), so the chat and the route page name the same amounts. Expected amounts are written out.
"""

from dataclasses import replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest

from app.core.clock import ISTANBUL
from app.route_engine.admission_catalog import PRODUCTION_CATALOG, OsmIdentity
from app.route_engine.admissions import AdmissionVisit, price_admissions
from app.schemas.admission_pricing import AdmissionPricingV1, FeeQuote, SourceEvidence
from app.text_edits.museum_card import (
    CARD_NAMES,
    CARDS_NOT_CALCULATED,
    MUSEUM_CARD_RULE,
    NO_MUSEUM_CARD_PRICES,
    museum_card_context,
)

D = Decimal
START = date(2026, 12, 20)
SOURCE = SourceEvidence(source_url="https://example.test/tickets", checked_at=START)

TOPKAPI: OsmIdentity = ("way", 335415778)
HAGIA_IRENE: OsmIdentity = ("relation", 4742554)
DOLMABAHCE: OsmIdentity = ("way", 24826707)
GALATA_TOWER: OsmIdentity = ("way", 23236783)
ARCHAEOLOGY: OsmIdentity = ("way", 335374188)
ISLAMIC_ARTS: OsmIdentity = ("node", 5113500256)
MAIDENS_TOWER: OsmIdentity = ("relation", 4429796)
CISTERN: OsmIdentity = ("way", 1184924695)


def visit(
    place_id: int,
    identity: OsmIdentity,
    fee: str,
    *,
    day: int = 1,
    minute: int = 600,
    verified: bool = True,
) -> AdmissionVisit:
    quote = FeeQuote(
        amount_try=D(fee),
        status="verified" if verified else "synthetic",
        source=SOURCE if verified else None,
    )
    arrival = datetime.combine(START, datetime.min.time(), ISTANBUL) + timedelta(
        days=day - 1, minutes=minute
    )
    return AdmissionVisit(place_id, identity, day, arrival, quote, position=place_id)


def price(
    visitor_type: Any, *visits: AdmissionVisit, days: int = 1, rate: str = "40"
) -> AdmissionPricingV1:
    extras = PRODUCTION_CATALOG.additional_charges[visitor_type]
    return price_admissions(
        [
            replace(v, additional_charges=extras.get(v.identity, ()))  # type: ignore[arg-type]
            for v in visits
        ],
        visitor_type=visitor_type,
        catalog=PRODUCTION_CATALOG,
        previous_purchase=None,
        eur_try_rate=D(rate),
        transport_per_day_try=dict.fromkeys(range(1, days + 1), D("200")),
    )


def figures(pricing: AdmissionPricingV1) -> dict[str, Any]:
    """What reaches the prompt, without the rule that comes with every set of figures."""
    context = museum_card_context(pricing, enabled=True)
    assert not isinstance(context, str)
    data = context.model_dump(exclude_none=True)
    assert data.pop("rule") == MUSEUM_CARD_RULE
    return data


def test_a_cheaper_card_comes_with_both_sums_and_the_saving() -> None:
    assert figures(price("citizen", visit(1, CISTERN, "2250"))) == {
        "result": "the card is cheaper, so route.total_cost_try includes the card once",
        "card": "MüzeKart",
        "card_price_try": 300,
        "single_tickets_try": 2250,
        "with_card_try": 300,
        "saving_try": 1950,
        "compared_ids": [1],
        "buy_on_day": 1,
        "valid_on_trip_days": [1],
        "visits": [{"id": 1, "entry": "with the card", "pays_try": 0, "ticket_try": 2250}],
    }


def test_a_card_that_a_visit_needs_claims_no_saving() -> None:
    """The museum sells citizens no ticket, so its estimated fee is not given as one."""
    pricing = price(
        "citizen",
        visit(1, ARCHAEOLOGY, "100", verified=False),
        visit(2, CISTERN, "2250", day=2),
        days=2,
    )

    assert figures(pricing) == {
        "result": (
            "a visit opens only with this card, so route.total_cost_try includes the card once; "
            "Rotala made no comparison, so do not say whether the card saves money"
        ),
        "card": "MüzeKart",
        "card_price_try": 300,
        "buy_on_day": 1,
        "valid_on_trip_days": [1, 2],
        "visits": [
            {"id": 1, "entry": "only with the card, no single ticket is sold", "pays_try": 0},
            {"id": 2, "entry": "with the card", "pays_try": 0, "ticket_try": 2250},
        ],
    }


def test_cheaper_single_tickets_come_with_the_card_price_and_without_a_saving() -> None:
    pricing = price(
        "foreign",
        visit(1, TOPKAPI, "2750"),
        visit(2, ARCHAEOLOGY, "600", minute=780),
        visit(3, ISLAMIC_ARTS, "680", minute=900),
    )

    assert figures(pricing) == {
        "result": "the card is not cheaper than the single tickets, so the route has no card",
        "card": "MuseumPass İstanbul",
        "card_price_try": 4200,
        "card_price_eur": 105,
        "single_tickets_try": 4030,
        "with_card_try": 4200,
        "compared_ids": [1, 2, 3],
    }


def test_amounts_with_kurus_are_not_rounded() -> None:
    """NFR-28: 105 EUR at 40.50 is 4,252.50 TL, as on the route page."""
    pricing = price(
        "foreign",
        visit(1, TOPKAPI, "2784.38"),
        visit(2, GALATA_TOWER, "1215", minute=780),
        visit(3, ARCHAEOLOGY, "607.50", minute=900),
        rate="40.5",
    )

    data = figures(pricing)

    assert data["card_price_try"] == data["with_card_try"] == "4252.50"
    assert data["single_tickets_try"] == "4606.88"
    assert data["saving_try"] == "354.38"


def test_a_card_only_visit_after_the_cutoff_has_no_price_at_all() -> None:
    """The MüzeKart opens Galata Tower until 18:14; the engine then knows no price (FR-35)."""
    assert figures(
        price("citizen", visit(1, GALATA_TOWER, "100", minute=1100, verified=False))
    ) == {
        "result": "a visit opens only with this card and its cost is not known",
        "card": "MüzeKart",
        "visits": [{"id": 1, "entry": "opens only with the card, cost not known"}],
    }


def test_a_route_without_a_card_or_a_comparison_has_no_card_figures() -> None:
    assert figures(price("citizen", visit(1, DOLMABAHCE, "250"))) == {
        "result": "the route has no card and Rotala made no comparison for it",
    }


def test_shared_tickets_and_the_boat_give_what_the_traveler_pays() -> None:
    """#167: Topkapı's ticket pays for Hagia Irene; the boat is paid beside the card."""
    pricing = price(
        "citizen",
        visit(1, TOPKAPI, "500"),
        visit(2, HAGIA_IRENE, "300", minute=780),
        visit(3, MAIDENS_TOWER, "110", minute=900),
    )

    assert figures(pricing)["visits"] == [
        {"id": 2, "entry": "included in the ticket of place 1", "pays_try": 0, "ticket_try": 300},
        {
            "id": 3,
            "entry": "only with the card, no single ticket is sold",
            "pays_try": 110,
            "extras": ["boat transfer 110 TRY"],
        },
    ]


def test_an_unconfirmed_extra_charge_says_so() -> None:
    pricing = price("foreign", visit(1, MAIDENS_TOWER, "1080"))

    assert figures(pricing)["visits"] == [
        {
            "id": 1,
            "entry": "own ticket",
            "pays_try": 1190,
            "ticket_try": 1080,
            "extras": ["boat transfer 110 TRY, NOT CONFIRMED, say so"],
        }
    ]


@pytest.mark.parametrize(
    ("admission", "paid", "charge", "expected"),
    [
        ("partial_card", "50", "20", {"entry": "the card pays a part of it", "pays_try": 70}),
        ("partial_card", "50", None, {"entry": "the card pays a part of it"}),
        ("unknown", None, "20", {"entry": "own ticket, cost not known"}),
    ],
)
def test_an_unknown_part_leaves_the_cost_of_the_visit_unknown(
    admission: Any, paid: str | None, charge: str | None, expected: dict[str, Any]
) -> None:
    """FR-35: never a sum that looks complete. The verified catalog has no such place today."""
    pricing = price("foreign", visit(1, MAIDENS_TOWER, "1080"))
    extra = pricing.visits[0].additional_charges[0]
    quote = FeeQuote(
        amount_try=None if charge is None else D(charge), status="verified", source=SOURCE
    )
    row = pricing.visits[0].model_copy(
        update={
            "admission": admission,
            "effective_admission_try": None if paid is None else D(paid),
            "additional_charges": (extra.model_copy(update={"quote": quote}),),
        }
    )

    data = figures(pricing.model_copy(update={"visits": (row,)}))["visits"][0]

    assert data.pop("extras") == [
        "boat transfer, price not known" if charge is None else "boat transfer 20 TRY"
    ]
    assert data == {"id": 1, "ticket_try": 1080, **expected}


def test_a_pass_is_valid_only_on_its_own_days_of_a_long_trip() -> None:
    """Five calendar days from day 2; the museum of day 7 keeps its own ticket."""
    pricing = price(
        "foreign",
        visit(1, DOLMABAHCE, "1500"),
        visit(2, TOPKAPI, "2750", day=2),
        visit(3, GALATA_TOWER, "1200", day=3),
        visit(4, ARCHAEOLOGY, "600", day=4),
        visit(5, ISLAMIC_ARTS, "680", day=7),
        days=7,
    )

    data = figures(pricing)

    assert (data["buy_on_day"], data["valid_on_trip_days"]) == (2, [2, 3, 4, 5, 6])
    assert data["saving_try"] == 350
    assert data["compared_ids"] == [v["id"] for v in data["visits"]] == [2, 3, 4]


def test_the_rule_leaves_no_room_for_a_wrong_saving_or_an_invented_reason() -> None:
    """Real answers of 23 Dec: "claim no saving" became "the card saves nothing", and two models
    made up why Dolmabahçe Palace is not covered (NFR-27)."""
    assert "claim no saving" not in MUSEUM_CARD_RULE
    assert "name a saving only when saving_try is given" in MUSEUM_CARD_RULE
    assert "give no reason why a place is or is not covered" in MUSEUM_CARD_RULE


def test_every_card_of_the_catalog_has_a_name() -> None:
    assert {card.code for card in PRODUCTION_CATALOG.cards.values()} == set(CARD_NAMES)


def test_a_route_planned_before_the_cards_has_a_note_without_figures() -> None:
    """The cards are on, but the engine has calculated nothing for this route yet (NFR-27)."""
    assert museum_card_context(None, enabled=True) == CARDS_NOT_CALCULATED
    assert not any(char.isdigit() for char in CARDS_NOT_CALCULATED)


@pytest.mark.parametrize("stored", [True, False])
def test_while_the_cards_are_off_the_note_stays(stored: bool) -> None:
    pricing = price("citizen", visit(1, CISTERN, "2250")) if stored else None

    assert museum_card_context(pricing, enabled=False) == NO_MUSEUM_CARD_PRICES
