"""A traveler's routes (WBS-3.1, #41; WBS-9.1, #71; contracts in Celil's comment of 15 Nov on #41
and in #71).

- POST /api/v1/routes  a trip request; 422 names each invalid field (FR-19); 401 without a
  login. A valid request gets 501 until generation is built (WBS-4.4), which then answers 201
  with the generated draft route and adds its own errors (FR-22, FR-29, UC-03 A6).
- GET /api/v1/routes  "My routes": saved routes and drafts, each most recently changed first
  (FR-60).
- GET /api/v1/routes/{route_id}  a route as stored, with its trip and visited places (FR-60).
- PATCH /api/v1/routes/{route_id}  `{"version", "title"}`: save a draft or rename a saved route
  (FR-59, FR-61).
- DELETE /api/v1/routes/{route_id}?version=  delete a saved route (FR-62); 204.
- GET /api/v1/routes/{route_id}/places/{place_id}  a visit with its place's current details
  (FR-55, #115).

One endpoint takes the trip request and generates the route (Q-55, answered by İbrahim on
18 Nov), so a request is checked once and sent once. Another user's route gets the same 404 as
an unknown one (FR-15); a change based on another version than the stored one gets 409 and
changes nothing (FR-63).
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Query, Response, status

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
from app.api.errors import field_error
from app.saved_routes.service import (
    delete_route,
    list_routes,
    set_title,
    stored_route,
    visit_details,
)
from app.schemas.stored_route import MyRoutes, StoredRoute, TitleChange, VisitDetails
from app.schemas.trip import TripRequest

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

NOT_AVAILABLE = "Route planning is not available yet."
PLACE_NOT_FOUND = "Place not found in this route"
MAX_PLACE_ID = 2**63 - 1  # places.id is a bigint
DRAFT_NOT_DELETABLE = (
    "Only a saved route can be deleted; a draft is deleted at the next route generation "
    "after 7 days without changes"
)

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
    status_code=status.HTTP_501_NOT_IMPLEMENTED,
    summary="Plan a route from a trip request",
    response_description=f'Until WBS-4.4: `{{"detail": "{NOT_AVAILABLE}"}}`',
    responses={
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "description": "One error per invalid field, e.g. `start_date_in_past`, "
            "`day_count_out_of_range`, `budget_not_positive`, `interests_empty`, "
            "`accommodation_outside_istanbul`; no submitted value is echoed"
        },
    },
)
def plan_route(body: TripRequest, user: CurrentUser) -> None:
    """Check a trip request. Implements FR-18 and FR-19.

    The checks run in `TripRequest` before this function is called, so only a valid request
    reaches it. Route generation (WBS-4.4) starts here; until then nothing is stored.
    """
    raise HTTPException(status_code=status.HTTP_501_NOT_IMPLEMENTED, detail=NOT_AVAILABLE)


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
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"description": "`route_id` is not a UUID"},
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
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "description": "The title is empty or longer than 200 characters after trimming, "
            "`version` is missing or not a positive integer, or the body has another field"
        },
    },
)
def change_title(
    route_id: uuid.UUID, body: TitleChange, user: CurrentUser, db: DbSession
) -> StoredRoute:
    """Save a draft under a title, or rename a saved route. Implements FR-59, FR-61 and FR-63.

    The title is trimmed and has 1-200 characters (BR-09). A real change increases `version`
    by one; the same title again on a saved route changes nothing. The answer is built while
    the route is still locked and the change is committed after it, so a failure changes
    nothing and the answer shows the state that was saved.
    """
    route = lock_route_for_change(db, route_id, user, body.version)
    set_title(db, route, body.title)
    answer = stored_route(db, route)
    db.commit()
    return answer


@router.delete(
    "/{route_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a saved route",
    responses={
        **_NOT_FOUND,
        **_CHANGED,
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "description": "`version` is missing or not a positive integer, or the route is a "
            "draft (`route_not_saved`, until Q-65 is answered)"
        },
    },
)
def delete_saved_route(
    route_id: uuid.UUID,
    version: Annotated[int, Query(ge=1, description="The version shown when deleting")],
    user: CurrentUser,
    db: DbSession,
) -> Response:
    """Delete a saved route with its stops and interests. Implements FR-62 and FR-63.

    The page asks for the confirmation first (WBS-9.2). FR-62 names saved routes only, so a
    draft is refused until Q-65 is answered; it is deleted after 7 days without changes (FR-64).
    """
    route = lock_route_for_change(db, route_id, user, version)
    if route.status != "saved":
        raise field_error("route_id", "route_not_saved", DRAFT_NOT_DELETABLE, location="path")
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
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "description": "`route_id` is not a UUID or `place_id` not a positive integer"
        },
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
