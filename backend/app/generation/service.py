"""Route generation behind POST /api/v1/routes (WBS-4.4 B1 and B2, #108).

The steps of UC-03 for one trip request:

1. Refuse early when the traveler has no generation left today (FR-29).
2. Select the candidates (WBS-4.2, Deniz); fewer than the trip has days give no route and a
   422 on `interests` (FR-22, Q-76): no LLM call, nothing counted. The places the traveler put
   into the trip (CR-19) are always candidates; one the LLM leaves out is added to its nearest
   day (Q-83), and one that cannot be planned is named in a warning (FR-41).
3. Load the candidates' hours, fees, visit and travel times (`load_place_data`, Mustafa) and
   commit the travel-time cache at once, so no lock is held during the LLM calls.
4. Count the generation in its own committed session, just before the first LLM call (FR-29),
   for the Istanbul day of that moment. If preparing took all of BR-12's time but the last
   `REPAIR_SECONDS` (kept for the repair, Q-77), nothing is counted and the answer is a 503: the
   LLM could not be asked any more.
5. Ask the LLM (`generate_llm_route`, FR-24, FR-25, BR-12); every call is logged (FR-28). The
   calls end `REPAIR_SECONDS` before the repair's deadline, so the repair still has time when
   every model hangs until its timeout (Q-77).
6. Check and repair the route, or, without a usable LLM answer (`no_provider`,
   `invalid_output`, or a route with a day that still does not fit after the repair, Q-87),
   build Rotala's own route and repair it the same way (`repair_or_own_route`, FR-26, FR-30 to
   FR-40, Q-74, Q-75); the repair ends 25 s after the request started (BR-12, Q-77 (a)), and
   violations it cannot remove stay as warnings.
7. Give each visit the explanation the LLM wrote for its place (Q-78); Rotala's own route has
   none and says so (`EXPLANATIONS_UNAVAILABLE`).
8. Store it as a draft (`create_draft`, Celil; FR-27, FR-64), link the generation's
   `llm_calls` rows to it, the failed ones included, and commit once (NFR-05).

A call log that cannot be written and a day of Rotala's own route that still does not fit after
the repair (FR-36) end in a readable 503 (NFR-04): no draft, the day's count stays, and the calls
already logged keep `route_id` null. A database error in any step, or a date overflow, is a
readable 503 too: the request's transaction is rolled back, so no draft is stored and no expired
draft is deleted (UC-03 E1, NFR-05). The trip's own dates cannot overflow, since `TripRequest`
refuses a trip whose last day is past the last date Python can hold (Q-80); the 503 stays as a
safety net.
"""

import contextlib
import logging
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import datetime
from typing import Any

import litellm
from fastapi import HTTPException, status
from sqlalchemy import update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.errors import field_error
from app.candidates.selection import select_candidates
from app.core import clock
from app.core.clock import today_in_istanbul
from app.core.config import Settings
from app.db.session import get_sessionmaker
from app.generation.checked_route import DayDoesNotFit, RepairedRoute, repair_or_own_route
from app.generation.route_inputs import engine_fees, prompt_candidate, trip_preferences
from app.generation.usage import count_generation, daily_limit_reached, has_generations_left
from app.llm.call_log import DbCallRecorder
from app.llm.client import route_client
from app.llm.prompts import TripPreferences
from app.llm.repair_prompts import make_repair_callback
from app.llm.route_generation import GENERATION_SECONDS, REPAIR_SECONDS, generate_llm_route
from app.models import LlmCall, User
from app.route_engine.admission_catalog import admission_catalog
from app.route_engine.costs import day_plan_costs
from app.route_engine.distance import (
    Coordinate,
    ors_client_from_settings,
    straight_line_from_settings,
)
from app.route_engine.load import daily_load_limit
from app.route_engine.required import required_place_reasons, with_required_warnings
from app.route_engine.timeline import day_plan_times, with_transit_travel_times
from app.route_engine.validate import TripRules, load_place_data, validate_route, visits_of
from app.route_engine.warning_codes import REQUIRED_PLACE_NOT_SCHEDULED
from app.saved_routes.service import create_draft
from app.schemas.candidate import CandidateQueryParams, RouteConstraints
from app.schemas.llm_route import LLMRoute
from app.schemas.route import Route
from app.schemas.stored_route import StoredRoute
from app.schemas.trip import TripRequest
from app.text_edits.regenerate import with_left_out
from app.transit import service as transit_service

