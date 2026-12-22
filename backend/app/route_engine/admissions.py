"""Deterministic route-wide admission pricing after the itinerary timeline (FR-35, FR-70)."""

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

from app.core.clock import ISTANBUL
from app.route_engine.admission_catalog import (
    AdmissionCatalog,
    CardPolicy,
    Coverage,
    OsmIdentity,
    SharedTicket,
)
from app.schemas.admission_pricing import (
    AdditionalCharge,
    AdmissionPricingV1,
    CardComparison,
    CardPurchase,
    CardQuote,
    CardWindow,
    DayAdmissionPricing,
    FeeQuote,
    PricingExplanation,
    PricingTotal,
    VisitAdmissionPricing,
    VisitorType,
)

CENT = Decimal("0.01")
ZERO = Decimal("0.00")
NIGHT_ENTRY_MINUTE = 19 * 60


def to_lira(amount: Decimal) -> Decimal:
    return amount.quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class AdmissionVisit:
    place_id: int
    identity: OsmIdentity | None
    day_number: int
    arrival: datetime  # Istanbul local timestamp
    original_fee: FeeQuote
    position: int = 1
    additional_charges: tuple[AdditionalCharge, ...] = ()
    legacy_fee: bool = False
    # Minutes since the trip day began: past 1440 after midnight. None = `arrival`'s clock time.
    arrival_minute: int | None = None


def entry_in_time(policy: CardPolicy, rule: Coverage, arrival_minute: int) -> bool:
    """Whether the card still opens the place: no night entry, no entry after a cutoff (#176)."""
    return arrival_minute < NIGHT_ENTRY_MINUTE and all(
        cutoff is None or arrival_minute <= cutoff
        for cutoff in (policy.latest_entry_minute, rule.latest_entry_minute)
    )


def _quote(
    policy: CardPolicy,
    visitor_type: VisitorType,
    previous: CardPurchase | None,
    rate: Decimal,
) -> CardQuote | None:
    if (
        previous
        and previous.quote.code == policy.code
        and previous.quote.visitor_type == visitor_type
    ):
        return previous.quote
    if policy.amount is None or policy.source is None or policy.source.checked_at is None:
        return None
    return CardQuote(
        code=policy.code,
        visitor_type=visitor_type,
        amount=policy.amount,
        currency=policy.currency,
        price_try=to_lira(policy.amount * rate if policy.currency == "EUR" else policy.amount),
        eur_try_rate=rate,
        source=policy.source,
    )


def _admission_amount(visit: AdmissionVisit) -> Decimal | None:
    amount = visit.original_fee.amount_try
    if not visit.additional_charges:
        return amount
    if len({extra.code for extra in visit.additional_charges}) != len(visit.additional_charges):
        raise ValueError("duplicate additional charge code on a visit")
    included = [e.quote.amount_try for e in visit.additional_charges if e.included_in_original_fee]
    if not included:
        return amount
    if amount is None or any(part is None for part in included):
        raise ValueError("a charge included in a planned fee needs known amounts")
    remaining = amount - sum((part for part in included if part is not None), ZERO)
    if remaining < ZERO:
        raise ValueError("included charges exceed the original planned fee")
    return remaining


def _coverage(
    visit: AdmissionVisit,
    policy: CardPolicy,
    current_extras: Mapping[OsmIdentity, tuple[AdditionalCharge, ...]],
) -> Coverage | None:
    if visit.identity is None:
        return None
    rule = policy.coverage.get(visit.identity)
    if rule is None or not rule.confirmed:
        return None
    current = current_extras.get(visit.identity, ())
    if not current:
        return rule
    if visit.legacy_fee:
        return None  # a legacy quote cannot establish what part of its amount pays for the extra
    kept_codes = {extra.code for extra in visit.additional_charges}
    if any(extra.included_in_original_fee and extra.code not in kept_codes for extra in current):
        return None  # newly classified component of a retained quote may not be waived
    return rule


