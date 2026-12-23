"""Every /api/v1 endpoint needs a login, except a fixed public list (WBS-2.2; FR-14).

The tests read the operations from the app's OpenAPI document, so endpoints added later
(WBS-3.1, 4.4, 6.2, 7.1, 9.1) are checked automatically, without relying on FastAPI's internal
route classes. The public list follows Q-51 (the operations table of Requirements Spec §3.1):
register and log in; reading place reviews joins it when FR-67 is built. Any other change to
PUBLIC_ENDPOINTS needs a change request.
"""

import re
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from app.api.deps import CurrentUser
from app.core.config import Settings
from app.db.session import get_db
from app.main import API_V1_PREFIX, create_app

PUBLIC_ENDPOINTS = {
    ("post", f"{API_V1_PREFIX}/auth/register"),
    ("post", f"{API_V1_PREFIX}/auth/login"),
    ("get", f"{API_V1_PREFIX}/places/{{place_id}}/reviews"),
}
HTTP_METHODS = {"get", "post", "put", "patch", "delete"}
ANY_ID = "00000000-0000-0000-0000-000000000000"


def api_v1_operations(app: FastAPI) -> dict[tuple[str, str], dict[str, Any]]:
    return {
        (method, path): operation
        for path, operations in app.openapi()["paths"].items()
        if path.startswith(API_V1_PREFIX)
        for method, operation in operations.items()
        if method in HTTP_METHODS
    }


def protected(app: FastAPI) -> Iterator[tuple[str, str]]:
    yield from sorted(set(api_v1_operations(app)) - PUBLIC_ENDPOINTS)


def test_public_endpoints_exist_and_need_no_token(app: FastAPI) -> None:
    operations = api_v1_operations(app)

    assert set(operations) >= PUBLIC_ENDPOINTS
    assert all("security" not in operations[endpoint] for endpoint in PUBLIC_ENDPOINTS)


def test_every_other_api_v1_endpoint_declares_the_bearer_token(app: FastAPI) -> None:
    operations = api_v1_operations(app)

    missing = [
        ep for ep in protected(app) if {"HTTPBearer": []} not in operations[ep].get("security", [])
    ]

    assert missing == []


def test_every_other_api_v1_endpoint_answers_401_without_a_token(
    app: FastAPI, client: TestClient
) -> None:
    app.dependency_overrides[get_db] = lambda: None  # the token is checked before any query

    answers = {
        (method, path): client.request(method, re.sub(r"\{[^}]+\}", ANY_ID, path)).status_code
        for method, path in protected(app)
    }

    assert {endpoint: status for endpoint, status in answers.items() if status != 401} == {}


@pytest.mark.parametrize("endpoint", sorted(PUBLIC_ENDPOINTS))
def test_public_endpoints_do_not_answer_401_without_a_token(
    app: FastAPI, client: TestClient, endpoint: tuple[str, str]
) -> None:
    app.dependency_overrides[get_db] = lambda: None
    method, path = endpoint

    assert client.request(method, path, json={}).status_code == 422  # body checked, no 401


def test_the_checks_tell_a_protected_from_an_unprotected_endpoint(settings: Settings) -> None:
    # Guards the guard: with no protected endpoint in PR A, the checks above pass trivially.
    router = APIRouter(prefix="/_test")

    @router.get("/open")
    def open_endpoint() -> dict[str, str]:
        return {}

    @router.get("/closed/{item_id}")
    def closed_endpoint(item_id: str, user: CurrentUser) -> dict[str, str]:
        return {}

    app = create_app(settings)
    app.include_router(router, prefix=API_V1_PREFIX)
    app.dependency_overrides[get_db] = lambda: None
    operations = api_v1_operations(app)
    open_ep = ("get", f"{API_V1_PREFIX}/_test/open")
    closed_ep = ("get", f"{API_V1_PREFIX}/_test/closed/{{item_id}}")

    assert {open_ep, closed_ep} <= set(protected(app))
    assert "security" not in operations[open_ep]
    assert operations[closed_ep]["security"] == [{"HTTPBearer": []}]
    with TestClient(app) as client:
        assert client.get(f"{API_V1_PREFIX}/_test/open").status_code == 200
        assert client.get(f"{API_V1_PREFIX}/_test/closed/{ANY_ID}").status_code == 401
