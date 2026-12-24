"""The place search of a manual edit (WBS-7.1, #73) and of the trip form (CR-19, #274).

- GET /api/v1/places/search?route_id=&q=  or  ?route_id=&category=  active places to add to the
  route, without the places already in it (FR-52, FR-65);
- without `route_id`: all active places, for a trip that is not planned yet.

A given route is loaded by id and owner first, so another user's route gets the same 404 as an
unknown one (FR-15); the search changes nothing, so no version is sent.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, status
from pydantic import BaseModel
from sqlalchemy import select

from app.api.deps import (
    NOT_AUTHENTICATED,
    ROUTE_NOT_FOUND,
    CurrentUser,
    DbSession,
    get_owned_route_or_404,
)
from app.api.errors import field_error, field_error_response
from app.models import RouteStop
from app.places import find_places_by_category
from app.places import search_places as search_by_name_or_area
from app.schemas.place import PlaceMatch
from app.schemas.trip import CategoryCode

router = APIRouter(
    prefix="/places",
    tags=["places"],
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "description": f'`{{"detail": "{NOT_AUTHENTICATED}"}}` with `WWW-Authenticate: '
            "Bearer`: the access token is missing, expired or invalid (FR-14)"
        }
    },
)

DEFAULT_LIMIT = 10
MAX_LIMIT = 20
ONE_SEARCH = "Search either by name (q) or by category, not both"


class PlaceSearchResult(BaseModel):
    """The places found; empty when nothing matches (UC-06 A2)."""

    places: list[PlaceMatch]


@router.get(
    "/search",
    summary="Search for a place to add to a route or a new trip",
    responses={
        status.HTTP_404_NOT_FOUND: {
            "description": f'`{{"detail": "{ROUTE_NOT_FOUND}"}}`: no route with this id is yours'
        },
        status.HTTP_422_UNPROCESSABLE_CONTENT: field_error_response(
            "Both or neither of `q` and `category` (`one_search` on `q`), an "
            "unknown category, a limit outside 1-20, or a `route_id` that is not a UUID"
        ),
    },
)
def search_places(
    user: CurrentUser,
    db: DbSession,
    route_id: Annotated[
        uuid.UUID | None,
        Query(description="The route the place would be added to; left out for a new trip"),
    ] = None,
    q: Annotated[
        str | None,
        Query(
            description="Name of a place or an area; case, Turkish letters and punctuation ignored"
        ),
    ] = None,
    category: Annotated[CategoryCode | None, Query(description="Main category")] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
) -> PlaceSearchResult:
    """Active places by name or area, or by main category, without the route's places. Implements
    FR-52 and FR-79.

    A name search ignores case, Turkish letters and punctuation, as the text-edit parser does
    (Q-71). When the text is the name of a district or a neighbourhood ("Kadıköy", "Karaköy"), the
    most popular places of that district follow the places with that name (CR-24). A category
    search orders by popularity, then id.

    The places already in the route are left out before the limit, so they never take a result's
    place; a removed place is not in the route and can be found again (BR-06). Inactive places are
    never found (FR-65).
    """
    route = None if route_id is None else get_owned_route_or_404(db, route_id, user)
    if (q is None) == (category is None):
        raise field_error("q", "one_search", ONE_SEARCH, location="query")
    in_route: set[int] = set()
    if route is not None:
        stops = db.scalars(select(RouteStop.place_id).where(RouteStop.route_id == route.id))
        in_route = {place_id for place_id in stops if place_id is not None}
    if category is None:
        places = search_by_name_or_area(db, q or "", limit=limit, exclude_ids=in_route)
    else:
        places = find_places_by_category(db, category, limit=limit, exclude_ids=in_route)
    return PlaceSearchResult(places=places)
