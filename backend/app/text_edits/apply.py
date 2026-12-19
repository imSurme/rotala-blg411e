"""Apply a parsed text edit to a stored route (WBS-6.2, #144).

Implements FR-23, FR-38, FR-39, FR-43, FR-47 (BR-04, BR-06, BR-13; Q-82, Q-84 to Q-86, Q-90 to
Q-92).

- **Merging** (`merge_edit`, no database): the parser's `RouteEdit` (absolute values, WBS-6.1)
  becomes the route's new budget, days, interests and `RouteConstraints`. A removed place moves
  into `removed_place_ids` and an added one into `required_place_ids` (BR-06); a weight for a
  category outside the interests adds it to them (Q-85), except "No X", which changes nothing
  and says so. A changed category weight or more days need the route LLM (Q-82); the rest is
  applied to the stored route here.
- **Without the route LLM** (`apply_without_llm`, PO decision of 14 Dec, Q-82):
  1. Removals, fewer days (the last days go; their required places move to a remaining day as
     an added place does, Q-84, so the daily load never drops one; only when every remaining day
     has 13 visits is it named in a notice and kept required, FR-41) and additions (Q-84; those
     with a named day first; a place of a dropped day is added like a new one with its planned
     cost, Q-92) are applied, and the only visit of a day is never left out (Q-86, after all
     changes). A refusal keeps the notices gathered before it.
  2. The days with an addition or a removal are reordered (FR-38); the others keep their order.
  3. The route is checked with the visits' planned costs (FR-43, BR-01). Without a failed check of
     FR-34 to FR-36 nothing else changes and a gap is not filled.
  4. With one, it is repaired (FR-39) with the candidates of the new constraints: never a
     required place, and the visits that stay keep their planned costs.
  5. The result is recalculated as a manual edit is (`recalculate`, FR-43): kept visits keep
     their costs and explanations, new ones get the current fee and no explanation (Q-68). A
     required visit that is no longer active or is closed on every trip day stays (the traveler
     did not ask to change it; FR-41 warns on the route view) and is named (Q-90 note); an
     addition the repair moved off its named day is named with the day it ended on (Q-91).
  A day that still does not fit (after 48:00) leaves the route unchanged (like Q-69).
- **Storing** (`store_edit`): one `replace_route_plan` with the new budget, days and interests,
  so `version` increases by exactly one (BR-10); the caller commits once (NFR-05).

Nothing here calls an LLM. The caller locks the route (`lock_route_for_change`) first.
"""

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Literal

from geoalchemy2 import Geometry
from sqlalchemy import cast, func, select
from sqlalchemy.orm import Session

from app.candidates.selection import resolve_closed_weekdays, select_candidates
from app.core.config import Settings
from app.llm.edit_parser import RouteEdit
from app.manual_edits.service import (
    MAX_VISITS_PER_DAY,
    DayDoesNotFitError,
    Days,
    PlannedVisit,
    planned_fee,
    planned_visits,
    recalculate,
    with_place_removed,
    with_place_required,
)
from app.models import Place, PlaceOpeningHours, Route, RouteInterest
from app.route_engine.admission_catalog import admission_catalog
from app.route_engine.costs import day_plan_costs
from app.route_engine.distance import (
    Coordinate,
    OrsClient,
    StraightLine,
    straight_line_from_settings,
)
from app.route_engine.load import daily_load_limit
from app.route_engine.reorder import reorder_day
from app.route_engine.repair import repair_route
from app.route_engine.timeline import day_plan_times
from app.route_engine.validate import PlaceData, TripRules, load_place_data, validate_route
from app.route_engine.warning_codes import DAY_DOES_NOT_FIT, DAY_OVERLOADED
from app.saved_routes.service import replace_route_plan
from app.schemas import route as route_format
from app.schemas.candidate import WEEKDAY_NAMES, CandidateQueryParams, RouteConstraints

DEFAULT_WEIGHT = 1  # a category without a stored weight (FR-22)

CENTS = Decimal("0.01")

NoticeCode = Literal[
    "category_not_an_interest",  # Q-85: "No X" when X is not an interest
    "last_visit_of_day",  # Q-86
    "day_full",  # Q-84: the named day has 13 visits
    "route_full",  # Q-84: every day has 13 visits
    # A required place that cannot be planned: no remaining day with room (fewer days, FR-41),
    # or inactive or closed on every trip day (Q-90).
    "required_place_unavailable",
    "day_does_not_fit",  # a day would end after 48:00 (like Q-69)
    "gaps_not_filled",  # Q-82: a weight of 0 without a usable LLM answer
    "too_few_places",  # FR-22: fewer candidates than days
    "required_places_do_not_fit",  # BR-04: more required places than the days hold
    # Q-91: an addition with a named day that the repair moved; `day` is the day it ended on.
    "place_moved_to_another_day",
]


