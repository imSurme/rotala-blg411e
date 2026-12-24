"""Dependencies shared by the API routers (WBS-2.2).

Every endpoint that needs a login takes `user: CurrentUser`; every endpoint that reads a route
loads it with `get_owned_route_or_404`, and every endpoint that changes one with
`lock_route_for_change` (WBS-9.1). A test fails when an `/api/v1` endpoint
other than register and login answers without a token or does not declare the bearer token in
the OpenAPI document (`tests/unit/backend/auth/test_protected_endpoints.py`).
"""

import ipaddress
import logging
import uuid
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.auth.service import ROLE_ADMIN
from app.auth.throttle import LoginThrottle
from app.auth.tokens import InvalidAccessTokenError, decode_access_token
from app.core.config import Settings
from app.db.session import get_db
from app.models import Route, User
from app.route_engine.distance import OrsClient, ors_client_from_settings

logger = logging.getLogger(__name__)

NOT_AUTHENTICATED = "Not authenticated"
ROUTE_NOT_FOUND = "Route not found"
ROUTE_CHANGED = "This route was changed elsewhere. Reload to see the latest version."
ADMIN_REQUIRED = "Administrator role required"

# Missing header or another scheme: 401 "Not authenticated" with `WWW-Authenticate: Bearer`.
_bearer = HTTPBearer(
    description="Access token from `POST /api/v1/auth/login` or `/register`; valid 60 minutes"
)

DbSession = Annotated[Session, Depends(get_db)]


def get_app_settings(request: Request) -> Settings:
    """The settings the app was created with (`create_app`)."""
    return request.app.state.settings


AppSettings = Annotated[Settings, Depends(get_app_settings)]


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(_bearer)],
    db: DbSession,
    settings: AppSettings,
) -> User:
    """The user of the access token. Implements FR-14, FR-17 and CR-19.

    Any problem gets the same 401: an expired, tampered or otherwise-signed token, the token
    of an account that was deleted or is inactive, or one from before a password change. The
    account is read from the database on every request, so no list of revoked tokens is needed.
    """
    try:
        token = decode_access_token(credentials.credentials, settings.jwt_secret)
    except InvalidAccessTokenError:
        raise _not_authenticated() from None
    user = db.get(User, token.user_id)
    if user is None or not user.is_active or user.token_version != token.version:
        raise _not_authenticated()
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_admin(user: CurrentUser) -> User:
    """The current user if their role is `admin`, otherwise 403. Implements FR-16.

    The role comes from the database row loaded by `get_current_user`, never from the token or
    the request (DatabaseSchema §4.2), so a change of role takes effect on the next request.
    """
    if user.role != ROLE_ADMIN:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=ADMIN_REQUIRED)
    return user


AdminUser = Annotated[User, Depends(require_admin)]


def client_ip(request: Request, settings: AppSettings) -> str:
    """The client address used by login throttling. Implements NFR-11 (Q-50, WBS-10.4).

    Locally it is the address the server sees. Behind Render's proxy that address is the proxy's
    for every client, so ten wrong passwords from anyone would lock the owner out, which NFR-11
    forbids. The deployment therefore names a header that its proxy sets and a caller cannot
    forge (`CLIENT_IP_HEADER`). `X-Forwarded-For` is never read: Render appends to it, so its
    first entry is whatever the caller sent. A missing value, or one that is not a single IP
    address, falls back to the address the server sees; the address is normalized, so one client
    has one key. Such a fallback is logged with the header's name but never its value (NFR-15),
    so a wrong header or a proxy that stops sending it shows at once on staging.
    """
    header = settings.client_ip_header
    if header:
        value = request.headers.get(header)
        if value is None:
            logger.warning("Client IP header %s is missing; using the connection address", header)
        else:
            try:
                return ipaddress.ip_address(value.strip()).compressed
            except ValueError:
                logger.warning(
                    "Client IP header %s is not one IP address; using the connection address",
                    header,
                )
    return request.client.host if request.client else "unknown"


ClientIp = Annotated[str, Depends(client_ip)]


def get_login_throttle(request: Request) -> LoginThrottle:
    """The app's login throttle (`create_app`), shared by all requests. Implements NFR-11.

    Login and account deletion use the same instance, so their password checks share one limit
    (Q-52).
    """
    return request.app.state.login_throttle


Throttle = Annotated[LoginThrottle, Depends(get_login_throttle)]


def get_ors_client(settings: AppSettings) -> OrsClient | None:
    """The routing client of the edits (WBS-7.1), or None without an API key (estimates only).

    Built per request from the settings with the shared pause after a failure (#25); tests
    replace it with a client whose HTTP call is a fake, so they never call ORS (R-08).
    """
    return ors_client_from_settings(settings)


RoutingClient = Annotated[OrsClient | None, Depends(get_ors_client)]


def get_owned_route_or_404(
    db: Session, route_id: uuid.UUID, user: User, *, lock_for_reading: bool = False
) -> Route:
    """The route if `user` owns it, otherwise 404. Implements FR-15.

    The query itself filters by owner (DatabaseSchema §4.2), so another user's route and a
    route that does not exist get the same answer. Administrators are no exception.

    With `lock_for_reading`, the row is locked `FOR SHARE` until the transaction ends, so a
    response read from the route and its stops in several queries sees no change or deletion
    in between: every change locks the row first (`lock_route_for_change`), and the draft
    cleanup skips it (WBS-9.1).
    """
    query = _owned_route(route_id, user)
    if lock_for_reading:
        query = query.with_for_update(read=True, of=Route).execution_options(populate_existing=True)
    route = db.scalar(query)
    if route is None:
        raise _route_not_found()
    return route


def lock_route_for_change(db: Session, route_id: uuid.UUID, user: User, version: int) -> Route:
    """The route of `user`, locked for one change based on `version`. Implements FR-15, FR-63.

    404 as in `get_owned_route_or_404`, before the version is compared, so a 409 never reveals
    another user's route. Any other version than the stored one, older or newer, gets 409: the
    traveler reloads and nothing is changed (BR-10). The row stays locked until the caller
    commits or rolls back, so two requests with the same version cannot both pass.

    The caller makes the whole change in this transaction and commits once. Updating the route
    row increases `version` by exactly one (the model's `version_id_col`) and the database sets
    `updated_at`; a change of stops only must also update the route row (WBS-6.2, WBS-7.1), or
    the version stays and the draft cleanup takes an edited draft for an old one (FR-64).
    """
    route = db.scalar(
        _owned_route(route_id, user)
        .with_for_update(of=Route)
        .execution_options(populate_existing=True)  # the locked row, not an older copy
    )
    if route is None:
        raise _route_not_found()
    if route.version != version:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=ROUTE_CHANGED)
    return route


def _owned_route(route_id: uuid.UUID, user: User) -> Select[tuple[Route]]:
    # The owner is part of the query, never checked afterwards (DatabaseSchema §4.2).
    return select(Route).where(Route.id == route_id, Route.user_id == user.id)


def _route_not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=ROUTE_NOT_FOUND)


def _not_authenticated() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=NOT_AUTHENTICATED,
        headers={"WWW-Authenticate": "Bearer"},
    )
