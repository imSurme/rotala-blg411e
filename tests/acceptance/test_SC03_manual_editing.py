"""Acceptance tests: the @SC-03 scenarios of tests/acceptance/features/manual_editing.feature.

Covered here (WBS-7.1, #73): the API steps of moving a visit, the place search and removing the
last visit of a day. Completed elsewhere:
- "A place added by hand stays after a text edit": the text edit is WBS-6.2, which proves that a
  later text edit keeps added places; this issue stores them in `constraints` (test_add_visit_api).
- "The remove control of the last visit of a day is disabled": a page step (WBS-7.2); the API
  side is the last scenario here.

Elena's 3-day draft, its places and the fake routing service (no network) are those of
tests/integration/backend/manual_edits/edit_data.py.
"""

from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from tests.integration.backend.manual_edits.edit_data import (
    FakeOrs,
    add_places,
    bearer,
    move_visit,
    ok,
    ors_client,
    remove_visit,
    search_places,
    stop_of,
    store_elena_route,
    visits,
    warnings_by_place,
)

from app.models import Route

pytestmark = pytest.mark.integration

LOGIN = "/api/v1/auth/login"
ROUTES = "/api/v1/routes"
ELENA = {"email": "elena@example.com", "password": "correct horse battery"}


@pytest.fixture
def client(api_app: Any) -> Iterator[TestClient]:
    from app.api.deps import get_ors_client

    api_app.dependency_overrides[get_ors_client] = lambda: ors_client(FakeOrs())
    with TestClient(api_app) as test_client:
        yield test_client


@pytest.fixture
def places(db_session: Session) -> dict[str, int]:
    return add_places(db_session)


@pytest.fixture
def her_route(db_session: Session, make_user: Callable[..., Any], places: dict[str, int]) -> Route:
    """Background: Elena owns a 3-day draft route."""
    return store_elena_route(db_session, make_user(**ELENA), places)


def log_in(client: TestClient) -> dict[str, str]:
    """Background: Elena is logged in."""
    response = client.post(LOGIN, json=ELENA)
    assert response.status_code == 200
    return bearer(response.json()["access_token"])


def test_SC03_moving_a_visit_up_keeps_the_travelers_order(
    client: TestClient, her_route: Route, places: dict[str, int]
) -> None:
    headers = log_in(client)
    museums, bazaar = places["archaeology"], places["spice_bazaar"]
    # Given day 2 of her route has "Archaeology Museums" as its first visit and "Spice Bazaar" as
    # its second
    opened = ok(client.get(f"{ROUTES}/{her_route.id}", headers=headers))
    assert visits(opened)[1] == [museums, bazaar]

    # When she moves "Spice Bazaar" up
    body = ok(move_visit(client, her_route.id, bazaar, "up", opened["version"], headers))

    # Then "Spice Bazaar" is the first visit of day 2 and "Archaeology Museums" the second
    assert visits(body)[1] == [bazaar, museums]
    # And the arrival times are recalculated for the new order: the bazaar opens the day at 09:00
    # and stays 90 minutes; the walk to the museums takes 11 minutes
    assert stop_of(body, bazaar)[1]["arrival_minute"] == 540
    assert stop_of(body, museums)[1]["arrival_minute"] == 641
    # And a visit that is now outside its opening hours keeps its position and shows a warning
    day, museums_stop = stop_of(body, museums)
    assert (day, museums_stop["position"]) == (2, 2)
    assert "PLACE_CLOSED" in warnings_by_place(body)[museums]


def test_SC03_a_search_without_turkish_letters_finds_a_place(
    api_client: TestClient, her_route: Route, places: dict[str, int]
) -> None:
    headers = log_in(api_client)

    # When she searches for "suleymaniye"
    found = ok(search_places(api_client, headers, route_id=str(her_route.id), q="suleymaniye"))

    names = [place["name"] for place in found["places"]]
    # Then the results include "Süleymaniye Camii"
    assert "Süleymaniye Camii" in names
    # And places already in her route are not offered: the hammam on day 1 matches too
    assert "Süleymaniye Hamamı" not in names
    assert {place["id"] for place in found["places"]}.isdisjoint(
        place
        for day in visits(ok(api_client.get(f"{ROUTES}/{her_route.id}", headers=headers)))
        for place in day
    )


def test_SC03_the_api_rejects_removing_the_last_visit_of_a_day(
    client: TestClient, her_route: Route, places: dict[str, int]
) -> None:
    headers = log_in(client)
    tower = places["galata"]
    # Given day 3 of her route has one visit
    assert visits(ok(client.get(f"{ROUTES}/{her_route.id}", headers=headers)))[2] == [tower]

    # When a request to remove that visit is sent to the API
    response = remove_visit(client, her_route.id, tower, 1, headers)

    # Then the request is rejected
    assert response.status_code == 422
    assert response.json()["detail"][0]["type"] == "last_visit_of_day"
    # And day 3 still has that visit
    reopened = ok(client.get(f"{ROUTES}/{her_route.id}", headers=headers))
    assert visits(reopened)[2] == [tower]
    assert reopened["version"] == 1
