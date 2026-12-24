"""The caller's own account (WBS-2.2, API contract in #22).

- POST /api/v1/account/delete  204; 422 for a wrong password; 403 for an administrator;
  429 after 10 wrong passwords or failed logins for the account from one IP address (Q-52)
- POST /api/v1/account/password 200 and a new token; 422 for a wrong current password or a new one
  that breaks the rules; 429 as above (CR-19)
- GET  /api/v1/account/places  200: the places of the traveler's saved routes (CR-19)
- GET  /api/v1/account/usage   200: what is left of today's limits (CR-19, FR-29)
- GET  /api/v1/account/reviews 200: the traveler's own reviews (CR-19, FR-67)
- GET, PUT /api/v1/account/preferences 200: the usual choices for a new trip (CR-19)
- GET  /api/v1/account/favorites 200: the favorite places; PUT and DELETE
  .../favorites/{place_id} answer with the new list (CR-19, #173)
- GET  /api/v1/account/export  200: the account, routes and reviews as JSON (CR-19)

The password goes in the body, never in the URL, so the operation is a POST.
"""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Response, status

from app.account.service import (
    add_favorite,
    export_account,
    favorites_of,
    my_reviews,
    preferences_of,
    remove_favorite,
    save_preferences,
    saved_places,
    usage_today,
)
from app.api.deps import NOT_AUTHENTICATED, AppSettings, ClientIp, CurrentUser, DbSession, Throttle
from app.api.errors import field_error, field_error_response, too_many_attempts
from app.api.routes.auth import token_for
from app.auth.passwords import verify_password
from app.auth.service import ROLE_ADMIN, change_password, delete_account
from app.core.clock import today_in_istanbul
from app.schemas.account import (
    AccountExport,
    DailyUsage,
    Favorites,
    MyPlaces,
    MyReviews,
    Preferences,
)
from app.schemas.auth import AccountDeletionRequest, PasswordChangeRequest, TokenResponse
from app.schemas.manual_edit import BIGINT_MAX

router = APIRouter(prefix="/account", tags=["account"])

ADMIN_DELETION = "Administrator accounts are removed with the setup command, not through the app"
PASSWORD_INCORRECT = "Password is incorrect"  # noqa: S105 - a message, not a secret
TOO_MANY_WRONG_PASSWORDS = "Too many wrong passwords. Try again in {wait}."
PLACE_NOT_FOUND = "Place not found"
FavoritePlaceId = Annotated[int, Path(ge=1, le=BIGINT_MAX)]
AUTH_REQUIRED = {
    status.HTTP_401_UNAUTHORIZED: {
        "description": f'`{{"detail": "{NOT_AUTHENTICATED}"}}` with `WWW-Authenticate: '
        "Bearer`: the access token is missing, expired or invalid (FR-14)"
    }
}


@router.post(
    "/delete",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete my account and all my routes",
    responses={
        status.HTTP_403_FORBIDDEN: {"description": ADMIN_DELETION},
        status.HTTP_422_UNPROCESSABLE_CONTENT: field_error_response(
            "The password is wrong (`password_incorrect`) or the body is invalid"
        ),
        status.HTTP_429_TOO_MANY_REQUESTS: {
            "description": "10 wrong passwords or failed logins for this account from this IP "
            "within 15 minutes; `Retry-After` gives the seconds to wait"
        },
    },
)
def delete_my_account(
    body: AccountDeletionRequest,
    user: CurrentUser,
    db: DbSession,
    throttle: Throttle,
    ip: ClientIp,
) -> Response:
    """Delete the caller's account after the password is confirmed. Implements FR-17 and BR-08.

    A wrong password is a 422 on the password field, not a 401, so the frontend does not log
    the traveler out (Q-42). The password check shares the login's attempt limit for the
    account's address and the IP address (NFR-11, Q-52), so a stolen token does not allow
    guessing the password; while it blocks, even the right password gets 429.
    """
    if user.role == ROLE_ADMIN:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=ADMIN_DELETION)
    wait = throttle.begin_attempt(user.email, ip)
    if wait is not None:
        raise too_many_attempts(TOO_MANY_WRONG_PASSWORDS, wait)
    if not verify_password(user.password_hash, body.password):
        raise field_error("password", "password_incorrect", PASSWORD_INCORRECT)
    delete_account(db, user)
    throttle.record_success(user.email, ip)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/password",
    summary="Change my password and log out my other devices",
    responses={
        **AUTH_REQUIRED,
        status.HTTP_422_UNPROCESSABLE_CONTENT: field_error_response(
            "The current password is wrong (`password_incorrect`), or the new one is too short, "
            "too long or too common (`password_too_common`)"
        ),
        status.HTTP_429_TOO_MANY_REQUESTS: {
            "description": "10 wrong passwords or failed logins for this account from this IP "
            "within 15 minutes; `Retry-After` gives the seconds to wait"
        },
    },
)
def change_my_password(
    body: PasswordChangeRequest,
    user: CurrentUser,
    db: DbSession,
    settings: AppSettings,
    throttle: Throttle,
    ip: ClientIp,
) -> TokenResponse:
    """Change the caller's password and return a new token. Implements FR-76, NFR-08 and NFR-09.

    Every token issued before is rejected from then on, so only this device stays logged in. A
    wrong current password is a 422 on its field and counts for the login's attempt limit, as in
    the deletion (Q-42, Q-52, NFR-11).
    """
    wait = throttle.begin_attempt(user.email, ip)
    if wait is not None:
        raise too_many_attempts(TOO_MANY_WRONG_PASSWORDS, wait)
    if not change_password(db, user, body.current_password, body.new_password):
        raise field_error("current_password", "password_incorrect", PASSWORD_INCORRECT)
    throttle.record_success(user.email, ip)
    return token_for(user, settings)


