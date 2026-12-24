"""A text edit that regenerates the route with the route LLM (WBS-6.2, #144).

Implements FR-23, FR-24 to FR-26, FR-38 to FR-40, FR-43, FR-47 (BR-04, BR-06, BR-12; Q-82, Q-83,
Q-85, Q-88 to Q-92; PO decisions of 12 to 15 Dec). A changed category weight or more days
(`merge_edit(...).regenerate`) go through the generation pipeline with the route's new
constraints, keeping places:

1. **Kept places** (Q-82), of the days that stay (BR-13): more days keep every place; a weight
   of 0 drops the places whose
   effective weight (`effective_category_weight`, FR-22: main or extra category) becomes 0; a
   weight lowered to 1 also those whose effective weight goes down; a raised weight (to 2, from
   0 to 1, or a category added to the interests, Q-85) keeps only the required places. With
   several changes the most restrictive one wins. Removed places never stay (BR-06).
2. **Candidates** of the new interests and constraints, with the kept places added as required
   for this query only (stored constraints are not changed), so the prompt can name them. Fewer
   candidates open on some trip day than days change nothing (`too_few_places`, FR-22), before
   any place data or LLM call. The place data is loaded in a session of its own and committed at
   once, so the travel-time cache is not held during the LLM calls.
3. **Unavailable required places** (Q-90): inactive (not a candidate) or closed on every trip
   day; they stay required but are not sent, counted or planned, and a notice names them.
4. **The route LLM** with `required_ids` = required + kept places (Q-83), within the attempts
   the parser left (Q-88) and up to `REPAIR_SECONDS` before the deadline (Q-77). A required place
   the answer leaves out is added like a text addition (`day_for`, Q-84); with every day at 13
   visits the answer is not usable (Q-83). An addition with a named day is moved to it, in the
   answer and in Rotala's own route (Q-91).
5. **No usable answer:** for a weight of 0 alone, the category's visits that are not required
   are removed from the stored route as in an edit without the LLM, the gaps stay and the reply
   says so (`gaps_not_filled`); if a day would be left empty, and for every other change,
   Rotala's own route is built with the remaining or kept places as required places (FR-26).
6. **Repair** (`repair_or_own_route`, shared with generation): the kept places are required, so
   neither the repair nor Rotala's own route replaces them. Visits that stay keep their planned
   costs (FR-43). No route (a day after 48:00, or too many required places) changes nothing.
   An addition the repair still moves off its named day is named (`place_moved_to_another_day`,
   Q-91).
7. **Explanations:** a stored one stays, else the LLM's, else none (Q-82, Q-78);
   `EXPLANATIONS_UNAVAILABLE` only on Rotala's own route when no visit has an explanation (Q-89).

The route is recalculated as every edit is (`recalculate`, FR-43). Nothing is stored or committed
here: the caller stores an `Applied` with `store_edit` and commits once (NFR-05).
"""

import time
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.candidates.selection import effective_category_weight, select_candidates
from app.core.config import Settings
from app.generation.checked_route import (
    DayDoesNotFit,
    RepairedRoute,
    RequiredPlacesDoNotFit,
    repair_or_own_route,
)
from app.generation.route_inputs import engine_fees, prompt_candidate, trip_preferences
from app.llm.client import LLMClient
from app.llm.edit_parser import RouteEdit
from app.llm.route_generation import REPAIR_SECONDS, generate_llm_route
from app.manual_edits.service import (
    MAX_VISITS_PER_DAY,
    DayDoesNotFitError,
    PlannedVisit,
    planned_visits,
    recalculate,
)
from app.models import Place, PlaceExtraCategory, Route
from app.route_engine.distance import (
    Coordinate,
    OrsClient,
    StraightLine,
    straight_line_from_settings,
)
from app.route_engine.required import with_required_warnings
from app.route_engine.validate import (
    PlaceData,
    TripRules,
    load_place_data,
    visits_of,
    with_visit_duration_overrides,
)
from app.route_engine.warning_codes import EXPLANATIONS_UNAVAILABLE
from app.schemas import route as route_format
from app.schemas.candidate import WEEKDAY_NAMES, CandidatePlace, CandidateQueryParams
from app.schemas.candidate import RouteConstraints as Constraints
from app.schemas.llm_route import LLMRoute
from app.schemas.trip import Language
from app.text_edits.apply import (
    DEFAULT_WEIGHT,
    Applied,
    MergedEdit,
    Notice,
    Unchanged,
    accommodation_days_for,
    accommodation_of,
    apply_to_stored,
    day_for,
    interests_of,
    merge_edit,
    moved_from_named_day,
    rules_for,
    with_planned_fees,
)

Weights = dict[str, int]


