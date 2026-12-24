"""A text edit or assistant chat message from the request to the stored route (WBS-6.2, CR-16).

Implements FR-23, FR-28, FR-29, FR-44 to FR-49, FR-63, BR-10, BR-12, BR-13, NFR-04, NFR-05,
NFR-15 and NFR-27:

1. Lock the route by id and owner and compare the version (404 for another user's route,
   FR-15; 409 for any other version, FR-63).
2. Check and count the traveler's daily quota (`TEXT_EDITS_PER_DAY`, default 50, FR-29) just
   before the first LLM call.
3. Build a grounded, privacy-safe route context (days, stops with their opening hours on the
   visit day, warnings, the traveler's visited marks (FR-81), the places they chose (FR-79),
   `has_accommodation` as a boolean only, up to 20 unused DB candidates with their opening hours
   on the trip's days, the engine's museum card figures (FR-70), and optional Istanbul weather at
   fixed city-center coordinates with the trip days it does not reach — never user PII or
   accommodation coordinates/name, NFR-15).
4. Parse the message (`parse_edit`, WBS-6.1, CR-16) within `EDIT_PARSE_SECONDS`.
   - `reply`: return grounded conversational reply with DB-verified `suggested_places` (route
     unchanged).
   - `clarification` / `rejected`: route unchanged.
   - `accepted`: apply changes (`regenerate` for category weight or more days; `apply_without_llm`
     for everything else including move/swap/replace/pace/budget_level/accommodation stops),
     store as next version (`store_edit`) with the plan of before it for one undo
     (`app.text_edits.undo`), link `llm_calls`, and commit once (NFR-05).
"""

import contextlib
import logging
import re
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import ROUND_CEILING, Decimal
from functools import partial
from typing import Any

from fastapi import HTTPException, status
from geoalchemy2 import Geometry
from sqlalchemy import Select, cast, func, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.account.service import favorites_of
from app.api.deps import lock_route_for_change
from app.candidates import resolve_district
from app.candidates.selection import (
    find_area_anchor,
    is_princes_island,
    resolve_closed_weekdays,
    select_candidates,
)
from app.core import clock
from app.core.clock import today_in_istanbul
from app.core.config import Settings
from app.core.text import fold
from app.generation.usage import count_text_edit, has_text_edits_left, text_edit_limit_reached
from app.llm.areas import area_of
from app.llm.call_log import DbCallRecorder
from app.llm.client import LLMClient, edit_client, route_client
from app.llm.edit_parser import (
    EDIT_PARSE_SECONDS,
    MAX_ATTEMPTS,
    EditAccepted,
    EditClarification,
    EditLookupArea,
    EditRejected,
    EditReply,
    EditRequest,
    EditRouteContext,
    RouteEdit,
    RoutePlace,
    parse_edit,
)
from app.llm.edit_prompts import (
    CandidateHint,
    MuseumCardFigures,
    RouteMeal,
    WeatherDaySummary,
)
from app.llm.route_generation import GENERATION_SECONDS
from app.meals.suggestions import suggest_dishes
from app.models import (
    Category,
    LlmCall,
    Place,
    PlaceOpeningHours,
    PlaceReview,
    Route,
    RouteStop,
    User,
)
from app.places.search import find_places_by_name
from app.route_engine.costs import load_place_fees, lookup_fee
from app.route_engine.distance import Coordinate, ors_client_from_settings
from app.route_engine.hours import (
    MINUTES_PER_DAY,
    OpeningInterval,
    PlaceHours,
    load_place_hours,
)
from app.route_engine.timeline import day_plan_times_by_day
from app.route_engine.warning_codes import (
    BUDGET_EXCEEDED,
    DAY_OVERLOADED,
    DAY_WINDOW_EXCEEDED,
    MEAL_OUTSIDE_WINDOW,
    PLACE_CLOSED,
)
from app.saved_routes.service import stored_days, stored_route, visited_place_ids
from app.schemas.candidate import (
    WEEKDAY_NAMES,
    CandidateQueryParams,
    RouteConstraints,
    WeekdayName,
)
from app.schemas.text_edit import NoticeCode as TextEditNoticeCode
from app.schemas.text_edit import (
    SuggestedPlace,
    TextEditApplied,
    TextEditChange,
    TextEditClarification,
    TextEditNotice,
    TextEditRejected,
    TextEditReply,
    TextEditRequest,
    TextEditResult,
    TextEditUnchanged,
)
from app.schemas.trip import Language
from app.text_edits.apply import (
    DEFAULT_WEIGHT,
    Applied,
    Notice,
    accommodation_of,
    apply_without_llm,
    interests_of,
    merge_edit,
    store_edit,
)
from app.text_edits.museum_card import museum_card_context
from app.text_edits.regenerate import regenerate
from app.text_edits.transit_lines import TRANSIT_RE, days_asked_about, transit_answers
from app.text_edits.undo import snapshot_before_edit
from app.weather.service import get_trip_weather, get_weather_cache, get_weather_client

logger = logging.getLogger(__name__)

Completion = Callable[..., Any]
SessionFactory = Callable[[], Session]

MAX_ASSISTANT_CANDIDATES = 15
MAX_WEATHER_ASSISTANT_CANDIDATES = 20
MAX_FAVORITE_CANDIDATES = 5  # within the two limits above, so the prompt does not grow (CR-23)

_INDOOR_CATEGORIES = frozenset({"museum", "palace", "place_of_worship"})
_INDOOR_NAME_TOKENS = (
    "sarnic",
    "cistern",
    "hamam",
    "muze",
    "museum",
    "kutuphane",
    "library",
    "kapalicarsi",
    "kapali carsi",
    "grand bazaar",
    "misir carsi",
    "spice bazaar",
    "pasaj",
    "bazilika",
    "basilica",
    "saray",
    "palace",
    "kasr",
)

_WEATHER_RE = re.compile(
    r"\b("
    r"hava|yagmur\w*|yagis\w*|kar\b|karli|soguk\w*|sicak\w*|derece\w*|"
    r"ruzgar\w*|firtina\w*|gunes\w*|bulut\w*|semsiye\w*|yagmurluk\w*|mont\w*|ceket\w*|"
    r"giy\w*|kiyafet\w*|usur\w*|usuy\w*|kapali|acik\s+hava|disari\w*|iklim\w*|mevsim\w*|"
    r"weather\w*|rain\w*|snow\w*|cold\w*|warm\w*|hot\b|temperature\w*|temps\b|degree\w*|wind\w*|"
    r"storm\w*|sun\b|sunny|cloud\w*|umbrella\w*|coat\w*|jacket\w*|wear\w*|cloth\w*|"
    r"pack\w*|indoor\w*|outdoor\w*|outside\b|forecast\w*|climate\w*|season\w*"
    r")\b"
)


def _wants_weather(
    text: str,
    history: Sequence[Any] = (),
    clarification: Any = None,
) -> bool:
    """Attach live weather only when the traveler asks about weather, clothing or indoor/outdoor
    conditions (or immediately follows up on a weather turn), avoiding unprompted weather chatter.
    """
    return _mentions(_WEATHER_RE, text, history, clarification)


# Star ratings and reviews (FR-67), in folded text.
_RATING_RE = re.compile(
    r"\b(puan\w*|yildiz\w*|yorum\w*|degerlendir\w*|rating\w*|rated|stars?|score\w*|review\w*)\b"
)

_FAVORITE_RE = re.compile(r"\b(favori\w*|favou?rite\w*)\b")  # FR-78, in folded text


def _mentions(
    pattern: re.Pattern[str],
    text: str,
    history: Sequence[Any] = (),
    clarification: Any = None,
) -> bool:
    """Whether the message, the question it answers or one of the last two turns matches."""
    return any(pattern.search(fold(item)) for item in _conversation(text, history, clarification))


def _conversation(text: str, history: Sequence[Any] = (), clarification: Any = None) -> list[str]:
    """The message, the question it answers with its request, and the last two turns, the latest
    first."""
    texts = [text]
    if clarification is not None:
        texts += [getattr(clarification, f, "") or "" for f in ("original_request", "question")]
    return texts + [getattr(turn, "text", "") or "" for turn in reversed(history[-2:])]


