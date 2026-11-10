"""Access tokens: signed JWTs that name a user and expire after 60 minutes.

Implements FR-11 (60-minute lifetime) and NFR-10 (signed with the secret from the environment).
The token holds only `sub` (the user's UUID), `iat` and `exp`: the role and the account state
are read from the database on every request, so a deleted or inactive account is rejected
without a token list (FR-17), and no e-mail address sits in the browser (NFR-15).
"""

import uuid
from datetime import UTC, datetime, timedelta

import jwt

ALGORITHM = "HS256"
ACCESS_TOKEN_LIFETIME = timedelta(minutes=60)  # FR-11
_REQUIRED_CLAIMS = ["exp", "iat", "sub"]


class InvalidAccessTokenError(Exception):
    """The token is malformed, expired, not signed with our secret or names no user ID."""


def utcnow() -> datetime:
    """The current time; tests replace it to issue tokens in the past."""
    return datetime.now(UTC)


def create_access_token(user_id: uuid.UUID, secret: str, now: datetime | None = None) -> str:
    """Issue a token for a user, valid for 60 minutes from `now`. Implements FR-11."""
    issued = now if now is not None else utcnow()
    claims = {
        "sub": str(user_id),
        "iat": int(issued.timestamp()),
        "exp": int((issued + ACCESS_TOKEN_LIFETIME).timestamp()),
    }
    return jwt.encode(claims, secret, algorithm=ALGORITHM)


def decode_access_token(token: str, secret: str) -> uuid.UUID:
    """Return the user ID of a valid token. Implements FR-11, FR-14 and NFR-10.

    Only HS256 is accepted (no `alg: none`, no other algorithm), every claim is required and
    there is no leeway on the expiry time.
    """
    try:
        claims = jwt.decode(
            token, secret, algorithms=[ALGORITHM], options={"require": _REQUIRED_CLAIMS}
        )
        return uuid.UUID(claims["sub"])
    except (jwt.InvalidTokenError, ValueError, TypeError) as error:
        raise InvalidAccessTokenError from error