def regenerate(
    db: Session,
    route: Route,
    edit: RouteEdit,
    *,
    settings: Settings,
    llm: LLMClient | None,
    attempts_left: int,
    ors: OrsClient | None,
    deadline: float,
    clock: Callable[[], float] = time.monotonic,
    sessions: Callable[[], Session] | None = None,
    language: Language = "en",
) -> Applied | Unchanged:
    """Regenerate the route for an edit that needs the route LLM (see the module docstring).

    `llm` is the route client (its calls are logged by its recorder, FR-28); `attempts_left` are
    the attempts the parser left (0 to 3, Q-88). `deadline` is a `clock()` value 25 s after the
    edit request started (BR-12): the repair ends then, the LLM calls `REPAIR_SECONDS` earlier.
    `sessions` opens the session that loads the place data and commits the travel-time cache
    before the LLM calls, apart from the route's transaction, which keeps the route locked
    (Celil, #164); without it, `db` is used (tests). `language` is the edit request's: the new
    explanations are written in it (CR-05, FR-24); kept visits keep theirs. Raises ValueError for
    an edit that needs no route LLM.
    """
    stored_interests = interests_of(db, route)
    merged = merge_edit(route, stored_interests, edit)
    if not merged.regenerate:
        raise ValueError("this edit needs no route LLM (Q-82)")
    notices = list(merged.notices)

    stored_days = planned_visits(db, route)
    stored_visits = {v.place_id: v for day in stored_days for v in day}
    old_weights = dict(Constraints.model_validate(route.constraints).category_weights)
    new_weights = dict(merged.constraints["category_weights"])
    levels = _Levels(stored_interests, old_weights, merged.interests, new_weights)

    removed = set(edit.remove_place_ids)
    # Only the days that stay (BR-13): fewer days drop the others' places (Deniz, Celil, #164).
    staying = [
        v.place_id
        for day in stored_days[: merged.day_count]
        for v in day
        if v.place_id not in removed
    ]
    required = set(merged.constraints["required_place_ids"])
    weights_of = _effective_weights(db, staying, levels)
    kept = (
        set()
        if levels.raised
        else {
            p
            for p in staying
            if weights_of[p][1] > 0
            and not (levels.lowered_to_one and weights_of[p][1] < weights_of[p][0])
        }
    )

    candidates = _candidates(db, route, merged, required | kept, settings)
    effective_start = merged.start_date or route.start_date
    effective_visitor_type = merged.visitor_type or route.visitor_type
    closed = _closed_on_every_day(candidates, effective_start, merged.day_count)
    candidate_ids = [c.id for c in candidates if c.id not in closed]
    if len(candidate_ids) < merged.day_count:  # FR-22, before any place data or LLM call
        return Unchanged(notices=[*notices, Notice(code="too_few_places")])
    unavailable = sorted(required - set(candidate_ids))
    notices += [Notice(code="required_place_unavailable", place_id=p) for p in unavailable]
    keep = (required | kept) & set(candidate_ids)

    merged_constraints = Constraints.model_validate(merged.constraints)
    acc_days = accommodation_days_for(merged)
    has_acc_return = any(plan.active for plan in acc_days.values())
    loaded = _place_data(
        db,
        sessions,
        candidate_ids,
        ors,
        accommodation_of(db, route),
        straight_line=straight_line_from_settings(settings),
        include_accommodation_return=has_acc_return,
    )
    if effective_visitor_type == route.visitor_type:
        loaded = with_planned_fees(loaded, list(stored_visits.values()))
    data = with_visit_duration_overrides(loaded, merged_constraints.visit_minutes_overrides)
    named = {a.place_id: a.day for a in edit.add_places if a.day is not None}
    named |= {m.place_id: m.target_day for m in edit.move_places}
    rules = rules_for(route, merged, settings)

    answer: LLMRoute | None = None
    llm_deadline = deadline - REPAIR_SECONDS
    if llm is not None and attempts_left > 0 and clock() < llm_deadline:
        fees = engine_fees(data, rules)  # a kept visit's planned fee too (Celil on #194)
        result = generate_llm_route(
            trip_preferences(
                day_count=merged.day_count,
                interests=[i for i in merged.interests if new_weights.get(i, DEFAULT_WEIGHT) > 0],
                pace=merged.pace,
                budget_level=merged.budget_level,
                rules=rules,  # the edit's budget and days (#189)
                required_ids=frozenset(keep),
                language=language,
            ),
            [prompt_candidate(c, fees) for c in candidates if c.id not in closed],
            client=llm,
            deadline=llm_deadline,
            max_attempts=attempts_left,
        )
        answer = result.route

    visits: list[list[int]] | None = None
    if answer is not None:
        visits = with_left_out(
            db, [[s.place_id for s in d.stops] for d in answer.days], keep, data, rules
        )
        if visits is not None:
            visits = on_named_days(visits, named, keep)
    elif (
        levels.zeroed
        and not (levels.raised or levels.lowered_to_one)
        and merged.day_count <= route.day_count
    ):
        dropped = frozenset(p for p in staying if weights_of[p][1] == 0 and p not in required)
        fallback = apply_to_stored(
            db,
            route,
            edit,
            merged,
            settings=settings,
            client=ors,
            deadline=deadline,
            clock=clock,
            dropped=dropped,
        )
        if isinstance(fallback, Applied):
            gaps = [Notice(code="gaps_not_filled")] if dropped else []
            # A required stop the stored route keeps, or one of a dropped day it has no room for,
            # is named by `apply_to_stored` (Q-90 note, FR-41), once (Deniz, #164, #205).
            planned = set().union(*visits_of(fallback.plan))
            ours = [
                n
                for n in notices[len(merged.notices) :]
                if n.place_id not in planned and n not in fallback.notices
            ]
            return replace(fallback, notices=[*fallback.notices, *ours, *gaps])
        if not any(n.code == "last_visit_of_day" for n in fallback.notices):
            return fallback
        keep |= (set(staying) - dropped) & set(candidate_ids)  # Q-82: an empty day: own route

    checked = repair_or_own_route(
        visits,
        data,
        rules,
        day_count=merged.day_count,
        candidates=candidate_ids,
        required=keep,
        deadline=deadline,
        clock=clock,
        arrange=lambda own: on_named_days(own, named, keep),
    )
    if isinstance(checked, DayDoesNotFit):
        return Unchanged(
            notices=[*notices, Notice(code="day_does_not_fit", day=min(checked.days, default=None))]
        )
    if isinstance(checked, RequiredPlacesDoNotFit):
        return Unchanged(notices=[*notices, Notice(code="required_places_do_not_fit")])
    notices += moved_from_named_day(edit, visits_of(checked.route))
    return _recalculated(
        db, route, merged, checked, answer, stored_visits, settings, ors, notices, data
    )


