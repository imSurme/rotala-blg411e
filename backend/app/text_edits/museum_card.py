"""The museum card figures the assistant may name (CR-07 #231, R16 #176, CR-16).

Implements FR-70 and NFR-27 for the chat: the amounts are those of the route's stored
`AdmissionPricingV1`, which the route page shows too, so the LLM neither calculates nor remembers
a card price, a saving or what a card covers. The orders to the LLM are data: the measured system
prompt stays as it is.
"""

from datetime import time
from decimal import Decimal

from app.llm.edit_prompts import Lira, MuseumCardFigures, MuseumCardVisit
from app.schemas.admission_pricing import (
    AdditionalCharge,
    AdmissionPricingV1,
    CardPurchase,
    VisitAdmissionPricing,
)

# NFR-27: sent while the card comparison (FR-70) is off, so that a question about a museum card is
# not answered from the model's own knowledge: with only the price named, gpt-oss-120b still advised
# buying one (22 Dec).
NO_MUSEUM_CARD_PRICES = (
    "museum card prices, coverage and savings are not in Rotala's data: do not state a price, do"
    " not say what a card covers or whether it pays off, do not advise for or against a card; say"
    " only that Rotala has no museum card data and that the official website has it"
)
# The cards are on, but the route was planned before that and has no stored calculation.
CARDS_NOT_CALCULATED = (
    "museum cards are not calculated for this route yet: do not state a card price, do not say what"
    " a card covers or whether it pays off, do not advise for or against a card; say only that"
    " Rotala calculates them with the next change of the route and that the official website has"
    " card prices and coverage"
)
# Worded after real answers (23 Dec): "claim no saving" became "the card saves nothing", and two of
# three models gave an invented reason why a palace is not covered.
MUSEUM_CARD_RULE = (
    "these are Rotala's only museum card figures, calculated for the route as it is now: state card"
    " prices, ticket sums and savings exactly as given here, never from history or your own"
    " knowledge, and calculate none; single_tickets_try and with_card_try are the two sums for the"
    " visits in compared_ids; name a saving only when saving_try is given; do not say that a card"
    " covers a place that is not listed here, and give no reason why a place is or is not covered;"
    " pays_try is what the traveler pays at that visit with its extras, ticket_try its single"
    " ticket; do not predict figures for a change, Rotala calculates them after it; for anything"
    " else about cards say that Rotala has no data and that the official website has it"
)
# As on the route page (`card.names` in frontend/src/i18n).
CARD_NAMES = {"museum_pass_istanbul": "MuseumPass İstanbul", "muze_kart": "MüzeKart"}

_RESULTS = {
    "card_cheaper": "the card is cheaper, so route.total_cost_try includes the card once",
    "single_tickets": "the card is not cheaper than the single tickets, so the route has no card",
    "mandatory_card": (
        "a visit opens only with this card, so route.total_cost_try includes the card once;"
        " Rotala made no comparison, so do not say whether the card saves money"
    ),
    "mandatory_card_unpriced": "a visit opens only with this card and its cost is not known",
}
_NO_CARD = "the route has no card and Rotala made no comparison for it"


