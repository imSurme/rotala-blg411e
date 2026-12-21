"""One entry point that builds and checks a route (WBS-5.3a, issue #52).

Implements the checks of UC-08 in one call: the timeline (FR-30, FR-33, FR-37), the opening hours
(FR-34), the costs (FR-35) and the daily load and day window (FR-36), with their FR-42 warnings.
Reordering (FR-38) and repair (FR-39 to FR-41) build on it in WBS-5.3b-d.

- `validate_route` takes the ordered visits of each day; `revalidate_route` takes a route that
  already has its meals and replaces them (FR-37). Neither needs a database: everything they read
  is in `PlaceData` and `TripRules`, so the repair can call them many times for candidate routes.
  `load_place_data` reads the data once.
- **Violations** are the failed checks of FR-34 to FR-36, which FR-39 repairs and FR-40 counts:
  a closed visit, the budget exceeded, a day above its load, past the day window, or one that
  does not fit at all. Other warnings (unknown hours or fees, estimated legs, a meal outside its
  window, prayer times) are information for the traveler, not violations.
- **Warnings** are in route order: by day, the day's own warnings before its stops' warnings,
  stops by position, and the route's warnings last. The returned route carries them.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.route_engine.admission_catalog import AdmissionCatalog
from app.route_engine.costs import (
    DayPlanCosts,
    PlaceFees,
    VisitorType,
    check_costs,
    load_place_fees,
)
from app.route_engine.distance import (
    Coordinate,
    OrsClient,
    StraightLine,
    get_travel_from_point,
    get_travel_matrix,
    get_travel_to_point,
)
from app.route_engine.hours import PlaceHours, check_opening_hours, load_place_hours
from app.route_engine.load import check_day_load
from app.route_engine.timeline import (
    BR_11_TIMES,
    DayAccommodationPlan,
    DayCache,
    DayPlanTimes,
    TravelTimes,
    build_timeline,
    load_visit_minutes,
)
from app.route_engine.warning_codes import (
    BUDGET_EXCEEDED,
    DAY_DOES_NOT_FIT,
    DAY_OVERLOADED,
    DAY_WINDOW_EXCEEDED,
    PLACE_CLOSED,
)
from app.schemas.admission_pricing import CardPurchase
from app.schemas.route import Route, RouteWarning

# The failed checks of FR-34 to FR-36 (FR-39, FR-40).
VIOLATIONS = frozenset(
    {PLACE_CLOSED, BUDGET_EXCEEDED, DAY_OVERLOADED, DAY_WINDOW_EXCEEDED, DAY_DOES_NOT_FIT}
)


@dataclass(frozen=True)
class PlaceData:
    """What the checks need about the places a route may visit (`load_place_data`)."""

    hours: Mapping[int, PlaceHours]
    fees: Mapping[int, PlaceFees]
    visit_minutes: Mapping[int, int]
    travel: TravelTimes


@dataclass(frozen=True)
class TripRules:
    """What the trip request and the settings fix for every check (BR-11)."""

    start_date: date
    visitor_type: VisitorType
    budget_try: Decimal
    plan: DayPlanCosts  # `day_plan_costs(settings, budget_level)`
    eur_try_rate: Decimal
    load_limit: int  # `daily_load_limit(settings, pace)`
    times: DayPlanTimes = BR_11_TIMES  # `day_plan_times(settings)`
    day_times: Mapping[int, DayPlanTimes] | None = None  # per-day overrides (CR-16)
    max_walking_minutes: int | None = None  # the traveler's lower limit (FR-33)
    admission_catalog: AdmissionCatalog | None = None
    previous_purchase: CardPurchase | None = None
    accommodation_days: Mapping[int, DayAccommodationPlan] | None = None  # CR-16


@dataclass(frozen=True)
class Validation:
    route: Route | None  # None when a day does not fit (DAY_DOES_NOT_FIT)
    warnings: list[RouteWarning]
    total_try: Decimal | None  # known costs; None without a route
    complete: bool  # False when a fee is unknown (the total is a lower bound)

    @property
    def violations(self) -> int:
        """The number of failed checks of FR-34 to FR-36 (FR-39, FR-40)."""
        return sum(warning.code in VIOLATIONS for warning in self.warnings)


def _route_order(warning: RouteWarning) -> tuple[bool, int, bool, int]:
    return (
        warning.day is None,
        warning.day or 0,
        warning.position is not None,
        warning.position or 0,
    )


def validate_route(
    visits_by_day: Sequence[Sequence[int]],
    data: PlaceData,
    rules: TripRules,
    *,
    cache: DayCache | None = None,
) -> Validation:
    """Build the timeline of the visits and run every check. Implements FR-30 to FR-37, FR-42.

    `visits_by_day` are the ordered place ids of each day. Every place must be in `data`; a
    missing one raises KeyError. When a day does not fit (FR-36), there is no route to price or
    check further, and only the timeline's warnings are returned. `cache` is `build_timeline`'s,
    for one `data` and `rules`.
    """
    route, timeline_warnings = build_timeline(
        visits_by_day,
        start_date=rules.start_date,
        visit_minutes=data.visit_minutes,
        travel=data.travel,
        hours=data.hours,
        plan=rules.plan,
        max_walking_minutes=rules.max_walking_minutes,
        times=rules.times,
        day_times=rules.day_times,
        cache=cache,
        accommodation_days=rules.accommodation_days,
    )
    if route is None:
        return Validation(None, sorted(timeline_warnings, key=_route_order), None, False)

    costs = check_costs(
        route,
        places=data.fees,
        visitor_type=rules.visitor_type,
        budget_try=rules.budget_try,
        plan=rules.plan,
        eur_try_rate=rules.eur_try_rate,
        start_date=rules.start_date,
        catalog=rules.admission_catalog,
        previous_purchase=rules.previous_purchase,
    )
    day_ends = {d: t.day_end for d, t in rules.day_times.items()} if rules.day_times else None
    warnings = sorted(
        timeline_warnings
        + check_opening_hours(route, rules.start_date, data.hours)
        + costs.warnings
        + check_day_load(route, rules.load_limit, rules.times.day_end, day_ends=day_ends),
        key=_route_order,
    )
    checked = costs.route.model_copy(update={"warnings": warnings})
    return Validation(checked, warnings, costs.total_try, costs.complete)


def visits_of(route: Route) -> list[list[int]]:
    """The ordered place ids of each day of a route; its meal breaks are left out (FR-37)."""
    return [
        [stop.place_id for stop in day.stops if stop.place_id is not None] for day in route.days
    ]


def revalidate_route(route: Route, data: PlaceData, rules: TripRules) -> Validation:
    """Validate a route that already has its timeline and meals, e.g. a stored route after an edit.

    Implements FR-37 (meal breaks are placed again, never added) and the checks of FR-43. The
    visits are built again from their place ids, so their planned costs, explanations and labels
    are not kept; re-attaching them to the visits that stay in the route (BR-01) is the edit
    flow's job (WBS-6.2, WBS-7.1).
    """
    return validate_route(visits_of(route), data, rules)


def load_place_data(
    session: Session,
    place_ids: Sequence[int],
    *,
    ors: OrsClient | None,
    straight_line: StraightLine,
    accommodation: Coordinate | None = None,
    include_accommodation_return: bool = False,
) -> PlaceData:
    """Hours, fees, visit times and travel times of the given places. Implements FR-31, FR-34,
    FR-35 (the data the checks need).

    Travel times come from the cache or ORS, with the configured straight-line values as the
    fallback (FR-32, BR-11). New rows are written in the session's transaction, so the caller
    commits. Legs from the accommodation are asked for when one is given and never cached; legs
    back to the accommodation are requested only when `include_accommodation_return` is True.
    Raises LookupError for an unknown place id.
    """
    ids = list(dict.fromkeys(place_ids))
    need_return = accommodation is not None and include_accommodation_return
    travel = TravelTimes(
        walking=get_travel_matrix(session, ids, "walking", ors, straight_line=straight_line),
        driving=get_travel_matrix(session, ids, "driving", ors, straight_line=straight_line),
        walking_from_start=(
            {}
            if accommodation is None
            else get_travel_from_point(
                session, accommodation, ids, "walking", ors, straight_line=straight_line
            )
        ),
        driving_from_start=(
            {}
            if accommodation is None
            else get_travel_from_point(
                session, accommodation, ids, "driving", ors, straight_line=straight_line
            )
        ),
        walking_to_start=(
            {}
            if not need_return
            else get_travel_to_point(
                session, ids, accommodation, "walking", ors, straight_line=straight_line
            )
        ),
        driving_to_start=(
            {}
            if not need_return
            else get_travel_to_point(
                session, ids, accommodation, "driving", ors, straight_line=straight_line
            )
        ),
    )
    return PlaceData(
        hours=load_place_hours(session, ids),
        fees=load_place_fees(session, ids),
        visit_minutes=load_visit_minutes(session, ids),
        travel=travel,
    )


def with_visit_duration_overrides(data: PlaceData, overrides: Mapping[int, int]) -> PlaceData:
    """Return `data` with per-route visit duration overrides applied (CR-16)."""
    if not overrides:
        return data
    return PlaceData(
        hours=data.hours,
        fees=data.fees,
        visit_minutes={**data.visit_minutes, **overrides},
        travel=data.travel,
    )
