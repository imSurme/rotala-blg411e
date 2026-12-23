"""Costs of a route: entry fees, meal and transport estimates, total and budget (WBS-5.2b).

Implements FR-35 and the cost warnings of FR-42 (BR-01, BR-05, BR-11; DatabaseSchema.md §3.1,
§3.7 b). All amounts are `Decimal` lira with two decimals (NFR-28); a float is never accepted.

- **Fee of a visit (BR-01):** the place's fee for the route's visitor type; if there is none, its
  `standard` fee; if there is none and `fee_status == 'default'`, its category's default fee or
  `0.00` lira for gateless open-air monuments (CR-14, #195); if there is none and `fee_status` is
  not `unknown`, its category's default fee (Q-59); otherwise unknown (`None`, a warning, never 0).
  A fee from the default fallback is assumed free and gets `FEE_ASSUMED_FREE`, as default hours get
  `HOURS_UNVERIFIED` (Q-53, BR-03, CR-14). Euro amounts are converted with one configured rate and
  rounded half up to 0.01 lira, like `round(numeric, 2)` in the SQL of §3.7 (b), which an
  integration test compares.
- **Total (FR-35):** visit fees + the meal breaks' costs + the daily transport estimate * days. The
  meal breaks get their estimate when they are placed (WBS-5.2c), so here they must have a cost.
  With an unknown fee the total is a lower bound and the route gets `BUDGET_INCOMPLETE`; when the
  known costs alone exceed the budget it gets `BUDGET_EXCEEDED` instead of `BUDGET_INCOMPLETE`
  (FR-35, PO on #18, 8 Nov). `BUDGET_BELOW_ESTIMATES` (below) can come with either.
- **Budget below the estimates (BR-05, Q-17):** when the budget does not even cover the meal and
  transport estimates, the route gets `BUDGET_BELOW_ESTIMATES`, so the traveler sees why.
- **Admission pricing (#167, #176):** when enabled, a route-wide snapshot calculates paid
  entitlements, effective admission charges and explicit transport and day totals from the
  completed timeline. The edit flows supply retained BR-01 quotes for visits that stay (FR-43).
- **Visits already paid by a palace ticket (Q-54, #167), without admission pricing:** Hagia
  Irene costs 0 lira when Topkapı Palace is visited on the same day, the Painting Museum when
  Dolmabahçe Palace is in the same route, for both visitor types (PO, 15 Dec). The rule is the
  catalog's `SHARED_TICKETS`, so it holds whether or not `admission_pricing_enabled` is on; with
  it on, `price_admissions` applies it. Such a visit gets no fee warning.
- **Legacy rows (FR-54, #115):** stored stops and totals still give the transport estimate and
  daily totals when no snapshot is present.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import ISTANBUL
from app.core.config import Settings
from app.models import Category, Place, PlaceFee
from app.route_engine.admission_catalog import SHARED_TICKETS, AdmissionCatalog, OsmIdentity
from app.route_engine.admissions import (
    CENT,
    ZERO,
    AdmissionVisit,
    card_quote,
    price_admissions,
    to_lira,
)
from app.route_engine.warning_codes import (
    BUDGET_BELOW_ESTIMATES,
    BUDGET_EXCEEDED,
    BUDGET_INCOMPLETE,
    FEE_ASSUMED_FREE,
    FEE_SYNTHETIC,
    FEE_UNKNOWN,
)
from app.schemas.admission_pricing import AdditionalCharge, CardPurchase, FeeQuote, SourceEvidence
from app.schemas.admission_pricing import VisitorType as VisitorType
from app.schemas.route import Route, RouteWarning
from app.schemas.trip import BudgetLevel


@dataclass(frozen=True)
class FeeRow:
    """One row of `place_fees`, as published (Q-15)."""

    visitor_type: str  # standard, foreign, citizen
    amount: Decimal
    currency: str  # TRY, EUR
    is_synthetic: bool = False
    source_url: str | None = None  # where and when the fee was taken (FR-55)
    checked_at: date | None = None


@dataclass(frozen=True)
class PlaceFees:
    """What the fee lookup needs to know about a place."""

    rows: tuple[FeeRow, ...]
    default_fee_try: Decimal | None  # the category's default; None = unknown
    fee_status: str = "default"  # places.fee_status; `unknown` never falls back to the default
    identity: OsmIdentity | None = None
    retained_quote: FeeQuote | None = None
    retained_additional: tuple[AdditionalCharge, ...] | None = None
    legacy_fee: bool = False


@dataclass(frozen=True)
class Fee:
    amount_try: Decimal | None  # None = unknown, 0 = free
    synthetic: bool = False
    assumed_free: bool = False  # taken from the category default (Q-53)
    row: FeeRow | None = None  # the published row it was taken from; None for a default or unknown

    def quote(self, eur_try_rate: Decimal) -> FeeQuote:
        """Capture the selected fee row, including its own evidence (FR-43, #176)."""
        row = self.row
        source = (
            SourceEvidence(source_url=row.source_url, checked_at=row.checked_at)
            if (row and row.source_url and row.source_url.strip())
            else None
        )
        if self.amount_try is None:
            status = "unknown"
        elif self.synthetic:
            status = "synthetic"
        elif self.assumed_free:
            status = "assumed_free"
        else:
            status = "verified" if source else "unverified"
        return FeeQuote(
            amount_try=self.amount_try,
            status=status,
            visitor_type=row.visitor_type if row else None,
            amount=row.amount if row else None,
            currency=row.currency if row else None,
            eur_try_rate=eur_try_rate if row and row.currency == "EUR" else None,
            source=source,
        )


@dataclass(frozen=True)
class DayPlanCosts:
    """The per-person estimates of one budget level (BR-11)."""

    lunch_try: Decimal
    dinner_try: Decimal
    transport_try: Decimal

    @property
    def per_day(self) -> Decimal:
        return self.lunch_try + self.dinner_try + self.transport_try


@dataclass(frozen=True)
class DayCost:
    """One day of a stored route: its transport estimate and its cost with it (FR-54)."""

    day_number: int
    transport_try: Decimal
    cost_try: Decimal  # known fees and meals + transport; a lower bound when a fee is unknown


@dataclass(frozen=True)
class RouteTotals:
    transport_try: Decimal  # the route's transport estimate, = the days' transport
    days: tuple[DayCost, ...]


@dataclass(frozen=True)
class CostCheck:
    route: Route  # every visit priced; `total_cost_try` = the known total
    total_try: Decimal  # known costs only; a lower bound when `complete` is False
    complete: bool  # False when a fee is unknown
    warnings: list[RouteWarning]


def lookup_fee(place: PlaceFees, visitor_type: VisitorType, eur_try_rate: Decimal) -> Fee:
    """Fee of a visit in lira (FR-35, FR-42, BR-01, BR-03; Q-53, Q-59, CR-14)."""
    if not isinstance(eur_try_rate, Decimal):
        raise TypeError("eur_try_rate must be a Decimal, never a float (NFR-28)")
    if (quote := place.retained_quote) is not None:
        return Fee(quote.amount_try, quote.status == "synthetic", quote.status == "assumed_free")
    by_type = {row.visitor_type: row for row in place.rows}
    row = by_type.get(visitor_type) or by_type.get("standard")
    if row is not None:
        amount = row.amount * eur_try_rate if row.currency == "EUR" else row.amount
        return Fee(to_lira(amount), row.is_synthetic, row=row)
    if place.fee_status == "default":
        default_fee = Decimal("0") if place.default_fee_try is None else place.default_fee_try
        return Fee(to_lira(default_fee), assumed_free=True)
    if place.fee_status != "unknown" and place.default_fee_try is not None:
        return Fee(to_lira(place.default_fee_try), assumed_free=True)
    return Fee(None)


def card_price_caps(
    places: Mapping[int, PlaceFees],
    *,
    visitor_type: VisitorType,
    catalog: AdmissionCatalog | None,
    previous_purchase: CardPurchase | None,
    eur_try_rate: Decimal,
) -> dict[int, Decimal]:
    """The card's price for each place whose ticket the card can replace (FR-70, #176).

    For choosing places before a route exists, never for pricing one: `price_admissions` decides
    from the visits and their arrival times. As there, a card-only place needs the card, and
    another place needs a verified ticket. A partly covered place and a place with a charge
    besides its ticket are left out.
    """
    policy = catalog.cards.get(visitor_type) if catalog is not None else None
    quote = policy and card_quote(policy, visitor_type, previous_purchase, eur_try_rate)
    if catalog is None or policy is None or quote is None:
        return {}
    extras = catalog.additional_charges.get(visitor_type, {})
    capped = []
    for place_id, place in places.items():
        rule = None if place.identity is None else policy.coverage.get(place.identity)
        if rule is None or not rule.confirmed or rule.mode == "partial":
            continue
        if place.retained_additional or extras.get(place.identity):
            continue
        fee = lookup_fee(place, visitor_type, eur_try_rate)
        if rule.mode == "mandatory" or (place.retained_quote or fee.quote(eur_try_rate)).verified:
            capped.append(place_id)
    return dict.fromkeys(capped, quote.price_try)


def day_plan_costs(settings: Settings, level: BudgetLevel) -> DayPlanCosts:
    """The meal and transport estimates of a budget level from the settings (BR-11)."""
    return DayPlanCosts(
        lunch_try=getattr(settings, f"lunch_try_{level}"),
        dinner_try=getattr(settings, f"dinner_try_{level}"),
        transport_try=getattr(settings, f"transport_try_{level}"),
    )


def check_costs(
    route: Route,
    *,
    places: Mapping[int, PlaceFees],
    visitor_type: VisitorType,
    budget_try: Decimal,
    plan: DayPlanCosts,
    eur_try_rate: Decimal,
    start_date: date | None = None,
    catalog: AdmissionCatalog | None = None,
    previous_purchase: CardPurchase | None = None,
) -> CostCheck:
    """Price the visits, add up the route and compare it with the budget. Implements FR-35, FR-42.

    `places` must hold every visited place (`load_place_fees`); a missing one raises KeyError.
    Stop warnings come first, in route order, then the route warnings.
    """
    covered = (
        shared_ticket_visits(route, places, visitor_type, eur_try_rate)
        if catalog is None
        else set()
    )
    stop_warnings: list[RouteWarning] = []
    total = Decimal("0.00")
    complete = True
    days = []
    admission_visits = []
    meals: dict[int, Decimal] = {}
    for day in route.days:
        meals[day.day_number] = ZERO
        stops = []
        for stop in day.stops:
            if stop.kind == "accommodation":
                stops.append(stop.model_copy(update={"cost_try": Decimal("0.00")}))
                continue
            if stop.kind == "meal":
                if stop.cost_try is None:
                    raise ValueError(
                        f"the meal break at day {day.day_number}, position {stop.position} "
                        "has no cost; meal breaks get their estimate when they are placed"
                    )
                total += stop.cost_try
                meals[day.day_number] += stop.cost_try
                stops.append(stop)
                continue

            place_id = stop.place_id
            if place_id is None:  # pragma: no cover - the Route model requires it for a visit
                raise ValueError("a visit needs a place_id")
            place = places[place_id]
            fee = (
                Fee(ZERO) if place_id in covered else lookup_fee(place, visitor_type, eur_try_rate)
            )
            if catalog is None:
                total += fee.amount_try or ZERO
                complete &= fee.amount_try is not None
                stop_warnings.extend(
                    _fee_warnings(
                        day.day_number,
                        stop.position,
                        fee.amount_try,
                        fee.synthetic,
                        fee.assumed_free,
                    )
                )
            else:
                if start_date is None:
                    raise ValueError("admission pricing needs the trip start date")
                arrival = datetime.combine(start_date, time(), ISTANBUL) + timedelta(
                    days=day.day_number - 1, minutes=stop.arrival_minute
                )
                extras = place.retained_additional
                if extras is None:
                    extras = catalog.additional_charges.get(visitor_type, {}).get(
                        place.identity, ()
                    )
                admission_visits.append(
                    AdmissionVisit(
                        place_id,
                        place.identity,
                        day.day_number,
                        arrival,
                        place.retained_quote or fee.quote(eur_try_rate),
                        stop.position,
                        extras,
                        legacy_fee=place.legacy_fee,
                        arrival_minute=stop.arrival_minute,
                    )
                )
            stops.append(stop.model_copy(update={"cost_try": fee.amount_try}))
        days.append(day.model_copy(update={"stops": stops}))

    snapshot = None
    if catalog is None:
        total += plan.transport_try * len(route.days)
    else:
        snapshot = price_admissions(
            admission_visits,
            visitor_type=visitor_type,
            catalog=catalog,
            previous_purchase=previous_purchase,
            eur_try_rate=eur_try_rate,
            transport_per_day_try=dict.fromkeys(meals, plan.transport_try),
            meal_per_day_try=meals,
        )
        total, complete = snapshot.total.known_try, snapshot.total.complete
        for visit in snapshot.visits:
            charges = [charge.quote for charge in visit.additional_charges]
            if visit.admission == "single_ticket":
                charges.append(visit.original_fee)
            if visit.remaining_admission_quote is not None:
                charges.append(visit.remaining_admission_quote)
            stop_warnings.extend(
                _fee_warnings(
                    visit.day_number,
                    visit.position,
                    None
                    if any(f.amount_try is None for f in charges)
                    else visit.effective_admission_try,
                    any(f.status == "synthetic" for f in charges),
                    any(f.status == "assumed_free" for f in charges),
                )
            )

    route_warnings: list[RouteWarning] = []
    exceeded = total > budget_try
    if not complete and not exceeded:
        route_warnings.append(RouteWarning(code=BUDGET_INCOMPLETE))
    if budget_try < plan.per_day * len(route.days):
        route_warnings.append(RouteWarning(code=BUDGET_BELOW_ESTIMATES))
    if exceeded:
        route_warnings.append(RouteWarning(code=BUDGET_EXCEEDED))

    priced = route.model_copy(
        update={"days": days, "total_cost_try": total, "admission_pricing": snapshot}
    )
    return CostCheck(priced, total, complete, stop_warnings + route_warnings)


def _fee_warnings(
    day: int, position: int, amount: Decimal | None, synthetic: bool, assumed: bool
) -> list[RouteWarning]:
    return [
        RouteWarning(code=code, day=day, position=position)
        for code, present in (
            (FEE_UNKNOWN, amount is None),
            (FEE_SYNTHETIC, synthetic),
            (FEE_ASSUMED_FREE, assumed),
        )
        if present
    ]


# The places a palace ticket may pay for (Q-54). An edit prices a visit of one of them again
# instead of keeping a planned cost from before admission pricing (FR-43), so a visit planned at
# 0 TL is charged once its palace is gone (`planned_fee`).
COVERABLE = frozenset(ticket.dependent for ticket in SHARED_TICKETS)


def shared_ticket_visits(
    route: Route,
    places: Mapping[int, PlaceFees],
    visitor_type: VisitorType,
    eur_try_rate: Decimal,
) -> set[int]:
    """The visited places whose admission another visit's ticket already pays. Implements Q-54.

    For routes priced without admission pricing (`check_costs` without a catalog). A place is
    visited at most once in a route (BR-04); a place without an identity is never covered and
    covers nothing. Only a paid ticket covers another place, as in `price_admissions`: a palace
    whose fee is unknown or 0 does not.
    """
    day_of = {
        stop.place_id: day.day_number
        for day in route.days
        for stop in day.stops
        if stop.place_id is not None
    }
    visited = {
        places[place_id].identity: place_id
        for place_id in day_of
        if places[place_id].identity is not None
    }
    covered = set()
    for ticket in SHARED_TICKETS:
        parent, dependent = visited.get(ticket.parent), visited.get(ticket.dependent)
        if parent is None or dependent is None:
            continue
        if not lookup_fee(places[parent], visitor_type, eur_try_rate).amount_try:
            continue
        if not ticket.same_day or day_of[parent] == day_of[dependent]:
            covered.add(dependent)
    return covered


def split_total(route: Route) -> RouteTotals:
    """The transport estimate of a priced route and each day's cost. Implements FR-54 (FR-35).

    Priced routes have explicit day totals and transport. For a legacy route, take the leftover
    after the known stop costs and split it evenly. A negative residual or a split that does
    not fit into whole cents raises ValueError.
    """
    if (snapshot := route.admission_pricing) is not None:
        return RouteTotals(
            sum((day.transport_try for day in snapshot.days), ZERO),
            tuple(
                DayCost(day.day_number, day.transport_try, day.total.known_try)
                for day in snapshot.days
            ),
        )
    known = {
        day.day_number: sum(
            (stop.cost_try for stop in day.stops if stop.cost_try is not None), Decimal("0.00")
        )
        for day in route.days
    }
    transport = route.total_cost_try - sum(known.values(), Decimal("0.00"))
    if transport < 0:
        raise ValueError(
            f"the total {route.total_cost_try} is below the known costs of the stops, "
            f"{route.total_cost_try - transport}"
        )
    per_day = transport / len(route.days)
    if per_day != per_day.quantize(CENT):
        raise ValueError(
            f"the transport estimate {transport} does not split equally between "
            f"{len(route.days)} days"
        )
    per_day = per_day.quantize(CENT)
    return RouteTotals(
        transport,
        tuple(DayCost(number, per_day, cost + per_day) for number, cost in known.items()),
    )


def load_place_fees(session: Session, place_ids: Sequence[int]) -> dict[int, PlaceFees]:
    """Fee rows and the category default of the given places, in two queries.

    Implements FR-35 (the data BR-01 needs). Raises LookupError for an unknown place id.
    """
    ids = list(dict.fromkeys(place_ids))
    if not ids:
        return {}
    places = {
        place_id: (default, status, (osm_type, osm_id))
        for place_id, default, status, osm_type, osm_id in session.execute(
            select(
                Place.id, Category.default_fee_try, Place.fee_status, Place.osm_type, Place.osm_id
            )
            .join(Category, Category.code == Place.category_code)
            .where(Place.id.in_(ids))
        )
    }
    missing = sorted(set(ids) - set(places))
    if missing:
        raise LookupError(f"unknown place ids: {missing}")

    rows: dict[int, list[FeeRow]] = {place_id: [] for place_id in ids}
    for fee in session.scalars(select(PlaceFee).where(PlaceFee.place_id.in_(ids))):
        rows[fee.place_id].append(
            FeeRow(
                fee.visitor_type,
                fee.amount,
                fee.currency,
                fee.is_synthetic,
                fee.source_url,
                fee.checked_at,
            )
        )
    return {place_id: PlaceFees(tuple(rows[place_id]), *places[place_id]) for place_id in ids}