def _eligible(
    visit: AdmissionVisit, amount: Decimal | None, rule: Coverage, policy: CardPolicy
) -> bool:
    if rule.mode == "partial" and (
        rule.remaining_admission is None or not rule.remaining_admission.verified
    ):
        return False
    minute = visit.arrival_minute
    if minute is None:
        minute = visit.arrival.hour * 60 + visit.arrival.minute
    return entry_in_time(policy, rule, minute) and (amount != ZERO or rule.mode == "mandatory")


def _shared_parents(
    visits: Sequence[AdmissionVisit],
    rules: Sequence[SharedTicket],
    amounts: Mapping[int, Decimal | None],
    mandatory: set[int],
) -> dict[int, int]:
    paid = {
        visit.identity: visit
        for visit in visits
        if visit.identity is not None
        and visit.place_id not in mandatory
        and (amounts[visit.place_id] or ZERO) > ZERO
    }
    shared = {rule.dependent: rule for rule in rules}
    return {
        visit.place_id: parent.place_id
        for visit in visits
        if visit.identity is not None
        and (rule := shared.get(visit.identity)) is not None
        and (parent := paid.get(rule.parent)) is not None
        and (not rule.same_day or parent.day_number == visit.day_number)
    }


def _admissions(
    visits: Sequence[AdmissionVisit],
    amounts: Mapping[int, Decimal | None],
    shared_parents: Mapping[int, int],
    mandatory: set[int],
    coverage: Mapping[int, Coverage],
    cache: dict[tuple[int, bool, bool], VisitAdmissionPricing] | None = None,
) -> tuple[VisitAdmissionPricing, ...]:
    """Apply only paid parents' entitlements to each ticket option (#167)."""
    priced = []
    for index, visit in enumerate(visits):
        place_id = visit.place_id
        rule = coverage.get(place_id)
        parent = shared_parents.get(place_id)
        parent_uses_card = parent in coverage
        if cache is not None:
            # Within one pricing call, only card coverage for this visit or its parent varies.
            key = (index, rule is not None, parent_uses_card)
            if key in cache:
                priced.append(cache[key])
                continue
        amount = amounts[place_id]
        residual = None
        if place_id in mandatory:
            admission, amount = ("card", ZERO) if rule else ("unknown", None)
        elif parent is not None and not parent_uses_card:
            admission, amount = "shared_ticket", ZERO
        elif rule:
            residual = rule.remaining_admission if rule.mode == "partial" else None
            admission, amount = (
                ("partial_card", residual.amount_try) if residual else ("card", ZERO)
            )
        elif amount is None:
            admission = "unknown"
        else:
            admission = "single_ticket"
        row = VisitAdmissionPricing(
            place_id=visit.place_id,
            day_number=visit.day_number,
            position=visit.position,
            original_fee=visit.original_fee,
            admission=admission,
            effective_admission_try=amount,
            shared_ticket_parent_place_id=parent if admission == "shared_ticket" else None,
            coverage_source=rule.source if rule and admission in {"card", "partial_card"} else None,
            remaining_admission_quote=residual,
            additional_charges=visit.additional_charges,
            legacy_fee=visit.legacy_fee,
            requires_card=place_id in mandatory,
        )
        if cache is not None:
            cache[key] = row
        priced.append(row)
    return tuple(priced)


def _windows(
    visits: Sequence[AdmissionVisit],
    eligible: Mapping[int, Coverage],
    shared_parents: Mapping[int, int],
    policy: CardPolicy,
    mandatory: set[int],
) -> Iterator[tuple[CardWindow, dict[int, Coverage]]]:
    """Yield one window per Istanbul date that has an actual card scan (CR-07, FR-70).

    A card-only visit that the card cannot open (night, cutoff) does not stop the comparison of
    the other visits (FR-35). A covered visit with a paid shared ticket is not a card scan.
    """
    required = mandatory & eligible.keys()
    ordered = sorted(
        (v for v in visits if v.place_id in eligible),
        key=lambda visit: (visit.arrival, visit.day_number, visit.position),
    )
    last_start = None
    for index, first in enumerate(ordered):
        start = first.arrival.date()
        if start == last_start:
            continue
        end = policy.validity.end(first.arrival)
        inclusive = policy.validity.inclusive_end
        in_window = {
            visit.place_id: eligible[visit.place_id]
            for visit in ordered[index:]
            if visit.arrival < end or (inclusive and visit.arrival == end)
        }
        coverage = {
            place_id: rule
            for place_id, rule in in_window.items()
            if place_id in mandatory
            or place_id not in shared_parents
            or shared_parents[place_id] in in_window
        }
        if first.place_id not in coverage or (required and required.isdisjoint(coverage)):
            continue
        last_start = start
        yield (
            CardWindow(
                valid_from=first.arrival,
                valid_until=end,
                inclusive_end=inclusive,
                charge_day=first.day_number,
                covered_place_ids=tuple(coverage),
            ),
            coverage,
        )