@dataclass(frozen=True)
class Notice:
    """Why a part of the request changed nothing or could not be planned; codes, not texts."""

    code: NoticeCode
    place_id: int | None = None
    day: int | None = None
    category: str | None = None


@dataclass(frozen=True)
class MergedEdit:
    """The route's trip and constraints after the edit (stored by `store_edit`)."""

    budget_try: Decimal
    day_count: int
    interests: list[str]
    constraints: dict[str, Any]
    changed: bool  # False: nothing to store
    regenerate: bool  # Q-82: a category weight or more days need the route LLM
    notices: list[Notice] = field(default_factory=list)


@dataclass(frozen=True)
class Applied:
    plan: route_format.Route
    merged: MergedEdit
    notices: list[Notice]


@dataclass(frozen=True)
class Unchanged:
    notices: list[Notice]


def merge_edit(route: Any, interests: Sequence[str], edit: RouteEdit) -> MergedEdit:
    """The route's budget, days, interests and constraints after `edit`. Implements FR-47 (BR-06,
    Q-82, Q-85).

    `route` needs `budget_try`, `day_count` and `constraints` (a stored `Route`); nothing of it
    is changed. A weight equal to the stored one changes nothing.
    """
    stored = RouteConstraints.model_validate(route.constraints)
    constraints: dict[str, Any] = stored.model_dump()
    new_interests = list(interests)
    notices: list[Notice] = []
    weights_changed = False
    for category, weight in edit.category_weights.items():
        if category not in new_interests:
            if weight == 0:  # Q-85: nothing to leave out
                notices.append(Notice(code="category_not_an_interest", category=category))
                continue
            new_interests.append(category)  # Q-85: added with its weight ("more" = 2)
        elif stored.category_weights.get(category, DEFAULT_WEIGHT) == weight:
            continue
        constraints["category_weights"] = {**constraints["category_weights"], category: weight}
        weights_changed = True
    if edit.max_walking_minutes is not None:
        constraints["max_walking_minutes"] = edit.max_walking_minutes
    for place_id in edit.remove_place_ids:
        constraints = with_place_removed(constraints, place_id)
    for addition in edit.add_places:
        constraints = with_place_required(constraints, addition.place_id)

    # As stored (Numeric(10, 2)), so the answer shows "2600.00" before the route is read again.
    budget_try = route.budget_try if edit.budget_try is None else edit.budget_try.quantize(CENTS)
    day_count = route.day_count if edit.day_count is None else edit.day_count
    changed = (
        weights_changed
        or budget_try != route.budget_try
        or day_count != route.day_count
        or constraints != stored.model_dump()
        # A required place that is not planned stays at the tail of `required_place_ids` when it
        # is added again, but the addition still plans it (Deniz, #164).
        or bool(edit.add_places)
        or bool(edit.remove_place_ids)
    )
    return MergedEdit(
        budget_try=budget_try,
        day_count=day_count,
        interests=new_interests,
        constraints=constraints,
        changed=changed,
        regenerate=weights_changed or day_count > route.day_count,
        notices=notices,
    )


def apply_without_llm(
    db: Session,
    route: Route,
    edit: RouteEdit,
    *,
    settings: Settings,
    client: OrsClient | None,
    deadline: float,
    clock: Callable[[], float] = time.monotonic,
) -> Applied | Unchanged:
    """Apply an edit that needs no route LLM to the stored route. Implements FR-38, FR-39, FR-43,
    FR-47 (BR-04, BR-13; Q-82, Q-84, Q-86; PO decision of 14 Dec).

    `deadline` is a `clock()` value and bounds the reordering and the repair (BR-12). Raises
    ValueError for an edit that needs the route LLM (`merge_edit(...).regenerate`).
    """
    merged = merge_edit(route, interests_of(db, route), edit)
    if merged.regenerate:
        raise ValueError("this edit needs the route LLM (Q-82)")
    if not merged.changed:
        return Unchanged(notices=list(merged.notices))
    return apply_to_stored(
        db, route, edit, merged, settings=settings, client=client, deadline=deadline, clock=clock
    )


