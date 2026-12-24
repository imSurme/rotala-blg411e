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
     required place or a visit marked as visited (FR-81, CR-23), which also stays on its day,
     and the visits that stay keep their planned costs.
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
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Literal

from geoalchemy2 import Geometry
from sqlalchemy import cast, func, select
from sqlalchemy.orm import Session

from app.candidates.selection import select_candidates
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
from app.models import Place, Route, RouteInterest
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
from app.route_engine.required import required_place_reasons, with_required_warnings
from app.route_engine.timeline import (
    DayAccommodationPlan,
    accommodation_days_from_constraints,
    day_plan_times_by_day,
    with_transit_travel_times,
)
from app.route_engine.validate import (
    PlaceData,
    TripRules,
    load_place_data,
    validate_route,
    with_visit_duration_overrides,
)
from app.route_engine.warning_codes import (
    DAY_DOES_NOT_FIT,
    DAY_OVERLOADED,
    REQUIRED_PLACE_NOT_SCHEDULED,
)
from app.saved_routes.service import replace_route_plan, visited_place_ids
from app.schemas import route as route_format
from app.schemas.candidate import AccommodationStop, CandidateQueryParams, RouteConstraints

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
    pace: str = "normal"
    budget_level: str = "mid_range"
    start_date: date | None = None
    visitor_type: str | None = None


@dataclass(frozen=True)
class Applied:
    plan: route_format.Route
    merged: MergedEdit
    notices: list[Notice]


@dataclass(frozen=True)
class Unchanged:
    notices: list[Notice]


def _merge_accommodation_stops(
    existing: Sequence[AccommodationStop],
    edits: Sequence[Any],
    day_count: int,
) -> list[dict[str, Any]]:
    """Apply `AccommodationEdit` items onto the stored list and drop days beyond `day_count`."""
    by_key: dict[tuple[int, str], int] = {
        (s.day, s.when): (s.minutes or 0) for s in existing if s.day <= day_count
    }
    for change in edits:
        days = range(1, day_count + 1) if change.day is None else (change.day,)
        for day in days:
            if not 1 <= day <= day_count:
                continue
            key = (day, change.when)
            if change.enabled:
                by_key[key] = change.minutes
            else:
                by_key.pop(key, None)
    ordered = sorted(by_key.items(), key=lambda item: (item[0][0], item[0][1] == "end"))
    return [
        AccommodationStop(day=day, when=when, minutes=minutes).model_dump()  # type: ignore[arg-type]
        for (day, when), minutes in ordered
    ]


