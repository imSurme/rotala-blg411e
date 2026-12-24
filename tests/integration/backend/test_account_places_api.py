"""The places of the traveler's saved routes, for the map of the account page (CR-19)."""

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from tests.integration.backend.saved_routes.route_data import LUNCH, add_place, store_route, visit

pytestmark = pytest.mark.integration

PLACES = "/api/v1/account/places"
KADIKOY = {"lat": 40.9901, "lon": 29.0250}
FATIH = {"lat": 41.0086, "lon": 28.9802}


@pytest.fixture
def places_of(
    api_client: TestClient, issue_token: Callable[..., str]
) -> Callable[[Any], dict[str, Any]]:
    def read(user: Any) -> dict[str, Any]:
        response = api_client.get(
            PLACES, headers={"Authorization": f"Bearer {issue_token(user.id)}"}
        )
        assert response.status_code == 200, response.text
        return response.json()

    return read


def test_each_place_of_the_saved_routes_is_listed_once(
    db_session: Session,
    make_user: Callable[..., Any],
    places_of: Callable[[Any], dict[str, Any]],
) -> None:
    user = make_user("elena@example.com")
    mosque = add_place(db_session, "Sultanahmet Camii", name_en="Blue Mosque", **FATIH)
    market = add_place(db_session, "Kadıköy Çarşısı", category="market", **KADIKOY)
    closed = add_place(db_session, "Kapanan Müze", active=False, **FATIH)
    store_route(db_session, user, [[visit(mosque), LUNCH], [visit(market)]], title="First")
    store_route(db_session, user, [[visit(mosque), visit(closed)]], title="Second")

    body = places_of(user)

    assert body["district_count"] == 2
    assert body["places"] == [
        {
            "place_id": place_id,
            "name": name,
            "name_en": name_en,
            "district": district,
            "lat": pytest.approx(point["lat"]),
            "lon": pytest.approx(point["lon"]),
        }
        for place_id, name, name_en, district, point in [
            (mosque, "Sultanahmet Camii", "Blue Mosque", "Fatih", FATIH),
            (market, "Kadıköy Çarşısı", None, "Kadıköy", KADIKOY),
            (closed, "Kapanan Müze", None, "Fatih", FATIH),
        ]
    ]


def test_drafts_and_other_travelers_routes_are_left_out(
    db_session: Session,
    make_user: Callable[..., Any],
    places_of: Callable[[Any], dict[str, Any]],
) -> None:
    elena, caner = make_user("elena@example.com"), make_user("caner@example.com")
    place = add_place(db_session, "Galata Kulesi")
    store_route(db_session, elena, [[visit(place)]])
    store_route(db_session, caner, [[visit(place)]], title="Caner's trip")

    assert places_of(elena) == {"places": [], "district_count": 0}
    assert len(places_of(caner)["places"]) == 1
