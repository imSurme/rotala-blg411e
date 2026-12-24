"""A traveler's routes (WBS-3.1, #41; WBS-9.1, #71; contracts in Celil's comment of 15 Nov on #41
and in #71).

- POST /api/v1/routes  a trip request; 422 names each invalid field (FR-19); 401 without a
  login. A valid request is generated and answered with 201 and the stored draft (WBS-4.4,
  FR-27); generation adds 422 `too_few_places` (FR-22), 429 at the daily limit (FR-29) and 503
  when no route can be planned (NFR-04); without a usable LLM answer the draft is Rotala's own
  route (FR-26).
- GET /api/v1/routes  "My routes": saved routes and drafts, each most recently changed first
  (FR-60).
- GET /api/v1/routes/{route_id}  a route as stored, with its trip and visited places (FR-60).
- PATCH /api/v1/routes/{route_id}  `{"version", "title"}`: save a draft or rename a saved route
  (FR-59, FR-61).
- DELETE /api/v1/routes/{route_id}?version=  delete a saved route or a draft (FR-62); 204.
- GET /api/v1/routes/{route_id}/places/{place_id}  a visit with its place's current details
  (FR-55, #115).
- POST /api/v1/routes/{route_id}/text-edits  `{"version", "text", "clarification"}`: an edit
  request in a sentence (FR-44 to FR-48, WBS-6.2); 200 with a `status` (`applied`, `unchanged`,
  `clarification`, `rejected`), 429 at the daily limit of text edits (FR-29), 503 when no LLM
  provider answers (UC-05 E2).
- POST /api/v1/routes/{route_id}/text-edits/undo  `{"version"}`: the plan of before the last
  assistant edit as the next version (CR-16); 409 when there is none or the route changed since.
- GET /api/v1/routes/{route_id}/transit?version=  information-only public transport suggestions
  for the legs between visits from Google Routes (FR-69, R17 #177); the route never changes.
- GET /api/v1/routes/{route_id}/paths?version=&day=  the way of a day's walks and drives along the
  streets from OpenRouteService, for the map only (FR-80); the route never changes.
- POST /api/v1/routes/{route_id}/explanations  `{"language"}`: the explanations that were written
  in the other language, translated by the LLM once and then stored (FR-24, CR-26); always 200 for
  the caller's own route, and the route never changes.
- PUT and DELETE /api/v1/routes/{route_id}/visited/{place_id}  mark a visit as visited, or take the
  mark back (FR-81); the plan and its version never change.

One endpoint takes the trip request and generates the route (Q-55, answered by İbrahim on
18 Nov), so a request is checked once and sent once. Another user's route gets the same 404 as
an unknown one (FR-15); a change based on another version than the stored one gets 409 and
changes nothing (FR-63).
"""

import time
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response, status

from app.api.deps import (
    NOT_AUTHENTICATED,
    ROUTE_CHANGED,
    ROUTE_NOT_FOUND,
    AppSettings,
    CurrentUser,
    DbSession,
    get_owned_route_or_404,
    lock_route_for_change,
)
from app.api.errors import field_error_response
from app.core import clock
from app.explanations.service import translate_route
from app.generation.service import (
    ROUTE_UNAVAILABLE,
    Completion,
    SessionFactory,
    generate_route,
    get_route_completion,
    get_session_factory,
)
from app.route_engine.directions import DirectionsClient
from app.route_engine.distance import Coordinate
from app.route_paths.service import (
    PathLookup,
    get_directions_client,
    get_path_lookup,
    street_paths,
)
from app.saved_routes.service import (
    delete_route,
    list_routes,
    mark_visited,
    set_title,
    stored_route,
    unmark_visited,
    visit_details,
    visited_place_ids,
)
from app.schemas.candidate import RouteConstraints
from app.schemas.route_paths import DayPaths
from app.schemas.stored_route import (
    ExplanationRequest,
    ExplanationTranslations,
    MyRoutes,
    StoredRoute,
    TitleChange,
    VisitDetails,
    VisitedPlaces,
)
from app.schemas.text_edit import TextEditRequest, TextEditResult, TextEditUndo
from app.schemas.transit import RouteTransit
from app.schemas.trip import TripRequest
from app.text_edits.service import TEXT_EDITING_UNAVAILABLE, edit_route_by_text
from app.text_edits.undo import NOTHING_TO_UNDO, undo_last_edit
from app.transit.client import TransitClient
from app.transit.service import (
    TransitCache,
    TransitCalls,
    get_transit_cache,
    get_transit_calls,
    get_transit_client,
    suggest_transit,
)

