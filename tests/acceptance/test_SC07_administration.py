"""Acceptance tests: the @SC-07 scenarios of tests/acceptance/features/administration.feature.

Covered here (WBS-2.2, #23 PR C): FR-16 and FR-65. Completed later:
- "A deactivated place is no longer planned and is flagged in saved routes": the deactivation
  and the candidate step are tested here (candidate selection, WBS-4.2). "The place search does
  not find it" needs the place search (WBS-7.1), and the warning in Elena's saved route needs
  the saved routes (WBS-9.1); until then her route is inserted directly.
"""

from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.candidates import select_candidates
from app.schemas.candidate import CandidateQueryParams

pytestmark = pytest.mark.integration

PLACES = "/api/v1/admin/places"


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


def test_SC07_a_deactivated_place_is_no_longer_planned(
    api_client: TestClient,
    db_session: Session,
    make_user: Any,
    make_route: Any,
    issue_token: Any,
    set_clock: Any,
) -> None:
    museum_b = add_museum(db_session, "Museum B", 1)
    other = add_museum(db_session, "Museum C", 2)
    assert museum_b in candidate_ids(db_session)

    # Given Zeynep is logged in as an administrator
    zeynep = make_user("zeynep@example.com", role="admin")
    # And Elena's saved route contains "Museum B" (inserted directly until WBS-9.1)
    elena = make_user("elena@example.com")
    route = make_route(elena, title="Old city")
    db_session.execute(
        text(
            "INSERT INTO route_stops (route_id, day_number, position, kind, place_id)"
            " VALUES (:route, 1, 1, 'visit', :place)"
        ),
        {"route": route.id, "place": museum_b},
    )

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
    # (The place search, WBS-7.1, and the warning in the saved route, WBS-9.1, come later.)
    # Elena's route still points to the place: it is deactivated, never deleted.
    assert (
        db_session.scalar(
            text("SELECT count(*) FROM route_stops WHERE place_id = :place"), {"place": museum_b}
        )
        == 1
    )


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