_PROXIMITY_TR_RE = re.compile(
    r"(?:^|[,.;:!?]\s*|\s+)([\w\s'\u2019-]{2,60}?)\s+"
    r"(?:cevresi\w*|etrafi\w*|yakini\w*|civari\w*|yanin\w*|bolgesi\w*)(?=\W|$)"
)
_PROXIMITY_EN_RE = re.compile(
    r"(?:^|\W)(?:around|near|close to|next to)\s+([\w\s'\u2019-]{2,50})(?=[,.;:!?]|$)"
)
_POSSESSIVE_RE = re.compile(r"['\u2019](?:nin|nun|in|un|na|ne|da|de|ta|te|ya|ye|a|e)$")


def _find_place_anchor(db: Session, text: str) -> tuple[str, float, float] | None:
    """Layer-1 dynamic DB lookup: if `text` asks about places near any place in our `places`
    table (e.g. 'Kapalıçarşı çevresinde', 'near Galata Tower'), resolve its PostGIS coordinates
    directly without hardcoding landmark lists (CR-16)."""
    folded = fold(text)
    if not folded:
        return None
    phrases: list[str] = []
    for match in _PROXIMITY_TR_RE.finditer(folded):
        words = [w for w in match.group(1).strip().split() if w]
        # Try 1 to 4 trailing words immediately before the proximity cue (longest first).
        for size in range(min(4, len(words)), 0, -1):
            candidate = _POSSESSIVE_RE.sub("", " ".join(words[-size:])).strip(" '\u2019-")
            if len(candidate) >= 3:
                phrases.append(candidate)
    for match in _PROXIMITY_EN_RE.finditer(folded):
        words = [w for w in match.group(1).strip().split() if w]
        for size in range(min(4, len(words)), 0, -1):
            candidate = " ".join(words[:size]).strip(" '\u2019-")
            if len(candidate) >= 3:
                phrases.append(candidate)
    seen: set[str] = set()
    for phrase in phrases:
        if phrase in seen:
            continue
        seen.add(phrase)
        matches = find_places_by_name(db, phrase, limit=1)
        if not matches:
            continue
        found = matches[0]
        geom = cast(Place.location, Geometry)
        row = db.execute(
            select(func.ST_Y(geom), func.ST_X(geom)).where(Place.id == found.id)
        ).one_or_none()
        if row is not None and row[0] is not None and row[1] is not None:
            return found.name, float(row[0]), float(row[1])
    return None


def _mentioned_area(
    text: str,
    history: Sequence[Any] = (),
    clarification: Any = None,
    *,
    db: Session | None = None,
) -> tuple[str, float, float] | None:
    """Detect an Istanbul district, neighborhood or DB place anchor in the message,
    clarification or prior turn (CR-16)."""
    texts_to_check: list[str] = [text]
    if clarification is not None:
        for field in ("original_request", "question"):
            val = getattr(clarification, field, "") or ""
            if val:
                texts_to_check.append(val)
    for turn in reversed(history[-2:]):
        val = getattr(turn, "text", "") or ""
        if val:
            texts_to_check.append(val)
    for item in texts_to_check:
        found = find_area_anchor(item)
        if found is not None:
            return found
    if db is not None:
        for item in texts_to_check:
            found = _find_place_anchor(db, item)
            if found is not None:
                return found
    return None


# The options of a schedule-conflict question (CR-16). Only these exact answers confirm the
# conflicting edit or cancel it; the decision never rests on the LLM's reading of the answer.
APPLY_ANYWAY_OPTIONS = {
    "en": ("Yes, apply anyway", "Apply anyway as is"),
    "tr": ("Evet, yine de uygula", "Yine de bu haliyle uygula"),
}
CANCEL_OPTIONS = {"en": "Cancel", "tr": "Vazgeç"}


def _normalized_answer(text: str) -> str:
    return text.strip().rstrip(".!").strip().casefold()


def _answer_confirms(body: TextEditRequest) -> bool:
    """True only when the traveler answers a question with an "apply anyway" option (CR-16)."""
    if body.clarification is None:
        return False
    answer = _normalized_answer(body.text)
    return any(
        answer == _normalized_answer(option)
        for options in APPLY_ANYWAY_OPTIONS.values()
        for option in options
    )


def _answer_cancels(body: TextEditRequest) -> bool:
    """True when the traveler answers a question with the "Cancel" option (CR-16)."""
    if body.clarification is None:
        return False
    answer = _normalized_answer(body.text)
    return any(answer == _normalized_answer(option) for option in CANCEL_OPTIONS.values())


TEXT_EDITING_UNAVAILABLE = (
    "Text editing is not available right now. You can still edit the route by hand, or try "
    "again in a few minutes."
)


def edit_route_by_text(
    db: Session,
    user: User,
    route_id: uuid.UUID,
    body: TextEditRequest,
    *,
    settings: Settings,
    sessions: SessionFactory,
    completion: Completion,
    started: float,
    now: datetime,
) -> TextEditResult:
    """Apply a traveler's edit/chat message to one of their routes (see the module docstring).

    `started` is the `time.monotonic()` value when the request started (BR-12); `now` the UTC
    time, for the early check of the daily limit and weather date window. Raises HTTPException:
    404, 409, 429 and 503.
    """
    try:
        return _edit(
            db,
            user,
            route_id,
            body,
            settings=settings,
            sessions=sessions,
            completion=completion,
            started=started,
            now=now,
        )
    except (SQLAlchemyError, OverflowError) as error:
        with contextlib.suppress(SQLAlchemyError):
            db.rollback()
        logger.warning("Text edit stopped: %s", type(error).__name__)
        raise _unavailable() from None


def _edit(
    db: Session,
    user: User,
    route_id: uuid.UUID,
    body: TextEditRequest,
    *,
    settings: Settings,
    sessions: SessionFactory,
    completion: Completion,
    started: float,
    now: datetime,
) -> TextEditResult:
    route = lock_route_for_change(db, route_id, user, body.version)
    if _answer_cancels(body):
        # The traveler declined the question: nothing changes, and no LLM call or text edit
        # is used (CR-16, FR-29).
        db.commit()
        return TextEditUnchanged(notices=[], reply=None)
    limit = settings.text_edits_per_day
    today = today_in_istanbul(now)
    if not has_text_edits_left(user, today, limit=limit):
        raise text_edit_limit_reached(limit, now)
    stored_interests = interests_of(db, route)
    active_day = (
        body.active_day
        if body.active_day is not None and 1 <= body.active_day <= route.day_count
        else None
    )
    context_for = partial(
        _context,
        db,
        route,
        stored_interests,
        favorites=[f.place_id for f in favorites_of(db, user).favorites if f.is_active],
        settings=settings,
        today=today,
        include_weather=_wants_weather(body.text, body.history, body.clarification),
        active_day=active_day,
        asks_about_ratings=_mentions(_RATING_RE, body.text, body.history, body.clarification),
        asks_about_favorites=_mentions(_FAVORITE_RE, body.text, body.history, body.clarification),
        transit_days=days_asked_about(
            _conversation(body.text, body.history, body.clarification), active_day, route.day_count
        )
        if _mentions(TRANSIT_RE, body.text, body.history, body.clarification)
        else None,
    )
    context = context_for(
        focus_area=_mentioned_area(body.text, body.history, body.clarification, db=db)
    )

    if time.monotonic() >= started + EDIT_PARSE_SECONDS:
        logger.warning("Text edit stopped: no time left for the parser before counting")
        raise _unavailable()
    counted_at = clock.utcnow()
    if not count_text_edit(sessions, user.id, today=today_in_istanbul(counted_at), limit=limit):
        raise text_edit_limit_reached(limit, counted_at)

    recorder = DbCallRecorder(sessions)
    parser = edit_client(settings, recorder, completion=completion)
    parsed = parse_edit(
        EditRequest(
            text=body.text,
            clarification=body.clarification,
            history=list(body.history),
        ),
        context,
        client=parser,
        find_places=partial(find_places_by_name, db),
        deadline=started + EDIT_PARSE_SECONDS,
        language=body.language,
    )
    # Layer 2 (CR-16): at most 1 agentic PostGIS lookup hop when the traveler names any
    # Istanbul hub/landmark not in our district list or `places` table (0 extra quota).
    if isinstance(parsed, EditLookupArea):
        attempts_left = MAX_ATTEMPTS - parser.attempts_started
        if attempts_left > 0 and time.monotonic() < started + EDIT_PARSE_SECONDS:
            context = context_for(focus_area=(parsed.area_name, parsed.lat, parsed.lon))
            parsed = parse_edit(
                EditRequest(
                    text=body.text,
                    clarification=body.clarification,
                    history=list(body.history),
                ),
                context,
                client=parser,
                find_places=partial(find_places_by_name, db),
                deadline=started + EDIT_PARSE_SECONDS,
                language=body.language,
                max_attempts=attempts_left,
            )
        if isinstance(parsed, EditLookupArea):
            parsed = EditRejected(reason="not_understood")
    if isinstance(parsed, EditReply):
        result: TextEditResult = TextEditReply(
            reply=parsed.reply,
            suggested_places=_suggested_places(db, parsed.suggested_place_ids),
            options=list(parsed.options),
        )
    elif isinstance(parsed, EditClarification):
        result = TextEditClarification(
            reason=parsed.reason, question=parsed.question, options=list(parsed.options)
        )
    elif isinstance(parsed, EditRejected):
        result = TextEditRejected(
            reason=parsed.reason,
            place_name=parsed.place_name,
            supported_changes=list(parsed.supported_changes),
        )
    elif isinstance(parsed, EditAccepted):
        result = _apply(
            db,
            route,
            parsed,
            stored_interests,
            settings=settings,
            sessions=sessions,
            llm=route_client(settings, recorder, completion=completion),
            attempts_left=max(0, MAX_ATTEMPTS - parser.attempts_started),
            deadline=started + GENERATION_SECONDS,
            language=body.language,
            confirmed=_answer_confirms(body),
        )
    else:  # EditUnavailable: no provider answered (UC-05 E2)
        logger.warning("Text edit stopped: no LLM provider answered the parser")
        _link_calls(db, recorder.ids, route.id)
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=TEXT_EDITING_UNAVAILABLE
        )
    _link_calls(db, recorder.ids, route.id)
    db.commit()
    return result