def _comparison(
    single: Sequence[VisitAdmissionPricing],
    card: Sequence[VisitAdmissionPricing],
    quote: CardQuote,
    window: CardWindow,
) -> CardComparison | None:
    """Compare only eligible visits and any charges restored when a bundle is no longer paid."""
    covered = {v.place_id for v in card if v.admission in {"card", "partial_card"}}
    if len(covered) < 2:
        return None
    single_try = ZERO
    option_try = quote.price_try
    for before, after in zip(single, card, strict=True):
        if before.admission == "shared_ticket" and after.admission != "shared_ticket":
            restored = after.effective_admission_try
            restored_quote = after.remaining_admission_quote or after.original_fee
            if restored is None or (restored > ZERO and not restored_quote.verified):
                return None  # the card option has an extra invoice we cannot verify
            option_try += restored
        elif before.place_id in covered and before.original_fee.verified:
            single_try += before.effective_admission_try or ZERO
            option_try += after.effective_admission_try or ZERO
        elif after.admission == "partial_card" and after.effective_admission_try is not None:
            # The remaining published charge still has to be paid.
            option_try += after.effective_admission_try
    if single_try == ZERO:
        return None
    return CardComparison(
        card_quote=quote,
        window=window,
        verified_single_tickets_try=single_try,
        verified_card_option_try=option_try,
        verified_saving_try=single_try - option_try if single_try > option_try else None,
    )


def _explanation(
    card_code: str | None,
    mandatory: bool,
    purchase: CardPurchase | None,
    comparison: CardComparison | None,
) -> PricingExplanation | None:
    if card_code is None:
        return None
    if mandatory and comparison is None:
        return PricingExplanation(
            code="mandatory_card" if purchase else "mandatory_card_unpriced",
            card_code=card_code,
            card_price_try=purchase.quote.price_try if purchase else None,
        )
    if comparison is None:
        return None
    return PricingExplanation(
        code="card_cheaper" if purchase else "single_tickets",
        card_code=card_code,
        card_price_try=comparison.card_quote.price_try,
        verified_single_tickets_try=comparison.verified_single_tickets_try,
        verified_card_option_try=comparison.verified_card_option_try,
        verified_saving_try=comparison.verified_saving_try,
    )


def _totals(
    visits: Sequence[VisitAdmissionPricing],
    transport: Mapping[int, Decimal],
    meals: Mapping[int, Decimal],
    purchase: CardPurchase | None,
) -> tuple[tuple[DayAdmissionPricing, ...], PricingTotal]:
    charges: dict[int, list[Decimal | None]] = {day: [] for day in transport}
    for visit in visits:
        charges[visit.day_number].append(visit.effective_admission_try)
        charges[visit.day_number].extend(
            extra.quote.amount_try for extra in visit.additional_charges
        )
    days = []
    for day, travel in sorted(transport.items()):
        card = purchase.quote.price_try if purchase and purchase.charge_day == day else ZERO
        meal = meals.get(day, ZERO)
        known = sum((amount for amount in charges[day] if amount is not None), travel + card + meal)
        days.append(
            DayAdmissionPricing(
                day_number=day,
                transport_try=travel,
                meal_try=meal,
                card_charge_try=card,
                total=PricingTotal(known_try=known, complete=None not in charges[day]),
            )
        )
    return tuple(days), PricingTotal(
        known_try=sum((day.total.known_try for day in days), ZERO),
        complete=all(day.total.complete for day in days),
    )


