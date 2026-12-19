"""A text edit from the request to the stored route (WBS-6.2, #144; UC-05).

Implements FR-23, FR-28, FR-29, FR-44 to FR-48, FR-63, BR-10, BR-12, BR-13, NFR-04 and NFR-05
(Q-62, Q-82 to Q-92). The steps of `edit_route_by_text`:

1. Lock the route by id and owner and compare the version (404 for another user's route,
   FR-15; 409 for any other version, FR-63). The row stays locked until the commit, so two
   edits of one version cannot both pass.
2. Refuse at the day's limit of text edits early (429, FR-29), then add the count just before
   the parser's first LLM call, in a session of its own (`count_text_edit`), so it is kept when
   the edit fails later. With no time left for that call, 503 without a count, as generation.
3. Parse the sentence (`parse_edit`, WBS-6.1) within `EDIT_PARSE_SECONDS`; only the day count
   and the route's place names reach the LLM, masked (NFR-15). No LLM provider → 503 (UC-05 E2).
   A clarification or a rejection changes nothing.
4. Apply the changes: a category weight or more days regenerate the route (`regenerate`, with
   the attempts the parser left, Q-88), everything else changes the stored route
   (`apply_without_llm`, Q-82). The repair ends `GENERATION_SECONDS` after the request started
   (BR-12, Q-77).
5. Store an applied edit as the next version (`store_edit`, BR-10), link the request's
   `llm_calls` rows to the route (DatabaseSchema §3.4) and commit once (NFR-05).

Any database error (a user row held by an account deletion too: the count waits at most 2 s),
a call log that cannot be written (FR-28) or a trip day after 31 Dec 9999 rolls back and answers
503 (NFR-04); the count stays, as for route generation.
"""

import contextlib
import logging
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from functools import partial
from typing import Any

from fastapi import HTTPException, status
from geoalchemy2 import Geometry
from sqlalchemy import cast, func, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import lock_route_for_change
from app.candidates import resolve_district
from app.core import clock
from app.core.clock import today_in_istanbul
from app.core.config import Settings
from app.generation.usage import count_text_edit, has_text_edits_left, text_edit_limit_reached
from app.llm.call_log import DbCallRecorder
from app.llm.client import LLMClient, edit_client, route_client
from app.llm.edit_parser import (
    EDIT_PARSE_SECONDS,
    MAX_ATTEMPTS,
    EditAccepted,
    EditClarification,
    EditRejected,
    EditRequest,
    EditRouteContext,
    RouteEdit,
    RoutePlace,
    parse_edit,
)
from app.llm.route_generation import GENERATION_SECONDS
from app.models import LlmCall, Place, Route, RouteStop, User
from app.places.search import find_places_by_name
from app.route_engine.distance import ors_client_from_settings
from app.saved_routes.service import stored_route
from app.schemas.candidate import RouteConstraints
from app.schemas.text_edit import (
    TextEditApplied,
    TextEditChange,
    TextEditClarification,
    TextEditNotice,
    TextEditRejected,
    TextEditRequest,
    TextEditResult,
    TextEditUnchanged,
)
from app.schemas.trip import Language
from app.text_edits.apply import (
    DEFAULT_WEIGHT,
    Applied,
    Notice,
    apply_without_llm,
    interests_of,
    merge_edit,
    store_edit,
)
from app.text_edits.regenerate import regenerate

logger = logging.getLogger(__name__)