logger = logging.getLogger(__name__)

SessionFactory = Callable[[], Session]
Completion = Callable[..., Any]

ROUTE_UNAVAILABLE = "Rotala could not plan a route right now. Please try again in a few minutes."
PLACE_GONE = "A place you added is no longer in Rotala. Remove it and plan again."
PLACES_DO_NOT_FIT = "The places you added do not fit into the trip. Remove some or add days."


def get_session_factory() -> SessionFactory:
    """Sessions for what is committed apart from the request: the day's count and the LLM call
    log (FR-29, FR-28). Replaced in tests."""
    return get_sessionmaker()


def get_route_completion() -> Completion:
    """The LLM call (`litellm.completion`). Tests replace it, so they never call a real LLM."""
    return litellm.completion


def generate_route(
    db: Session,
    user: User,
    trip: TripRequest,
    *,
    settings: Settings,
    sessions: SessionFactory,
    completion: Completion,
    started: float,
    now: datetime,
) -> StoredRoute:
    """Generate a route for `trip`, store it as a draft of `user` and return it.

    Implements FR-22, FR-24 to FR-29, FR-64, NFR-04 and NFR-05 (Q-55, Q-76, Q-77, Q-78, Q-80).
    `started` is the `time.monotonic()` value when the request started: the whole repair ends
    `GENERATION_SECONDS` after it and the LLM calls `REPAIR_SECONDS` before that (BR-12, Q-77).
    `now` is the UTC time when the request started, for the early check of the daily limit and
    the 7 days of FR-64; the count itself takes the Istanbul day at the moment it is added.
    Raises HTTPException: 422 `too_few_places`, 429 at the daily limit and 503 when no route can
    be stored (the call log cannot be written, no time before the first LLM call, a day of
    Rotala's own route that still does not fit after the repair; see the module docstring), also
    on any database error, after rolling back. Without a usable LLM answer, the draft is Rotala's
    own route (FR-26, Q-87).
    """
    try:
        return _generate_route(
            db,
            user,
            trip,
            settings=settings,
            sessions=sessions,
            completion=completion,
            started=started,
            now=now,
        )
    except (SQLAlchemyError, OverflowError) as error:  # 422, 429 and 503 pass through as they are
        with contextlib.suppress(SQLAlchemyError):  # a lost connection is rolled back anyway
            db.rollback()
        logger.warning("Route generation stopped: %s", type(error).__name__)
        raise _unavailable() from None