def merge_edit(route: Any, interests: Sequence[str], edit: RouteEdit) -> MergedEdit:
    """The route's budget, days, pace, budget level, interests and constraints after `edit`.
    Implements FR-47 (BR-06, Q-82, Q-85, CR-16).

    `route` needs `budget_try`, `day_count` and `constraints` (a stored `Route`); nothing of it
    is changed. A weight equal to the stored one changes nothing.
    """
    stored = RouteConstraints.model_validate(route.constraints)
    stored_raw = stored.model_dump()
    for opt_key, is_empty in (
        ("accommodation_stops", not stored.accommodation_stops),
        ("day_start_minute", stored.day_start_minute is None),
        ("day_end_minute", stored.day_end_minute is None),
        ("lunch_minute", stored.lunch_minute is None),
        ("dinner_minute", stored.dinner_minute is None),
        ("meal_minutes", stored.meal_minutes is None),
        ("day_hours_overrides", not stored.day_hours_overrides),
        ("meal_times_overrides", not stored.meal_times_overrides),
        ("visit_minutes_overrides", not stored.visit_minutes_overrides),
        ("transport_mode", stored.transport_mode is None),
        ("transit_modes", not stored.transit_modes),
    ):
        if is_empty and opt_key not in route.constraints:
            stored_raw.pop(opt_key, None)
    constraints: dict[str, Any] = dict(stored_raw)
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
    for rep in edit.replace_places:
        constraints = with_place_removed(constraints, rep.remove_place_id)
        constraints = with_place_required(constraints, rep.add_place_id)

    budget_try = route.budget_try if edit.budget_try is None else edit.budget_try.quantize(CENTS)
    day_count = route.day_count if edit.day_count is None else edit.day_count
    old_pace = getattr(route, "pace", "normal")
    old_level = getattr(route, "budget_level", "mid_range")
    old_start_date = getattr(route, "start_date", None)
    old_visitor_type = getattr(route, "visitor_type", None)
    pace = old_pace if edit.pace is None else edit.pace
    budget_level = old_level if edit.budget_level is None else edit.budget_level
    start_date = old_start_date if edit.start_date is None else edit.start_date
    visitor_type = old_visitor_type if edit.visitor_type is None else edit.visitor_type

    if edit.accommodation_edits or any(s.day > day_count for s in stored.accommodation_stops):
        merged_acc = _merge_accommodation_stops(
            stored.accommodation_stops, edit.accommodation_edits, day_count
        )
        if merged_acc or "accommodation_stops" in route.constraints:
            constraints["accommodation_stops"] = merged_acc
        else:
            constraints.pop("accommodation_stops", None)
    elif not stored.accommodation_stops and "accommodation_stops" not in route.constraints:
        constraints.pop("accommodation_stops", None)

    if edit.day_start_minute is not None:
        constraints["day_start_minute"] = edit.day_start_minute
    if edit.day_end_minute is not None:
        constraints["day_end_minute"] = edit.day_end_minute
    if edit.lunch_minute is not None:
        constraints["lunch_minute"] = edit.lunch_minute
    if edit.dinner_minute is not None:
        constraints["dinner_minute"] = edit.dinner_minute
    if edit.meal_minutes is not None:
        constraints["meal_minutes"] = edit.meal_minutes

    merged_day_hours: dict[int, dict[str, int | None]] = {
        day: ov.model_dump() for day, ov in stored.day_hours_overrides.items() if day <= day_count
    }
    if edit.day_start_minute is not None:
        for ov in merged_day_hours.values():
            ov["start_minute"] = None
    if edit.day_end_minute is not None:
        for ov in merged_day_hours.values():
            ov["end_minute"] = None
    for day, ov in edit.day_hours_overrides.items():
        if day <= day_count:
            cur = dict(merged_day_hours.get(day, {"start_minute": None, "end_minute": None}))
            if ov.start_minute is not None:
                cur["start_minute"] = ov.start_minute
            if ov.end_minute is not None:
                cur["end_minute"] = ov.end_minute
            merged_day_hours[day] = cur
    merged_day_hours = {
        day: ov
        for day, ov in merged_day_hours.items()
        if ov.get("start_minute") is not None or ov.get("end_minute") is not None
    }
    if merged_day_hours or "day_hours_overrides" in route.constraints:
        constraints["day_hours_overrides"] = merged_day_hours
    else:
        constraints.pop("day_hours_overrides", None)

    merged_meal_days: dict[int, dict[str, int | None]] = {
        day: ov.model_dump() for day, ov in stored.meal_times_overrides.items() if day <= day_count
    }
    if edit.lunch_minute is not None:
        for ov in merged_meal_days.values():
            ov["lunch_minute"] = None
    if edit.dinner_minute is not None:
        for ov in merged_meal_days.values():
            ov["dinner_minute"] = None
    if edit.meal_minutes is not None:
        for ov in merged_meal_days.values():
            ov["meal_minutes"] = None
    for day, ov in edit.meal_times_overrides.items():
        if day <= day_count:
            cur = dict(
                merged_meal_days.get(
                    day, {"lunch_minute": None, "dinner_minute": None, "meal_minutes": None}
                )
            )
            if ov.lunch_minute is not None:
                cur["lunch_minute"] = ov.lunch_minute
            if ov.dinner_minute is not None:
                cur["dinner_minute"] = ov.dinner_minute
            if ov.meal_minutes is not None:
                cur["meal_minutes"] = ov.meal_minutes
            merged_meal_days[day] = cur
    merged_meal_days = {
        day: ov
        for day, ov in merged_meal_days.items()
        if ov.get("lunch_minute") is not None
        or ov.get("dinner_minute") is not None
        or ov.get("meal_minutes") is not None
    }
    if merged_meal_days or "meal_times_overrides" in route.constraints:
        constraints["meal_times_overrides"] = merged_meal_days
    else:
        constraints.pop("meal_times_overrides", None)

    overrides = dict(stored.visit_minutes_overrides)
    for duration_edit in edit.visit_durations:
        overrides[duration_edit.place_id] = duration_edit.minutes
    for place_id in edit.remove_place_ids:
        overrides.pop(place_id, None)
    for rep in edit.replace_places:
        overrides.pop(rep.remove_place_id, None)
    if overrides or "visit_minutes_overrides" in route.constraints:
        constraints["visit_minutes_overrides"] = overrides
    else:
        constraints.pop("visit_minutes_overrides", None)

    if edit.transport_mode is not None:
        constraints["transport_mode"] = edit.transport_mode
    elif stored.transport_mode is None and "transport_mode" not in route.constraints:
        constraints.pop("transport_mode", None)

    if edit.transit_modes is not None:
        if edit.transit_modes or "transit_modes" in route.constraints:
            constraints["transit_modes"] = list(edit.transit_modes)
        else:
            constraints.pop("transit_modes", None)
    elif not stored.transit_modes and "transit_modes" not in route.constraints:
        constraints.pop("transit_modes", None)

    changed = (
        weights_changed
        or budget_try != route.budget_try
        or day_count != route.day_count
        or pace != old_pace
        or budget_level != old_level
        or start_date != old_start_date
        or visitor_type != old_visitor_type
        or constraints != stored_raw
        or bool(edit.add_places)
        or bool(edit.remove_place_ids)
        or bool(edit.move_places)
        or bool(edit.swap_days)
        or bool(edit.replace_places)
    )
    return MergedEdit(
        budget_try=budget_try,
        day_count=day_count,
        interests=new_interests,
        constraints=constraints,
        changed=changed,
        regenerate=weights_changed or day_count > route.day_count,
        notices=notices,
        pace=pace,
        budget_level=budget_level,
        start_date=start_date,
        visitor_type=visitor_type,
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
    touched: set[int] = set()  # day indexes with an addition, removal, replacement or move
    explicit_order_days: set[int] = set()  # days where user picked explicit start/end order

    # Swap whole days first (CR-16)
    for swap in edit.swap_days:
        a, b = swap.day_a - 1, swap.day_b - 1
        if 0 <= a < len(days) and 0 <= b < len(days) and a != b:
            days[a], days[b] = days[b], days[a]

    # In-place replacements (CR-16)
    for rep in edit.replace_places:
        for index, day in enumerate(days):
            for pos, visit in enumerate(day):
                if visit.place_id == rep.remove_place_id:
                    day[pos] = PlannedVisit(place_id=rep.add_place_id, added=True)
                    touched.add(index)
                    break

    removed = set(edit.remove_place_ids) | dropped
    removals = {(index, v.place_id) for index, day in enumerate(days) for v in day}
    removals = {(index, place_id) for index, place_id in removals if place_id in removed}
    days = [[v for v in day if v.place_id not in removed] for day in days]
    touched |= {index for index, _ in removals}

    # Moves between days or to start/end of a day (CR-16)
    moved_out_of: dict[int, int] = {}
    for move in edit.move_places:
        found_visit: PlannedVisit | None = None
        source_index: int | None = None
        for index, day in enumerate(days):
            for pos, visit in enumerate(day):
                if visit.place_id == move.place_id:
                    found_visit = day.pop(pos)
                    source_index = index
                    break
            if found_visit is not None:
                break
        if found_visit is None or source_index is None:
            continue
        target = move.target_day - 1
        if target >= len(days):
            continue
        if len(days[target]) >= MAX_VISITS_PER_DAY:
            full = Notice(code="day_full", place_id=move.place_id, day=move.target_day)
            return Unchanged(notices=[*notices, full])
        if move.position == "start":
            days[target].insert(0, found_visit)
            explicit_order_days.add(target)
        elif move.position == "end":
            days[target].append(found_visit)
            explicit_order_days.add(target)
        else:
            days[target].append(found_visit)
            touched.add(target)
        if source_index != target:
            moved_out_of.setdefault(source_index, move.place_id)
            touched.add(source_index)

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
        explicit_order_days = {index for index in explicit_order_days if index < merged.day_count}

    merged_constraints = RouteConstraints.model_validate(merged.constraints)
    effective_start = merged.start_date or route.start_date
    effective_visitor_type = merged.visitor_type or route.visitor_type
    reprice_visits = effective_visitor_type != route.visitor_type
    acc_days = accommodation_days_from_constraints(merged_constraints.accommodation_stops)
    has_acc_return = any(plan.active for plan in acc_days.values())
    all_ids = [v.place_id for day in days for v in day] + [v.place_id for v in moved] + added_ids
    straight_line = straight_line_from_settings(settings)
    loaded_data = load_place_data(
        db,
        all_ids,
        ors=client,
        straight_line=straight_line,
        accommodation=accommodation_of(db, route),
        include_accommodation_return=has_acc_return,
    )
    if not reprice_visits:
        loaded_data = with_planned_fees(
            loaded_data,
            [*(v for day in days for v in day), *left.values()],
        )
    data = with_visit_duration_overrides(loaded_data, merged_constraints.visit_minutes_overrides)
    if merged_constraints.transport_mode == "transit":
        data = replace(data, travel=with_transit_travel_times(data.travel))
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
            place_id = next((p for i, p in sorted(removals) if i == index), moved_out_of.get(index))
            last = Notice(code="last_visit_of_day", place_id=place_id, day=index + 1)
            return Unchanged(notices=[*notices, last])

    days = _reordered(
        days,
        touched - explicit_order_days,
        effective_start,
        data,
        rules,
        deadline=deadline,
        clock=clock,
    )
    # Pure structural, accommodation, replacement and schedule-timing edits (move_place,
    # swap_days, replace_place, set_accommodation_stop, set_day_hours, set_visit_duration)
    # behave like manual edits: preserve the traveler's chosen places and explicit order instead
    # of running repair_route (which could drop a visit and insert an unrequested replacement).
    needs_repair = bool(
        edit.budget_try is not None
        or edit.day_count is not None
        or edit.category_weights
        or edit.max_walking_minutes is not None
        or edit.pace is not None
        or edit.budget_level is not None
        or edit.add_places
        or edit.remove_place_ids
        or dropped
    )
    if needs_repair and validate_route(_ids(days), data, rules).violations:
        marked = marked_visits(db, route, edit)
        # Their days after the traveler's own moves; not stored as required places (BR-06).
        visited = {p: n for n, day in enumerate(_ids(days), start=1) for p in day if p in marked}
        keep = required | set(visited)
        repaired = _repaired(
            db,
            route,
            merged,
            days,
            rules,
            client,
            keep,
            fixed=set(visited),
            straight_line=straight_line,
            deadline=deadline,
            clock=clock,
        )
        if isinstance(repaired, Notice):
            return Unchanged(notices=[*notices, repaired])
        days, data, spares = repaired
        by_place = {visit.place_id: visit for day in days for visit in day}
        in_order = back_on_their_days(
            _ids(days), visited, keep, data, rules, spares=spares, deadline=deadline, clock=clock
        )
        days = [
            [by_place.get(p, PlannedVisit(place_id=p, added=True)) for p in day] for day in in_order
        ]

    notices += [
        Notice(code="required_place_unavailable", place_id=place_id)
        for place_id in unavailable_places(
            db,
            [v.place_id for day in days for v in day if v.place_id in required],
            effective_start,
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
            max_walking_minutes=merged_constraints.max_walking_minutes,
            pace=merged.pace,
            budget_level=merged.budget_level,
            accommodation_days=acc_days,
            day_start_minute=merged_constraints.day_start_minute,
            day_end_minute=merged_constraints.day_end_minute,
            lunch_minute=merged_constraints.lunch_minute,
            dinner_minute=merged_constraints.dinner_minute,
            meal_minutes=merged_constraints.meal_minutes,
            day_hours_overrides=merged_constraints.day_hours_overrides,
            meal_times_overrides=merged_constraints.meal_times_overrides,
            visit_minutes_overrides=merged_constraints.visit_minutes_overrides,
            transport_mode=merged_constraints.transport_mode,
            transit_modes=merged_constraints.transit_modes,
            start_date=effective_start,
            visitor_type=effective_visitor_type,
            reprice_visits=reprice_visits,
            place_data=data,
        )
    except DayDoesNotFitError as too_long:
        day = too_long.days[0] if too_long.days else None
        return Unchanged(notices=[*notices, Notice(code="day_does_not_fit", day=day)])
    plan = with_required_warnings(db, plan, required, effective_start, merged.day_count)  # FR-41
    return Applied(plan=plan, merged=merged, notices=notices)


def store_edit(
    db: Session, route: Route, applied: Applied, *, undo_snapshot: Mapping[str, Any] | None = None
) -> None:
    """Store the edited route as the next version (BR-10, NFR-05); flushed, not committed.

    `undo_snapshot` keeps the plan of before the edit for one undo (CR-16)."""
    replace_route_plan(
        db,
        route,
        applied.plan,
        applied.merged.constraints,
        budget_try=applied.merged.budget_try,
        day_count=applied.merged.day_count,
        route_interests=applied.merged.interests,
        pace=applied.merged.pace,
        budget_level=applied.merged.budget_level,
        start_date=applied.merged.start_date,
        visitor_type=applied.merged.visitor_type,
        undo_snapshot=undo_snapshot,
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
    their real hours (Q-90, issue #26), in the given order (FR-41's reasons)."""
    reasons = required_place_reasons(db, place_ids, start_date, day_count)
    return [p for p, code in reasons.items() if code != REQUIRED_PLACE_NOT_SCHEDULED]


def marked_visits(db: Session, route: Route, edit: RouteEdit) -> set[int]:
    """The visits marked as visited (FR-81) that the request does not name for removal: Rotala's
    own planning neither drops nor moves them (CR-23)."""
    named = {*edit.remove_place_ids, *(r.remove_place_id for r in edit.replace_places)}
    return set(visited_place_ids(db, route)) - named


def on_named_days(
    visits: Sequence[Sequence[int]],
    named: Mapping[int, int],
    keep: set[int],
    spares: Sequence[int] = (),
) -> list[list[int]]:
    """Q-91 (PO, 15 Dec; Celil, #164): each addition with a named day moved to that day as its
    last visit, unless the day has 13 visits (BR-04). A day it leaves empty takes the named day's
    last visit that is not named for that day and not kept (else not named for it), so two
    additions on each other's named days swap (Deniz, #164, #205). Without one it takes the first
    place of `spares` that is not planned, and without that the place stays."""
    days = [list(day) for day in visits]
    for place_id, number in named.items():
        target = number - 1
        current = next((i for i, day in enumerate(days) if place_id in day), None)
        if current is None or current == target or not 0 <= target < len(days):
            continue
        if len(days[target]) >= MAX_VISITS_PER_DAY:
            continue
        days[current].remove(place_id)
        days[target].append(place_id)
        if days[current]:
            continue
        others = [p for p in reversed(days[target]) if named.get(p) != number]
        spare = next((p for p in others if p not in keep), next(iter(others), None))
        if spare is None:  # only places named for that day
            planned = {p for day in days for p in day}
            unused = next((p for p in spares if p not in planned), None)
            if unused is not None:
                days[current].append(unused)
                continue
            days[target].remove(place_id)  # leave this one where it was
            days[current].append(place_id)
            continue
        days[target].remove(spare)
        days[current].append(spare)
    return days


def back_on_their_days(
    visits: Sequence[Sequence[int]],
    day_of: Mapping[int, int],
    keep: set[int],
    data: PlaceData,
    rules: TripRules,
    *,
    spares: Sequence[int],
    deadline: float,
    clock: Callable[[], float],
) -> list[list[int]]:
    """The repaired visits with the places of `day_of` on their days again, and the days this
    changes reordered (FR-38). The repair never drops a place it must keep, but may move it to
    another day (FR-39); a visit marked as visited took place on its day (FR-81, CR-23). `spares`
    are the candidates, best first, for a day this leaves empty; `data` covers them."""
    days = on_named_days(visits, day_of, keep, spares)
    return [
        day
        if day == list(before)
        else reorder_day(
            day,
            rules.start_date + timedelta(days=index),
            data,
            rules,
            deadline=deadline,
            clock=clock,
        )
        for index, (before, day) in enumerate(zip(visits, days, strict=True))
    ]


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
    start_date: date,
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
            start_date + timedelta(days=index),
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
    fixed: set[int],
    straight_line: StraightLine,
    deadline: float,
    clock: Callable[[], float],
) -> tuple[Days, PlaceData, list[int]] | Notice:
    """FR-39 with the candidates of the new constraints, which are returned too; a
    `day_does_not_fit` notice naming the first such day when a day still ends after 48:00 (like
    Q-69)."""
    accommodation = accommodation_of(db, route)
    effective_visitor_type = merged.visitor_type or route.visitor_type
    candidates = [
        candidate.id
        for candidate in select_candidates(
            db,
            CandidateQueryParams(
                interests=merged.interests,
                visitor_type=effective_visitor_type,
                accommodation_lon=None if accommodation is None else accommodation.lon,
                accommodation_lat=None if accommodation is None else accommodation.lat,
                constraints=RouteConstraints.model_validate(merged.constraints),
                eur_try_rate=rules.eur_try_rate,
            ),
        )
    ]
    kept = [visit for day in days for visit in day]
    merged_constraints = RouteConstraints.model_validate(merged.constraints)
    acc_days = accommodation_days_from_constraints(merged_constraints.accommodation_stops)
    loaded = load_place_data(
        db,
        [*(visit.place_id for visit in kept), *candidates],
        ors=client,
        straight_line=straight_line,
        accommodation=accommodation,
        include_accommodation_return=any(plan.active for plan in acc_days.values()),
    )
    if effective_visitor_type == route.visitor_type:
        loaded = with_planned_fees(loaded, kept)
    data = with_visit_duration_overrides(loaded, merged_constraints.visit_minutes_overrides)
    if merged_constraints.transport_mode == "transit":
        data = replace(data, travel=with_transit_travel_times(data.travel))
    repair = repair_route(
        _ids(days),
        data,
        rules,
        required=required,
        candidates=candidates,
        fixed=fixed,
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
    return days, data, candidates


def with_planned_fees(data: PlaceData, kept: Sequence[PlannedVisit]) -> PlaceData:
    """`data` whose fees give the kept visits their planned costs (FR-43, BR-01)."""
    planned = {
        visit.place_id: planned_fee(visit, data.fees.get(visit.place_id))
        for visit in kept
        if not visit.added
    }
    return replace(data, fees={**data.fees, **planned})


def accommodation_days_for(merged: MergedEdit) -> dict[int, DayAccommodationPlan]:
    """Per-day accommodation stop plan parsed from `merged.constraints` (CR-16)."""
    stops = RouteConstraints.model_validate(merged.constraints).accommodation_stops
    return accommodation_days_from_constraints(stops)


def rules_for(route: Route, merged: MergedEdit, settings: Settings) -> TripRules:
    snapshot = route.pricing_snapshot()
    parsed = RouteConstraints.model_validate(merged.constraints)
    base_times, day_times = day_plan_times_by_day(
        settings,
        day_start_minute=parsed.day_start_minute,
        day_end_minute=parsed.day_end_minute,
        lunch_minute=parsed.lunch_minute,
        dinner_minute=parsed.dinner_minute,
        meal_minutes=parsed.meal_minutes,
        day_hours_overrides=parsed.day_hours_overrides,
        meal_times_overrides=parsed.meal_times_overrides,
    )
    return TripRules(
        start_date=merged.start_date or route.start_date,
        visitor_type=merged.visitor_type or route.visitor_type,
        budget_try=merged.budget_try,
        plan=day_plan_costs(settings, merged.budget_level),
        eur_try_rate=settings.eur_try_rate,
        load_limit=daily_load_limit(settings, merged.pace),
        times=base_times,
        day_times=day_times or None,
        max_walking_minutes=parsed.max_walking_minutes,
        accommodation_days=accommodation_days_from_constraints(parsed.accommodation_stops),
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