@router.get("/places", summary="List the places of my saved routes", responses=AUTH_REQUIRED)
def my_places(user: CurrentUser, db: DbSession) -> MyPlaces:
    """Each place of the caller's saved routes once, with its district. Implements FR-72."""
    return saved_places(db, user)


@router.get("/usage", summary="Read what is left of my daily limits", responses=AUTH_REQUIRED)
def my_usage(user: CurrentUser, settings: AppSettings) -> DailyUsage:
    """Routes and assistant messages left until midnight in Istanbul. Implements FR-73, FR-29."""
    return usage_today(
        user,
        today_in_istanbul(),
        routes=settings.route_generations_per_day,
        messages=settings.text_edits_per_day,
    )


@router.get("/reviews", summary="List my reviews", responses=AUTH_REQUIRED)
def list_my_reviews(user: CurrentUser, db: DbSession) -> MyReviews:
    """The caller's reviews, last changed first; they are changed and deleted through
    `/api/v1/places/{place_id}/reviews/me`. Implements FR-74 and FR-67."""
    return my_reviews(db, user)


@router.get("/preferences", summary="Read my trip preferences", responses=AUTH_REQUIRED)
def my_preferences(user: CurrentUser) -> Preferences:
    """The caller's usual choices for a new trip, empty until saved. Implements FR-77."""
    return preferences_of(user)


@router.put(
    "/preferences",
    summary="Save my trip preferences",
    responses={
        **AUTH_REQUIRED,
        status.HTTP_422_UNPROCESSABLE_CONTENT: field_error_response(
            "An unknown value or an unexpected field"
        ),
    },
)
def replace_my_preferences(body: Preferences, user: CurrentUser, db: DbSession) -> Preferences:
    """Replace the caller's preferences; what is left out becomes no preference.
    Implements FR-77 and NFR-12."""
    return save_preferences(db, user, body)


@router.get("/favorites", summary="List my favorite places", responses=AUTH_REQUIRED)
def my_favorites(user: CurrentUser, db: DbSession) -> Favorites:
    """The caller's favorite places, last added first. Implements FR-78."""
    return favorites_of(db, user)


@router.put(
    "/favorites/{place_id}",
    summary="Add a favorite place",
    responses={
        **AUTH_REQUIRED,
        status.HTTP_404_NOT_FOUND: {"description": PLACE_NOT_FOUND},
        status.HTTP_422_UNPROCESSABLE_CONTENT: field_error_response("The place id is not valid"),
    },
)
def add_my_favorite(place_id: FavoritePlaceId, user: CurrentUser, db: DbSession) -> Favorites:
    """Mark an active place as a favorite of the caller. Implements FR-78."""
    if not add_favorite(db, user, place_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=PLACE_NOT_FOUND)
    return favorites_of(db, user)


@router.delete(
    "/favorites/{place_id}",
    summary="Remove a favorite place",
    responses={
        **AUTH_REQUIRED,
        status.HTTP_422_UNPROCESSABLE_CONTENT: field_error_response("The place id is not valid"),
    },
)
def remove_my_favorite(place_id: FavoritePlaceId, user: CurrentUser, db: DbSession) -> Favorites:
    """Take a place out of the caller's favorites; nothing changes when it was not there.
    Implements FR-78."""
    remove_favorite(db, user, place_id)
    return favorites_of(db, user)


@router.get("/export", summary="Download my account, routes and reviews", responses=AUTH_REQUIRED)
def export_my_data(user: CurrentUser, db: DbSession, response: Response) -> AccountExport:
    """The caller's account, routes and reviews as JSON; never the password hash.
    Implements FR-75 (KVKK Art. 11)."""
    response.headers["Cache-Control"] = "no-store"
    return export_account(db, user)
