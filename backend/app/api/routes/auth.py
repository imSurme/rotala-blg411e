"""Register and log in (WBS-2.2, API contract in #22).

- POST /api/v1/auth/register  201 and a token; 422 for invalid fields or a taken address
- POST /api/v1/auth/login     200 and a token; 401 for wrong credentials

There is no logout endpoint: the server keeps no list of tokens, so the frontend only drops the
token, and a copied token stays valid until it expires (FR-13).
"""

from fastapi import APIRouter, HTTPException, status

from app.api.deps import AppSettings, DbSession
from app.api.errors import field_error
from app.auth.service import EmailTakenError, authenticate, register_user
from app.auth.tokens import ACCESS_TOKEN_LIFETIME, create_access_token
from app.core.config import Settings
from app.models import User
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse

router = APIRouter(prefix="/auth", tags=["auth"])

EMAIL_TAKEN = "An account with this e-mail address already exists"
INCORRECT_CREDENTIALS = "E-mail address or password is incorrect"


@router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    summary="Register as a traveler and log in",
    responses={
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "description": "A field is invalid, the address has an account (`email_taken`), "
            "or the password is too short, too long or too common (`password_too_common`)"
        }
    },
)
def register(body: RegisterRequest, db: DbSession, settings: AppSettings) -> TokenResponse:
    """Create a traveler account and return an access token. Implements FR-08 to FR-10."""
    try:
        user = register_user(db, body.email, body.password)
    except EmailTakenError:
        raise field_error("email", "email_taken", EMAIL_TAKEN) from None
    return _token_for(user, settings)


@router.post(
    "/login",
    summary="Log in",
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "description": "E-mail address or password is incorrect (the same answer for both)"
        }
    },
)
def login(body: LoginRequest, db: DbSession, settings: AppSettings) -> TokenResponse:
    """Return an access token valid for 60 minutes. Implements FR-11 and FR-12."""
    user = authenticate(db, body.email, body.password)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=INCORRECT_CREDENTIALS,
            headers={"WWW-Authenticate": "Bearer"},
        )
    return _token_for(user, settings)


def _token_for(user: User, settings: Settings) -> TokenResponse:
    """The token body after a registration or a login. Implements FR-08, FR-11, NFR-10."""
    return TokenResponse(
        access_token=create_access_token(user.id, settings.jwt_secret),
        expires_in=int(ACCESS_TOKEN_LIFETIME.total_seconds()),
    )