def apply_to_stored(
    db: Session,
    route: Route,
    edit: RouteEdit,
    merged: MergedEdit,
    *,
    settings: Settings,
    client: OrsClient | None,
    deadline: float,
    clock: Callable[[], float] = time.monotonic,
    dropped: frozenset[int] = frozenset(),
) -> Applied | Unchanged:
    """Steps 1 to 5 of the module docstring for `edit`, merged into `merged`.

    `dropped` are visits that go as removals do but are not stored as removed (BR-06): a weight
    of 0 without a usable LLM answer (Q-82). A day left without a visit gives `last_visit_of_day`
    with one of the places that left it.
    """
    notices = list(merged.notices)
    days = planned_visits(db, route)
    required = set(merged.constraints["required_place_ids"])
    touched: set[int] = set()  # day indexes with an addition or a removal

    removed = set(edit.remove_place_ids) | dropped
    removals = {(index, v.place_id) for index, day in enumerate(days) for v in day}
    removals = {(index, place_id) for index, place_id in removals if place_id in removed}
    days = [[v for v in day if v.place_id not in removed] for day in days]
    touched |= {index for index, _ in removals}

    added_ids = [a.place_id for a in edit.add_places]
    moved: list[PlannedVisit] = []
    # Q-92: a place of a dropped day counts as in the route no more; added again, it keeps its
    # planned cost (BR-01).
    left: dict[int, PlannedVisit] = {}
    if merged.day_count < len(days):  # BR-13: the last days go, their required places move
        left = {v.place_id: v for day in days[merged.day_count :] for v in day}
        moved = [v for v in left.values() if v.place_id in required and v.place_id not in added_ids]
        days = days[: merged.day_count]
        touched = {index for index in touched if index < merged.day_count}

    all_ids = [v.place_id for day in days for v in day] + [v.place_id for v in moved] + added_ids
    straight_line = straight_line_from_settings(settings)
    data = with_planned_fees(
        load_place_data(
            db,
            all_ids,
            ors=client,
            straight_line=straight_line,
            accommodation=accommodation_of(db, route),
        ),
        [*(v for day in days for v in day), *left.values()],
    )
    rules = rules_for(route, merged, settings)

    for visit in moved:  # as an added place (Q-84, PO 14 Dec)
        index = day_for(db, _ids(days), visit.place_id, data, rules)
        if index is None:  # every remaining day has 13 visits (BR-04, FR-41)
            notices.append(Notice(code="required_place_unavailable", place_id=visit.place_id))
            continue
        days[index].append(visit)
        touched.add(index)

    # A named day first, so a place without one cannot fill it (Celil, #164).
    for addition in sorted(edit.add_places, key=lambda a: a.day is None):
        new = left.get(addition.place_id, PlannedVisit(place_id=addition.place_id, added=True))
        if addition.day is not None:
            if len(days[addition.day - 1]) >= MAX_VISITS_PER_DAY:
                full = Notice(code="day_full", place_id=addition.place_id, day=addition.day)
                return Unchanged(notices=[*notices, full])
            index = addition.day - 1
        else:
            found = day_for(db, _ids(days), addition.place_id, data, rules)
            if found is None:
                return Unchanged(
                    notices=[*notices, Notice(code="route_full", place_id=addition.place_id)]
                )
            index = found
        days[index].append(new)
        touched.add(index)

    for index, day in enumerate(days):  # Q-86, after all changes of the sentence
        if not day:
            place_id = next(p for i, p in sorted(removals) if i == index)
            last = Notice(code="last_visit_of_day", place_id=place_id, day=index + 1)
            return Unchanged(notices=[*notices, last])

    days = _reordered(days, touched, route, data, rules, deadline=deadline, clock=clock)
    if validate_route(_ids(days), data, rules).violations:
        repaired = _repaired(
            db,
            route,
            merged,
            days,
            rules,
            client,
            required,
            straight_line=straight_line,
            deadline=deadline,
            clock=clock,
        )
        if isinstance(repaired, Notice):
            return Unchanged(notices=[*notices, repaired])
        days, data = repaired

    notices += [
        Notice(code="required_place_unavailable", place_id=place_id)
        for place_id in unavailable_places(
            db,
            [v.place_id for day in days for v in day if v.place_id in required],
            route.start_date,
            merged.day_count,
        )
    ]
    notices += moved_from_named_day(edit, _ids(days))
    try:
        plan = recalculate(
            db,
            route,
            days,
            settings=settings,
            client=client,
            budget_try=merged.budget_try,
            max_walking_minutes=merged.constraints["max_walking_minutes"],
            place_data=data,
        )
    except DayDoesNotFitError as too_long:
        day = too_long.days[0] if too_long.days else None
        return Unchanged(notices=[*notices, Notice(code="day_does_not_fit", day=day)])
    return Applied(plan=plan, merged=merged, notices=notices)