def _apply(
    db: Session,
    route: Route,
    parsed: EditAccepted,
    stored_interests: Sequence[str],
    *,
    settings: Settings,
    sessions: SessionFactory,
    llm: LLMClient,
    attempts_left: int,
    deadline: float,
    language: Language,
    confirmed: bool = False,
) -> TextEditResult:
    edit = parsed.edit
    before = _Before(
        budget_try=route.budget_try,
        day_count=route.day_count,
        pace=route.pace,
        budget_level=route.budget_level,
        start_date=route.start_date,
        visitor_type=route.visitor_type,
        interests=list(stored_interests),
        constraints=RouteConstraints.model_validate(route.constraints),
    )
    merged = merge_edit(route, stored_interests, edit)
    ors = ors_client_from_settings(settings)
    if merged.regenerate:
        outcome = regenerate(
            db,
            route,
            edit,
            settings=settings,
            llm=llm,
            attempts_left=attempts_left,
            ors=ors,
            deadline=deadline,
            clock=time.monotonic,
            sessions=sessions,
            language=language,
        )
    else:
        outcome = apply_without_llm(
            db, route, edit, settings=settings, client=ors, deadline=deadline, clock=time.monotonic
        )

    names = _names(db, [n.place_id for n in parsed.notices if n.place_id and not n.place_name])
    parser_notices = [
        TextEditNotice(
            code=n.code,
            place_id=n.place_id,
            place_name=n.place_name or (None if n.place_id is None else names.get(n.place_id)),
            day=n.day,
            minutes=n.minutes,
        )
        for n in parsed.notices
    ]
    if not isinstance(outcome, Applied):
        notices = parser_notices + _notices(db, outcome.notices)
        return TextEditUnchanged(notices=notices, reply=None)

    if not confirmed:
        conflict = _schedule_conflict(
            db, route, edit, outcome, settings=settings, language=language
        )
        if conflict is not None:
            return conflict

    caused = _new_warnings(db, route, edit, outcome)
    store_edit(db, route, outcome, undo_snapshot=snapshot_before_edit(db, route))
    changes = _changes(db, edit, before, outcome)
    moved_off_day = any(n.code == "place_moved_to_another_day" for n in outcome.notices)
    return TextEditApplied(
        route=stored_route(db, route),
        changes=changes,
        notices=parser_notices + _notices(db, outcome.notices) + caused,
        reply=None if moved_off_day else parsed.reply,
    )


@dataclass(frozen=True)
class _Before:
    budget_try: Decimal
    day_count: int
    pace: str
    budget_level: str
    start_date: date
    visitor_type: str
    interests: list[str]
    constraints: RouteConstraints