# --- Steps ----------------------------------------------------------------------------------------


class _Levels:
    """Each category's weight before and after the edit; 0 outside the interests (FR-22)."""

    def __init__(
        self,
        old_interests: Sequence[str],
        old_weights: Weights,
        new_interests: Sequence[str],
        new_weights: Weights,
    ) -> None:
        self.old_interests, self.old_weights = list(old_interests), old_weights
        self.new_interests, self.new_weights = list(new_interests), new_weights
        pairs = [
            (_level(c, old_interests, old_weights), _level(c, new_interests, new_weights))
            for c in {*old_interests, *new_interests}
        ]
        self.raised = any(new > old for old, new in pairs)  # keep only required places
        self.lowered_to_one = any(old == 2 and new == 1 for old, new in pairs)
        self.zeroed = any(old > 0 and new == 0 for old, new in pairs)


def _level(category: str, interests: Sequence[str], weights: Weights) -> int:
    return weights.get(category, DEFAULT_WEIGHT) if category in interests else 0


def _effective_weights(
    db: Session, place_ids: Sequence[int], levels: _Levels
) -> dict[int, tuple[float, float]]:
    """Each place's effective weight before and after the edit, as candidate selection has it."""
    if not place_ids:
        return {}
    main = dict(
        db.execute(select(Place.id, Place.category_code).where(Place.id.in_(place_ids))).all()
    )
    extras: dict[int, list[str]] = {p: [] for p in place_ids}
    for place_id, code in db.execute(
        select(PlaceExtraCategory.place_id, PlaceExtraCategory.category_code).where(
            PlaceExtraCategory.place_id.in_(place_ids)
        )
    ):
        extras[place_id].append(code)
    return {
        p: (
            effective_category_weight(main[p], extras[p], levels.old_interests, levels.old_weights),
            effective_category_weight(main[p], extras[p], levels.new_interests, levels.new_weights),
        )
        for p in place_ids
    }


def _candidates(
    db: Session, route: Route, merged: MergedEdit, keep: set[int], settings: Settings
) -> list[CandidatePlace]:
    """FR-22's candidates of the new interests and constraints, with `keep` as required (FR-23)."""
    accommodation = accommodation_of(db, route)
    constraints = {**merged.constraints, "required_place_ids": sorted(keep)}
    return select_candidates(
        db,
        CandidateQueryParams(
            interests=merged.interests,
            visitor_type=merged.visitor_type or route.visitor_type,
            accommodation_lon=None if accommodation is None else accommodation.lon,
            accommodation_lat=None if accommodation is None else accommodation.lat,
            constraints=Constraints.model_validate(constraints),
            eur_try_rate=settings.eur_try_rate,
        ),
    )


