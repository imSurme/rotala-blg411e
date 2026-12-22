"""POST /api/v1/auth/register on a real database (WBS-2.2; FR-08 to FR-10, NFR-07 to NFR-09)."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.auth import service
from app.auth.passwords import verify_password

pytestmark = pytest.mark.integration

REGISTER = "/api/v1/auth/register"
ME = "/api/v1/_test/me"
EMAIL = "elena@example.com"
PASSWORD = "correct horse battery"  # noqa: S105 - test credential
EMAIL_TAKEN = {
    "type": "email_taken",
    "loc": ["body", "email"],
    "msg": "An account with this e-mail address already exists",
}


def password_of(length: int) -> str:
    return ("tqzv" * 40)[:length]


def accounts(db: Session, email: str) -> list[Any]:
    """The stored rows for an address, read with SQL (not through the ORM's identity map)."""
    return list(
        db.execute(
            text(
                "SELECT id, email, password_hash, role, is_active, last_login_at "
                "FROM users WHERE lower(email) = lower(:email)"
            ),
            {"email": email},
        )
    )


def test_register_creates_traveler_and_returns_token(
    api_client: TestClient, db_session: Session
) -> None:
    response = api_client.post(REGISTER, json={"email": EMAIL, "password": PASSWORD})

    assert response.status_code == 201
    body = response.json()
    assert set(body) == {"access_token", "token_type", "expires_in"}
    assert (body["token_type"], body["expires_in"]) == ("bearer", 3600)
    (account,) = accounts(db_session, EMAIL)
    assert (account.role, account.is_active) == ("traveler", True)


def test_returned_token_works_on_a_protected_endpoint(
    api_client: TestClient, db_session: Session
) -> None:
    token = api_client.post(REGISTER, json={"email": EMAIL, "password": PASSWORD}).json()

    response = api_client.get(ME, headers={"Authorization": f"Bearer {token['access_token']}"})

    assert response.status_code == 200
    (account,) = accounts(db_session, EMAIL)
    assert response.json() == {"id": str(account.id), "role": "traveler"}


def test_register_stores_email_in_lower_case(api_client: TestClient, db_session: Session) -> None:
    api_client.post(REGISTER, json={"email": "Elena@Example.com", "password": PASSWORD})

    (account,) = accounts(db_session, EMAIL)
    assert account.email == EMAIL


def test_register_sets_last_login_at(api_client: TestClient, db_session: Session) -> None:
    api_client.post(REGISTER, json={"email": EMAIL, "password": PASSWORD})

    (account,) = accounts(db_session, EMAIL)
    assert account.last_login_at is not None  # registration logs the user in (FR-08)


@pytest.mark.parametrize(("field", "value"), [("role", "admin"), ("nickname", "mal")])
def test_register_with_an_extra_field_is_rejected_and_creates_no_account(
    api_client: TestClient, db_session: Session, field: str, value: str
) -> None:
    body = {"email": "mallory@example.com", "password": PASSWORD, field: value}

    response = api_client.post(REGISTER, json=body)

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", field]
    assert accounts(db_session, "mallory@example.com") == []


@pytest.mark.parametrize("email", [EMAIL, "ELENA@example.com", "  Elena@Example.COM "])
def test_register_duplicate_email_in_any_case_is_rejected_on_the_email_field(
    api_client: TestClient, db_session: Session, make_user: Any, email: str
) -> None:
    make_user(EMAIL)

    response = api_client.post(REGISTER, json={"email": email, "password": PASSWORD})

    assert response.status_code == 422
    assert response.json() == {"detail": [EMAIL_TAKEN]}
    assert len(accounts(db_session, EMAIL)) == 1


def test_concurrent_duplicate_gets_the_same_error_not_500(
    api_client: TestClient, db_session: Session, make_user: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Another request created the account between our check and our INSERT.
    make_user(EMAIL)
    db_session.commit()  # the other request's commit: the API's rollback must not undo it
    monkeypatch.setattr(service, "email_exists", lambda db, email: False)

    response = api_client.post(REGISTER, json={"email": EMAIL, "password": PASSWORD})

    assert response.status_code == 422
    assert response.json() == {"detail": [EMAIL_TAKEN]}
    assert len(accounts(db_session, EMAIL)) == 1


@pytest.mark.parametrize(
    ("length", "error_type", "message"),
    [
        (7, "string_too_short", "This password is too short: use at least 8 characters"),
        (129, "string_too_long", "This password is too long: use at most 128 characters"),
    ],
)
def test_register_password_of_7_or_129_characters_is_rejected(
    api_client: TestClient, db_session: Session, length: int, error_type: str, message: str
) -> None:
    password = password_of(length)
    response = api_client.post(REGISTER, json={"email": EMAIL, "password": password})

    assert response.status_code == 422
    assert response.json() == {
        "detail": [{"type": error_type, "loc": ["body", "password"], "msg": message}]
    }
    assert password not in response.text  # NFR-07
    assert accounts(db_session, EMAIL) == []


@pytest.mark.parametrize("length", [8, 9, 127, 128])
def test_register_password_of_8_to_128_characters_is_accepted(
    api_client: TestClient, length: int
) -> None:
    response = api_client.post(REGISTER, json={"email": EMAIL, "password": password_of(length)})

    assert response.status_code == 201


@pytest.mark.parametrize("password", ["password123", "Password123"])
def test_register_common_password_is_rejected_on_the_password_field(
    api_client: TestClient, db_session: Session, password: str
) -> None:
    response = api_client.post(REGISTER, json={"email": EMAIL, "password": password})

    assert response.status_code == 422
    assert response.json() == {
        "detail": [
            {
                "type": "password_too_common",
                "loc": ["body", "password"],
                "msg": "This password is too common",
            }
        ]
    }
    assert accounts(db_session, EMAIL) == []


def test_register_invalid_email_is_rejected_on_the_email_field(
    api_client: TestClient,
) -> None:
    response = api_client.post(REGISTER, json={"email": "elena.example.com", "password": PASSWORD})

    assert response.status_code == 422
    (error,) = response.json()["detail"]
    assert (error["type"], error["loc"]) == ("email_invalid", ["body", "email"])


@pytest.mark.parametrize("field", ["email", "password"])
@pytest.mark.parametrize(
    ("value", "error_type"),
    [(None, "missing"), (12345678, "string_type")],
    ids=["missing", "number"],
)
def test_register_without_a_text_value_is_rejected_on_that_field(
    api_client: TestClient, db_session: Session, field: str, value: int | None, error_type: str
) -> None:
    """Implements FR-10, NFR-12: `None` stands for a field left out of the request."""
    users_before = db_session.scalar(text("SELECT count(*) FROM users"))
    body: dict[str, object] = {"email": EMAIL, "password": PASSWORD}
    if value is None:
        del body[field]
    else:
        body[field] = value

    response = api_client.post(REGISTER, json=body)

    assert response.status_code == 422
    (error,) = response.json()["detail"]
    assert (error["type"], error["loc"]) == (error_type, ["body", field])
    assert db_session.scalar(text("SELECT count(*) FROM users")) == users_before


def test_register_stores_an_argon2id_hash_not_the_password(
    api_client: TestClient, db_session: Session
) -> None:
    api_client.post(REGISTER, json={"email": EMAIL, "password": PASSWORD})

    (account,) = accounts(db_session, EMAIL)
    assert account.password_hash.startswith("$argon2id$")
    assert PASSWORD not in account.password_hash
    assert verify_password(account.password_hash, PASSWORD)


def test_register_response_contains_no_password_or_hash(
    api_client: TestClient, db_session: Session
) -> None:
    response = api_client.post(REGISTER, json={"email": EMAIL, "password": PASSWORD})

    (account,) = accounts(db_session, EMAIL)
    assert PASSWORD not in response.text
    assert account.password_hash not in response.text