def _changes(
    db: Session, edit: RouteEdit, before: _Before, applied: Applied
) -> list[TextEditChange]:
    """The request's changes that the stored route shows (FR-48, CR-16)."""
    merged = applied.merged
    changes: list[TextEditChange] = []
    if merged.budget_try != before.budget_try:
        changes.append(TextEditChange(type="set_budget", budget_try=merged.budget_try))
    if merged.day_count != before.day_count:
        changes.append(TextEditChange(type="set_day_count", day_count=merged.day_count))
    if merged.pace != before.pace:
        changes.append(TextEditChange(type="set_pace", pace=merged.pace))  # type: ignore[arg-type]
    if merged.budget_level != before.budget_level:
        changes.append(
            TextEditChange(type="set_budget_level", budget_level=merged.budget_level)  # type: ignore[arg-type]
        )
    if merged.visitor_type is not None and merged.visitor_type != before.visitor_type:
        changes.append(
            TextEditChange(type="set_visitor_type", visitor_type=merged.visitor_type)  # type: ignore[arg-type]
        )
    if merged.start_date is not None and merged.start_date != before.start_date:
        changes.append(TextEditChange(type="set_start_date", start_date=merged.start_date))
    new_weights = merged.constraints["category_weights"]
    for category in edit.category_weights:
        old = _level(category, before.interests, before.constraints.category_weights)
        new = _level(category, merged.interests, new_weights)
        if new is not None and new != old:
            changes.append(
                TextEditChange(type="set_category_weight", category=category, weight=new)
            )
    walking = merged.constraints["max_walking_minutes"]
    if edit.max_walking_minutes is not None and walking != before.constraints.max_walking_minutes:
        changes.append(TextEditChange(type="set_max_walking", minutes=walking))

    new_constraints = RouteConstraints.model_validate(merged.constraints)
    if (
        new_constraints.day_start_minute != before.constraints.day_start_minute
        or new_constraints.day_end_minute != before.constraints.day_end_minute
    ):
        changes.append(
            TextEditChange(
                type="set_day_hours",
                start_time=(
                    _day_hour_str(new_constraints.day_start_minute)
                    if new_constraints.day_start_minute != before.constraints.day_start_minute
                    else None
                ),
                end_time=(
                    _day_hour_str(new_constraints.day_end_minute)
                    if new_constraints.day_end_minute != before.constraints.day_end_minute
                    else None
                ),
            )
        )
    for target_day, ov in sorted(edit.day_hours_overrides.items()):
        new_ov = new_constraints.day_hours_overrides.get(target_day)
        old_ov = before.constraints.day_hours_overrides.get(target_day)
        if new_ov is not None and new_ov != old_ov:
            changes.append(
                TextEditChange(
                    type="set_day_hours",
                    day=target_day,
                    start_time=(
                        _day_hour_str(new_ov.start_minute)
                        if ov.start_minute is not None
                        and (old_ov is None or new_ov.start_minute != old_ov.start_minute)
                        else None
                    ),
                    end_time=(
                        _day_hour_str(new_ov.end_minute)
                        if ov.end_minute is not None
                        and (old_ov is None or new_ov.end_minute != old_ov.end_minute)
                        else None
                    ),
                )
            )
    if (
        new_constraints.transit_modes != before.constraints.transit_modes
        or new_constraints.transport_mode != before.constraints.transport_mode
    ):
        changes.append(
            TextEditChange(
                type="set_transit_modes",
                transport_mode=new_constraints.transport_mode,
                transit_modes=list(new_constraints.transit_modes),
            )
        )
    if (
        new_constraints.lunch_minute != before.constraints.lunch_minute
        or new_constraints.dinner_minute != before.constraints.dinner_minute
        or new_constraints.meal_minutes != before.constraints.meal_minutes
    ):
        changes.append(
            TextEditChange(
                type="set_meal_times",
                lunch_time=(
                    _day_hour_str(new_constraints.lunch_minute)
                    if new_constraints.lunch_minute != before.constraints.lunch_minute
                    else None
                ),
                dinner_time=(
                    _day_hour_str(new_constraints.dinner_minute)
                    if new_constraints.dinner_minute != before.constraints.dinner_minute
                    else None
                ),
                minutes=(
                    new_constraints.meal_minutes
                    if new_constraints.meal_minutes != before.constraints.meal_minutes
                    else None
                ),
            )
        )
    for target_day, ov in sorted(edit.meal_times_overrides.items()):
        new_ov = new_constraints.meal_times_overrides.get(target_day)
        old_ov = before.constraints.meal_times_overrides.get(target_day)
        if new_ov is not None and new_ov != old_ov:
            changes.append(
                TextEditChange(
                    type="set_meal_times",
                    day=target_day,
                    lunch_time=(
                        _day_hour_str(new_ov.lunch_minute)
                        if ov.lunch_minute is not None
                        and (old_ov is None or new_ov.lunch_minute != old_ov.lunch_minute)
                        else None
                    ),
                    dinner_time=(
                        _day_hour_str(new_ov.dinner_minute)
                        if ov.dinner_minute is not None
                        and (old_ov is None or new_ov.dinner_minute != old_ov.dinner_minute)
                        else None
                    ),
                    minutes=(
                        new_ov.meal_minutes
                        if ov.meal_minutes is not None
                        and (old_ov is None or new_ov.meal_minutes != old_ov.meal_minutes)
                        else None
                    ),
                )
            )

    day_of = {
        stop.place_id: number
        for number, day in enumerate(applied.plan.days, start=1)
        for stop in day.stops
        if stop.place_id is not None
    }
    added = [a.place_id for a in edit.add_places if a.place_id in day_of]
    removed = list(edit.remove_place_ids)
    moved = [m for m in edit.move_places if m.place_id in day_of]
    replaced = [r for r in edit.replace_places if r.add_place_id in day_of]
    duration_edits = [
        vd
        for vd in edit.visit_durations
        if vd.place_id in day_of
        and new_constraints.visit_minutes_overrides.get(vd.place_id)
        != before.constraints.visit_minutes_overrides.get(vd.place_id)
    ]
    names = _names(
        db,
        [
            *added,
            *removed,
            *(m.place_id for m in moved),
            *(r.add_place_id for r in replaced),
            *(r.remove_place_id for r in replaced),
            *(vd.place_id for vd in duration_edits),
        ],
    )
    changes += [
        TextEditChange(type="add_place", place_id=p, place_name=names.get(p), day=day_of[p])
        for p in added
    ]
    changes += [
        TextEditChange(type="remove_place", place_id=p, place_name=names.get(p)) for p in removed
    ]
    changes += [
        TextEditChange(
            type="move_place",
            place_id=m.place_id,
            place_name=names.get(m.place_id),
            day=day_of[m.place_id],
        )
        for m in moved
    ]
    changes += [
        TextEditChange(type="swap_days", day=s.day_a, other_day=s.day_b) for s in edit.swap_days
    ]
    changes += [
        TextEditChange(
            type="replace_place",
            place_id=r.add_place_id,
            place_name=names.get(r.add_place_id),
            replaced_place_id=r.remove_place_id,
            replaced_place_name=names.get(r.remove_place_id),
            day=day_of[r.add_place_id],
        )
        for r in replaced
    ]
    for acc_edit in edit.accommodation_edits:
        changes.append(
            TextEditChange(
                type="set_accommodation_stop",
                day=acc_edit.day,
                accommodation_when=acc_edit.when,
                accommodation_enabled=acc_edit.enabled,
                minutes=acc_edit.minutes if acc_edit.when == "midday" else None,
            )
        )
    changes += [
        TextEditChange(
            type="set_visit_duration",
            place_id=vd.place_id,
            place_name=names.get(vd.place_id),
            minutes=vd.minutes,
        )
        for vd in duration_edits
    ]
    return changes


def _level(category: str, interests: Sequence[str], weights: Mapping[str, int]) -> int | None:
    return weights.get(category, DEFAULT_WEIGHT) if category in interests else None


def _notices(db: Session, notices: Sequence[Notice]) -> list[TextEditNotice]:
    names = _names(db, [n.place_id for n in notices if n.place_id is not None])
    return [
        TextEditNotice(
            code=n.code,
            place_id=n.place_id,
            place_name=None if n.place_id is None else names.get(n.place_id),
            day=n.day,
            category=n.category,  # type: ignore[arg-type]
        )
        for n in notices
    ]


def _names(db: Session, place_ids: Sequence[int]) -> dict[int, str]:
    if not place_ids:
        return {}
    rows = db.execute(select(Place.id, Place.name).where(Place.id.in_(place_ids))).all()
    return {place_id: name for place_id, name in rows}


def _before_closed_place_ids(db: Session, route: Route) -> set[int]:
    """Place IDs that already carried a `PLACE_CLOSED` warning before the edit (CR-16)."""
    positions = {
        (w["day"], w["position"])
        for w in route.warnings
        if isinstance(w, dict)
        and w.get("code") == PLACE_CLOSED
        and isinstance(w.get("day"), int)
        and isinstance(w.get("position"), int)
    }
    if not positions:
        return set()
    rows = db.execute(
        select(RouteStop.day_number, RouteStop.position, RouteStop.place_id).where(
            RouteStop.route_id == route.id,
            RouteStop.kind == "visit",
            RouteStop.place_id.is_not(None),
        )
    ).all()
    return {
        place_id
        for day_num, pos, place_id in rows
        if place_id is not None and (day_num, pos) in positions
    }


_DAY_WARNINGS: dict[str, TextEditNoticeCode] = {
    DAY_OVERLOADED: "day_overloaded",
    DAY_WINDOW_EXCEEDED: "day_window_exceeded",
}


def _new_warnings(
    db: Session, route: Route, edit: RouteEdit, outcome: Applied
) -> list[TextEditNotice]:
    """The warnings the edit causes that the stored `route` does not have yet (CR-16).

    Implements FR-42 and FR-48 for the chat: the assistant writes its reply before the edit is
    applied, so code compares the warnings. Called before the edit is stored. A warning the
    route already had is not new: a closed place is compared by place, and a day by its number
    before any swapped days.
    """
    plan, merged = outcome.plan, outcome.merged
    had = {(w.get("code"), w.get("day")) for w in route.warnings}
    old_day = list(range(route.day_count + 1))
    if not merged.regenerate:
        for swap in edit.swap_days:
            old_day[swap.day_a], old_day[swap.day_b] = old_day[swap.day_b], old_day[swap.day_a]
    was_closed = _before_closed_place_ids(db, route)
    stops = {(day.day_number, stop.position): stop for day in plan.days for stop in day.stops}

    budget: list[TextEditNotice] = []
    days: list[TextEditNotice] = []
    closed: dict[int, int] = {}  # place id -> day
    for warning in plan.warnings:
        if warning.code == BUDGET_EXCEEDED and (BUDGET_EXCEEDED, None) not in had:
            budget.append(
                TextEditNotice(
                    code="budget_exceeded",
                    amount_try=plan.total_cost_try - merged.budget_try,
                    at_least=any(s.kind == "visit" and s.cost_try is None for s in stops.values()),
                )
            )
        elif warning.code in _DAY_WARNINGS and warning.day is not None:
            before = old_day[warning.day] if warning.day < len(old_day) else None
            if (warning.code, before) not in had:
                days.append(TextEditNotice(code=_DAY_WARNINGS[warning.code], day=warning.day))
        elif warning.code == PLACE_CLOSED and warning.day and warning.position:
            place_id = stops[warning.day, warning.position].place_id
            if place_id is not None and place_id not in was_closed:
                closed[place_id] = warning.day
    names = _names(db, list(closed))
    return [
        *budget,
        *days,
        *(
            TextEditNotice(
                code="place_closed", place_id=place_id, place_name=names.get(place_id), day=day
            )
            for place_id, day in closed.items()
        ),
    ]