def _generate_route(
    db: Session,
    user: User,
    trip: TripRequest,
    *,
    settings: Settings,
    sessions: SessionFactory,
    completion: Completion,
    started: float,
    now: datetime,
) -> StoredRoute:
    limit = settings.route_generations_per_day
    if not has_generations_left(user, today_in_istanbul(now), limit=limit):
        raise daily_limit_reached(limit, now)

    blocked = _blocked_required_places(db, trip)
    candidates = [
        candidate
        for candidate in select_candidates(db, _candidate_query(trip, settings))
        if candidate.id not in blocked
    ]
    # The traveler's places that can be planned (CR-19); the others are named at the end (FR-41).
    required = set(trip.required_place_ids) & {candidate.id for candidate in candidates}
    if len(candidates) < trip.day_count:
        raise field_error(
            "interests",
            "too_few_places",
            f"Too few places match your interests for a {trip.day_count}-day trip. "
            "Choose more interests or fewer days.",
        )
    data = load_place_data(
        db,
        [candidate.id for candidate in candidates],
        ors=ors_client_from_settings(settings),
        straight_line=straight_line_from_settings(settings),
        accommodation=(
            None
            if trip.accommodation is None
            else Coordinate(lat=trip.accommodation.lat, lon=trip.accommodation.lon)
        ),
    )
    db.commit()  # the travel-time cache (FR-31), before the LLM calls

    deadline = started + GENERATION_SECONDS  # the repair's (BR-12, Q-77 (a))
    llm_deadline = deadline - REPAIR_SECONDS  # the rest is kept for the repair (Q-77)
    if time.monotonic() >= llm_deadline:  # no LLM call could start: do not spend the count
        logger.warning("Route generation stopped: no time left for the LLM after preparing")
        raise _unavailable()
    counted_at = clock.utcnow()  # the day of the count, also when the request began before 00:00
    if not count_generation(sessions, user.id, today=today_in_istanbul(counted_at), limit=limit):
        raise daily_limit_reached(limit, counted_at)

    rules = _rules(trip, settings)
    # The fees the route engine checks (BR-01), so the prompt and the repair read one source;
    # as a text edit's regeneration does (Deniz on #194).
    fees = engine_fees(data, rules)
    prefs = _preferences(trip, rules, required)
    prompt_candidates = [prompt_candidate(c, fees) for c in candidates]
    recorder = DbCallRecorder(sessions)
    llm = route_client(settings, recorder, completion=completion)
    try:
        result = generate_llm_route(
            prefs,
            prompt_candidates,
            client=llm,
            deadline=llm_deadline,
        )
    except SQLAlchemyError as error:  # the call log could not be written (FR-28)
        logger.warning(
            "Route generation stopped: the LLM call log could not be written (%s)",
            type(error).__name__,
        )
        raise _unavailable() from None
    if result.route is None:
        logger.warning(
            "Route generation uses Rotala's own route (FR-26): %s after %d attempt(s)",
            result.fallback_reason,
            result.attempts,
        )

    repair_correct = (
        None
        if result.route is None
        else make_repair_callback(prefs, prompt_candidates, client=llm, clock=time.monotonic)
    )
    # Stage 1 (CR-16): when planning for public transport, scale motorized legs with calibrated
    # Istanbul transit overhead so repair_route and opening-hour checks never overpack a day.
    planning_data = (
        replace(data, travel=with_transit_travel_times(data.travel))
        if trip.transport_mode == "transit"
        else data
    )
    visits = (
        None
        if result.route is None
        else with_left_out(
            db,
            [[stop.place_id for stop in day.stops] for day in result.route.days],
            required,
            planning_data,
            rules,
        )
    )
    checked = repair_or_own_route(
        visits,
        planning_data,
        rules,
        day_count=trip.day_count,
        candidates=[candidate.id for candidate in candidates],
        required=required,
        deadline=deadline,
        clock=time.monotonic,  # the clock of `started` (Q-77 (a))
        correct=repair_correct,
    )
    if isinstance(checked, DayDoesNotFit):
        logger.warning(
            "Route generation stored no route: day_does_not_fit on day %s after the repair"
            " of Rotala's own route",
            ", ".join(str(day) for day in checked.days) or "unknown",
        )
        if required:  # the traveler can change this one, unlike Rotala's own choice of places
            raise field_error("required_place_ids", "required_places_do_not_fit", PLACES_DO_NOT_FIT)
        raise _unavailable()
    if not isinstance(checked, RepairedRoute):  # RequiredPlacesDoNotFit: never with 10 places
        logger.warning("Route generation stored no route: required places do not fit")
        raise _unavailable()

    if checked.own_ordering and result.route is not None:
        logger.warning(
            "Route generation uses Rotala's own route (FR-26, Q-87): a day of the LLM's route"
            " still does not fit after the repair"
        )
    built_route = checked.route
    # Stage 2 (CR-16): refine only the final route's motorized legs with live Google Transit
    # durations (warming the shared TransitCache at zero extra quota when the page opens).
    if trip.transport_mode == "transit":
        stay_coord = (
            None
            if trip.accommodation is None
            else Coordinate(lat=trip.accommodation.lat, lon=trip.accommodation.lon)
        )
        pairs, from_start, to_start = transit_service.fetch_transit_durations(
            db,
            built_route.days,
            start_date=trip.start_date,
            accommodation=stay_coord,
            allowed_modes=(),
            settings=settings,
            account=user.id,
            now=now,
            day_start=rules.times.day_start,
            deadline_seconds=stage2_seconds(deadline, time.monotonic()),
        )
        if pairs or from_start or to_start:
            refined_data = replace(
                data,
                travel=with_transit_travel_times(
                    data.travel,
                    actual_transit=pairs,
                    actual_from_start=from_start,
                    actual_to_start=to_start,
                ),
            )
            refined = validate_route(visits_of(built_route), refined_data, rules)
            if refined.route is not None:
                built_route = refined.route
    plan = with_explanations(built_route, None if checked.own_ordering else result.route)
    plan = with_required_warnings(  # FR-41
        db, plan, trip.required_place_ids, trip.start_date, trip.day_count
    )
    stored = create_draft(db, user, trip, plan, now=now)
    _link_calls(db, recorder.ids, stored.id)
    db.commit()
    return stored