def store_edit(db: Session, route: Route, applied: Applied) -> None:
    """Store the edited route as the next version (BR-10, NFR-05); flushed, not committed."""
    replace_route_plan(
        db,
        route,
        applied.plan,
        applied.merged.constraints,
        budget_try=applied.merged.budget_try,
        day_count=applied.merged.day_count,
        route_interests=applied.merged.interests,
    )


# --- Steps ----------------------------------------------------------------------------------------


def _ids(days: Days) -> list[list[int]]:
    return [[visit.place_id for visit in day] for day in days]


def day_for(
    db: Session, days: Sequence[Sequence[int]], place_id: int, data: PlaceData, rules: TripRules
) -> int | None:
    """Q-84: the index of the nearest day where the place fits, else of the nearest day with
    fewer than 13 visits (`DAY_OVERLOADED`, which the repair tries to fix); None when every day
    has 13. `days` are the visits' place ids; `data` covers them and the place."""
    index = _nearest_day(db, days, place_id, data, rules, must_fit=True)
    if index is None:
        index = _nearest_day(db, days, place_id, data, rules, must_fit=False)
    return index


def _nearest_day(
    db: Session,
    days: Sequence[Sequence[int]],
    place_id: int,
    data: PlaceData,
    rules: TripRules,
    *,
    must_fit: bool,
) -> int | None:
    """The index of the day whose nearest visit is closest to the place and that has room.

    Q-84: fewer than 13 visits (BR-04) and, with `must_fit`, within the daily load and the day
    (FR-36) with the place as its last visit. Days without a visit come last.
    """
    distances = _distances(db, place_id, [p for day in days for p in day])

    def nearest(index: int) -> tuple[bool, float]:
        found = [distances[p] for p in days[index]]
        return (not found, min(found, default=0.0))

    for index in sorted(range(len(days)), key=nearest):
        if len(days[index]) >= MAX_VISITS_PER_DAY:
            continue
        if not must_fit:
            return index
        # Only this day, on its own date: another day (even an emptied one) neither fails the
        # check nor hides a problem of this one (Deniz, #164).
        day_rules = replace(rules, start_date=rules.start_date + timedelta(days=index))
        problems = validate_route([[*days[index], place_id]], data, day_rules).warnings
        if not any(w.code in (DAY_OVERLOADED, DAY_DOES_NOT_FIT) and w.day == 1 for w in problems):
            return index
    return None


def unavailable_places(
    db: Session, place_ids: Sequence[int], start_date: date, day_count: int
) -> list[int]:
    """Of the given places, those no longer active or closed on every weekday of the trip by
    their real hours (Q-90, issue #26), in the given order."""
    if not place_ids:
        return []
    rows = db.execute(
        select(
            Place.id,
            Place.is_active,
            Place.hours_status,
            select(func.array_agg(PlaceOpeningHours.weekday.distinct()))
            .where(PlaceOpeningHours.place_id == Place.id)
            .scalar_subquery(),
        ).where(Place.id.in_(place_ids))
    ).all()
    weekdays = {WEEKDAY_NAMES[(start_date + timedelta(days=n)).weekday()] for n in range(day_count)}
    gone = {
        place_id
        for place_id, active, hours_status, open_weekdays in rows
        if not active or weekdays <= set(resolve_closed_weekdays(hours_status, open_weekdays))
    }
    return [p for p in dict.fromkeys(place_ids) if p in gone]


def moved_from_named_day(edit: RouteEdit, days: Sequence[Sequence[int]]) -> list[Notice]:
    """Q-91: an addition with a named day that is planned on another day (the repair moved it)."""
    day_of = {p: number for number, day in enumerate(days, start=1) for p in day}
    return [
        Notice(code="place_moved_to_another_day", place_id=a.place_id, day=day_of[a.place_id])
        for a in edit.add_places
        if a.day is not None and a.place_id in day_of and day_of[a.place_id] != a.day
    ]


def _distances(db: Session, place_id: int, others: Sequence[int]) -> dict[int, float]:
    """Metres from the place to each of the others (PostGIS geography)."""
    if not others:
        return {}
    origin = select(Place.location).where(Place.id == place_id).scalar_subquery()
    rows = db.execute(
        select(Place.id, func.ST_Distance(Place.location, origin)).where(Place.id.in_(others))
    )
    return {row[0]: float(row[1]) for row in rows}