def _schedule_conflict(
    db: Session,
    route: Route,
    edit: RouteEdit,
    outcome: Applied,
    *,
    settings: Settings,
    language: Language,
) -> TextEditClarification | None:
    """Detect newly closed stops or unmet meal windows before committing, asking the traveler
    for confirmation with concrete recovery options (CR-16)."""
    new_constraints = RouteConstraints.model_validate(outcome.merged.constraints)
    base_times, day_times = day_plan_times_by_day(
        settings,
        day_start_minute=new_constraints.day_start_minute,
        day_end_minute=new_constraints.day_end_minute,
        lunch_minute=new_constraints.lunch_minute,
        dinner_minute=new_constraints.dinner_minute,
        meal_minutes=new_constraints.meal_minutes,
        day_hours_overrides=new_constraints.day_hours_overrides,
        meal_times_overrides=new_constraints.meal_times_overrides,
    )
    stop_by_pos = {
        (day.day_number, stop.position): stop for day in outcome.plan.days for stop in day.stops
    }

    uses_repair = bool(
        outcome.merged.regenerate
        or edit.budget_try is not None
        or edit.day_count is not None
        or edit.category_weights
        or edit.max_walking_minutes is not None
        or edit.pace is not None
        or edit.budget_level is not None
        or edit.add_places
        or edit.remove_place_ids
    )
    if not uses_repair:
        before_closed = _before_closed_place_ids(db, route)
        newly_closed: list[tuple[int, int]] = []
        seen_closed: set[tuple[int, int]] = set()
        for warning in outcome.plan.warnings:
            if warning.code != PLACE_CLOSED or warning.day is None or warning.position is None:
                continue
            stop = stop_by_pos.get((warning.day, warning.position))
            if stop is None or stop.place_id is None or stop.place_id in before_closed:
                continue
            key = (warning.day, stop.place_id)
            if key not in seen_closed:
                seen_closed.add(key)
                newly_closed.append(key)
        if newly_closed:
            names = _names(db, [pid for _, pid in newly_closed])
            shown = newly_closed[:3]
            extra = len(newly_closed) - len(shown)
            if language == "tr":
                parts = [f"{names.get(pid, 'Mekan')} ({day}. gün)" for day, pid in shown]
                listed = ", ".join(parts) + (f" (+{extra})" if extra > 0 else "")
                question = (
                    f"Bu değişiklikle şu duraklar ziyaret saatinde kapalı kalıyor: {listed}. "
                    "Yine de uygulayayım mı?"
                )
                options: list[str] = []
                affected_days = sorted({day for day, _ in newly_closed})
                if (
                    edit.day_start_minute is None
                    and not edit.day_hours_overrides
                    and any(day_times.get(d, base_times).day_start > 9 * 60 for d in affected_days)
                ):
                    options.append("Günü 09:00'da başlat ve uygula")
                options.extend([APPLY_ANYWAY_OPTIONS["tr"][0], CANCEL_OPTIONS["tr"]])
            else:
                parts = [f"{names.get(pid, 'Place')} (day {day})" for day, pid in shown]
                listed = ", ".join(parts) + (f" (+{extra})" if extra > 0 else "")
                question = (
                    f"With this change, these stops fall outside opening hours: {listed}. "
                    "Apply anyway?"
                )
                options = []
                affected_days = sorted({day for day, _ in newly_closed})
                if (
                    edit.day_start_minute is None
                    and not edit.day_hours_overrides
                    and any(day_times.get(d, base_times).day_start > 9 * 60 for d in affected_days)
                ):
                    options.append("Start the day at 09:00 and apply")
                options.extend([APPLY_ANYWAY_OPTIONS["en"][0], CANCEL_OPTIONS["en"]])
            return TextEditClarification(
                reason="schedule_conflict", question=question, options=options
            )

    global_meal = (
        edit.lunch_minute is not None
        or edit.dinner_minute is not None
        or edit.meal_minutes is not None
    )
    if global_meal or edit.meal_times_overrides:
        unmet: list[tuple[int, str, str]] = []
        for warning in outcome.plan.warnings:
            if (
                warning.code != MEAL_OUTSIDE_WINDOW
                or warning.day is None
                or warning.position is None
            ):
                continue
            ov = edit.meal_times_overrides.get(warning.day)
            if not global_meal and ov is None:
                continue
            stop = stop_by_pos.get((warning.day, warning.position))
            if stop is None or stop.kind != "meal":
                continue
            label = stop.label or "Lunch"
            check_lunch = (
                edit.lunch_minute is not None
                or edit.meal_minutes is not None
                or (ov is not None and (ov.lunch_minute is not None or ov.meal_minutes is not None))
            )
            check_dinner = (
                edit.dinner_minute is not None
                or edit.meal_minutes is not None
                or (
                    ov is not None and (ov.dinner_minute is not None or ov.meal_minutes is not None)
                )
            )
            if label == "Lunch" and not check_lunch:
                continue
            if label == "Dinner" and not check_dinner:
                continue
            unmet.append((warning.day, label, _day_hour_str(stop.arrival_minute)))
        if unmet:
            shown_meals = unmet[:4]
            extra_meals = len(unmet) - len(shown_meals)
            unmet_days = sorted({day for day, _, _ in unmet})
            late_start = any(day_times.get(d, base_times).day_start > 9 * 60 for d in unmet_days)
            long_meal = any(day_times.get(d, base_times).meal_minutes > 30 for d in unmet_days)
            single_day_edit = not global_meal and len(unmet_days) == 1
            if language == "tr":
                parts = [
                    f"{day}. gün {'öğle' if label == 'Lunch' else 'akşam'} ({actual})"
                    for day, label, actual in shown_meals
                ]
                listed = ", ".join(parts) + (f" (+{extra_meals})" if extra_meals > 0 else "")
                question = (
                    "İstediğin yemek saatini uyguladığımızda kapanış saatleri nedeniyle şu "
                    f"günlerde yemek aralığa sığmıyor: {listed}. Nasıl ilerleyelim?"
                )
                options = []
                if late_start and edit.day_start_minute is None and not edit.day_hours_overrides:
                    options.append(
                        f"{unmet_days[0]}. günü 09:00'da başlat ve uygula"
                        if single_day_edit
                        else "Günü 09:00'da başlat ve uygula"
                    )
                if (
                    long_meal
                    and edit.meal_minutes is None
                    and not any(
                        ov.meal_minutes is not None for ov in edit.meal_times_overrides.values()
                    )
                ):
                    options.append("Yemek molasını 30 dk yap ve uygula")
                options.extend([APPLY_ANYWAY_OPTIONS["tr"][1], CANCEL_OPTIONS["tr"]])
            else:
                parts = [
                    f"day {day} {label.lower()} ({actual})" for day, label, actual in shown_meals
                ]
                listed = ", ".join(parts) + (f" (+{extra_meals})" if extra_meals > 0 else "")
                question = (
                    "With the requested meal time, opening hours keep these days outside the "
                    f"meal window: {listed}. How would you like to proceed?"
                )
                options = []
                if late_start and edit.day_start_minute is None and not edit.day_hours_overrides:
                    options.append(
                        f"Start day {unmet_days[0]} at 09:00 and apply"
                        if single_day_edit
                        else "Start the day at 09:00 and apply"
                    )
                if (
                    long_meal
                    and edit.meal_minutes is None
                    and not any(
                        ov.meal_minutes is not None for ov in edit.meal_times_overrides.values()
                    )
                ):
                    options.append("Set meal breaks to 30 min and apply")
                options.extend([APPLY_ANYWAY_OPTIONS["en"][1], CANCEL_OPTIONS["en"]])
            return TextEditClarification(
                reason="schedule_conflict", question=question, options=options
            )

    return None


def _suggested_places(db: Session, place_ids: Sequence[int]) -> list[SuggestedPlace]:
    """Load verified DB details for suggested place IDs (NFR-27: never invent names/districts)."""
    if not place_ids:
        return []
    geometry = cast(Place.location, Geometry)
    rows = db.execute(
        select(
            Place.id,
            Place.name,
            Place.name_en,
            Place.category_code,
            Place.address,
            func.ST_Y(geometry).label("lat"),
            func.ST_X(geometry).label("lon"),
        ).where(Place.id.in_(place_ids), Place.is_active.is_(True))
    ).all()
    by_id = {
        row.id: SuggestedPlace(
            place_id=row.id,
            name=row.name,
            name_en=row.name_en,
            category_code=row.category_code,
            district=resolve_district(row.address, row.lat, row.lon),
        )
        for row in rows
    }
    return [by_id[pid] for pid in place_ids if pid in by_id]


