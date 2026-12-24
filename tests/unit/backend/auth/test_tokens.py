"""Access tokens (WBS-2.2; FR-11, FR-14, NFR-10)."""

import base64
import json
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.auth.tokens import (
    ACCESS_TOKEN_LIFETIME,
    AccessToken,
    InvalidAccessTokenError,
    create_access_token,
    decode_access_token,
)

SECRET = secrets.token_urlsafe(48)
USER_ID = uuid.uuid4()


def b64(data: dict[str, object]) -> str:
    return base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode()


def now() -> datetime:
    return datetime.now(UTC)


def claims_for(user_id: str, issued: datetime) -> dict[str, object]:
    return {
        "sub": user_id,
        "iat": int(issued.timestamp()),
        "exp": int((issued + timedelta(minutes=60)).timestamp()),
    }


def test_claims_are_sub_iat_exp_only() -> None:
    claims = jwt.decode(create_access_token(USER_ID, SECRET), SECRET, algorithms=["HS256"])

    assert set(claims) == {"sub", "iat", "exp"}  # no role, no e-mail address (NFR-15)
    assert claims["sub"] == str(USER_ID)
    assert claims["exp"] - claims["iat"] == 3600
    assert timedelta(minutes=60) == ACCESS_TOKEN_LIFETIME


def test_header_alg_is_hs256() -> None:
    assert jwt.get_unverified_header(create_access_token(USER_ID, SECRET))["alg"] == "HS256"


def test_token_valid_59_minutes_after_issue() -> None:
    token = create_access_token(USER_ID, SECRET, now=now() - timedelta(minutes=59))

    assert decode_access_token(token, SECRET) == AccessToken(USER_ID, version=0)


def test_the_version_is_in_the_token_after_a_password_change() -> None:
    token = create_access_token(USER_ID, SECRET, version=3)

    assert decode_access_token(token, SECRET) == AccessToken(USER_ID, version=3)


@pytest.mark.parametrize("version", ["1", 1.5, True, None])
def test_a_version_that_is_no_whole_number_is_rejected(version: object) -> None:
    claims = {**claims_for(str(USER_ID), now()), "ver": version}

    with pytest.raises(InvalidAccessTokenError):
        decode_access_token(jwt.encode(claims, SECRET, algorithm="HS256"), SECRET)


@pytest.mark.parametrize("minutes", [60, 61])
def test_token_rejected_from_60_minutes_after_issue(minutes: int) -> None:
    token = create_access_token(USER_ID, SECRET, now=now() - timedelta(minutes=minutes))

    with pytest.raises(InvalidAccessTokenError):
        decode_access_token(token, SECRET)


def test_tampered_payload_rejected() -> None:
    header, _, signature = create_access_token(USER_ID, SECRET).split(".")
    other_user = b64(claims_for(str(uuid.uuid4()), now()))

    with pytest.raises(InvalidAccessTokenError):
        decode_access_token(f"{header}.{other_user}.{signature}", SECRET)


def test_token_signed_with_other_key_rejected() -> None:
    token = create_access_token(USER_ID, secrets.token_urlsafe(48))

    with pytest.raises(InvalidAccessTokenError):
        decode_access_token(token, SECRET)


def test_alg_none_rejected() -> None:
    unsigned = f"{b64({'alg': 'none', 'typ': 'JWT'})}.{b64(claims_for(str(USER_ID), now()))}."

    with pytest.raises(InvalidAccessTokenError):
        decode_access_token(unsigned, SECRET)


@pytest.mark.parametrize("missing", ["sub", "iat", "exp"])
def test_token_without_a_required_claim_rejected(missing: str) -> None:
    claims = claims_for(str(USER_ID), now())
    del claims[missing]

    with pytest.raises(InvalidAccessTokenError):
        decode_access_token(jwt.encode(claims, SECRET, algorithm="HS256"), SECRET)


def test_sub_that_is_not_a_uuid_rejected() -> None:
    token = jwt.encode(claims_for("admin", now()), SECRET, algorithm="HS256")

    with pytest.raises(InvalidAccessTokenError):
        decode_access_token(token, SECRET)


@pytest.mark.parametrize("garbage", ["", "abc", "a.b.c", "Bearer x.y.z"])
def test_garbage_rejected(garbage: str) -> None:
    with pytest.raises(InvalidAccessTokenError):
        decode_access_token(garbage, SECRET)