def museum_card_context(
    pricing: AdmissionPricingV1 | None, *, enabled: bool
) -> MuseumCardFigures | str:
    """What the assistant gets about museum cards: the route's figures, or why there are none.

    Implements FR-70, NFR-27 and NFR-28. `enabled` is `ADMISSION_PRICING_ENABLED`; while it is
    off, no figures are sent, also for a route that was priced with a card before.
    """
    if not enabled:
        return NO_MUSEUM_CARD_PRICES
    if pricing is None:
        return CARDS_NOT_CALCULATED
    visits = [_visit(visit) for visit in pricing.visits if _differs_from_ticket(visit)]
    explanation, comparison, purchase = pricing.explanation, pricing.comparison, pricing.purchase
    if explanation is None:
        return MuseumCardFigures(rule=MUSEUM_CARD_RULE, result=_NO_CARD, visits=visits or None)
    quote = purchase.quote if purchase else comparison.card_quote if comparison else None
    return MuseumCardFigures(
        rule=MUSEUM_CARD_RULE,
        result=_RESULTS[explanation.code],
        card=CARD_NAMES.get(explanation.card_code, "museum card"),
        card_price_try=_lira(quote.price_try) if quote else None,
        card_price_eur=_lira(quote.amount) if quote and quote.currency == "EUR" else None,
        single_tickets_try=_lira(comparison.verified_single_tickets_try) if comparison else None,
        with_card_try=_lira(comparison.verified_card_option_try) if comparison else None,
        saving_try=(
            _lira(comparison.verified_saving_try)
            if comparison and comparison.verified_saving_try is not None
            else None
        ),
        compared_ids=list(comparison.window.covered_place_ids) if comparison else None,
        buy_on_day=purchase.charge_day if purchase else None,
        valid_on_trip_days=_valid_days(purchase, len(pricing.days)) if purchase else None,
        visits=visits or None,
    )


def _lira(amount: Decimal) -> Lira:
    """Exact, as on the route page: 300, or "4252.50" with both decimals (never a float)."""
    return int(amount) if amount == amount.to_integral_value() else f"{amount:.2f}"


def _valid_days(purchase: CardPurchase, day_count: int) -> list[int]:
    """The trip days on which the card is valid, from the day it is bought."""
    end = purchase.valid_until
    nights = (end.date() - purchase.valid_from.date()).days
    ends_at_midnight = end.time() == time() and not purchase.inclusive_end
    last = purchase.charge_day + nights - (1 if ends_at_midnight else 0)
    return list(range(purchase.charge_day, min(last, day_count) + 1))


def _differs_from_ticket(visit: VisitAdmissionPricing) -> bool:
    """Whether the traveler pays something else at the visit than its own ticket."""
    return bool(
        visit.admission in {"card", "partial_card", "shared_ticket"}
        or visit.requires_card
        or visit.additional_charges
    )


def _visit(visit: VisitAdmissionPricing) -> MuseumCardVisit:
    if visit.admission == "card" and visit.requires_card:
        entry = "only with the card, no single ticket is sold"
    elif visit.admission == "card":
        entry = "with the card"
    elif visit.admission == "partial_card":
        entry = "the card pays a part of it"
    elif visit.admission == "shared_ticket":
        entry = f"included in the ticket of place {visit.shared_ticket_parent_place_id}"
    elif visit.requires_card:
        entry = "opens only with the card, cost not known"
    else:
        entry = "own ticket" if visit.admission == "single_ticket" else "own ticket, cost not known"
    amounts = [
        visit.effective_admission_try,
        *(charge.quote.amount_try for charge in visit.additional_charges),
    ]
    known = [amount for amount in amounts if amount is not None]
    # Only a published ticket price: a card-only museum sells none, so its stored fee is a guess.
    fee = visit.original_fee
    has_ticket = (
        fee.verified
        and not visit.requires_card
        and not any(charge.included_in_original_fee for charge in visit.additional_charges)
    )
    return MuseumCardVisit(
        id=visit.place_id,
        entry=entry,
        pays_try=_lira(sum(known, Decimal(0))) if len(known) == len(amounts) else None,
        ticket_try=_lira(fee.amount_try) if has_ticket and fee.amount_try is not None else None,
        extras=[_extra(charge) for charge in visit.additional_charges] or None,
    )


def _extra(charge: AdditionalCharge) -> str:
    name = charge.code.replace("_", " ")
    if charge.quote.amount_try is None:
        return f"{name}, price not known"
    text = f"{name} {_lira(charge.quote.amount_try)} TRY"
    return text if charge.quote.verified else f"{text}, NOT CONFIRMED, say so"
