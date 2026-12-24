"""POST /api/v1/account/password on a real database (CR-19; NFR-07 to NFR-09, NFR-11)."""

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

pytestmark = pytest.mark.integration

CHANGE = "/api/v1/account/password"
LOGIN = "/api/v1/auth/login"
ME = "/api/v1/_test/me"
EMAIL = "elena@example.com"
OLD = "correct horse battery"
NEW = "staple tram ferry 9"
WRONG = "wrong password 123"


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def log_in(client: TestClient, password: str) -> Any:
    return client.post(LOGIN, json={"email": EMAIL, "password": password})


def change(client: TestClient, token: str, current: str, new: str) -> Any:
    return client.post(
        CHANGE, json={"current_password": current, "new_password": new}, headers=bearer(token)
    )


def test_a_change_logs_out_every_other_device(
    api_client: TestClient, make_user: Callable[..., Any]
) -> None:
    make_user(EMAIL, OLD)
    phone = log_in(api_client, OLD).json()["access_token"]
    laptop = log_in(api_client, OLD).json()["access_token"]

    response = change(api_client, laptop, OLD, NEW)

    assert response.status_code == 200
    fresh = response.json()["access_token"]
    assert response.json()["expires_in"] == 3600
    assert api_client.get(ME, headers=bearer(fresh)).status_code == 200
    for old_token in (phone, laptop):
        assert api_client.get(ME, headers=bearer(old_token)).status_code == 401
    assert log_in(api_client, OLD).status_code == 401
    again = log_in(api_client, NEW)
    assert again.status_code == 200
    assert api_client.get(ME, headers=bearer(again.json()["access_token"])).status_code == 200


def test_a_second_change_ends_the_token_of_the_first(
    api_client: TestClient, make_user: Callable[..., Any]
) -> None:
    make_user(EMAIL, OLD)
    first = change(api_client, log_in(api_client, OLD).json()["access_token"], OLD, NEW)
    token = first.json()["access_token"]

    assert change(api_client, token, NEW, OLD).status_code == 200
    assert api_client.get(ME, headers=bearer(token)).status_code == 401


def test_a_wrong_current_password_changes_nothing(
    api_client: TestClient, make_user: Callable[..., Any]
) -> None:
    make_user(EMAIL, OLD)
    token = log_in(api_client, OLD).json()["access_token"]

    response = change(api_client, token, WRONG, NEW)

    assert response.status_code == 422
    [error] = response.json()["detail"]
    assert (error["type"], error["loc"]) == ("password_incorrect", ["body", "current_password"])
    assert WRONG not in response.text
    assert api_client.get(ME, headers=bearer(token)).status_code == 200
    assert log_in(api_client, OLD).status_code == 200


@pytest.mark.parametrize(
    ("new", "problem"),
    [
        ("short12", "string_too_short"),
        ("x" * 129, "string_too_long"),
        ("password123", "password_too_common"),
    ],
)
def test_the_new_password_follows_the_registration_rules(
    api_client: TestClient, make_user: Callable[..., Any], new: str, problem: str
) -> None:
    make_user(EMAIL, OLD)
    token = log_in(api_client, OLD).json()["access_token"]

    response = change(api_client, token, OLD, new)

    assert response.status_code == 422
    [error] = response.json()["detail"]
    assert (error["type"], error["loc"]) == (problem, ["body", "new_password"])
    assert new not in response.text
    assert log_in(api_client, OLD).status_code == 200


def test_guessing_is_blocked_with_the_login_and_the_deletion(
    api_client: TestClient, make_user: Callable[..., Any]
) -> None:
    make_user(EMAIL, OLD)
    token = log_in(api_client, OLD).json()["access_token"]
    for _ in range(10):
        assert change(api_client, token, WRONG, NEW).status_code == 422

    blocked = change(api_client, token, OLD, NEW)

    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers
    assert log_in(api_client, OLD).status_code == 429


def test_the_new_password_is_stored_as_a_hash_only(
    api_client: TestClient, db_session: Session, make_user: Callable[..., Any]
) -> None:
    user = make_user(EMAIL, OLD)
    before = user.password_hash
    change(api_client, log_in(api_client, OLD).json()["access_token"], OLD, NEW)

    db_session.refresh(user)
    assert user.password_hash.startswith("$argon2id$")
    assert user.password_hash != before
    assert NEW not in user.password_hash