def stage2_seconds(deadline: float, now: float) -> float:
    """Seconds Stage 2 (CR-16) may wait for Google: at most 5 s, and never past the generation's
    own deadline (BR-12)."""
    return min(5.0, max(0.0, deadline - now))


def with_explanations(route: Route, answer: LLMRoute | None) -> Route:
    """`route` with each visit's explanation from the LLM's answer, matched by place. Implements
    FR-24 (Q-78).

    An explanation belongs to its place, so it stays when the repair moves the visit. Meal
    breaks, places the repair added or put in for another, and every visit of Rotala's own route
    (no answer, FR-26) have none.
    """
    explanations = (
        {}
        if answer is None
        else {stop.place_id: stop.explanation for day in answer.days for stop in day.stops}
    )
    days = [
        day.model_copy(
            update={
                "stops": [
                    stop.model_copy(update={"explanation": explanations.get(stop.place_id)})
                    if stop.kind == "visit"
                    else stop
                    for stop in day.stops
                ]
            }
        )
        for day in route.days
    ]
    return route.model_copy(update={"days": days})


def _blocked_required_places(db: Session, trip: TripRequest) -> set[int]:
    """The places the traveler put into the trip that no day of it can hold: not active, or closed
    on every day (FR-41, Q-90). An id that is not a place gets a 422. Implements CR-19."""
    reasons = required_place_reasons(db, trip.required_place_ids, trip.start_date, trip.day_count)
    if len(reasons) < len(trip.required_place_ids):
        raise field_error("required_place_ids", "place_not_found", PLACE_GONE)
    return {p for p, reason in reasons.items() if reason != REQUIRED_PLACE_NOT_SCHEDULED}


def _candidate_query(trip: TripRequest, settings: Settings) -> CandidateQueryParams:
    accommodation = trip.accommodation
    return CandidateQueryParams(
        interests=list(trip.interests),
        visitor_type=trip.visitor_type,
        accommodation_lon=None if accommodation is None else accommodation.lon,
        accommodation_lat=None if accommodation is None else accommodation.lat,
        constraints=RouteConstraints(required_place_ids=trip.required_place_ids),
        eur_try_rate=settings.eur_try_rate,
    )


def _preferences(trip: TripRequest, rules: TripRules, required: set[int]) -> TripPreferences:
    """Only what the prompt may carry (NFR-15): no accommodation, budget amount or visitor type;
    the entry budget and the visit minutes of a day come from `rules` (#189)."""
    return trip_preferences(
        day_count=trip.day_count,
        interests=list(trip.interests),
        pace=trip.pace,
        budget_level=trip.budget_level,
        rules=rules,
        required_ids=frozenset(required),
        language=trip.language,  # CR-05: only the wording of the explanation rule
    )


def _rules(trip: TripRequest, settings: Settings) -> TripRules:
    return TripRules(
        start_date=trip.start_date,
        visitor_type=trip.visitor_type,
        budget_try=trip.budget_try,
        plan=day_plan_costs(settings, trip.budget_level),
        eur_try_rate=settings.eur_try_rate,
        load_limit=daily_load_limit(settings, trip.pace),
        times=day_plan_times(settings),
        admission_catalog=admission_catalog(settings),
    )


def _link_calls(db: Session, call_ids: Sequence[int], route_id: uuid.UUID) -> None:
    """Set `llm_calls.route_id` of the generation's calls to the new draft (DatabaseSchema §3.4).

    In the caller's transaction, so the link and the draft are committed together.
    """
    if call_ids:
        db.execute(update(LlmCall).where(LlmCall.id.in_(call_ids)).values(route_id=route_id))


def _unavailable() -> HTTPException:
    return HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=ROUTE_UNAVAILABLE)
