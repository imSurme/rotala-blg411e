"""Favorite places API: signed-in traveler's saved wishlist of active Istanbul places.

- GET    /api/v1/favorites             list the traveler's favorite places (newest first)
- PUT    /api/v1/favorites/{place_id}  add an active place to favorites (idempotent)
- DELETE /api/v1/favorites/{place_id}  remove a place from favorites (idempotent)
"""

from typing import Annotated

from fastapi import APIRouter, Path, status

from app.api.deps import NOT_AUTHENTICATED, CurrentUser, DbSession
from app.api.errors import field_error_response
from app.community import PLACE_NOT_FOUND, add_favorite, list_favorites, remove_favorite
from app.schemas.community import FavoriteListResponse, FavoriteStatusResponse
from app.schemas.manual_edit import BIGINT_MAX

router = APIRouter(
    prefix="/favorites",
    tags=["favorites"],
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "description": f'`{{"detail": "{NOT_AUTHENTICATED}"}}` with `WWW-Authenticate: '
            "Bearer`: the access token is missing, expired or invalid (FR-14)"
        }
    },
)


@router.get("", summary="List the signed-in traveler's favorite places")
def get_favorites(user: CurrentUser, db: DbSession) -> FavoriteListResponse:
    """Return the signed-in traveler's active favorite places, newest first."""
    return list_favorites(db, user.id)


@router.put(
    "/{place_id}",
    summary="Add a place to the signed-in traveler's favorites",
    responses={
        status.HTTP_404_NOT_FOUND: {
            "description": (
                f'`{{"detail": "{PLACE_NOT_FOUND}"}}`: place does not exist or is inactive'
            )
        },
        status.HTTP_422_UNPROCESSABLE_CONTENT: field_error_response("Invalid `place_id`"),
    },
)
def put_favorite(
    place_id: Annotated[int, Path(ge=1, le=BIGINT_MAX, description="Place identifier")],
    user: CurrentUser,
    db: DbSession,
) -> FavoriteStatusResponse:
    """Save an active place to favorites (idempotent)."""
    return add_favorite(db, user, place_id)


@router.delete(
    "/{place_id}",
    summary="Remove a place from the signed-in traveler's favorites",
    responses={
        status.HTTP_422_UNPROCESSABLE_CONTENT: field_error_response("Invalid `place_id`"),
    },
)
def delete_favorite(
    place_id: Annotated[int, Path(ge=1, le=BIGINT_MAX, description="Place identifier")],
    user: CurrentUser,
    db: DbSession,
) -> FavoriteStatusResponse:
    """Remove a place from favorites (idempotent)."""
    return remove_favorite(db, user, place_id)