router = APIRouter(
    prefix="/routes",
    tags=["routes"],
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "description": f'`{{"detail": "{NOT_AUTHENTICATED}"}}` with `WWW-Authenticate: '
            "Bearer`: the access token is missing, expired or invalid (FR-14)"
        }
    },
)

PLACE_NOT_FOUND = "Place not found in this route"
MAX_PLACE_ID = 2**63 - 1  # places.id is a bigint
VisitedPlaceId = Annotated[int, Path(ge=1, le=MAX_PLACE_ID, description="The visited place's id")]

_NOT_FOUND = {
    status.HTTP_404_NOT_FOUND: {
        "description": f'`{{"detail": "{ROUTE_NOT_FOUND}"}}`: no route with this id is yours'
    }
}
_CHANGED = {
    status.HTTP_409_CONFLICT: {
        "description": f'`{{"detail": "{ROUTE_CHANGED}"}}`: `version` is not the stored '
        "version; nothing is changed"
    }
}


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Plan a route from a trip request",
    response_description="The generated route, stored as a draft of the caller (FR-27)",
    responses={
        status.HTTP_422_UNPROCESSABLE_CONTENT: field_error_response(
            "One error per invalid field, e.g. `start_date_in_past`, "
            "`day_count_out_of_range`, `budget_not_positive`, `interests_empty`, "
            "`accommodation_outside_istanbul`; no submitted value is echoed. "
            "`too_few_places` on `interests`: fewer places match the interests than the trip "
            "has days, so no route is planned and nothing is counted (FR-22, Q-76)"
        ),
        status.HTTP_429_TOO_MANY_REQUESTS: {
            "description": "The daily limit of route generations is reached (FR-29). The limit "
            "is the setting `ROUTE_GENERATIONS_PER_DAY`; with its default of 5: "
            '`{"detail": "You have planned 5 routes today. You can plan again after midnight, '
            'Istanbul time."}`',
            "headers": {
                "Retry-After": {
                    "description": "Seconds until midnight in Istanbul, when the count starts "
                    "again",
                    "schema": {"type": "integer", "minimum": 1},
                }
            },
        },
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "description": f'`{{"detail": "{ROUTE_UNAVAILABLE}"}}`: no route could be planned '
            "now: the call log could not be written, a day of Rotala's own route still ends after "
            "48:00 after the repair (FR-36, FR-39), the time ran out before the first LLM call, "
            "or a database error (NFR-04). No draft is stored. The generation is counted for the "
            "day once the first LLM call was due, not when the time ran out before it. Without "
            "a usable LLM answer the answer is not a 503 but 201 with Rotala's own route: no "
            "explanations and the route warning `EXPLANATIONS_UNAVAILABLE` (FR-26). An LLM "
            "route with a day that still ends after 48:00 after the repair is not a usable "
            "answer (Q-87)"
        },
    },
)
def plan_route(
    body: TripRequest,
    user: CurrentUser,
    db: DbSession,
    settings: AppSettings,
    sessions: Annotated[SessionFactory, Depends(get_session_factory)],
    completion: Annotated[Completion, Depends(get_route_completion)],
) -> StoredRoute:
    """Generate a route for a trip request and store it as a draft. Implements FR-18, FR-19,
    FR-22, FR-24 to FR-29 and FR-38 to FR-40 (Q-55).

    The checks run in `TripRequest` before this function is called, so only a valid request
    reaches it. The steps are in `app.generation.service.generate_route`.
    """
    started = time.monotonic()  # BR-12: the repair ends 25 s after this, the LLM calls 3 s earlier
    return generate_route(
        db,
        user,
        body,
        settings=settings,
        sessions=sessions,
        completion=completion,
        started=started,
        now=clock.utcnow(),
    )