def price_admissions(
    visits: Sequence[AdmissionVisit],
    *,
    visitor_type: VisitorType,
    catalog: AdmissionCatalog,
    previous_purchase: CardPurchase | None,
    eur_try_rate: Decimal,
    transport_per_day_try: Mapping[int, Decimal],
    meal_per_day_try: Mapping[int, Decimal] | None = None,
) -> AdmissionPricingV1:
    """Price every option from the planned quotes. Implements FR-35, FR-43, FR-70 and #167."""
    if not isinstance(eur_try_rate, Decimal):
        raise TypeError("eur_try_rate must be a Decimal, never a float (NFR-28)")
    visits = [
        replace(visit, arrival=visit.arrival.astimezone(ISTANBUL))
        if visit.arrival.tzinfo is not None and visit.arrival.tzinfo != ISTANBUL
        else visit
        for visit in visits
    ]
    amounts = {visit.place_id: _admission_amount(visit) for visit in visits}
    policy = catalog.cards.get(visitor_type)
    extras = catalog.additional_charges.get(visitor_type, {})
    rules = {
        visit.place_id: rule
        for visit in visits
        if policy and (rule := _coverage(visit, policy, extras)) is not None
    }
    mandatory = {place_id for place_id, rule in rules.items() if rule.mode == "mandatory"}
    parents = _shared_parents(visits, catalog.shared_tickets, amounts, mandatory)
    trip_days = len(transport_per_day_try)
    optimize_start = bool(policy and policy.code == "museum_pass_istanbul" and trip_days in {6, 7})
    cache = {} if optimize_start else None
    single = selected = _admissions(visits, amounts, parents, mandatory, {}, cache)
    comparison = None
    purchase = None
    if policy and (quote := _quote(policy, visitor_type, previous_purchase, eur_try_rate)):
        eligible = {
            visit.place_id: rule
            for visit in visits
            if (rule := rules.get(visit.place_id))
            and _eligible(visit, amounts[visit.place_id], rule, policy)
        }
        # Only a card-only visit that the card opens makes the card obligatory (PO, 20 Dec, #221).
        card_needed = not mandatory.isdisjoint(eligible)
        best_rank = None
        best_window = None
        for window, coverage in _windows(visits, eligible, parents, policy, mandatory):
            card = _admissions(visits, amounts, parents, mandatory, coverage, cache)
            candidate = None if card_needed else _comparison(single, card, quote, window)
            buys_card = card_needed or (
                candidate is not None and candidate.verified_saving_try is not None
            )
            if optimize_start:
                if not card_needed and candidate is None:
                    continue
                # A lost shared waiver with no ticket quote cannot establish a cheaper window.
                # Optional comparisons already reject this. A mandatory window can still win
                # when it is needed to cover more card-only visits.
                restored_unknown_count = (
                    sum(
                        before.admission == "shared_ticket"
                        and after.effective_admission_try is None
                        for before, after in zip(single, card, strict=True)
                    )
                    if card_needed
                    else 0
                )
                # Prefer any verified winning option over a window shown only for comparison.
                # Extras, transport and meals are fixed across windows. The admission subtotal
                # is a lower bound when a charge is unknown (FR-35).
                rank = (
                    not buys_card,
                    -len(mandatory & coverage.keys()),
                    restored_unknown_count,
                    sum((v.effective_admission_try or ZERO for v in card), quote.price_try),
                    window.charge_day,
                )
                if best_rank is not None and rank >= best_rank:
                    continue
                best_rank = rank
            comparison = candidate
            if buys_card:
                selected = card
                best_window = window
            if not optimize_start:
                break
        if best_window is not None:
            purchase = CardPurchase(quote=quote, **best_window.model_dump())
    days, total = _totals(selected, transport_per_day_try, meal_per_day_try or {}, purchase)
    return AdmissionPricingV1(
        visitor_type=visitor_type,
        selected_option="card" if purchase else "single_tickets",
        mandatory=bool(mandatory),
        visits=selected,
        comparison=comparison,
        purchase=purchase,
        days=days,
        total=total,
        explanation=_explanation(
            policy.code if policy else None, bool(mandatory), purchase, comparison
        ),
    )
