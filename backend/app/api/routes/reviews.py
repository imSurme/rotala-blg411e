"""Place reviews API (WBS-12.1, FR-67, FR-68, #173).

- GET    /api/v1/places/{place_id}/reviews     public read: count, overall average, newest reviews
- GET    /api/v1/places/{place_id}/reviews/me  signed-in traveler's own review for this place
- PUT    /api/v1/places/{place_id}/reviews/me  create or update the signed-in traveler's review
- DELETE /api/v1/places/{place_id}/reviews/me  delete the signed-in traveler's own review

Public reads require no token (Q-51) and never expose emails, internal user IDs or route data.
"""

from typing import Annotated

from fastapi import APIRouter, Path, Query, status

from app.api.deps import NOT_AUTHENTICATED, CurrentUser, DbSession
from app.api.errors import field_error_response
from app.community import (
    PLACE_NOT_FOUND,
    REVIEW_NOT_FOUND,
    delete_my_review,
    get_my_review,
    list_place_reviews,
    upsert_my_review,
)
from app.schemas.community import (
    MyReviewResponse,
    PlaceReviewMutationResponse,
    PlaceReviewsResponse,
    PlaceReviewSummary,
    ReviewUpsertRequest,
)
from app.schemas.manual_edit import BIGINT_MAX

router = APIRouter(prefix="/places", tags=["reviews"])

AUTH_REQUIRED_RESPONSE = {
    status.HTTP_401_UNAUTHORIZED: {
        "description": f'`{{"detail": "{NOT_AUTHENTICATED}"}}` with `WWW-Authenticate: '
        "Bearer`: the access token is missing, expired or invalid (FR-14)"
    }
}
PLACE_NOT_FOUND_RESPONSE = {
    status.HTTP_404_NOT_FOUND: {
        "description": f'`{{"detail": "{PLACE_NOT_FOUND}"}}`: place does not exist or is inactive'
    }
}


@router.get(
    "/{place_id}/reviews",
    summary="Read public ratings and reviews for a place",
    responses={
        **PLACE_NOT_FOUND_RESPONSE,
        status.HTTP_422_UNPROCESSABLE_CONTENT: field_error_response(
            "Invalid `place_id`, `limit` outside 1-50, or negative `offset`"
        ),
    },
)
def read_place_reviews(
    place_id: Annotated[int, Path(ge=1, le=BIGINT_MAX, description="Place identifier")],
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    offset: Annotated[int, Query(ge=0, le=BIGINT_MAX)] = 0,
) -> PlaceReviewsResponse:
    """Return total count, overall average rating and newest reviews for an active place."""
    return list_place_reviews(db, place_id, limit=limit, offset=offset)


@router.get(
    "/{place_id}/reviews/me",
    summary="Read the signed-in traveler's review for a place",
    responses={
        **AUTH_REQUIRED_RESPONSE,
        **PLACE_NOT_FOUND_RESPONSE,
        status.HTTP_422_UNPROCESSABLE_CONTENT: field_error_response("Invalid `place_id`"),
    },
)
def read_my_review(
    place_id: Annotated[int, Path(ge=1, le=BIGINT_MAX, description="Place identifier")],
    user: CurrentUser,
    db: DbSession,
) -> MyReviewResponse:
    """Return the signed-in traveler's own review for this place, or null if none exists."""
    return get_my_review(db, user, place_id)


@router.put(
    "/{place_id}/reviews/me",
    summary="Create or update the signed-in traveler's review for a place",
    responses={
        **AUTH_REQUIRED_RESPONSE,
        **PLACE_NOT_FOUND_RESPONSE,
        status.HTTP_422_UNPROCESSABLE_CONTENT: field_error_response(
            "Rating outside integer 1-5, comment over 1,000 characters, or unexpected field"
        ),
    },
)
def save_my_review(
    place_id: Annotated[int, Path(ge=1, le=BIGINT_MAX, description="Place identifier")],
    body: ReviewUpsertRequest,
    user: CurrentUser,
    db: DbSession,
) -> PlaceReviewMutationResponse:
    """Create or update the signed-in traveler's review; owner always comes from the session."""
    return upsert_my_review(db, user, place_id, rating=body.rating, comment=body.comment)


@router.delete(
    "/{place_id}/reviews/me",
    summary="Delete the signed-in traveler's review for a place",
    responses={
        **AUTH_REQUIRED_RESPONSE,
        status.HTTP_404_NOT_FOUND: {
            "description": (
                f'`{{"detail": "{REVIEW_NOT_FOUND}"}}`: no review by this user for the place'
            )
        },
        status.HTTP_422_UNPROCESSABLE_CONTENT: field_error_response("Invalid `place_id`"),
    },
)
def remove_my_review(
    place_id: Annotated[int, Path(ge=1, le=BIGINT_MAX, description="Place identifier")],
    user: CurrentUser,
    db: DbSession,
) -> PlaceReviewSummary:
    """Delete the signed-in traveler's review (allowed even if the place was deactivated; Q-97)."""
    return delete_my_review(db, user, place_id)
