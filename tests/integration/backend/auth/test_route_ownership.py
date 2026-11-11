"""The ownership lookup, through a test-only endpoint (WBS-2.2; FR-15).

Every route endpoint of WBS-4.4, 6.2, 7.1 and 9.1 uses this lookup and adds its own
two-traveler test.
"""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.integration

ROUTE_NOT_FOUND = {"detail": "Route not found"}


def url(route_id: uuid.UUID) -> str:
    return f"/api/v1/_test/routes/{route_id}"


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def elenas_route(make_user: Any, make_route: Any) -> Any:
    return make_route(make_user("elena@example.com"), title="Cultural Istanbul")


def test_owner_gets_the_route(api_client: TestClient, elenas_route: Any, issue_token: Any) -> None:
    response = api_client.get(
        url(elenas_route.id), headers=bearer(issue_token(elenas_route.user_id))
    )

    assert response.status_code == 200
    assert response.json() == {"id": str(elenas_route.id)}


def test_another_traveler_gets_404(
    api_client: TestClient, elenas_route: Any, make_user: Any, issue_token: Any
) -> None:
    caner = make_user("caner@example.com")

    response = api_client.get(url(elenas_route.id), headers=bearer(issue_token(caner.id)))

    assert (response.status_code, response.json()) == (404, ROUTE_NOT_FOUND)


def test_an_administrator_gets_404_for_another_users_route(
    api_client: TestClient, elenas_route: Any, make_user: Any, issue_token: Any
) -> None:
    zeynep = make_user("zeynep@example.com", role="admin")

    response = api_client.get(url(elenas_route.id), headers=bearer(issue_token(zeynep.id)))

    assert (response.status_code, response.json()) == (404, ROUTE_NOT_FOUND)


def test_an_unknown_route_gets_the_same_404(
    api_client: TestClient, make_user: Any, issue_token: Any
) -> None:
    caner = make_user("caner@example.com")

    response = api_client.get(url(uuid.uuid4()), headers=bearer(issue_token(caner.id)))

    assert (response.status_code, response.json()) == (404, ROUTE_NOT_FOUND)


def test_the_route_lookup_needs_a_token(api_client: TestClient, elenas_route: Any) -> None:
    assert api_client.get(url(elenas_route.id)).status_code == 401
