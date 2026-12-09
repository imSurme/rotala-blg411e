"""Manual edits of a route's visits (WBS-7.1, issue #73; Hikmet's buttons, WBS-7.2).

- DELETE /api/v1/routes/{route_id}/visits/{place_id}?version=  remove a visit (FR-50).
- POST /api/v1/routes/{route_id}/visits/{place_id}/move  `{"version", "direction"}`: move a visit
  up or down within its day (FR-51).
- POST /api/v1/routes/{route_id}/visits  `{"version", "place_id", "day"}`: add a found place to a
  day (FR-52).

Each change is applied exactly as asked, recalculated and stored at once as the next version
(FR-53, FR-43); it answers the same `StoredRoute` as opening the route. The route is locked by id
and owner first (404 for another user's route, FR-15), then its version is compared (409 for any
other, FR-63). The change is flushed, the answer is built while the row is still locked, and
then the transaction commits once, so a failure changes nothing (NFR-05).
"""

import uuid
from collections.abc import Mapping
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Path, Query, status
from sqlalchemy.orm import Session

from app.api.deps import (
    NOT_AUTHENTICATED,
    ROUTE_CHANGED,
    ROUTE_NOT_FOUND,
    AppSettings,
    CurrentUser,
    DbSession,
    RoutingClient,
    lock_route_for_change,
)
from app.api.errors import field_error, field_error_response
from app.manual_edits.service import (
    DayDoesNotFitError,
    EditRefusedError,
    add_visit,
    move_visit,
    planned_visits,
    recalculate,
    remove_visit,
    with_place_removed,
    with_place_required,
)
from app.models import Route
from app.saved_routes.service import replace_route_plan, stored_route
from app.schemas import route as route_format
from app.schemas.manual_edit import BIGINT_MAX, VisitAdd, VisitMove
from app.schemas.stored_route import StoredRoute

router = APIRouter(
    prefix="/routes",
    tags=["manual edits"],
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "description": f'`{{"detail": "{NOT_AUTHENTICATED}"}}` with `WWW-Authenticate: '
            "Bearer`: the access token is missing, expired or invalid (FR-14)"
        },
        status.HTTP_404_NOT_FOUND: {
            "description": f'`{{"detail": "{ROUTE_NOT_FOUND}"}}`: no route with this id is yours'
        },
        status.HTTP_409_CONFLICT: {
            "description": f'`{{"detail": "{ROUTE_CHANGED}"}}`: `version` is not the stored '
            "version; nothing is changed"
        },
    },
)

# Checked before the route is locked, so an id that cannot exist never reaches the database.
PathPlaceId = Annotated[int, Path(ge=1, le=BIGINT_MAX, description="The visited place's id")]

TOO_LONG = (
    "`day_does_not_fit` when the change would make a day end after 48:00 (Q-69); nothing is changed"
)


@router.delete(
    "/{route_id}/visits/{place_id}",
    summary="Remove a visit",
    responses={
        status.HTTP_422_UNPROCESSABLE_CONTENT: field_error_response(
            "`last_visit_of_day` (the only visit of its day) or "
            "`place_not_in_route` on `place_id`; `version` missing or not a positive integer; "
            + TOO_LONG
        )
    },
)
def remove(
    route_id: uuid.UUID,
    place_id: PathPlaceId,
    version: Annotated[int, Query(ge=1, description="The version the change is based on")],
    user: CurrentUser,
    db: DbSession,
    settings: AppSettings,
    client: RoutingClient,
) -> StoredRoute:
    """Remove a visit and recalculate the route. Implements FR-50, FR-53 and BR-06.

    The place moves into `removed_place_ids` and out of `required_place_ids`, so a later text
    edit leaves it out (WBS-6.2). The only visit of a day cannot be removed (UC-06 A4); meal
    breaks do not count.
    """
    route = lock_route_for_change(db, route_id, user, version)
    try:
        days = remove_visit(planned_visits(db, route), place_id)
        constraints = with_place_removed(route.constraints, place_id)
        return _store(
            db, route, recalculate(db, route, days, settings=settings, client=client), constraints
        )
    except EditRefusedError as refused:
        raise _refused(refused) from None
    except DayDoesNotFitError as too_long:
        raise field_error("place_id", "day_does_not_fit", str(too_long), location="path") from None


@router.post(
    "/{route_id}/visits/{place_id}/move",
    summary="Move a visit up or down within its day",
    responses={
        status.HTTP_422_UNPROCESSABLE_CONTENT: field_error_response(
            "`cannot_move` on `direction` (up on the first visit of a day, down "
            "on the last), `place_not_in_route` on `place_id`, an invalid body or another "
            "field; " + TOO_LONG
        )
    },
)
def move(
    route_id: uuid.UUID,
    place_id: PathPlaceId,
    body: VisitMove,
    user: CurrentUser,
    db: DbSession,
    settings: AppSettings,
    client: RoutingClient,
) -> StoredRoute:
    """Swap a visit with the previous or next visit of its day. Implements FR-51, FR-53, FR-43.

    Meal breaks do not count and are placed again (FR-37). The new order is kept even when a
    visit is now closed; it gets a warning instead (`@SC-03`).
    """
    route = lock_route_for_change(db, route_id, user, body.version)
    try:
        days = move_visit(planned_visits(db, route), place_id, body.direction)
        return _store(db, route, recalculate(db, route, days, settings=settings, client=client))
    except EditRefusedError as refused:
        raise _refused(refused) from None
    except DayDoesNotFitError as too_long:
        raise field_error("direction", "day_does_not_fit", str(too_long)) from None


@router.post(
    "/{route_id}/visits",
    summary="Add a found place to a day",
    responses={
        status.HTTP_422_UNPROCESSABLE_CONTENT: field_error_response(
            "`place_not_found` (unknown or inactive) or `place_already_in_route` "
            "on `place_id`; `day_out_of_range` or `day_full` (13 visits) on `day`; an invalid "
            "body or another field; " + TOO_LONG
        )
    },
)
def add(
    route_id: uuid.UUID,
    body: VisitAdd,
    user: CurrentUser,
    db: DbSession,
    settings: AppSettings,
    client: RoutingClient,
) -> StoredRoute:
    """Add a place found with the place search to a day. Implements FR-52, FR-53, BR-01, BR-06.

    The place is visited once, at its current fee, as the day's last visit (Q-67) and without an
    explanation or a warning for that (Q-68); it becomes a required place and is no longer a
    removed one, so a later text edit keeps it (WBS-6.2).
    """
    route = lock_route_for_change(db, route_id, user, body.version)
    try:
        days = add_visit(db, planned_visits(db, route), body.place_id, body.day)
        constraints = with_place_required(route.constraints, body.place_id)
        return _store(
            db, route, recalculate(db, route, days, settings=settings, client=client), constraints
        )
    except EditRefusedError as refused:
        raise _refused(refused) from None
    except DayDoesNotFitError as too_long:
        raise field_error("day", "day_does_not_fit", str(too_long)) from None


def _store(
    db: Session,
    route: Route,
    plan: route_format.Route,
    constraints: Mapping[str, Any] | None = None,
) -> StoredRoute:
    """Store the plan, answer with the route as stored, then commit once (NFR-05)."""
    replace_route_plan(db, route, plan, constraints)
    answer = stored_route(db, route)
    db.commit()
    return answer


def _refused(refused: EditRefusedError) -> HTTPException:
    return field_error(refused.field, refused.error_type, str(refused), location=refused.location)