def _is_indoor(category: str, name: str, name_en: str | None) -> bool:
    if category in _INDOOR_CATEGORIES:
        return True
    folded = fold(f"{name} {name_en or ''}")
    return any(token in folded for token in _INDOOR_NAME_TOKENS)


def _clock_str(minute: int | None) -> str | None:
    if minute is None:
        return None
    hours, mins = divmod(minute % 1440, 60)
    return f"{hours:02d}:{mins:02d}"


def _day_hour_str(minute: int | None) -> str | None:
    if minute is None:
        return None
    hours, mins = divmod(minute, 60)
    return f"{hours:02d}:{mins:02d}"


def _weekday_hours(rows: Sequence[OpeningInterval], weekday: int) -> str:
    """The opening hours of `weekday` in the rows of one season, "" when it is closed."""
    intervals = []
    for row in sorted(rows, key=lambda row: row.opens_minute):
        if row.weekday != weekday:
            continue
        closes = _day_hour_str(row.closes_minute)
        if row.closes_minute > MINUTES_PER_DAY:
            closes = f"{_clock_str(row.closes_minute)} next day"
        interval = f"{_day_hour_str(row.opens_minute)}-{closes}"
        if row.last_entry_minute is not None:
            interval += f" (last entry {_clock_str(row.last_entry_minute)})"
        intervals.append(interval)
    return ", ".join(intervals)


def _hours_on_visit_day(place: PlaceHours, day: date) -> str:
    """The place's opening hours on `day` in words the assistant can pass on (CR-16).

    Implements NFR-27: `default` hours are the category's, so they are marked as unverified, and
    hours without trusted rows for the date are unknown, never closed (FR-34, as in
    `classify_visit`). As in the visit details (FR-55), an interval of the day before that runs
    past midnight belongs to that day.

    The two notes are orders on purpose: with a bare "unknown" the models answered from their own
    knowledge ("open 24/7", 22 Dec). They are data, so the measured system prompt stays as it is.
    """
    valid = [row for row in place.intervals if row.valid_on(day)]
    if place.hours_status == "unknown" or not valid:
        return "not in Rotala's data, do not state any hours"
    hours = _weekday_hours(valid, day.weekday()) or "closed"
    if place.hours_status == "default":
        return f"usually {hours}, NOT VERIFIED, say so"
    return hours


def _closed_weekdays(place: PlaceHours, day: date) -> list[WeekdayName]:
    """The weekdays the place is closed on in the season of `day`, from published hours only
    (NFR-27), so that a question about another day than the visit needs no guess (CR-16)."""
    return resolve_closed_weekdays(
        place.hours_status, [row.weekday for row in place.intervals if row.valid_on(day)]
    )


def _other_hours(place: PlaceHours, day: date) -> dict[WeekdayName, str]:
    """The open weekdays with other hours than the weekday of `day`, in the season of `day`.

    Implements NFR-27 for a question about another day than the visit ("How late is it open on
    Friday?", CR-16): without them the hours of the visit day look like every day's. Only published
    hours, and only when they differ between the open days; closed days are in `closed_weekdays`.
    """
    if place.hours_status not in ("verified", "osm"):
        return {}
    valid = [row for row in place.intervals if row.valid_on(day)]
    by_day = {n: hours for n in range(7) if (hours := _weekday_hours(valid, n))}
    if len(set(by_day.values())) < 2:
        return {}
    visit_day = by_day.get(day.weekday())
    return {WEEKDAY_NAMES[n]: hours for n, hours in by_day.items() if hours != visit_day}


def _hours_on_trip_days(place: PlaceHours, days: Sequence[date]) -> str | dict[str, str]:
    """The opening hours of a place outside the route on the trip's `days` (CR-16).

    Implements NFR-27 with the words of `_hours_on_visit_day`. One value when every day has the
    same hours; otherwise each value with its weekdays ("Saturday, Sunday"), which names every
    trip day once (a trip has at most 7 days) and keeps the prompt short.
    """
    weekdays: dict[str, list[str]] = {}
    for day in days:
        weekdays.setdefault(_hours_on_visit_day(place, day), []).append(
            WEEKDAY_NAMES[day.weekday()]
        )
    if len(weekdays) == 1:
        return next(iter(weekdays))
    return {", ".join(names): hours for hours, names in weekdays.items()}


def _with_trip_hours(
    db: Session, route: Route, candidates: Sequence[CandidateHint]
) -> list[CandidateHint]:
    """The chosen candidates with their opening hours on the days of the trip (NFR-27, CR-16)."""
    hours = load_place_hours(db, [c.place_id for c in candidates])
    days = [route.start_date + timedelta(days=n) for n in range(route.day_count)]
    return [
        c.model_copy(update={"hours_on_trip_days": _hours_on_trip_days(hours[c.place_id], days)})
        for c in candidates
    ]


def _average_ratings(db: Session, place_ids: Sequence[int]) -> dict[int, dict[str, Any]]:
    """`rating` and `rating_count` of the places that have ratings, as their public average shows
    them (FR-67). Implements FR-68: neither the text of a review nor its author is read here."""
    rows = db.execute(
        select(PlaceReview.place_id, func.avg(PlaceReview.rating), func.count())
        .where(PlaceReview.place_id.in_(place_ids))
        .group_by(PlaceReview.place_id)
    )
    return {
        place_id: {"rating": round(float(average), 1), "rating_count": count}
        for place_id, average, count in rows
    }


def _format_warnings(db: Session, warnings: Sequence[Mapping[str, Any]]) -> list[str]:
    """The stored warnings as short lines for the assistant (NFR-27).

    A warning about a place left out of the timeline (FR-41) names it: the place is in no other
    part of the route data.
    """
    ids = {w["place_id"] for w in warnings if w.get("place_id") is not None}
    names: dict[int, str] = {}
    if ids:
        for place_id, name in db.execute(select(Place.id, Place.name).where(Place.id.in_(ids))):
            names[place_id] = name
    result: list[str] = []
    for w in warnings:
        code = w.get("code")
        if not code:
            continue
        day = w.get("day")
        pos = w.get("position")
        if day is not None and pos is not None:
            result.append(f"day {day} stop {pos}: {code}")
        elif day is not None:
            result.append(f"day {day}: {code}")
        elif (name := names.get(w.get("place_id"))) is not None:
            result.append(f"route: {code} ({name})")
        else:
            result.append(f"route: {code}")
    return result


def _legs_from_accommodation(db: Session, route: Route) -> set[tuple[int, int]]:
    """(day, position) of every visit whose leg starts at the accommodation: a day's first visit
    when the route has one, and the first visit after a midday accommodation stop (CR-16)."""
    if route.accommodation_location is None:
        return set()
    stops = db.execute(
        select(RouteStop.day_number, RouteStop.position, RouteStop.kind)
        .where(RouteStop.route_id == route.id)
        .order_by(RouteStop.day_number, RouteStop.position)
    ).all()
    found: set[tuple[int, int]] = set()
    day: int | None = None
    at_stay = False
    for stop in stops:
        if stop.day_number != day:
            day, at_stay = stop.day_number, True
        if stop.kind == "accommodation":
            at_stay = True
        elif stop.kind == "visit":
            if at_stay:
                found.add((stop.day_number, stop.position))
            at_stay = False
    return found


