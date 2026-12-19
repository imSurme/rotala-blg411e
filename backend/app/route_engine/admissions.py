"""Deterministic route-wide admission pricing after the itinerary timeline (FR-35, FR-70)."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

from app.route_engine.admission_catalog import AdmissionCatalog, CardPolicy, Coverage, OsmIdentity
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


def _eligibility(visit: AdmissionVisit, policy: CardPolicy) -> Coverage | None:
    rule = policy.coverage.get(visit.identity) if visit.identity else None
    if rule is None or rule.mode in {"excluded", "unresolved"} or not rule.verified:
        return None
    if rule.mode == "partial" and (
        rule.remaining_admission is None or not rule.remaining_admission.verified
    ):
        return None
    minute = visit.arrival.hour * 60 + visit.arrival.minute
    for cutoff in (policy.latest_entry_minute, rule.latest_entry_minute):
        if cutoff is not None and minute > cutoff:
            return None
    if visit.original_fee.amount_try == ZERO and rule.mode != "mandatory":
        return None
    return rule


def _admissions(
    visits: Sequence[AdmissionVisit],
    catalog: AdmissionCatalog,
    mandatory: set[int],
    coverage: Mapping[int, Coverage],
) -> tuple[VisitAdmissionPricing, ...]:
    """Resolve the paid parent first in each option, so a card cannot grant a bundle (#167)."""
    paid = {
        visit.identity: visit
        for visit in visits
        if visit.identity is not None
        and visit.place_id not in coverage
        and visit.place_id not in mandatory
        and (visit.original_fee.amount_try or ZERO) > ZERO
    }
    shared = {rule.dependent: rule for rule in catalog.shared_tickets}
    priced = []
    for visit in visits:
        fee = visit.original_fee
        rule = coverage.get(visit.place_id)
        shared_rule = shared.get(visit.identity) if visit.identity else None
        parent = paid.get(shared_rule.parent) if shared_rule else None
        if (
            shared_rule
            and shared_rule.same_day
            and parent
            and parent.arrival.date() != visit.arrival.date()
        ):
            parent = None
        amount = fee.amount_try
        residual = None
        if rule and rule.mode == "mandatory":
            admission, amount = "card", ZERO
        elif parent:
            admission, amount = "shared_ticket", ZERO
        elif rule:
            residual = rule.remaining_admission if rule.mode == "partial" else None
            admission, amount = (
                ("partial_card", residual.amount_try) if residual else ("card", ZERO)
            )
        elif visit.place_id in mandatory or amount is None:
            admission, amount = "unknown", None
        else:
            admission = "single_ticket"
        priced.append(
            VisitAdmissionPricing(
                place_id=visit.place_id,
                day_number=visit.day_number,
                position=visit.position,
                original_fee=fee,
                admission=admission,
                effective_admission_try=amount,
                shared_ticket_parent_place_id=parent.place_id
                if admission == "shared_ticket"
                else None,
                coverage_source=rule.source
                if rule and admission in {"card", "partial_card"}
                else None,
                remaining_admission_quote=residual,
                additional_charges=visit.additional_charges,
            )
        )
    return tuple(priced)


def _window(
    visits: Sequence[AdmissionVisit],
    single: Sequence[VisitAdmissionPricing],
    policy: CardPolicy,
    mandatory: set[int],
) -> tuple[CardWindow | None, dict[int, Coverage]]:
    eligible = {
        visit.place_id: coverage
        for visit in visits
        if (coverage := _eligibility(visit, policy)) is not None
    }
    shared = {visit.place_id for visit in single if visit.admission == "shared_ticket"}
    ordered = sorted(visits, key=lambda visit: (visit.arrival, visit.day_number, visit.position))
    first = next((v for v in ordered if v.place_id in eligible and v.place_id not in shared), None)
    if first is None:
        return None, {}
    begin = first.arrival
    end = policy.validity.end(begin)
    inclusive = policy.validity.inclusive_end
    coverage = {
        visit.place_id: eligible[visit.place_id]
        for visit in ordered
        if visit.place_id in eligible
        and begin <= visit.arrival
        and (visit.arrival < end or (inclusive and visit.arrival == end))
    }
    if mandatory and not mandatory.intersection(coverage):
        # An optional visit must not start the only purchase so early that it cannot help
        # any mandatory visit. Apply the same policy starting at the first eligible mandatory.
        first = next(
            (v for v in ordered if v.place_id in mandatory and v.place_id in eligible), None
        )
        if first is None:
            return None, {}
        begin = first.arrival
        end = policy.validity.end(begin)
        coverage = {
            visit.place_id: eligible[visit.place_id]
            for visit in ordered
            if visit.place_id in eligible
            and begin <= visit.arrival
            and (visit.arrival < end or (inclusive and visit.arrival == end))
        }
    return (
        CardWindow(
            valid_from=begin,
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
    if sum(v.place_id in covered and v.admission != "shared_ticket" for v in single) < 2:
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
    mandatory: bool, purchase: CardPurchase | None, comparison: CardComparison | None
) -> PricingExplanation | None:
    if mandatory and purchase:
        return PricingExplanation(
            code="mandatory_card",
            en=f"Some visits require the museum card ({purchase.quote.price_try:.2f} TRY).",
            tr=f"Bazı ziyaretler için müze kartı gerekli ({purchase.quote.price_try:.2f} TL).",
        )
    if mandatory:
        return PricingExplanation(
            code="mandatory_card_unpriced",
            en="Some visits require the museum card. Its cost is unknown for this plan.",
            tr="Bazı ziyaretler için müze kartı gerekli. Bu planda kartın maliyeti bilinmiyor.",
        )
    if comparison is None:
        return None
    single = f"{comparison.verified_single_tickets_try:.2f}"
    card = f"{comparison.verified_card_option_try:.2f}"
    if purchase:
        saving = f"{comparison.verified_saving_try:.2f}"
        return PricingExplanation(
            code="card_cheaper",
            en=(
                f"Museum card option: {card} TRY. Published single tickets: {single} TRY. "
                f"Saves {saving} TRY."
            ),
            tr=(
                f"Müze kartı seçeneği: {card} TL. Yayımlanan tekil biletler: {single} TL. "
                f"Tasarruf: {saving} TL."
            ),
        )
    return PricingExplanation(
        code="single_tickets",
        en=f"Published single tickets: {single} TRY. Museum card option: {card} TRY.",
        tr=f"Yayımlanan tekil biletler: {single} TL. Müze kartı seçeneği: {card} TL.",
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
    policy = catalog.cards.get(visitor_type)
    mandatory = {
        visit.place_id
        for visit in visits
        if policy
        and visit.identity in policy.coverage
        and policy.coverage[visit.identity].mode == "mandatory"
        and policy.coverage[visit.identity].verified
    }
    selected = _admissions(visits, catalog, mandatory, {})
    comparison = None
    purchase = None
    if policy and (quote := _quote(policy, visitor_type, previous_purchase, eur_try_rate)):
        window, coverage = _window(visits, selected, policy, mandatory)
        if window:
            card = _admissions(visits, catalog, mandatory, coverage)
            covered = {v.place_id for v in card if v.admission in {"card", "partial_card"}}
            window = window.model_copy(
                update={
                    "covered_place_ids": tuple(i for i in window.covered_place_ids if i in covered)
                }
            )
            if not mandatory:
                comparison = _comparison(selected, card, quote, window)
            if mandatory or (comparison and comparison.verified_saving_try is not None):
                selected = card
                purchase = CardPurchase(quote=quote, **window.model_dump())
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
        explanation=_explanation(bool(mandatory), purchase, comparison),
    )
