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
- **Visits already paid by a palace ticket (Q-54, #167):** Hagia Irene costs 0 lira when Topkapı
  Palace is visited on the same day (its ticket is valid for one day), the Painting Museum when
  Dolmabahçe Palace is in the same route, for both visitor types (PO, 15 Dec). The rule is keyed by
  the places' OSM identity (`SHARED_TICKETS`) and holds for the total, the day totals and the
  budget check alike, so the traveler never pays twice. Such a visit gets no fee warning.
- **Transport and day totals of a stored route (FR-54, #115):** the total above minus the stops'
  known costs is the transport estimate, the same on every day; `split_total` takes it from the
  stored stops and total, so a later change of the settings does not change a planned route.

Keeping the planned cost of visits that stay in a route after an edit (BR-01, FR-43) belongs to the
edit flow (WBS-6.2, WBS-7.1); `check_costs` prices every visit with the current fee.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import Category, Place, PlaceFee
from app.route_engine.warning_codes import (
    BUDGET_BELOW_ESTIMATES,
    BUDGET_EXCEEDED,
    BUDGET_INCOMPLETE,
    FEE_ASSUMED_FREE,
    FEE_SYNTHETIC,
    FEE_UNKNOWN,
)
from app.schemas.route import Route, RouteWarning

VisitorType = Literal["foreign", "citizen"]
OsmIdentity = tuple[str, int]  # (osm_type, osm_id), as in `places`
BudgetLevel = Literal["economy", "mid_range", "high"]

CENT = Decimal("0.01")


@dataclass(frozen=True)
class SharedTicket:
    """A place whose admission is part of another place's ticket (Q-54, #167)."""

    parent: OsmIdentity
    dependent: OsmIdentity
    same_day: bool  # True: only on the parent's day; False: anywhere in the route


SHARED_TICKETS = (
    SharedTicket(("way", 335415778), ("relation", 4742554), same_day=True),  # Topkapı, Hagia Irene
    SharedTicket(("way", 24826707), ("way", 175523076), same_day=False),  # Dolmabahçe, Painting M.
)
# The places a palace ticket may pay for. An edit prices them again instead of keeping their
# planned cost (FR-43), so a visit planned at 0 TL is charged once its palace is gone.
COVERABLE = frozenset(ticket.dependent for ticket in SHARED_TICKETS)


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
    identity: OsmIdentity | None = None  # for the shared tickets of Q-54; None = no such rule


@dataclass(frozen=True)
class Fee:
    amount_try: Decimal | None  # None = unknown, 0 = free
    synthetic: bool = False
    assumed_free: bool = False  # taken from the category default (Q-53)
    row: FeeRow | None = None  # the published row it was taken from; None for a default or unknown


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


def _to_lira(amount: Decimal) -> Decimal:
    return amount.quantize(CENT, rounding=ROUND_HALF_UP)


def lookup_fee(place: PlaceFees, visitor_type: VisitorType, eur_try_rate: Decimal) -> Fee:
    """Fee of a visit in lira (FR-35, FR-42, BR-01, BR-03; Q-53, Q-59, CR-14)."""
    if not isinstance(eur_try_rate, Decimal):
        raise TypeError("eur_try_rate must be a Decimal, never a float (NFR-28)")
    by_type = {row.visitor_type: row for row in place.rows}
    row = by_type.get(visitor_type) or by_type.get("standard")
    if row is not None:
        amount = row.amount * eur_try_rate if row.currency == "EUR" else row.amount
        return Fee(_to_lira(amount), row.is_synthetic, row=row)
    if place.fee_status == "default":
        default_fee = Decimal("0") if place.default_fee_try is None else place.default_fee_try
        return Fee(_to_lira(default_fee), assumed_free=True)
    if place.fee_status != "unknown" and place.default_fee_try is not None:
        return Fee(_to_lira(place.default_fee_try), assumed_free=True)
    return Fee(None)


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
) -> CostCheck:
    """Price the visits, add up the route and compare it with the budget. Implements FR-35, FR-42.

    `places` must hold every visited place (`load_place_fees`); a missing one raises KeyError.
    Stop warnings come first, in route order, then the route warnings.
    """
    covered = shared_ticket_visits(route, places)
    stop_warnings: list[RouteWarning] = []
    total = Decimal("0.00")
    complete = True
    days = []
    for day in route.days:
        stops = []
        for stop in day.stops:
            if stop.kind == "meal":
                if stop.cost_try is None:
                    raise ValueError(
                        f"the meal break at day {day.day_number}, position {stop.position} "
                        "has no cost; meal breaks get their estimate when they are placed"
                    )
                total += stop.cost_try
                stops.append(stop)
                continue

            place_id = stop.place_id
            if place_id is None:  # pragma: no cover - the Route model requires it for a visit
                raise ValueError("a visit needs a place_id")
            fee = (
                Fee(Decimal("0.00"))
                if place_id in covered
                else lookup_fee(places[place_id], visitor_type, eur_try_rate)
            )
            where = {"day": day.day_number, "position": stop.position}
            if fee.amount_try is None:
                complete = False
                stop_warnings.append(RouteWarning(code=FEE_UNKNOWN, **where))
            else:
                total += fee.amount_try
                if fee.synthetic:
                    stop_warnings.append(RouteWarning(code=FEE_SYNTHETIC, **where))
                if fee.assumed_free:
                    stop_warnings.append(RouteWarning(code=FEE_ASSUMED_FREE, **where))
            stops.append(stop.model_copy(update={"cost_try": fee.amount_try}))
        days.append(day.model_copy(update={"stops": stops}))

    total += plan.transport_try * len(route.days)

    route_warnings: list[RouteWarning] = []
    exceeded = total > budget_try
    if not complete and not exceeded:
        route_warnings.append(RouteWarning(code=BUDGET_INCOMPLETE))
    if budget_try < plan.per_day * len(route.days):
        route_warnings.append(RouteWarning(code=BUDGET_BELOW_ESTIMATES))
    if exceeded:
        route_warnings.append(RouteWarning(code=BUDGET_EXCEEDED))

    priced = route.model_copy(update={"days": days, "total_cost_try": total})
    return CostCheck(priced, total, complete, stop_warnings + route_warnings)


def shared_ticket_visits(route: Route, places: Mapping[int, PlaceFees]) -> set[int]:
    """The visited places whose admission another visit's ticket already pays. Implements Q-54.

    A place is visited at most once in a route (BR-04). A place without an identity is never
    covered and covers nothing.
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
        if not ticket.same_day or day_of[parent] == day_of[dependent]:
            covered.add(dependent)
    return covered


def split_total(route: Route) -> RouteTotals:
    """The transport estimate of a priced route and each day's cost. Implements FR-54 (FR-35).

    `check_costs` builds the total as the stops' known costs + the daily transport estimate * days
    (NFR-28), so the total minus the known costs is the transport, split equally between the days,
    and the days' costs add up to the total exactly. A total below the known costs, or a transport
    that does not split into whole 0.01 lira per day, was not built that way and raises ValueError.
    """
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
    """Fee rows, the category default and the OSM identity of the given places, in two queries.

    Implements FR-35 (the data BR-01 and Q-54 need). Raises LookupError for an unknown place id.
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