def _context(
    db: Session,
    route: Route,
    interests: Sequence[str],
    *,
    settings: Settings,
    today: Any,
    include_weather: bool = False,
    active_day: int | None = None,
    focus_area: tuple[str, float, float] | None = None,
    asks_about_ratings: bool = False,
    favorites: Sequence[int] = (),
    asks_about_favorites: bool = False,
    transit_days: Sequence[int] | None = None,
) -> EditRouteContext:
    """Grounded, privacy-safe route context for the assistant (NFR-15, NFR-27). `favorites` are the
    traveler's active favorite places, last added first (FR-78). `transit_days` are the days of a
    question about public transport (FR-69), None for any other request."""
    rows = db.execute(
        select(
            RouteStop.day_number,
            RouteStop.position,
            RouteStop.arrival_minute,
            RouteStop.departure_minute,
            RouteStop.travel_mode,
            RouteStop.travel_minutes_from_previous,
            RouteStop.cost_try,
            RouteStop.explanation,
            Place.id,
            Place.name,
            Place.name_en,
            Place.category_code,
            Place.address,
            func.ST_Y(cast(Place.location, Geometry)).label("lat"),
            func.ST_X(cast(Place.location, Geometry)).label("lon"),
        )
        .join(Place, Place.id == RouteStop.place_id)
        .where(RouteStop.route_id == route.id)
        .order_by(RouteStop.day_number, RouteStop.position)
    ).all()

    museum_card = museum_card_context(
        route.pricing_snapshot(), enabled=settings.admission_pricing_enabled
    )
    # These visits have their costs in the card figures; a ticket price beside them would be a
    # second, different answer to what the traveler pays (FR-70, NFR-27).
    priced_by_card = (
        {visit.id for visit in museum_card.visits or ()}
        if isinstance(museum_card, MuseumCardFigures)
        else set()
    )

    route_place_ids = {row.id for row in rows}
    from_stay = _legs_from_accommodation(db, route)
    visited = set(visited_place_ids(db, route))
    constraints = RouteConstraints.model_validate(route.constraints)
    must_see = set(constraints.required_place_ids)
    hours = load_place_hours(db, sorted(route_place_ids))
    places = [
        RoutePlace(
            place_id=row.id,
            name=row.name,
            name_en=row.name_en,
            district=resolve_district(row.address, row.lat, row.lon),
            day=row.day_number,
            category=row.category_code,
            area=area_of(row.lat, row.lon),
            arrival=_clock_str(row.arrival_minute),
            departure=_clock_str(row.departure_minute),
            # NFR-15, Q-94: a leg that starts at the accommodation is a distance to it.
            travel_mode=None if (row.day_number, row.position) in from_stay else row.travel_mode,
            travel_minutes=None
            if (row.day_number, row.position) in from_stay
            else row.travel_minutes_from_previous,
            fee_try=None
            if row.cost_try is None or row.id in priced_by_card
            else int(row.cost_try.to_integral_value(rounding=ROUND_CEILING)),
            indoor=_is_indoor(row.category_code, row.name, row.name_en),
            hours_on_visit_day=_hours_on_visit_day(
                hours[row.id], route.start_date + timedelta(days=row.day_number - 1)
            ),
            closed_weekdays=_closed_weekdays(
                hours[row.id], route.start_date + timedelta(days=row.day_number - 1)
            ),
            other_hours=_other_hours(
                hours[row.id], route.start_date + timedelta(days=row.day_number - 1)
            ),
            visited=row.id in visited,
            must_see=row.id in must_see,
            favorite=row.id in favorites,
            explanation=row.explanation if row.day_number == active_day else None,
        )
        for row in rows
    ]

    # The dishes are chosen when a route is read, never stored (FR-37, CR-06): chosen here from the
    # same stops, they are the ones on the route page. No LLM and no network.
    planned_days = stored_days(db, route)
    with_dishes = suggest_dishes(
        planned_days,
        {row.id: (row.lat, row.lon) for row in rows},
        route.budget_level,  # type: ignore[arg-type]
    )
    meals = [
        RouteMeal(
            day=day.day_number,
            label=stop.label or "Meal",
            arrival=_clock_str(stop.arrival_minute) or "00:00",
            departure=_clock_str(stop.departure_minute) or "00:00",
            dish=None if stop.suggestion is None else stop.suggestion.name,
            dish_en=None if stop.suggestion is None else stop.suggestion.name_en,
        )
        for day in with_dishes
        for stop in day.stops
        if stop.kind == "meal"
    ]

    candidates = _assistant_candidates(
        db,
        route,
        interests,
        constraints,
        route_place_ids,
        settings,
        balance_indoor_outdoor=include_weather,
        focus_area=focus_area,
    )
    candidates = _with_favorites(
        db,
        route,
        constraints,
        candidates,
        [place_id for place_id in favorites if place_id not in route_place_ids],
        settings,
        limit=MAX_WEATHER_ASSISTANT_CANDIDATES
        if include_weather or focus_area is not None
        else MAX_ASSISTANT_CANDIDATES,
    )
    candidates = _with_trip_hours(db, route, candidates)  # whichever way they were chosen
    ratings = _average_ratings(db, [*route_place_ids, *(c.place_id for c in candidates)])
    places = [p.model_copy(update=ratings.get(p.place_id, {})) for p in places]
    candidates = [c.model_copy(update=ratings.get(c.place_id, {})) for c in candidates]

    day_weekdays = [
        WEEKDAY_NAMES[(route.start_date + timedelta(days=n)).weekday()]
        for n in range(route.day_count)
    ]
    weather_status = "not_requested"
    weather_days: list[WeatherDaySummary] = []
    days_without_forecast: list[int] = []
    if include_weather:
        forecast = get_trip_weather(
            route.start_date,
            route.day_count,
            today=today,
            client=get_weather_client(settings),
            cache=get_weather_cache(),
        )
        weather_status = forecast.reason
        by_date = {d.date: d for d in forecast.days}
        weather_days = [
            WeatherDaySummary(
                day=n + 1,
                date=day_date,
                weekday=day_weekdays[n],
                temp_min_c=w.temp_min_c,
                temp_max_c=w.temp_max_c,
                rain_probability_pct=w.rain_probability_pct,
                precipitation_mm=w.precipitation_mm,
                condition=w.condition,
            )
            for n in range(route.day_count)
            if (day_date := route.start_date + timedelta(days=n)) in by_date
            for w in (by_date[day_date],)
        ]
        if forecast.available:  # else `weather_status` says why there is none at all
            with_forecast = {summary.day for summary in weather_days}
            days_without_forecast = [
                day for day in range(1, route.day_count + 1) if day not in with_forecast
            ]

    transit = None
    if transit_days is not None:
        transit = transit_answers(
            planned_days,
            transit_days,
            route.start_date,
            {row.id: Coordinate(lat=row.lat, lon=row.lon) for row in rows},
            {row.id: row.name for row in rows},
            settings=settings,
            allowed_modes=constraints.transit_modes,
        )

    return EditRouteContext(
        budget_try=route.budget_try,
        day_count=route.day_count,
        interests=list(interests),
        constraints=constraints,
        places=places,
        pace=route.pace,  # type: ignore[arg-type]
        budget_level=route.budget_level,  # type: ignore[arg-type]
        has_accommodation=route.accommodation_location is not None,
        active_day=active_day,
        visitor_type=route.visitor_type,  # type: ignore[arg-type]
        start_date=route.start_date,
        day_start=_day_hour_str(constraints.day_start_minute),
        day_end=_day_hour_str(constraints.day_end_minute),
        lunch_time=_day_hour_str(constraints.lunch_minute),
        dinner_time=_day_hour_str(constraints.dinner_minute),
        meal_minutes=constraints.meal_minutes,
        meals=meals,
        transport_mode=constraints.transport_mode,
        transit_modes=list(constraints.transit_modes),
        total_cost_try=route.total_cost_try,
        total_travel_minutes=route.total_travel_minutes,
        warnings=_format_warnings(db, route.warnings or []),
        trip_month=route.start_date.month,
        day_weekdays=day_weekdays,
        focus_area=None if focus_area is None else focus_area[0],
        candidates=candidates,
        weather_status=weather_status,
        weather=weather_days,
        days_without_forecast=days_without_forecast,
        asks_about_ratings=asks_about_ratings,
        asks_about_favorites=asks_about_favorites,
        transit=transit,
        museum_card=museum_card,
    )


def _nearest_area_candidates(
    db: Session,
    route: Route,
    constraints: RouteConstraints,
    route_place_ids: set[int],
    settings: Settings,
    area_name: str,
    area_lat: float,
    area_lon: float,
    *,
    limit: int = 12,
) -> list[CandidateHint]:
    """Zero-cost PostGIS retrieval of the closest active DB places to a mentioned district/area."""
    exclude_islands = area_name != "Adalar"
    anchor = func.ST_GeogFromText(f"SRID=4326;POINT({area_lon} {area_lat})")
    distance_expr = func.ST_Distance(Place.location, anchor).label("distance_m")
    stmt = (
        _hint_rows(route_place_ids, constraints)
        .add_columns(distance_expr)
        .order_by(distance_expr.asc(), Place.popularity_score.desc())
        .limit(limit * 4)
    )
    raw_rows = db.execute(stmt).all()
    if exclude_islands:
        raw_rows = sorted(raw_rows, key=lambda r: is_princes_island(r.lat, r.lon))
    if not raw_rows:
        return []
    # Keep nearby recommendations diverse across categories (at most 3 per category first, then
    # fill any remaining slots by distance) so a district query does not return 4 churches in a row.
    cat_counts: dict[str, int] = {}
    rows: list[Any] = []
    overflow: list[Any] = []
    for row in raw_rows:
        if cat_counts.get(row.category_code, 0) < 3:
            rows.append(row)
            cat_counts[row.category_code] = cat_counts.get(row.category_code, 0) + 1
        else:
            overflow.append(row)
        if len(rows) >= limit:
            break
    if len(rows) < limit:
        rows.extend(overflow[: limit - len(rows)])
    distances = {row.id: round(float(row.distance_m) / 1000.0, 1) for row in rows}
    return [
        hint.model_copy(update={"distance_km": distances[hint.place_id]})
        for hint in _hints(db, route, rows, settings)
    ]


