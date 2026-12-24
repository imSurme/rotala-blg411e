"""Register and log in (WBS-2.2, API contract in #22).

- POST /api/v1/auth/register  201 and a token; 422 for invalid fields or a taken address
- POST /api/v1/auth/login     200 and a token; 401 for wrong credentials; 429 after 10 failures

There is no logout endpoint: the server keeps no list of tokens, so the frontend only drops the
token, and a copied token stays valid until it expires (FR-13) or the password is changed (CR-19).
"""

from fastapi import APIRouter, HTTPException, status

from app.api.deps import AppSettings, ClientIp, DbSession, Throttle
from app.api.errors import field_error, field_error_response, too_many_attempts
from app.auth.service import EmailTakenError, authenticate, register_user
from app.auth.tokens import ACCESS_TOKEN_LIFETIME, create_access_token
from app.core.config import Settings
from app.models import User
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse

router = APIRouter(prefix="/auth", tags=["auth"])

EMAIL_TAKEN = "An account with this e-mail address already exists"
INCORRECT_CREDENTIALS = "E-mail address or password is incorrect"
TOO_MANY_FAILED_LOGINS = "Too many failed logins. Try again in {wait}."


@router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    summary="Register as a traveler and log in",
    responses={
        status.HTTP_422_UNPROCESSABLE_CONTENT: field_error_response(
            "A field is invalid, the address has an account (`email_taken`), "
            "or the password is too short, too long or too common (`password_too_common`)"
        ),
    },
)
def register(body: RegisterRequest, db: DbSession, settings: AppSettings) -> TokenResponse:
    """Create a traveler account and return an access token. Implements FR-08 to FR-10."""
    try:
        user = register_user(db, body.email, body.password)
    except EmailTakenError:
        raise field_error("email", "email_taken", EMAIL_TAKEN) from None
    return token_for(user, settings)


@router.post(
    "/login",
    summary="Log in",
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "description": "E-mail address or password is incorrect (the same answer for both)"
        },
        status.HTTP_422_UNPROCESSABLE_CONTENT: field_error_response("The request body is invalid"),
        status.HTTP_429_TOO_MANY_REQUESTS: {
            "description": "10 failed logins for this address from this IP within 15 minutes; "
            "`Retry-After` gives the seconds to wait"
        },
    },
)
def login(
    body: LoginRequest, db: DbSession, settings: AppSettings, throttle: Throttle, ip: ClientIp
) -> TokenResponse:
    """Return an access token valid for 60 minutes. Implements FR-11, FR-12 and NFR-11.

    While an address is blocked from an IP, even the right password gets 429. The attempt is
    counted before the password is checked, so parallel requests cannot pass the limit.
    """
    wait = throttle.begin_attempt(body.email, ip)
    if wait is not None:
        raise too_many_attempts(TOO_MANY_FAILED_LOGINS, wait)
    user = authenticate(db, body.email, body.password)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=INCORRECT_CREDENTIALS,
            headers={"WWW-Authenticate": "Bearer"},
        )
    throttle.record_success(body.email, ip)
    return token_for(user, settings)


def token_for(user: User, settings: Settings) -> TokenResponse:
    """The token body after a registration, a login or a password change. Implements FR-08, FR-11,
    NFR-10 and CR-19."""
    return TokenResponse(
        access_token=create_access_token(user.id, settings.jwt_secret, version=user.token_version),
        expires_in=int(ACCESS_TOKEN_LIFETIME.total_seconds()),
    )
