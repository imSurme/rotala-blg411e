"""Manual edits of a stored route: remove, move or add a visit (WBS-7.1, issue #73).

Implements FR-50 to FR-53 and FR-43 (BR-01, BR-04, BR-06). Each change is applied exactly as the
traveler asked and the route is recalculated in that order at once; it is never reordered,
repaired or undone, and problems become warnings (FR-53, UC-06 step 4).

- **What belongs to a visit stays with it:** visits are matched by `place_id`. A visit that stays
  keeps its explanation and the cost it was planned with (`null` = unknown, `0.00` = free), with
  its synthetic or assumed-free flag, read from its stored warning (FR-43, BR-01). Only an added
  visit gets its place's current fee, with Q-59's rule for an unknown one (`lookup_fee`). So
  does a visit a palace ticket may pay for, when it was planned before admission pricing (Q-54,
  #167): it is free only while its palace is in the route (`check_costs`).
- **The day plan is built again** with `build_timeline` from the visits in the new order: the
  stored start date and pace, the traveler's walking limit, every visited place's visit time and
  hours (an inactive place included), both travel modes between the places and, with an
  accommodation, from it. A leg the routing service cannot give is a straight-line estimate with
  `TRAVEL_ESTIMATED` (FR-32, UC-06 E2).
- **Warnings** of the timeline, the costs, the opening hours and the daily load replace the
  stored ones of those codes. Stored warnings of other codes without a position (e.g. a required
  place that could not be scheduled, FR-41) stay; positioned ones of other codes are dropped,
  because their positions would point at other stops after the change (Celil, 27 Nov; confirmed
  by Mustafa on #84, 4 Dec). `PLACE_INACTIVE` is never stored (Q-66).
- **PO decisions of 5 Dec** (docs/QUESTIONS.md): an added place is the day's last visit (Q-67)
  and has no explanation and no warning for that (Q-68); an edit that would make a day end after
  48:00 is refused (`DayDoesNotFitError`, Q-69).

The caller locks the route (`lock_route_for_change`), stores the result with
`replace_route_plan`, builds its answer while the row is still locked and commits once
(NFR-05). Nothing is written before the change is known to be valid, except travel times the
routing service gave, which `get_travel_matrix` caches in the same transaction.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Literal

from geoalchemy2 import Geometry
from sqlalchemy import cast, func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import Place, Route, RouteStop
from app.route_engine.admission_catalog import admission_catalog
from app.route_engine.costs import (
    COVERABLE,
    FeeRow,
    PlaceFees,
    check_costs,
    day_plan_costs,
    load_place_fees,
)
from app.route_engine.distance import (
    Coordinate,
    OrsClient,
    StraightLine,
    get_travel_from_point,
    get_travel_matrix,
    get_travel_to_point,
    straight_line_from_settings,
)
from app.route_engine.hours import check_opening_hours, load_place_hours
from app.route_engine.load import check_day_load, daily_load_limit
from app.route_engine.timeline import (
    DayAccommodationPlan,
    TravelTimes,
    accommodation_days_from_constraints,
    build_timeline,
    day_plan_times_by_day,
    load_visit_minutes,
    with_transit_travel_times,
)
from app.route_engine.validate import PlaceData
from app.route_engine.warning_codes import (
    BUDGET_BELOW_ESTIMATES,
    BUDGET_EXCEEDED,
    BUDGET_INCOMPLETE,
    DAY_DOES_NOT_FIT,
    DAY_OVERLOADED,
    DAY_WINDOW_EXCEEDED,
    FEE_ASSUMED_FREE,
    FEE_SYNTHETIC,
    FEE_UNKNOWN,
    HOURS_UNKNOWN,
    HOURS_UNVERIFIED,
    MEAL_OUTSIDE_WINDOW,
    PLACE_CLOSED,
    PLACE_INACTIVE,
    PRAYER_TIMES,
    TRAVEL_ESTIMATED,
)
from app.schemas import route as route_format
from app.schemas.admission_pricing import VisitAdmissionPricing
from app.schemas.candidate import RouteConstraints
from app.schemas.llm_route import MAX_VISITS_PER_DAY as MAX_VISITS_PER_DAY
from app.transit import service as transit_service

MEAL_BREAKS_PER_DAY = 2

# The codes an edit computes again; stored warnings of these codes are replaced.
RECALCULATED_CODES = frozenset(
    {
        PLACE_CLOSED,
        HOURS_UNKNOWN,
        HOURS_UNVERIFIED,
        PRAYER_TIMES,
        FEE_UNKNOWN,
        FEE_SYNTHETIC,
        FEE_ASSUMED_FREE,
        BUDGET_INCOMPLETE,
        BUDGET_EXCEEDED,
        BUDGET_BELOW_ESTIMATES,
        TRAVEL_ESTIMATED,
        MEAL_OUTSIDE_WINDOW,
        DAY_OVERLOADED,
        DAY_WINDOW_EXCEEDED,
        DAY_DOES_NOT_FIT,
        PLACE_INACTIVE,
    }
)

LAST_VISIT_OF_DAY = "The only visit of a day cannot be removed"
PLACE_NOT_IN_ROUTE = "This place is not in the route"
CANNOT_MOVE_UP = "The first visit of a day cannot move up"
CANNOT_MOVE_DOWN = "The last visit of a day cannot move down"
PLACE_NOT_FOUND = "This place is not available"
PLACE_ALREADY_IN_ROUTE = "This place is already in the route"
DAY_OUT_OF_RANGE = "Choose one of the days of the trip"
DAY_FULL = f"This day already has {MAX_VISITS_PER_DAY} visits"

Direction = Literal["up", "down"]


class EditRefusedError(Exception):
    """A change that cannot be made; the route stays as it was. The message names no value."""

    def __init__(self, field: str, error_type: str, message: str, *, location: str) -> None:
        super().__init__(message)
        self.field = field
        self.error_type = error_type
        self.location = location


class DayDoesNotFitError(Exception):
    """The change would make these days end after 48:00 (`MAX_MINUTE`); refused by Q-69."""

    def __init__(self, days: Sequence[int]) -> None:
        self.days = list(days)
        listed = ", ".join(str(day) for day in self.days)
        super().__init__(
            f"This change would make day {listed} end after the next night, so it is not stored"
        )


@dataclass(frozen=True)
class PlannedVisit:
    """A visit with what was planned for it (FR-43). An added visit has no plan yet."""

    place_id: int
    cost_try: Decimal | None = None
    explanation: str | None = None
    synthetic: bool = False
    assumed_free: bool = False
    added: bool = False
    admission: VisitAdmissionPricing | None = None


Days = list[list[PlannedVisit]]


def planned_visits(db: Session, route: Route) -> Days:
    """The visits of each day in order, with their planned costs, flags and explanations."""
    snapshot = route.pricing_snapshot()
    pricing = {visit.place_id: visit for visit in snapshot.visits} if snapshot else {}
    flags: dict[tuple[int, int], set[str]] = {}
    for warning in route.warnings:
        if warning.get("position") is not None:
            flags.setdefault((warning["day"], warning["position"]), set()).add(warning["code"])
    days: Days = [[] for _ in range(route.day_count)]
    rows = db.execute(
        select(
            RouteStop.day_number,
            RouteStop.position,
            RouteStop.place_id,
            RouteStop.cost_try,
            RouteStop.explanation,
        )
        .where(RouteStop.route_id == route.id, RouteStop.kind == "visit")
        .order_by(RouteStop.day_number, RouteStop.position)
    )
    for row in rows:
        codes = flags.get((row.day_number, row.position), set())
        days[row.day_number - 1].append(
            PlannedVisit(
                place_id=row.place_id,
                cost_try=row.cost_try,
                explanation=row.explanation,
                synthetic=FEE_SYNTHETIC in codes,
                assumed_free=FEE_ASSUMED_FREE in codes,
                admission=pricing.get(row.place_id),
            )
        )
    return days


def remove_visit(days: Days, place_id: int) -> Days:
    """The days without the visit. Implements FR-50 (UC-06 A4: never a day's only visit)."""
    day, index = _find(days, place_id)
    if len(days[day]) == 1:
        raise EditRefusedError("place_id", "last_visit_of_day", LAST_VISIT_OF_DAY, location="path")
    changed = [list(visits) for visits in days]
    del changed[day][index]
    return changed


def move_visit(days: Days, place_id: int, direction: Direction) -> Days:
    """The days with the visit swapped with the previous or next visit of its day (FR-51).

    Meal breaks do not count: they are placed again (FR-37). The first visit cannot move up and
    the last cannot move down (UC-06 A3).
    """
    day, index = _find(days, place_id)
    other = index - 1 if direction == "up" else index + 1
    if not 0 <= other < len(days[day]):
        message = CANNOT_MOVE_UP if direction == "up" else CANNOT_MOVE_DOWN
        raise EditRefusedError("direction", "cannot_move", message, location="body")
    changed = [list(visits) for visits in days]
    changed[day][index], changed[day][other] = changed[day][other], changed[day][index]
    return changed


def add_visit(db: Session, days: Days, place_id: int, day: int) -> Days:
    """The days with the place as the last visit of `day`. Implements FR-52 (BR-04, FR-65).

    The place must be active (also when it was deactivated after the search) and not yet in the
    route; the day must be one of the trip's and have fewer than 13 visits. It goes last (Q-67) and
    has no explanation (Q-68).
    """
    if not db.scalar(select(Place.is_active).where(Place.id == place_id)):
        raise EditRefusedError("place_id", "place_not_found", PLACE_NOT_FOUND, location="body")
    if any(visit.place_id == place_id for visits in days for visit in visits):
        raise EditRefusedError(
            "place_id", "place_already_in_route", PLACE_ALREADY_IN_ROUTE, location="body"
        )
    if not 1 <= day <= len(days):
        raise EditRefusedError("day", "day_out_of_range", DAY_OUT_OF_RANGE, location="body")
    if len(days[day - 1]) >= MAX_VISITS_PER_DAY:
        raise EditRefusedError("day", "day_full", DAY_FULL, location="body")
    changed = [list(visits) for visits in days]
    changed[day - 1].append(PlannedVisit(place_id=place_id, added=True))
    return changed


def with_place_removed(constraints: Mapping[str, Any], place_id: int) -> dict[str, Any]:
    """BR-06: a removed place is no longer required and is left out of later generations."""
    return _with_places(
        constraints, place_id, into="removed_place_ids", out_of="required_place_ids"
    )


def with_place_required(constraints: Mapping[str, Any], place_id: int) -> dict[str, Any]:
    """BR-06: an added place is required and no longer removed."""
    return _with_places(
        constraints, place_id, into="required_place_ids", out_of="removed_place_ids"
    )


def recalculate(
    db: Session,
    route: Route,
    days: Days,
    *,
    settings: Settings,
    client: OrsClient | None,
    budget_try: Decimal | None = None,
    max_walking_minutes: int | None = None,
    place_data: PlaceData | None = None,
    pace: str | None = None,
    budget_level: str | None = None,
    accommodation_days: Mapping[int, DayAccommodationPlan] | None = None,
    day_start_minute: int | None = None,
    day_end_minute: int | None = None,
    lunch_minute: int | None = None,
    dinner_minute: int | None = None,
    meal_minutes: int | None = None,
    day_hours_overrides: Mapping[int, Any] | None = None,
    meal_times_overrides: Mapping[int, Any] | None = None,
    visit_minutes_overrides: Mapping[int, int] | None = None,
    transport_mode: str | None = None,
    transit_modes: Sequence[str] | None = None,
    start_date: date | None = None,
    visitor_type: str | None = None,
    reprice_visits: bool = False,
) -> route_format.Route:
    """The route of `days` in the traveler's order, priced, with all its warnings (FR-53).

    Raises `DayDoesNotFitError` when a day would end after 48:00. The travel times the routing
    service gives are cached in the session's transaction (`get_travel_matrix`).

    `budget_try`, `max_walking_minutes`, `pace`, `budget_level`, `accommodation_days`,
    `day_start_minute`, `day_end_minute` and `visit_minutes_overrides` replace the route's stored
    values for a text edit (WBS-6.2, CR-16); `route` is not changed, and `replace_route_plan`
    stores them with the plan, so `version` increases by exactly one (BR-10).
    """
    place_ids = [visit.place_id for visits in days for visit in visits]
    stored_constraints = RouteConstraints.model_validate(route.constraints)
    times, day_times = day_plan_times_by_day(
        settings,
        day_start_minute=(
            stored_constraints.day_start_minute if day_start_minute is None else day_start_minute
        ),
        day_end_minute=(
            stored_constraints.day_end_minute if day_end_minute is None else day_end_minute
        ),
        lunch_minute=(stored_constraints.lunch_minute if lunch_minute is None else lunch_minute),
        dinner_minute=(
            stored_constraints.dinner_minute if dinner_minute is None else dinner_minute
        ),
        meal_minutes=(stored_constraints.meal_minutes if meal_minutes is None else meal_minutes),
        day_hours_overrides=(
            stored_constraints.day_hours_overrides
            if day_hours_overrides is None
            else day_hours_overrides
        ),
        meal_times_overrides=(
            stored_constraints.meal_times_overrides
            if meal_times_overrides is None
            else meal_times_overrides
        ),
    )
    effective_level = route.budget_level if budget_level is None else budget_level
    effective_pace = route.pace if pace is None else pace
    plan = day_plan_costs(settings, effective_level)
    effective_acc = (
        accommodation_days_from_constraints(stored_constraints.accommodation_stops)
        if accommodation_days is None
        else dict(accommodation_days)
    )
    overrides = (
        stored_constraints.visit_minutes_overrides
        if visit_minutes_overrides is None
        else visit_minutes_overrides
    )
    effective_start = route.start_date if start_date is None else start_date
    effective_visitor_type = route.visitor_type if visitor_type is None else visitor_type
    effective_transport = (
        stored_constraints.transport_mode if transport_mode is None else transport_mode
    )
    effective_transit_modes = (
        stored_constraints.transit_modes if transit_modes is None else list(transit_modes)
    )
    visit_minutes = {**load_visit_minutes(db, place_ids), **overrides}
    hours = load_place_hours(db, place_ids)
    raw_travel = _travel_times(
        db,
        route,
        days,
        client,
        straight_line=straight_line_from_settings(settings),
        accommodation_days=effective_acc,
    )
    effective_travel = (
        with_transit_travel_times(raw_travel) if effective_transport == "transit" else raw_travel
    )
    effective_walk = (
        stored_constraints.max_walking_minutes
        if max_walking_minutes is None
        else max_walking_minutes
    )
    visits_by_day = [[visit.place_id for visit in visits] for visits in days]
    built, timeline_warnings = build_timeline(
        visits_by_day,
        start_date=effective_start,
        visit_minutes=visit_minutes,
        travel=effective_travel,
        hours=hours,
        plan=plan,
        max_walking_minutes=effective_walk,
        times=times,
        day_times=day_times or None,
        accommodation_days=effective_acc,
    )
    if built is None:
        raise DayDoesNotFitError([w.day for w in timeline_warnings if w.code == DAY_DOES_NOT_FIT])

    if effective_transport == "transit":
        stay_coord: Coordinate | None = None
        if route.accommodation_location is not None:
            geometry = cast(Route.accommodation_location, Geometry)
            row = db.execute(
                select(func.ST_Y(geometry), func.ST_X(geometry)).where(Route.id == route.id)
            ).one_or_none()
            if row is not None and row[0] is not None and row[1] is not None:
                stay_coord = Coordinate(lat=row[0], lon=row[1])
        pairs, from_start, to_start = transit_service.fetch_transit_durations(
            db,
            built.days,
            start_date=effective_start,
            accommodation=stay_coord,
            allowed_modes=effective_transit_modes,
            settings=settings,
            account=route.user_id,
            day_start=times.day_start,
            deadline_seconds=5.0,
            cached_only=True,  # the route row is locked: no network call (CR-16, NFR-04)
        )
        if pairs or from_start or to_start:
            refined, refined_warnings = build_timeline(
                visits_by_day,
                start_date=effective_start,
                visit_minutes=visit_minutes,
                travel=with_transit_travel_times(
                    raw_travel,
                    actual_transit=pairs,
                    actual_from_start=from_start,
                    actual_to_start=to_start,
                ),
                hours=hours,
                plan=plan,
                max_walking_minutes=effective_walk,
                times=times,
                day_times=day_times or None,
                accommodation_days=effective_acc,
            )
            if refined is not None:
                built, timeline_warnings = refined, refined_warnings

    visits = {visit.place_id: visit for planned in days for visit in planned}
    snapshot = route.pricing_snapshot()
    catalog = admission_catalog(settings, has_snapshot=snapshot is not None)
    if reprice_visits:
        fees = load_place_fees(db, place_ids)
    else:
        fees = (
            load_place_fees(db, place_ids)  # every identity, for the shared tickets too (Q-54)
            if place_data is None
            else dict(place_data.fees)
        )
        fees.update(
            {
                place_id: planned_fee(visit, fees.get(place_id))
                for place_id, visit in visits.items()
                if not visit.added
            }
        )
    costs = check_costs(
        built,
        places=fees,
        visitor_type=effective_visitor_type,
        budget_try=route.budget_try if budget_try is None else budget_try,
        plan=plan,
        eur_try_rate=settings.eur_try_rate,
        start_date=effective_start,
        catalog=catalog,
        previous_purchase=snapshot.purchase if snapshot else None,
    )
    priced = costs.route
    day_ends = {d: t.day_end for d, t in day_times.items()} if day_times else None
    computed = [
        *timeline_warnings,
        *check_opening_hours(priced, effective_start, hours),
        *costs.warnings,
        *check_day_load(
            priced, daily_load_limit(settings, effective_pace), times.day_end, day_ends=day_ends
        ),
    ]
    for stored in map(route_format.RouteWarning.model_validate, route.warnings):
        if stored.code in RECALCULATED_CODES or stored.position is not None or stored in computed:
            continue
        if stored.place_id in visits:  # FR-41: a required place left out is in the route again
            continue
        computed.append(stored)  # kept: a code this edit does not compute, without a position
    warnings = sorted(computed, key=_warning_order)
    return route_format.Route(
        days=[
            day.model_copy(
                update={
                    "stops": [
                        stop
                        if stop.place_id is None
                        else stop.model_copy(
                            update={"explanation": visits[stop.place_id].explanation}
                        )
                        for stop in day.stops
                    ]
                }
            )
            for day in priced.days
        ],
        total_cost_try=priced.total_cost_try,
        total_travel_minutes=priced.total_travel_minutes,
        warnings=warnings,
        admission_pricing=priced.admission_pricing,
    )


def _find(days: Days, place_id: int) -> tuple[int, int]:
    for day, visits in enumerate(days):
        for index, visit in enumerate(visits):
            if visit.place_id == place_id:
                return day, index
    raise EditRefusedError("place_id", "place_not_in_route", PLACE_NOT_IN_ROUTE, location="path")


def _with_places(
    constraints: Mapping[str, Any], place_id: int, *, into: str, out_of: str
) -> dict[str, Any]:
    changed = dict(constraints)
    changed[into] = [p for p in changed.get(into, []) if p != place_id] + [place_id]
    changed[out_of] = [p for p in changed.get(out_of, []) if p != place_id]
    RouteConstraints.model_validate(changed)  # stored only when valid (DatabaseSchema §3.3)
    return changed


def planned_fee(visit: PlannedVisit, current: PlaceFees | None = None) -> PlaceFees:
    """Use the kept quote and evidence, or the amount and flags of a pre-snapshot visit (FR-43).

    A pre-snapshot visit a palace ticket may pay for (Q-54, `COVERABLE`) keeps the current fee
    instead: its planned cost may be the 0 TL of the shared ticket, which must go once the palace
    leaves the route.
    """
    identity = current.identity if current else None
    if visit.admission is None and current is not None and identity in COVERABLE:
        return current
    if visit.admission is not None:
        return PlaceFees(
            rows=(),
            default_fee_try=None,
            identity=identity,
            retained_quote=visit.admission.original_fee,
            retained_additional=visit.admission.additional_charges,
            legacy_fee=visit.admission.legacy_fee,
        )
    retained = {"identity": identity, "retained_additional": (), "legacy_fee": True}
    if visit.cost_try is None:
        return PlaceFees(rows=(), default_fee_try=None, fee_status="unknown", **retained)
    if visit.assumed_free:
        return PlaceFees(rows=(), default_fee_try=visit.cost_try, fee_status="default", **retained)
    row = FeeRow("standard", visit.cost_try, "TRY", visit.synthetic)
    return PlaceFees(rows=(row,), default_fee_try=None, fee_status="osm", **retained)


def _travel_times(
    db: Session,
    route: Route,
    days: Days,
    client: OrsClient | None,
    *,
    straight_line: StraightLine,
    accommodation_days: Mapping[int, DayAccommodationPlan] | None = None,
) -> TravelTimes:
    """Both modes between the places and, with an accommodation, from/to it (FR-31, FR-33, CR-16).

    A day starts at the accommodation; legs back to the accommodation are requested only when at
    least one day has an accommodation stop (midday break or end-of-day return).
    """
    place_ids = [visit.place_id for visits in days for visit in visits]
    walking = get_travel_matrix(db, place_ids, "walking", client, straight_line=straight_line)
    driving = get_travel_matrix(db, place_ids, "driving", client, straight_line=straight_line)
    start = _accommodation(db, route)
    if start is None:
        return TravelTimes(walking, driving)
    acc = accommodation_days or {}
    has_midday = any(plan.midday_minutes is not None for plan in acc.values())
    has_return = any(plan.active for plan in acc.values())
    from_targets = place_ids if has_midday else [visits[0].place_id for visits in days if visits]
    to_targets = (
        place_ids
        if has_midday
        else [
            visits[-1].place_id
            for index, visits in enumerate(days)
            if visits and acc.get(index + 1, DayAccommodationPlan()).return_end
        ]
    )
    return TravelTimes(
        walking,
        driving,
        get_travel_from_point(
            db, start, from_targets, "walking", client, straight_line=straight_line
        ),
        get_travel_from_point(
            db, start, from_targets, "driving", client, straight_line=straight_line
        ),
        get_travel_to_point(db, to_targets, start, "walking", client, straight_line=straight_line)
        if has_return and to_targets
        else {},
        get_travel_to_point(db, to_targets, start, "driving", client, straight_line=straight_line)
        if has_return and to_targets
        else {},
    )


def _accommodation(db: Session, route: Route) -> Coordinate | None:
    if route.accommodation_location is None:
        return None
    geometry = cast(Route.accommodation_location, Geometry)
    lat, lon = db.execute(
        select(func.ST_Y(geometry), func.ST_X(geometry)).where(Route.id == route.id)
    ).one()
    return Coordinate(lat=lat, lon=lon)


def _warning_order(warning: route_format.RouteWarning) -> tuple[bool, int, int]:
    """Order warnings by day, its stops, then the route, as in validation. Implements FR-53."""
    return (warning.day is None, warning.day or 0, warning.position or 0)
