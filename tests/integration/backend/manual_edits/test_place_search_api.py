"""The place search of a manual edit, `GET /api/v1/places/search` (WBS-7.1, #73; FR-52, FR-65).

By name (`q`, the shared lookup of #70) or by main category, active places only, without the
places already in the route: they are left out before the limit, so they never take a result's
place (`@SC-03`). A removed place is not in the route and can be found again (BR-06). The token
and the route's owner: test_edit_access.py.
"""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy.orm import Session
from tests.integration.backend.manual_edits.edit_data import PLACES, add_filler, ok, search_places

from app.candidates import resolve_district
from app.models import Route

pytestmark = pytest.mark.integration


def names(response: Response) -> list[str]:
    return [place["name"] for place in ok(response)["places"]]


def test_a_search_without_turkish_letters_finds_the_place(
    api_client: TestClient, route: Route, places: dict[str, int], as_elena: dict[str, str]
) -> None:
    mosque = PLACES["suleymaniye_mosque"]

    response = search_places(api_client, as_elena, route_id=str(route.id), q="suleymaniye")

    # Süleymaniye Hamamı matches too, but it is in Elena's route.
    assert ok(response) == {
        "places": [
            {
                "id": places["suleymaniye_mosque"],
                "name": "Süleymaniye Camii",
                "name_en": "Süleymaniye Mosque",
                "district": resolve_district(None, mosque.lat, mosque.lon),
                "category_code": "place_of_worship",
            }
        ]
    }


@pytest.mark.parametrize(
    ("search", "expected"),
    [
        ({"q": "muze"}, ["Sakıp Sabancı Müzesi", "Pera Müzesi"]),
        ({"category": "museum"}, ["Sakıp Sabancı Müzesi", "Pera Müzesi"]),
    ],
)
def test_a_place_of_the_route_never_takes_a_results_place(
    api_client: TestClient,
    route: Route,
    places: dict[str, int],
    as_elena: dict[str, str],
    search: dict[str, str],
    expected: list[str],
) -> None:
    """The Archaeology Museums would be the top match; the next place below the limit appears."""
    response = search_places(api_client, as_elena, route_id=str(route.id), limit=2, **search)

    assert names(response) == expected


@pytest.mark.parametrize(
    ("q", "expected"), [("sakip-sabanci", ["Sakıp Sabancı Müzesi"]), (" .-, ", [])]
)
def test_a_name_search_ignores_punctuation(
    api_client: TestClient,
    route: Route,
    places: dict[str, int],
    as_elena: dict[str, str],
    q: str,
    expected: list[str],
) -> None:
    """Q-71 (b): `q` is folded like the stored names; punctuation alone finds nothing."""
    response = search_places(api_client, as_elena, route_id=str(route.id), q=q)

    assert names(response) == expected


def test_a_removed_place_can_be_found_again(
    api_client: TestClient, route: Route, places: dict[str, int], as_elena: dict[str, str]
) -> None:
    response = search_places(api_client, as_elena, route_id=str(route.id), q="kapalicarsi")

    assert names(response) == ["Kapalıçarşı"]


def test_a_category_search_matches_the_main_category_most_popular_first(
    api_client: TestClient, route: Route, places: dict[str, int], as_elena: dict[str, str]
) -> None:
    """Sabancı was inserted last but is the most popular; Pera and İstanbul Modern are equally
    popular, so the lower id comes first. Left out: the Archaeology Museums (in the route),
    Rahmi M. Koç (inactive) and Dolmabahçe, whose main category is palace."""
    response = search_places(api_client, as_elena, route_id=str(route.id), category="museum")

    assert names(response) == ["Sakıp Sabancı Müzesi", "Pera Müzesi", "İstanbul Modern"]
    assert {place["category_code"] for place in ok(response)["places"]} == {"museum"}


def test_an_inactive_place_is_never_found(
    api_client: TestClient, route: Route, places: dict[str, int], as_elena: dict[str, str]
) -> None:
    response = search_places(api_client, as_elena, route_id=str(route.id), q="rahmi")

    assert names(response) == []


def test_no_match_gives_an_empty_list(
    api_client: TestClient, route: Route, places: dict[str, int], as_elena: dict[str, str]
) -> None:
    response = search_places(api_client, as_elena, route_id=str(route.id), q="xyzzy")

    assert ok(response) == {"places": []}


