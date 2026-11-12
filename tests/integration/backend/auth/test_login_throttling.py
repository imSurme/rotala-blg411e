"""Login throttling through the API (WBS-2.2; NFR-11, FR-12, UC-02 A2)."""

import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.integration

LOGIN = "/api/v1/auth/login"
EMAIL = "elena@example.com"
PASSWORD = "correct horse battery"  # noqa: S105 - test credential
WRONG = "wrong password 123"
TOO_MANY = {"detail": "Too many failed logins. Try again in 15 minutes."}


def fail(client: TestClient, email: str = EMAIL, times: int = 10) -> None:
    for _ in range(times):
        assert client.post(LOGIN, json={"email": email, "password": WRONG}).status_code == 401


def test_the_eleventh_attempt_gets_429_with_retry_after(
    api_client: TestClient, make_user: Any
) -> None:
    make_user(EMAIL, PASSWORD)
    fail(api_client)

    response = api_client.post(LOGIN, json={"email": EMAIL, "password": WRONG})

    assert (response.status_code, response.json()) == (429, TOO_MANY)
    assert response.headers["retry-after"] == "900"


def test_the_correct_password_during_a_block_also_gets_429(
    api_client: TestClient, make_user: Any
) -> None:
    make_user(EMAIL, PASSWORD)
    fail(api_client)

    response = api_client.post(LOGIN, json={"email": EMAIL, "password": PASSWORD})

    assert response.status_code == 429


def test_an_unknown_email_is_throttled_the_same_way(api_client: TestClient) -> None:
    # Otherwise only addresses with an account would ever get 429 (FR-12).
    fail(api_client, email="nobody@example.com")

    response = api_client.post(LOGIN, json={"email": "nobody@example.com", "password": WRONG})

    assert (response.status_code, response.json()) == (429, TOO_MANY)


def test_another_ip_address_is_not_blocked(
    api_client: TestClient, client_from: Callable[[str], TestClient], make_user: Any
) -> None:
    make_user(EMAIL, PASSWORD)
    fail(api_client)

    response = client_from("198.51.100.9").post(LOGIN, json={"email": EMAIL, "password": PASSWORD})

    assert response.status_code == 200


def test_parallel_attempts_cannot_pass_the_check_together(
    api_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The password check takes long enough that all requests overlap; no database query runs.
    def slow_wrong_password(db: Any, email: str, password: str) -> None:
        time.sleep(0.3)

    monkeypatch.setattr("app.api.routes.auth.authenticate", slow_wrong_password)
    body = {"email": EMAIL, "password": WRONG}

    with ThreadPoolExecutor(max_workers=20) as pool:
        codes = list(pool.map(lambda _: api_client.post(LOGIN, json=body).status_code, range(20)))

    assert sorted(codes) == [401] * 10 + [429] * 10


def test_a_successful_login_clears_the_count(api_client: TestClient, make_user: Any) -> None:
    make_user(EMAIL, PASSWORD)
    fail(api_client, times=9)
    assert api_client.post(LOGIN, json={"email": EMAIL, "password": PASSWORD}).status_code == 200

    fail(api_client, times=9)

    assert api_client.post(LOGIN, json={"email": EMAIL, "password": PASSWORD}).status_code == 200