Completion = Callable[..., Any]
SessionFactory = Callable[[], Session]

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
    """Apply a traveler's edit request to one of their routes (see the module docstring).

    `started` is the `time.monotonic()` value when the request started (BR-12); `now` the UTC
    time, for the early check of the daily limit. Raises HTTPException: 404, 409, 429 and 503.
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
    # OverflowError: a trip day after 31 Dec 9999 (as generation; Deniz, #164).
    except (SQLAlchemyError, OverflowError) as error:  # 404, 409, 429, 503 pass through as they are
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
    limit = settings.text_edits_per_day
    if not has_text_edits_left(user, today_in_istanbul(now), limit=limit):
        raise text_edit_limit_reached(limit, now)
    stored_interests = interests_of(db, route)
    context = _context(db, route, stored_interests)

    if time.monotonic() >= started + EDIT_PARSE_SECONDS:  # no LLM call could start: no count
        logger.warning("Text edit stopped: no time left for the parser before counting")
        raise _unavailable()
    counted_at = clock.utcnow()  # the day of the count, also when the request began before 00:00
    if not count_text_edit(sessions, user.id, today=today_in_istanbul(counted_at), limit=limit):
        raise text_edit_limit_reached(limit, counted_at)

    recorder = DbCallRecorder(sessions)
    parser = edit_client(settings, recorder, completion=completion)
    parsed = parse_edit(
        EditRequest(text=body.text, clarification=body.clarification),
        context,
        client=parser,
        find_places=partial(find_places_by_name, db),
        deadline=started + EDIT_PARSE_SECONDS,
        language=body.language,  # CR-05
    )
    if isinstance(parsed, EditClarification):
        result: TextEditResult = TextEditClarification(
            reason=parsed.reason, question=parsed.question, options=list(parsed.options)
        )
    elif isinstance(parsed, EditRejected):
        result = TextEditRejected(
            reason=parsed.reason,
            place_name=parsed.place_name,
            supported_changes=list(parsed.supported_changes),
            admission_pricing=route.pricing_snapshot(),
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
) -> TextEditResult:
    edit = parsed.edit
    before = _Before(
        budget_try=route.budget_try,
        day_count=route.day_count,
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

    # The parser names a place already in the route by its id only (Deniz, #164).
    names = _names(db, [n.place_id for n in parsed.notices if n.place_id and not n.place_name])
    parser_notices = [
        TextEditNotice(
            code=n.code,
            place_id=n.place_id,
            place_name=n.place_name or (None if n.place_id is None else names.get(n.place_id)),
            minutes=n.minutes,
        )
        for n in parsed.notices
    ]
    if not isinstance(outcome, Applied):
        notices = parser_notices + _notices(db, outcome.notices)
        return TextEditUnchanged(notices=notices, admission_pricing=route.pricing_snapshot())

    store_edit(db, route, outcome)
    changes = _changes(db, edit, before, outcome)
    return TextEditApplied(
        route=stored_route(db, route),
        changes=changes,
        notices=parser_notices + _notices(db, outcome.notices),
    )


@dataclass(frozen=True)
class _Before:
    """The route as it was before the edit, for the summary of changes (FR-48)."""

    budget_try: Decimal
    day_count: int
    interests: list[str]
    constraints: RouteConstraints


def _changes(
    db: Session, edit: RouteEdit, before: _Before, applied: Applied
) -> list[TextEditChange]:
    """The request's changes that the stored route shows (FR-48), in the request's order of
    types: budget, days, categories, walking, additions, removals."""
    merged = applied.merged
    changes: list[TextEditChange] = []
    if merged.budget_try != before.budget_try:
        changes.append(TextEditChange(type="set_budget", budget_try=merged.budget_try))
    if merged.day_count != before.day_count:
        changes.append(TextEditChange(type="set_day_count", day_count=merged.day_count))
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

    day_of = {
        stop.place_id: number
        for number, day in enumerate(applied.plan.days, start=1)
        for stop in day.stops
        if stop.place_id is not None
    }
    added = [a.place_id for a in edit.add_places if a.place_id in day_of]
    # The parser takes removals only from the route's places and additions only from the others
    # (BR-13 notices otherwise); an applied edit has done both.
    removed = list(edit.remove_place_ids)
    names = _names(db, [*added, *removed])
    changes += [
        TextEditChange(type="add_place", place_id=p, place_name=names.get(p), day=day_of[p])
        for p in added
    ]
    changes += [
        TextEditChange(type="remove_place", place_id=p, place_name=names.get(p)) for p in removed
    ]
    return changes


def _level(category: str, interests: Sequence[str], weights: Mapping[str, int]) -> int | None:
    """A category's weight, or None when it is not an interest."""
    return weights.get(category, DEFAULT_WEIGHT) if category in interests else None


def _notices(db: Session, notices: Sequence[Notice]) -> list[TextEditNotice]:
    names = _names(db, [n.place_id for n in notices if n.place_id is not None])
    return [
        TextEditNotice(
            code=n.code,
            place_id=n.place_id,
            place_name=None if n.place_id is None else names.get(n.place_id),
            day=n.day,
            category=n.category,  # type: ignore[arg-type]  # a CategoryCode from merge_edit
        )
        for n in notices
    ]


def _names(db: Session, place_ids: Sequence[int]) -> dict[int, str]:
    if not place_ids:
        return {}
    rows = db.execute(select(Place.id, Place.name).where(Place.id.in_(place_ids))).all()
    return {place_id: name for place_id, name in rows}


def _context(db: Session, route: Route, interests: Sequence[str]) -> EditRouteContext:
    """The route as the parser sees it; only the day count and the places reach the LLM."""
    rows = db.execute(
        select(
            RouteStop.day_number,
            Place.id,
            Place.name,
            Place.name_en,
            Place.address,
            func.ST_Y(cast(Place.location, Geometry)).label("lat"),
            func.ST_X(cast(Place.location, Geometry)).label("lon"),
        )
        .join(Place, Place.id == RouteStop.place_id)
        .where(RouteStop.route_id == route.id)
        .order_by(RouteStop.day_number, RouteStop.position)
    ).all()
    return EditRouteContext(
        budget_try=route.budget_try,
        day_count=route.day_count,
        interests=list(interests),
        constraints=RouteConstraints.model_validate(route.constraints),
        places=[
            RoutePlace(
                place_id=row.id,
                name=row.name,
                name_en=row.name_en,
                district=resolve_district(row.address, row.lat, row.lon),
                day=row.day_number,
            )
            for row in rows
        ],
    )


def _link_calls(db: Session, call_ids: Sequence[int], route_id: uuid.UUID) -> None:
    """Set `llm_calls.route_id` of the edit's calls to the route, in the edit's transaction."""
    if call_ids:
        db.execute(update(LlmCall).where(LlmCall.id.in_(call_ids)).values(route_id=route_id))


def _unavailable() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=TEXT_EDITING_UNAVAILABLE
    )