@router.get("", summary="My routes: saved routes and drafts")
def my_routes(user: CurrentUser, db: DbSession) -> MyRoutes:
    """The caller's saved routes and drafts, each most recently changed first. Implements FR-60.

    Each row has the `version` to send when the route is renamed or deleted from the list. The
    page adds the note that drafts are deleted after 7 days without changes.
    """
    return list_routes(db, user)


@router.get(
    "/{route_id}",
    summary="Open a route",
    responses={
        **_NOT_FOUND,
        status.HTTP_422_UNPROCESSABLE_CONTENT: field_error_response("`route_id` is not a UUID"),
    },
)
def open_route(route_id: uuid.UUID, user: CurrentUser, db: DbSession) -> StoredRoute:
    """One of the caller's routes as stored. Implements FR-59, FR-60 and FR-15.

    Stops, planned costs, explanations, totals and warnings are the stored ones; each visit of a
    place that is no longer active adds a `PLACE_INACTIVE` warning (FR-65). Opening a route
    changes neither its `version` nor `updated_at`.
    """
    # Locked FOR SHARE while it is read, so a change or deletion cannot come in between.
    return stored_route(db, get_owned_route_or_404(db, route_id, user, lock_for_reading=True))


@router.patch(
    "/{route_id}",
    summary="Save a draft under a title, or rename a saved route",
    responses={
        **_NOT_FOUND,
        **_CHANGED,
        status.HTTP_422_UNPROCESSABLE_CONTENT: field_error_response(
            "The title is empty or longer than 200 characters after trimming, has no visible "
            "character (`title_not_visible`), `version` is missing or not a positive integer, "
            "or the body has another field"
        ),
    },
)
def change_title(
    route_id: uuid.UUID, body: TitleChange, user: CurrentUser, db: DbSession
) -> StoredRoute:
    """Save a draft under a title, or rename a saved route. Implements FR-59, FR-61 and FR-63.

    The title is trimmed, has 1-200 characters and at least one visible one (BR-09). A real
    change increases `version` by one; the same title again on a saved route changes nothing.
    The answer is built while the route is still locked and the change is committed after it,
    so a failure changes nothing and the answer shows the state that was saved.
    """
    route = lock_route_for_change(db, route_id, user, body.version)
    set_title(db, route, body.title)
    answer = stored_route(db, route)
    db.commit()
    return answer


@router.delete(
    "/{route_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a saved route or a draft",
    responses={
        **_NOT_FOUND,
        **_CHANGED,
        status.HTTP_422_UNPROCESSABLE_CONTENT: field_error_response(
            "`version` is missing or not a positive integer"
        ),
    },
)
def delete_saved_route(
    route_id: uuid.UUID,
    version: Annotated[int, Query(ge=1, description="The version shown when deleting")],
    user: CurrentUser,
    db: DbSession,
) -> Response:
    """Delete a saved route or a draft with its stops and interests.

    Implements FR-15, FR-62 and FR-63.

    The page asks for the confirmation first (WBS-9.2). Drafts are deleted by hand too (CR-03,
    #128, Q-65); a draft nobody deletes is still removed after 7 days without changes (FR-64).
    """
    route = lock_route_for_change(db, route_id, user, version)
    delete_route(db, route)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/{route_id}/places/{place_id}",
    summary="The details of a visit",
    responses={
        status.HTTP_404_NOT_FOUND: {
            "description": f'`{{"detail": "{ROUTE_NOT_FOUND}"}}`: no route with this id is yours; '
            f'`{{"detail": "{PLACE_NOT_FOUND}"}}`: the route has no visit of this place'
        },
        status.HTTP_422_UNPROCESSABLE_CONTENT: field_error_response(
            "`route_id` is not a UUID or `place_id` not an integer from 1 to 2^63 - 1"
        ),
    },
)
def visit_of_place(
    route_id: uuid.UUID,
    place_id: Annotated[int, Path(ge=1, le=MAX_PLACE_ID)],
    user: CurrentUser,
    db: DbSession,
    settings: AppSettings,
) -> VisitDetails:
    """A visit of one of the caller's routes with its place's details. Implements FR-55, FR-15.

    The planned visit and its planned cost, the place's address and website, its opening hours
    on the visit date with their status and source and the visit's status (FR-34), and its
    current fee for the route's visitor type with its source or "synthetic" (BR-01). Reading it
    changes neither the route's `version` nor `updated_at`.
    """
    route = get_owned_route_or_404(db, route_id, user, lock_for_reading=True)
    try:
        return visit_details(db, route, place_id, settings.eur_try_rate)
    except LookupError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=PLACE_NOT_FOUND) from None


