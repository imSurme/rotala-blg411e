"""Access tokens: signed JWTs that name a user and expire after 60 minutes.

Implements FR-11 (60-minute lifetime) and NFR-10 (signed with the secret from the environment).
The token holds only `sub` (the user's UUID), `iat` and `exp`: the role and the account state
are read from the database on every request, so a deleted or inactive account is rejected
without a token list (FR-17), and no e-mail address sits in the browser (NFR-15). After a password
change it also holds `ver`, the account's token version: a token with another version than the
account's was issued before the change and is rejected (CR-19).
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt

ALGORITHM = "HS256"
ACCESS_TOKEN_LIFETIME = timedelta(minutes=60)  # FR-11
_REQUIRED_CLAIMS = ["exp", "iat", "sub"]


class InvalidAccessTokenError(Exception):
    """The token is malformed, expired, not signed with our secret or names no user ID."""


@dataclass(frozen=True)
class AccessToken:
    """What a valid token says: whose it is and which version of the account's tokens."""

    user_id: uuid.UUID
    version: int


def utcnow() -> datetime:
    """The current time; tests replace it to issue tokens in the past."""
    return datetime.now(UTC)


def create_access_token(
    user_id: uuid.UUID, secret: str, now: datetime | None = None, *, version: int = 0
) -> str:
    """Issue a token for a user, valid for 60 minutes from `now`. Implements FR-11.

    `version` is the account's `token_version`; 0, before any password change, is left out.
    """
    issued = now if now is not None else utcnow()
    claims: dict[str, str | int] = {
        "sub": str(user_id),
        "iat": int(issued.timestamp()),
        "exp": int((issued + ACCESS_TOKEN_LIFETIME).timestamp()),
    }
    if version:
        claims["ver"] = version
    return jwt.encode(claims, secret, algorithm=ALGORITHM)


def decode_access_token(token: str, secret: str) -> AccessToken:
    """Return the user ID and the version of a valid token. Implements FR-11, FR-14 and NFR-10.

    Only HS256 is accepted (no `alg: none`, no other algorithm), every claim is required and
    there is no leeway on the expiry time.
    """
    try:
        claims = jwt.decode(
            token, secret, algorithms=[ALGORITHM], options={"require": _REQUIRED_CLAIMS}
        )
        version = claims.get("ver", 0)
        if type(version) is not int:
            raise ValueError("the token version is not a whole number")
        return AccessToken(uuid.UUID(claims["sub"]), version)
    except (jwt.InvalidTokenError, ValueError, TypeError) as error:
        raise InvalidAccessTokenError from error
