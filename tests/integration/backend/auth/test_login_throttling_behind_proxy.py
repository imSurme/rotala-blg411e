"""Login throttling behind a proxy (WBS-10.4; NFR-11, Q-50, #47).

On Render every request reaches the API from the proxy's address, so all clients share it. With
`CLIENT_IP_HEADER` set, the throttle counts per account and real client again: NFR-11's test (the
11th attempt from another address is not blocked) holds, and a forged `X-Forwarded-For` changes
nothing. Here every request comes from the test client's one address, like behind the proxy.
"""

import secrets
from typing import Any

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.integration

LOGIN = "/api/v1/auth/login"
EMAIL = "elena@example.com"
PASSWORD = "correct horse battery"  # noqa: S105 - test credential
WRONG = "wrong password 123"
HEADER = "CF-Connecting-IP"
CLIENT_A = "198.51.100.23"
CLIENT_B = "203.0.113.9"


@pytest.fixture
def api_settings() -> Any:
    """Test settings with the client address taken from the proxy's header."""
    from app.core.config import Settings

    secret = secrets.token_urlsafe(48)  # generated per test, never in the code (NFR-13)
    return Settings(_env_file=None, jwt_secret_key=secret, client_ip_header=HEADER)


def login(client: TestClient, password: str, headers: dict[str, str]) -> int:
    response = client.post(LOGIN, json={"email": EMAIL, "password": password}, headers=headers)
    return response.status_code


def block_client_a(client: TestClient) -> None:
    for _ in range(10):
        assert login(client, WRONG, {HEADER: CLIENT_A}) == 401


def test_ten_failures_block_only_that_client(api_client: TestClient, make_user: Any) -> None:
    make_user(EMAIL, PASSWORD)
    block_client_a(api_client)

    assert login(api_client, WRONG, {HEADER: CLIENT_A}) == 429
    assert login(api_client, PASSWORD, {HEADER: CLIENT_B}) == 200


def test_a_forged_x_forwarded_for_does_not_lift_the_block(
    api_client: TestClient, make_user: Any
) -> None:
    make_user(EMAIL, PASSWORD)
    block_client_a(api_client)

    forged = {HEADER: CLIENT_A, "X-Forwarded-For": "192.0.2.1"}

    assert login(api_client, PASSWORD, forged) == 429