@router.post(
    "/{route_id}/text-edits",
    summary="Chat with Rotala AI or edit a route in natural language",
    response_description="What the message did: `applied` with the next version of the route, "
    "the changes (FR-48), notices and optional `reply`; `unchanged` with the notices that say "
    "why; `reply` with a grounded conversational reply, verified `suggested_places` from our "
    "database and quick follow-up `options` (CR-16); `clarification` with a question and "
    "`options` to pick (FR-46); `rejected` with the supported changes (FR-46).",
    responses={
        **_NOT_FOUND,
        **_CHANGED,
        status.HTTP_422_UNPROCESSABLE_CONTENT: field_error_response(
            "An empty or too long `text` (at most 1,000 characters), a `version` below 1, or an "
            "unknown field (NFR-12)"
        ),
        status.HTTP_429_TOO_MANY_REQUESTS: {
            "description": "The daily limit of text edits is reached (FR-29). The limit is the "
            "setting `TEXT_EDITS_PER_DAY`; with its default of 50: "
            '`{"detail": "You have used your 50 text edits today. You can edit by text again '
            'after midnight, Istanbul time. Manual editing is still available."}`',
            "headers": {
                "Retry-After": {
                    "description": "Seconds until midnight in Istanbul, when the count starts "
                    "again",
                    "schema": {"type": "integer", "minimum": 1},
                }
            },
        },
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "description": f'`{{"detail": "{TEXT_EDITING_UNAVAILABLE}"}}`: no LLM provider '
            "answered the request (UC-05 E2), the call log could not be written (FR-28) or a "
            "database error (NFR-04). The route is unchanged; the edit is counted for the day "
            "once the first LLM call was due. Without a usable answer of the route LLM a "
            "regeneration uses Rotala's own route instead (FR-26, Q-88)"
        },
    },
)
def edit_by_text(
    route_id: uuid.UUID,
    body: TextEditRequest,
    user: CurrentUser,
    db: DbSession,
    settings: AppSettings,
    sessions: Annotated[SessionFactory, Depends(get_session_factory)],
    completion: Annotated[Completion, Depends(get_route_completion)],
) -> TextEditResult:
    """Apply an edit request typed as a sentence. Implements FR-23, FR-44 to FR-48, FR-63, BR-10,
    BR-13 (UC-05, Q-82 to Q-90).

    The steps are in `app.text_edits.service.edit_route_by_text`.
    """
    started = time.monotonic()  # BR-12: the repair ends 25 s after this, the LLM calls 3 s earlier
    return edit_route_by_text(
        db,
        user,
        route_id,
        body,
        settings=settings,
        sessions=sessions,
        completion=completion,
        started=started,
        now=clock.utcnow(),
    )


@router.post(
    "/{route_id}/text-edits/undo",
    summary="Undo the last assistant edit",
    response_description="The route with the plan of before the edit, as its next version",
    responses={
        **_NOT_FOUND,
        status.HTTP_409_CONFLICT: {
            "description": f'`{{"detail": "{ROUTE_CHANGED}"}}`: `version` is not the stored '
            f'version; `{{"detail": "{NOTHING_TO_UNDO}"}}`: the last change of the route was not '
            "an assistant edit, or it was undone already; nothing is changed"
        },
        status.HTTP_422_UNPROCESSABLE_CONTENT: field_error_response(
            "`route_id` is not a UUID, `version` is missing or not a positive integer, or the "
            "body has another field"
        ),
    },
)
def undo_text_edit(
    route_id: uuid.UUID, body: TextEditUndo, user: CurrentUser, db: DbSession
) -> StoredRoute:
    """Take back the last assistant edit, one step only (CR-16, BR-10, FR-63).

    The costs are the ones planned then (BR-01). It uses no LLM call and no text edit of the
    day (FR-29).
    """
    return undo_last_edit(db, user, route_id, body.version)