def _closed_on_every_day(
    candidates: Sequence[CandidatePlace], start_date: date, day_count: int
) -> set[int]:
    """Candidates closed on every weekday of the trip by their real hours (Q-90, issue #26)."""
    weekdays = {WEEKDAY_NAMES[(start_date + timedelta(days=n)).weekday()] for n in range(day_count)}
    return {c.id for c in candidates if weekdays <= set(c.closed_weekdays)}


def _place_data(
    db: Session,
    sessions: Callable[[], Session] | None,
    place_ids: Sequence[int],
    ors: OrsClient | None,
    accommodation: Coordinate | None,
    *,
    straight_line: StraightLine,
    include_accommodation_return: bool = False,
) -> PlaceData:
    """`load_place_data` in a session of its own, committed at once (FR-31), so the travel-time
    cache rows are not held during the LLM calls (as generation does; Celil, #164)."""
    if sessions is None:
        return load_place_data(
            db,
            place_ids,
            ors=ors,
            straight_line=straight_line,
            accommodation=accommodation,
            include_accommodation_return=include_accommodation_return,
        )
    with sessions() as session:
        data = load_place_data(
            session,
            place_ids,
            ors=ors,
            straight_line=straight_line,
            accommodation=accommodation,
            include_accommodation_return=include_accommodation_return,
        )
        session.commit()
    return data


def on_named_days(
    visits: Sequence[Sequence[int]], named: dict[int, int], keep: set[int]
) -> list[list[int]]:
    """Q-91 (PO, 15 Dec; Celil, #164): each addition with a named day moved to that day as its
    last visit, unless the day has 13 visits (BR-04). A day it leaves empty takes the named day's
    last visit that is not named for that day and not kept (else not named for it), so two
    additions on each other's named days swap (Deniz, #164, #205); without one the place stays."""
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
        if spare is None:  # only places named for that day: leave this one where it was
            days[target].remove(place_id)
            days[current].append(place_id)
            continue
        days[target].remove(spare)
        days[current].append(spare)
    return days


def with_left_out(
    db: Session, visits: list[list[int]], keep: set[int], data: PlaceData, rules: TripRules
) -> list[list[int]] | None:
    """Q-83: each kept place the answer left out, added like a text addition (Q-84); None when
    every day has 13 visits (the answer is not usable). Also for a new trip's places (CR-19)."""
    planned = {p for day in visits for p in day}
    for place_id in sorted(keep - planned):
        index = day_for(db, visits, place_id, data, rules)
        if index is None:
            return None
        visits[index].append(place_id)
    return visits


def _recalculated(
    db: Session,
    route: Route,
    merged: MergedEdit,
    checked: RepairedRoute,
    answer: LLMRoute | None,
    stored_visits: dict[int, PlannedVisit],
    settings: Settings,
    ors: OrsClient | None,
    notices: list[Notice],
    data: PlaceData,
) -> Applied | Unchanged:
    """The checked route priced and explained as an edit (FR-43; Q-82, Q-89)."""
    written = (
        {}
        if answer is None or checked.own_ordering
        else {s.place_id: s.explanation for d in answer.days for s in d.stops}
    )

    def planned(place_id: int) -> PlannedVisit:
        stored = stored_visits.get(place_id)
        if stored is not None:
            return replace(stored, explanation=stored.explanation or written.get(place_id))
        return PlannedVisit(place_id=place_id, added=True, explanation=written.get(place_id))

    merged_constraints = Constraints.model_validate(merged.constraints)
    effective_start = merged.start_date or route.start_date
    effective_visitor_type = merged.visitor_type or route.visitor_type
    days = [[planned(p) for p in day] for day in visits_of(checked.route)]
    try:
        plan = recalculate(
            db,
            route,
            days,
            settings=settings,
            client=ors,
            budget_try=merged.budget_try,
            max_walking_minutes=merged_constraints.max_walking_minutes,
            pace=merged.pace,
            budget_level=merged.budget_level,
            accommodation_days=accommodation_days_for(merged),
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
            place_data=data,
            reprice_visits=effective_visitor_type != route.visitor_type,
        )
    except DayDoesNotFitError as too_long:
        day = too_long.days[0] if too_long.days else None
        return Unchanged(notices=[*notices, Notice(code="day_does_not_fit", day=day)])
    warnings = [w for w in plan.warnings if w.code != EXPLANATIONS_UNAVAILABLE]
    explained = any(v.explanation for day in days for v in day)
    if checked.own_ordering and not explained:
        warnings.append(route_format.RouteWarning(code=EXPLANATIONS_UNAVAILABLE))
    plan = with_required_warnings(  # FR-41: a required place left out is named
        db,
        plan.model_copy(update={"warnings": warnings}),
        merged.constraints["required_place_ids"],
        effective_start,
        merged.day_count,
    )
    return Applied(plan=plan, merged=merged, notices=notices)