def _reordered(
    days: Days,
    touched: set[int],
    route: Route,
    data: PlaceData,
    rules: TripRules,
    *,
    deadline: float,
    clock: Callable[[], float],
) -> Days:
    """FR-38 on the days with an addition or a removal; the other days keep their order."""
    reordered: Days = []
    for index, day in enumerate(days):
        if index not in touched or len(day) < 2:
            reordered.append(day)
            continue
        by_place = {visit.place_id: visit for visit in day}
        order = reorder_day(
            [visit.place_id for visit in day],
            route.start_date + timedelta(days=index),
            data,
            rules,
            deadline=deadline,
            clock=clock,
        )
        reordered.append([by_place[place_id] for place_id in order])
    return reordered


def _repaired(
    db: Session,
    route: Route,
    merged: MergedEdit,
    days: Days,
    rules: TripRules,
    client: OrsClient | None,
    required: set[int],
    *,
    straight_line: StraightLine,
    deadline: float,
    clock: Callable[[], float],
) -> tuple[Days, PlaceData] | Notice:
    """FR-39 with the candidates of the new constraints; a `day_does_not_fit` notice naming the
    first such day when a day still ends after 48:00 (like Q-69)."""
    accommodation = accommodation_of(db, route)
    candidates = [
        candidate.id
        for candidate in select_candidates(
            db,
            CandidateQueryParams(
                interests=merged.interests,
                visitor_type=route.visitor_type,
                accommodation_lon=None if accommodation is None else accommodation.lon,
                accommodation_lat=None if accommodation is None else accommodation.lat,
                constraints=RouteConstraints.model_validate(merged.constraints),
                eur_try_rate=rules.eur_try_rate,
            ),
        )
    ]
    kept = [visit for day in days for visit in day]
    data = with_planned_fees(
        load_place_data(
            db,
            [*(visit.place_id for visit in kept), *candidates],
            ors=client,
            straight_line=straight_line,
            accommodation=accommodation,
        ),
        kept,
    )
    repair = repair_route(
        _ids(days),
        data,
        rules,
        required=required,
        candidates=candidates,
        correct=None,
        deadline=deadline,
        clock=clock,
    )
    if repair.validation.route is None:
        days_too_long = [
            w.day for w in repair.validation.warnings if w.code == DAY_DOES_NOT_FIT and w.day
        ]
        return Notice(code="day_does_not_fit", day=min(days_too_long, default=None))
    by_place = {visit.place_id: visit for visit in kept}
    days = [
        [
            by_place.get(stop.place_id, PlannedVisit(place_id=stop.place_id, added=True))
            for stop in day.stops
            if stop.place_id is not None
        ]
        for day in repair.validation.route.days
    ]
    return days, data


def with_planned_fees(data: PlaceData, kept: Sequence[PlannedVisit]) -> PlaceData:
    """`data` whose fees give the kept visits their planned costs (FR-43, BR-01)."""
    planned = {
        visit.place_id: planned_fee(visit, data.fees.get(visit.place_id))
        for visit in kept
        if not visit.added
    }
    return replace(data, fees={**data.fees, **planned})


def rules_for(route: Route, merged: MergedEdit, settings: Settings) -> TripRules:
    snapshot = route.pricing_snapshot()
    return TripRules(
        start_date=route.start_date,
        visitor_type=route.visitor_type,
        budget_try=merged.budget_try,
        plan=day_plan_costs(settings, route.budget_level),
        eur_try_rate=settings.eur_try_rate,
        load_limit=daily_load_limit(settings, route.pace),
        times=day_plan_times(settings),
        max_walking_minutes=merged.constraints["max_walking_minutes"],
        admission_catalog=admission_catalog(settings, has_snapshot=snapshot is not None),
        previous_purchase=snapshot.purchase if snapshot else None,
    )


def interests_of(db: Session, route: Route) -> list[str]:
    return list(
        db.scalars(
            select(RouteInterest.category_code)
            .where(RouteInterest.route_id == route.id)
            .order_by(RouteInterest.category_code)
        )
    )


def accommodation_of(db: Session, route: Route) -> Coordinate | None:
    if route.accommodation_location is None:
        return None
    geometry = cast(Route.accommodation_location, Geometry)
    lat, lon = db.execute(
        select(func.ST_Y(geometry), func.ST_X(geometry)).where(Route.id == route.id)
    ).one()
    return Coordinate(lat=lat, lon=lon)