@router.get(
    "/{route_id}/transit",
    summary="Public transport suggestions for the route's legs",
    responses={
        **_NOT_FOUND,
        **_CHANGED,
        status.HTTP_422_UNPROCESSABLE_CONTENT: field_error_response(
            "`route_id` is not a UUID, or `version` is missing or not a positive integer"
        ),
    },
)
def transit_suggestions(
    route_id: uuid.UUID,
    version: Annotated[int, Query(ge=1, description="The version of the route on the page")],
    response: Response,
    user: CurrentUser,
    db: DbSession,
    settings: AppSettings,
    client: Annotated[TransitClient | None, Depends(get_transit_client)],
    cache: Annotated[TransitCache, Depends(get_transit_cache)],
    calls: Annotated[TransitCalls, Depends(get_transit_calls)],
) -> RouteTransit:
    """A Google Routes transit suggestion, or the reason there is none, for every leg between two
    visits of one of the caller's routes. Implements FR-69 (R17, #177), NFR-04 and FR-15.

    Information only: the route keeps its order, times, legs and costs, and nothing is stored.
    The page asks after the route is shown, with the version it shows: another version than the
    stored one gets 409 before Google is asked, and the answer carries its version (#219 review).
    A day's first leg leaves the accommodation, whose position goes to Google (PO decision,
    18 Dec). Google failing, its limit, the account's daily number of requests or no key set is
    still 200, with the leg's status as a notice and `available` false when no leg got an answer.
    No browser or proxy keeps the answer. Reading changes neither the route's `version` nor
    `updated_at`.
    """
    route = get_owned_route_or_404(db, route_id, user, lock_for_reading=True)
    if route.version != version:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=ROUTE_CHANGED)
    stored = stored_route(db, route)
    route_constraints = RouteConstraints.model_validate(route.constraints)
    custom_day_start = route_constraints.day_start_minute
    allowed_transit_modes = route_constraints.transit_modes
    # Ends the read lock: Google may take seconds, and a change must not wait for it (FR-63).
    db.commit()
    response.headers["Cache-Control"] = "private, no-store"
    places = {
        place_id: Coordinate(lat=place.lat, lon=place.lon)
        for place_id, place in stored.places.items()
    }
    # The accommodation goes to Google for the day's first leg (PO decision, 18 Dec).
    stay = stored.trip.accommodation
    default_day_start = settings.day_window_start.hour * 60 + settings.day_window_start.minute
    return suggest_transit(
        stored.route.days,
        stored.trip.start_date,
        places,
        client=client,
        cache=cache,
        now=clock.utcnow(),
        version=version,
        accommodation=(None if stay is None else Coordinate(lat=stay.lat, lon=stay.lon)),
        calls=calls,
        account=user.id,
        day_start=default_day_start if custom_day_start is None else custom_day_start,
        allowed_modes=allowed_transit_modes,
    )


@router.get(
    "/{route_id}/paths",
    summary="The way of a day's walks and drives along the streets",
    responses={
        **_NOT_FOUND,
        **_CHANGED,
        status.HTTP_422_UNPROCESSABLE_CONTENT: field_error_response(
            "`route_id` is not a UUID, or `version` or `day` is missing or not a positive integer"
        ),
    },
)
def day_paths(
    route_id: uuid.UUID,
    version: Annotated[int, Query(ge=1, description="The version of the route on the page")],
    day: Annotated[int, Query(ge=1, description="The number of the day on the map")],
    response: Response,
    user: CurrentUser,
    db: DbSession,
    client: Annotated[DirectionsClient | None, Depends(get_directions_client)],
    lookup: Annotated[PathLookup, Depends(get_path_lookup)],
) -> DayPaths:
    """The shape of the walking and driving legs of one day of one of the caller's routes, for the
    map. Implements FR-80 (CR-20), NFR-04 and FR-15.

    Information only: the route keeps its order, times and costs, and nothing is stored. The page
    asks after the route is shown and draws straight lines until then. A leg that has no shape is
    left out and stays a straight line: its time is an estimate, it is a public transport leg, no
    key is set, a limit is reached, or OpenRouteService did not answer. That is still 200. Another
    version than the stored one gets 409. No browser or proxy keeps the answer.
    """
    route = get_owned_route_or_404(db, route_id, user, lock_for_reading=True)
    if route.version != version:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=ROUTE_CHANGED)
    stored = stored_route(db, route)
    # Ends the read lock: the service may take seconds, and a change must not wait (FR-63).
    db.commit()
    response.headers["Cache-Control"] = "private, no-store"
    shown = next((d for d in stored.route.days if d.day_number == day), None)
    stay = stored.trip.accommodation
    legs = (
        []
        if shown is None
        else street_paths(
            shown,
            {
                place_id: Coordinate(lat=place.lat, lon=place.lon)
                for place_id, place in stored.places.items()
            },
            client=client,
            lookup=lookup,
            accommodation=None if stay is None else Coordinate(lat=stay.lat, lon=stay.lon),
            warnings=stored.route.warnings,
            transit_trip=stored.trip.transport_mode == "transit",
        )
    )
    return DayPaths(version=version, day_number=day, legs=legs)


