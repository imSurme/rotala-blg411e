"""Acceptance tests: the @SC-07 scenarios of tests/acceptance/features/administration.feature.

Covered here (WBS-2.2, #23 PR C; WBS-9.1, #72; WBS-7.1, #73): FR-16, FR-65, FR-60, FR-52 and,
from CR-01 (#61), FR-06. Completed later: in "A deactivated place is no longer planned and is
flagged in saved routes", the sentence "This place is currently not available" is the page's text
for the `PLACE_INACTIVE` warning (WBS-8.1, WBS-9.2); the API step is tested here.
"""

from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session
from tests.integration.backend.saved_routes.route_data import LUNCH, store_route, visit

from app.candidates import select_candidates
from app.schemas.candidate import CandidateQueryParams
from data.scripts.load_places import format_load_report, load_places_to_db

pytestmark = pytest.mark.integration

PLACES = "/api/v1/admin/places"
ROUTES = "/api/v1/routes"
SEARCH = "/api/v1/places/search"


def add_museum(db_session: Session, name: str, osm_id: int) -> int:
    return db_session.scalar(
        text(
            "INSERT INTO places (osm_type, osm_id, name, category_code, location,"
            " popularity_score, hours_status, fee_status)"
            " VALUES ('node', :osm_id, :name, 'museum', 'SRID=4326;POINT(28.98 41.01)',"
            " 0.9, 'default', 'unknown') RETURNING id"
        ),
        {"osm_id": osm_id, "name": name},
    )


def candidate_ids(db_session: Session) -> list[int]:
    params = CandidateQueryParams(interests=["museum"], eur_try_rate="50")
    return [candidate.id for candidate in select_candidates(db_session, params)]


def found_ids(api_client: TestClient, token: str, route_id: Any, **search: str) -> list[int]:
    """The places the manual-edit search finds for `route_id`, by name (`q`) or `category`."""
    response = api_client.get(
        SEARCH,
        params={"route_id": str(route_id), **search},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    return [place["id"] for place in response.json()["places"]]


def test_SC07_a_deactivated_place_is_no_longer_planned(
    api_client: TestClient,
    db_session: Session,
    make_user: Any,
    issue_token: Any,
    set_clock: Any,
) -> None:
    museum_b = add_museum(db_session, "Museum B", 1)
    other = add_museum(db_session, "Museum C", 2)
    assert museum_b in candidate_ids(db_session)

    # Given Zeynep is logged in as an administrator
    zeynep = make_user("zeynep@example.com", role="admin")
    # And Elena's saved route contains "Museum B" (her second visit of day 1)
    elena = make_user("elena@example.com")
    route = store_route(
        db_session, elena, [[visit(other), visit(museum_b), LUNCH]], title="Old city"
    )
    # The search leaves out the places already in the route, so it is run from a draft of hers
    # without "Museum B"; before the deactivation it finds the place by name and by category.
    draft = store_route(db_session, elena, [[visit(other), LUNCH]])
    elena_token = issue_token(elena.id)
    assert museum_b in found_ids(api_client, elena_token, draft.id, q="Museum B")
    assert museum_b in found_ids(api_client, elena_token, draft.id, category="museum")

    # When Zeynep deactivates "Museum B" through the API
    set_clock(datetime(2026, 12, 1, 6, 30, tzinfo=UTC))
    response = api_client.patch(
        f"{PLACES}/{museum_b}",
        json={"is_active": False},
        headers={"Authorization": f"Bearer {issue_token(zeynep.id)}"},
    )
    assert response.status_code == 200

    # Then "Museum B" is not selected as a candidate for new routes
    candidates = candidate_ids(db_session)
    assert museum_b not in candidates
    assert other in candidates
    # And the place search does not find "Museum B", by name or by category
    assert museum_b not in found_ids(api_client, elena_token, draft.id, q="Museum B")
    assert museum_b not in found_ids(api_client, elena_token, draft.id, category="museum")
    # And Elena's saved route shows "This place is currently not available" at "Museum B":
    # the API flags that visit; the page turns the code into the sentence (WBS-9.2).
    opened = api_client.get(
        f"{ROUTES}/{route.id}", headers={"Authorization": f"Bearer {elena_token}"}
    ).json()
    assert opened["route"]["warnings"] == [{"code": "PLACE_INACTIVE", "day": 1, "position": 2}]
    assert opened["places"][str(museum_b)]["is_active"] is False
    # The visit stays in her route: the place is deactivated, never deleted.
    assert [stop["place_id"] for stop in opened["route"]["days"][0]["stops"]] == [
        other,
        museum_b,
        None,
    ]


def test_SC07_a_traveler_cannot_use_administrator_operations(
    api_client: TestClient, db_session: Session, make_user: Any, issue_token: Any
) -> None:
    museum = add_museum(db_session, "Museum B", 1)

    # Given Caner is logged in as a traveler
    caner = make_user("caner@example.com")
    headers = {"Authorization": f"Bearer {issue_token(caner.id)}"}

    # When he tries to deactivate a place
    response = api_client.patch(f"{PLACES}/{museum}", json={"is_active": False}, headers=headers)

    # Then the request is refused (HTTP 403)
    assert response.status_code == 403
    # and the place is unchanged
    assert (
        db_session.scalar(text("SELECT is_active FROM places WHERE id = :id"), {"id": museum})
        is True
    )
    # The other administrator operations refuse him too (FR-16).
    assert (
        api_client.get(PLACES, params={"deactivated": "true"}, headers=headers).status_code == 403
    )
    usage = api_client.get(
        "/api/v1/admin/llm-usage",
        params={"from": "2026-12-01", "to": "2026-12-01"},
        headers=headers,
    )
    assert usage.status_code == 403


def place_data() -> list[dict[str, Any]]:
    """The cleaned place data as the loader reads it; it lists both museums as open."""
    return [
        {
            "osm_type": "node",
            "osm_id": osm_id,
            "name": name,
            "category_code": "museum",
            "lat": 41.01,
            "lon": 28.98,
            "is_active": True,
        }
        for osm_id, name in ((1, "Museum B"), (2, "Museum C"))
    ]


def test_SC07_a_later_data_load_keeps_a_deactivated_place_inactive(
    api_client: TestClient, db_session: Session, make_user: Any, issue_token: Any
) -> None:
    load_places_to_db(place_data(), db_session)
    museum_b = db_session.scalar(
        text("SELECT id FROM places WHERE osm_type = 'node' AND osm_id = 1")
    )

    # Given Zeynep deactivated "Museum B" through the API
    zeynep = make_user("zeynep@example.com", role="admin")
    response = api_client.patch(
        f"{PLACES}/{museum_b}",
        json={"is_active": False},
        headers={"Authorization": f"Bearer {issue_token(zeynep.id)}"},
    )
    assert response.status_code == 200
    # And the place data still lists "Museum B" as open
    data = place_data()
    assert data[0]["name"] == "Museum B"
    assert data[0]["is_active"] is True

    # When the data maintainer loads the place data again
    report = load_places_to_db(data, db_session)

    # Then "Museum B" is still inactive
    assert (
        db_session.scalar(text("SELECT is_active FROM places WHERE id = :id"), {"id": museum_b})
        is False
    )
    # And the load report counts one place kept inactive for an administrator
    assert report["places_kept_inactive_by_admin"] == 1
    assert "kept 1 places inactive for an administrator" in format_load_report(report)
