"""Acceptance test: the @FR-81 scenario of route_view.feature (CR-21, #299).

The button in the list and the pin on the map are tested in visitedPlaces.test.tsx (Vitest).
"""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from tests.integration.backend.saved_routes.route_data import add_place, store_route, visit

pytestmark = pytest.mark.integration


def test_SC04_a_place_marked_as_visited_on_the_phone_is_marked_on_every_device(
    api_client: TestClient,
    db_session: Session,
    make_user: Callable[..., Any],
    issue_token: Callable[..., str],
) -> None:
    # Given Elena's saved route visits "Galata Tower" and "Pera Museum"
    elena = make_user("elena@example.com")
    phone, computer = (
        {"Authorization": f"Bearer {issue_token(elena.id, datetime.now(UTC))}"} for _ in range(2)
    )
    tower = add_place(db_session, "Galata Kulesi", name_en="Galata Tower")
    museum = add_place(db_session, "Pera Müzesi", name_en="Pera Museum")
    route = store_route(db_session, elena, [[visit(tower), visit(museum)]], title="Trip")
    url = f"/api/v1/routes/{route.id}"
    before = api_client.get(url, headers=computer).json()

    # When she marks "Galata Tower" as visited on her phone
    marked = api_client.put(f"{url}/visited/{tower}", headers=phone)
    assert marked.status_code == 200, marked.text
    # And she opens the route on another device
    after = api_client.get(url, headers=computer).json()

    # Then "Galata Tower" is shown as visited and "Pera Museum" is not
    assert after["visited_place_ids"] == [tower]
    # And the times, the costs and the version of the route are the same as before
    assert {**after, "visited_place_ids": []} == before