@router.post(
    "/{route_id}/explanations",
    summary="The route's explanations in the language of the page",
    responses={
        **_NOT_FOUND,
        status.HTTP_422_UNPROCESSABLE_CONTENT: field_error_response(
            "`route_id` is not a UUID, `language` is missing or neither `en` nor `tr`, or the "
            "body has another field"
        ),
    },
)
def explanations_in_language(
    route_id: uuid.UUID,
    body: ExplanationRequest,
    user: CurrentUser,
    db: DbSession,
    settings: AppSettings,
    sessions: Annotated[SessionFactory, Depends(get_session_factory)],
    completion: Annotated[Completion, Depends(get_route_completion)],
) -> ExplanationTranslations:
    """The explanations of one of the caller's routes that are not in `language`, translated.
    Implements FR-24, FR-29, NFR-04, NFR-31 and FR-15 (CR-26).

    The page asks after the route is shown and keeps the original texts until then, and for every
    text that is not in the answer. Only texts without a stored translation go to the LLM, all in
    one call, which counts for the daily limit `TRANSLATIONS_PER_DAY` (30 by default). A failing
    LLM and a reached limit are still 200, with a `status`. No version is needed: the texts are
    matched by the original, and neither the route's `version` nor `updated_at` changes.
    """
    return translate_route(
        db,
        user,
        route_id,
        body.language,
        settings=settings,
        sessions=sessions,
        completion=completion,
    )


@router.put(
    "/{route_id}/visited/{place_id}",
    summary="Mark a visit as visited",
    responses={
        status.HTTP_404_NOT_FOUND: {
            "description": f'`{{"detail": "{ROUTE_NOT_FOUND}"}}`: no route with this id is yours; '
            f'`{{"detail": "{PLACE_NOT_FOUND}"}}`: the route has no visit of this place'
        },
        status.HTTP_422_UNPROCESSABLE_CONTENT: field_error_response("An id is not valid"),
    },
)
def mark_as_visited(
    route_id: uuid.UUID, place_id: VisitedPlaceId, user: CurrentUser, db: DbSession
) -> VisitedPlaces:
    """Mark a visit of one of the caller's routes as visited. Implements FR-81 and FR-15.

    No version is needed: the plan does not change, and marking twice is the same as once.
    """
    # FOR SHARE, so the route is not deleted or edited before the mark is stored.
    route = get_owned_route_or_404(db, route_id, user, lock_for_reading=True)
    if not mark_visited(db, route, place_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=PLACE_NOT_FOUND)
    answer = VisitedPlaces(place_ids=visited_place_ids(db, route))
    db.commit()
    return answer


@router.delete(
    "/{route_id}/visited/{place_id}",
    summary="Take the visited mark of a visit back",
    responses={
        **_NOT_FOUND,
        status.HTTP_422_UNPROCESSABLE_CONTENT: field_error_response("An id is not valid"),
    },
)
def unmark_as_visited(
    route_id: uuid.UUID, place_id: VisitedPlaceId, user: CurrentUser, db: DbSession
) -> VisitedPlaces:
    """Take a mark back; nothing changes when there is none. Implements FR-81 and FR-15."""
    route = get_owned_route_or_404(db, route_id, user, lock_for_reading=True)
    unmark_visited(db, route, place_id)
    answer = VisitedPlaces(place_ids=visited_place_ids(db, route))
    db.commit()
    return answer