def _hint_rows(route_place_ids: set[int], constraints: RouteConstraints) -> Select[Any]:
    """The active places that may be offered for the route, with the columns `_hints` needs: none
    of the route, none the traveler removed from it and none of a category they do not want."""
    geom = cast(Place.location, Geometry)
    stmt = (
        select(
            Place.id,
            Place.name,
            Place.name_en,
            Place.category_code,
            Place.address,
            func.coalesce(Place.visit_minutes, Category.default_visit_minutes, 60).label(
                "visit_minutes"
            ),
            Place.hours_status,
            func.ST_Y(geom).label("lat"),
            func.ST_X(geom).label("lon"),
        )
        .join(Category, Category.code == Place.category_code)
        .where(Place.is_active.is_(True))
    )
    excluded_ids = route_place_ids | set(constraints.removed_place_ids)
    excluded_cats = {cat for cat, w in constraints.category_weights.items() if w == 0}
    if excluded_ids:
        stmt = stmt.where(Place.id.notin_(excluded_ids))
    if excluded_cats:
        stmt = stmt.where(Place.category_code.notin_(excluded_cats))
    return stmt


def _hints(
    db: Session, route: Route, rows: Sequence[Any], settings: Settings
) -> list[CandidateHint]:
    """The rows of `_hint_rows` as candidates, with their fees and closed weekdays."""
    ids = [row.id for row in rows]
    fees = load_place_fees(db, ids)
    open_days: dict[int, set[int]] = {pid: set() for pid in ids}
    for pid, weekday in db.execute(
        select(PlaceOpeningHours.place_id, PlaceOpeningHours.weekday).where(
            PlaceOpeningHours.place_id.in_(ids)
        )
    ):
        open_days[pid].add(weekday)

    hints: list[CandidateHint] = []
    for row in rows:
        fee = lookup_fee(fees[row.id], route.visitor_type, settings.eur_try_rate)  # type: ignore[arg-type]
        closed = (
            [WEEKDAY_NAMES[d] for d in range(7) if d not in open_days[row.id]]
            if row.hours_status in ("verified", "osm") and open_days[row.id]
            else []
        )
        hints.append(
            CandidateHint(
                place_id=row.id,
                name=row.name,
                name_en=row.name_en,
                category=row.category_code,
                district=resolve_district(row.address, row.lat, row.lon),
                area=area_of(row.lat, row.lon),
                visit_minutes=row.visit_minutes,
                fee_try=None
                if fee.amount_try is None
                else int(fee.amount_try.to_integral_value(rounding=ROUND_CEILING)),
                indoor=_is_indoor(row.category_code, row.name, row.name_en),
                closed_weekdays=closed,
            )
        )
    return hints


def _with_favorites(
    db: Session,
    route: Route,
    constraints: RouteConstraints,
    candidates: Sequence[CandidateHint],
    favorites: Sequence[int],
    settings: Settings,
    *,
    limit: int,
) -> list[CandidateHint]:
    """The candidates with the traveler's `favorites` marked, and the last added ones that are not
    among them added (at most `MAX_FAVORITE_CANDIDATES`). Implements FR-78 for the assistant: it can
    only add a place it gets as a candidate (NFR-27).

    They come last, in the places of the last candidates once there are `limit`: a replacement
    without a name still takes the best candidate, and the prompt does not grow.
    """
    known = {c.place_id for c in candidates}
    missing = [place_id for place_id in favorites if place_id not in known]
    rows = {
        row.id: row
        for row in db.execute(_hint_rows(set(), constraints).where(Place.id.in_(missing)))
    }
    added = [rows[p] for p in missing if p in rows][:MAX_FAVORITE_CANDIDATES]
    marked = [
        c.model_copy(update={"favorite": True}) if c.place_id in favorites else c
        for c in candidates
    ]
    if not added:
        return marked
    kept = marked[: limit - len(added)]
    return kept + [
        hint.model_copy(update={"favorite": True}) for hint in _hints(db, route, added, settings)
    ]


def _assistant_candidates(
    db: Session,
    route: Route,
    interests: Sequence[str],
    constraints: RouteConstraints,
    route_place_ids: set[int],
    settings: Settings,
    *,
    balance_indoor_outdoor: bool = False,
    focus_area: tuple[str, float, float] | None = None,
) -> list[CandidateHint]:
    """Top unused DB candidates for grounded suggestions and replacements (NFR-27)."""
    if not interests:
        return []
    area_hints: list[CandidateHint] = []
    if focus_area is not None:
        try:
            area_hints = _nearest_area_candidates(
                db,
                route,
                constraints,
                route_place_ids,
                settings,
                focus_area[0],
                focus_area[1],
                focus_area[2],
                limit=12,
            )
        except Exception as err:
            logger.warning("Area candidate retrieval failed: %s", type(err).__name__)
    area_ids = {h.place_id for h in area_hints}
    accommodation = accommodation_of(db, route)
    query_interests = list(interests)
    if balance_indoor_outdoor:
        for cat in (
            "museum",
            "palace",
            "place_of_worship",
            "park",
            "viewpoint",
            "historic",
            "attraction",
        ):
            if cat not in query_interests and constraints.category_weights.get(cat) != 0:
                query_interests.append(cat)
    try:
        found = select_candidates(
            db,
            CandidateQueryParams(
                interests=query_interests,  # type: ignore[arg-type]
                visitor_type=route.visitor_type,  # type: ignore[arg-type]
                accommodation_lon=None if accommodation is None else accommodation.lon,
                accommodation_lat=None if accommodation is None else accommodation.lat,
                constraints=constraints,
                max_candidates=60 if balance_indoor_outdoor else 40,
                eur_try_rate=settings.eur_try_rate,
            ),
        )
    except Exception:  # never fail chat if candidate lookup has an unexpected issue
        return area_hints
    all_hints = [
        CandidateHint(
            place_id=c.id,
            name=c.name,
            name_en=c.name_en,
            category=c.category_code,
            district=c.district,
            area=area_of(c.lat, c.lon),
            visit_minutes=c.visit_minutes,
            fee_try=None
            if c.estimated_fee_try is None
            else int(c.estimated_fee_try.to_integral_value(rounding=ROUND_CEILING)),
            indoor=_is_indoor(c.category_code, c.name, c.name_en),
            closed_weekdays=list(c.closed_weekdays),
        )
        for c in found
        if c.id not in route_place_ids and c.id not in area_ids
    ]
    if area_hints:
        target = MAX_WEATHER_ASSISTANT_CANDIDATES
        return (area_hints + all_hints)[:target]
    if balance_indoor_outdoor:
        half = MAX_WEATHER_ASSISTANT_CANDIDATES // 2
        indoor = [h for h in all_hints if h.indoor]
        outdoor = [h for h in all_hints if not h.indoor]
        picked = indoor[:half] + outdoor[:half]
        if len(picked) < MAX_WEATHER_ASSISTANT_CANDIDATES:
            extras = indoor[half:] + outdoor[half:]
            picked.extend(extras[: MAX_WEATHER_ASSISTANT_CANDIDATES - len(picked)])
        return picked
    return all_hints[:MAX_ASSISTANT_CANDIDATES]


def _link_calls(db: Session, call_ids: Sequence[int], route_id: uuid.UUID) -> None:
    if call_ids:
        db.execute(update(LlmCall).where(LlmCall.id.in_(call_ids)).values(route_id=route_id))


def _unavailable() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=TEXT_EDITING_UNAVAILABLE
    )