def test_ten_places_by_default_and_at_most_twenty(
    api_client: TestClient,
    db_session: Session,
    route: Route,
    places: dict[str, int],
    as_elena: dict[str, str],
) -> None:
    """By name and by category; the shared name lookup's own default (5) is not the API's."""
    for number in range(1, 22):  # "Tarihi Yer 1" to "Tarihi Yer 21", museums outside the route
        add_filler(db_session, number, category="museum")
    route_id = str(route.id)

    for search in ({"q": "tarihi"}, {"category": "museum"}):
        default = search_places(api_client, as_elena, route_id=route_id, **search)
        fewer = search_places(api_client, as_elena, route_id=route_id, limit=19, **search)
        most = search_places(api_client, as_elena, route_id=route_id, limit=20, **search)

        assert len(names(default)) == 10, search
        assert len(names(fewer)) == 19, search
        assert len(names(most)) == 20, search


@pytest.mark.parametrize(
    ("params", "field"),
    [
        ({"q": "muze", "category": "museum"}, None),
        ({}, None),
        ({"category": "zoo"}, "category"),
        ({"q": "muze", "limit": 0}, "limit"),
        ({"q": "muze", "limit": 21}, "limit"),
        ({"q": "muze", "limit": "ten"}, "limit"),
    ],
    ids=["q and category", "neither", "unknown category", "limit 0", "limit 21", "limit ten"],
)
def test_an_invalid_search_gets_422_on_the_query(
    api_client: TestClient,
    route: Route,
    places: dict[str, int],
    as_elena: dict[str, str],
    params: dict[str, Any],
    field: str | None,
) -> None:
    """Exactly one of `q` and `category`; which of them is named is the endpoint's choice."""
    response = search_places(api_client, as_elena, route_id=str(route.id), **params)

    assert response.status_code == 422, response.text
    detail = response.json()["detail"]
    locs = [error["loc"] for error in detail]
    assert locs, "the 422 names a field"
    assert all(len(loc) == 2 and loc[0] == "query" for loc in locs), locs
    assert all(set(error) == {"type", "loc", "msg"} for error in detail), detail  # no value echoed
    if field is not None:
        assert ["query", field] in locs
    else:
        assert [error["type"] for error in detail] == ["one_search"]


def test_a_route_id_that_is_not_a_uuid_gets_422(
    api_client: TestClient, places: dict[str, int], as_elena: dict[str, str]
) -> None:
    response = search_places(api_client, as_elena, route_id="not-a-uuid", q="muze")

    assert response.status_code == 422, response.text
    assert ["query", "route_id"] in [error["loc"] for error in response.json()["detail"]]


def test_a_search_without_a_route_leaves_nothing_out(
    api_client: TestClient, route: Route, places: dict[str, int], as_elena: dict[str, str]
) -> None:
    """The trip form searches before there is a route (CR-19, #274), so a place of a saved route
    is found too, by name and by category; an inactive place still is not (FR-65)."""
    by_name = names(search_places(api_client, as_elena, q="suleymaniye"))
    museums = names(search_places(api_client, as_elena, category="museum"))

    assert sorted(by_name) == ["Süleymaniye Camii", "Süleymaniye Hamamı"]
    assert len(museums) == 4
    assert names(search_places(api_client, as_elena, q="rahmi")) == []


def test_a_search_without_a_route_needs_a_login_and_one_filter(
    api_client: TestClient, places: dict[str, int], as_elena: dict[str, str]
) -> None:
    assert search_places(api_client, None, q="muze").status_code == 401
    assert search_places(api_client, as_elena).status_code == 422


def test_an_area_gives_matching_names_first_and_then_its_places(
    api_client: TestClient, route: Route, places: dict[str, int], as_elena: dict[str, str]
) -> None:
    """CR-24: "Galata" is in the name of the tower and a neighbourhood of Beyoğlu; every place
    comes once, and the limit counts them together."""
    found = names(search_places(api_client, as_elena, q="galata"))
    one = names(search_places(api_client, as_elena, q="galata", limit=1))

    assert found[0] == "Galata Kulesi"
    assert "Pera Müzesi" in found
    assert len(found) == len(set(found))
    assert one == ["Galata Kulesi"]


def test_an_area_search_leaves_out_the_routes_places_and_inactive_ones(
    api_client: TestClient, route: Route, places: dict[str, int], as_elena: dict[str, str]
) -> None:
    """CR-24, FR-65: Galata Kulesi is in Elena's route."""
    in_route = names(search_places(api_client, as_elena, route_id=str(route.id), q="Beyoğlu"))
    new_trip = names(search_places(api_client, as_elena, q="Beyoğlu", limit=20))

    assert "Pera Müzesi" in in_route
    assert "Galata Kulesi" not in in_route
    assert "Galata Kulesi" in new_trip
    assert not any("Rahmi" in name for name in new_trip)
