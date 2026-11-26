"""Place deactivation by an administrator on PostGIS (WBS-2.2, #23 PR C).

PATCH /api/v1/admin/places/{place_id} and GET /api/v1/admin/places?deactivated=true: FR-65,
FR-16, NFR-04, NFR-12; Q-34 (the mark that keeps a place inactive), Q-48 (the list). The rows sit
in the test's transaction, which is rolled back afterwards.
"""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

pytestmark = pytest.mark.integration

PLACES = "/api/v1/admin/places"
DEC_1_0930_IST = datetime(2026, 12, 1, 6, 30, tzinfo=UTC)  # 09:30 in Istanbul
DEC_2_1015_IST = datetime(2026, 12, 2, 7, 15, tzinfo=UTC)


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def add_place(db_session: Session) -> Callable[..., int]:
    """Insert a place directly, as the loader would, and return its ID."""
    count = 0

    def add(
        name: str,
        *,
        wikidata_id: str | None = None,
        category: str = "museum",
        is_active: bool = True,
        deactivated_by_admin_at: datetime | None = None,
    ) -> int:
        nonlocal count
        count += 1
        return db_session.scalar(
            text(
                "INSERT INTO places (osm_type, osm_id, wikidata_id, name, category_code,"
                " location, is_active, deactivated_by_admin_at) VALUES ('node', :osm_id, :qid,"
                " :name, :category, 'SRID=4326;POINT(28.98 41.01)', :active, :marked)"
                " RETURNING id"
            ),
            {
                "osm_id": 900_000 + count,
                "qid": wikidata_id,
                "name": name,
                "category": category,
                "active": is_active,
                "marked": deactivated_by_admin_at,
            },
        )

    return add


@pytest.fixture
def admin(make_user: Any, issue_token: Any) -> dict[str, str]:
    zeynep = make_user("zeynep@example.com", role="admin")
    return bearer(issue_token(zeynep.id))


@pytest.fixture
def traveler(make_user: Any, issue_token: Any) -> dict[str, str]:
    caner = make_user("caner@example.com")
    return bearer(issue_token(caner.id))


def stored(db_session: Session, place_id: int) -> tuple[bool, datetime | None]:
    row = db_session.execute(
        text("SELECT is_active, deactivated_by_admin_at FROM places WHERE id = :id"),
        {"id": place_id},
    ).one()
    return row.is_active, row.deactivated_by_admin_at


# --- PATCH: deactivate and reactivate (FR-65) ----------------------------------------------


def test_an_administrator_deactivates_a_place(
    api_client: TestClient, admin: dict[str, str], add_place: Any, db_session: Session, set_clock
) -> None:
    museum = add_place("Ayasofya", wikidata_id="Q47476")
    set_clock(DEC_1_0930_IST)

    response = api_client.patch(f"{PLACES}/{museum}", json={"is_active": False}, headers=admin)

    assert response.status_code == 200
    assert response.json() == {
        "id": museum,
        "name": "Ayasofya",
        "is_active": False,
        "deactivated_by_admin_at": "2026-12-01T09:30:00+03:00",
    }
    assert stored(db_session, museum) == (False, DEC_1_0930_IST)


def test_repeating_a_deactivation_changes_nothing(
    api_client: TestClient, admin: dict[str, str], add_place: Any, db_session: Session, set_clock
) -> None:
    museum = add_place("Ayasofya")
    set_clock(DEC_1_0930_IST)
    first = api_client.patch(f"{PLACES}/{museum}", json={"is_active": False}, headers=admin)
    set_clock(DEC_2_1015_IST)

    again = api_client.patch(f"{PLACES}/{museum}", json={"is_active": False}, headers=admin)

    assert again.status_code == 200
    assert again.json() == first.json()  # the mark keeps the first moment
    assert stored(db_session, museum) == (False, DEC_1_0930_IST)


def test_an_administrator_reactivates_a_place(
    api_client: TestClient, admin: dict[str, str], add_place: Any, db_session: Session
) -> None:
    museum = add_place("Ayasofya", is_active=False, deactivated_by_admin_at=DEC_1_0930_IST)

    response = api_client.patch(f"{PLACES}/{museum}", json={"is_active": True}, headers=admin)

    assert response.status_code == 200
    assert response.json() == {
        "id": museum,
        "name": "Ayasofya",
        "is_active": True,
        "deactivated_by_admin_at": None,
    }
    assert stored(db_session, museum) == (True, None)


def test_repeating_a_reactivation_changes_nothing(
    api_client: TestClient, admin: dict[str, str], add_place: Any, db_session: Session
) -> None:
    museum = add_place("Ayasofya")

    response = api_client.patch(f"{PLACES}/{museum}", json={"is_active": True}, headers=admin)

    assert response.status_code == 200
    assert response.json()["is_active"] is True
    assert stored(db_session, museum) == (True, None)


def test_deactivating_a_place_a_data_load_deactivated_marks_it(
    api_client: TestClient, admin: dict[str, str], add_place: Any, db_session: Session, set_clock
) -> None:
    # Inactive because it was missing from a load (FR-06): from now on the administrator's
    # deactivation wins, so the place stays inactive when it comes back (Q-34).
    museum = add_place("Ayasofya", is_active=False)
    set_clock(DEC_1_0930_IST)

    response = api_client.patch(f"{PLACES}/{museum}", json={"is_active": False}, headers=admin)

    assert response.status_code == 200
    assert stored(db_session, museum) == (False, DEC_1_0930_IST)


def test_reactivating_a_place_a_data_load_deactivated(
    api_client: TestClient, admin: dict[str, str], add_place: Any, db_session: Session
) -> None:
    museum = add_place("Ayasofya", is_active=False)

    response = api_client.patch(f"{PLACES}/{museum}", json={"is_active": True}, headers=admin)

    assert response.status_code == 200
    assert stored(db_session, museum) == (True, None)


def test_a_reactivation_that_repeats_an_active_wikidata_id_gets_409(
    api_client: TestClient, admin: dict[str, str], add_place: Any, db_session: Session
) -> None:
    old = add_place(
        "Ayasofya", wikidata_id="Q47476", is_active=False, deactivated_by_admin_at=DEC_1_0930_IST
    )
    add_place("Ayasofya Camii", wikidata_id="Q47476")  # the active place with the same ID
    # The refused change is rolled back; commit the rows first, as the loader would have, so
    # that the rollback does not take them along (the test's transaction still ends rolled back).
    db_session.commit()

    response = api_client.patch(f"{PLACES}/{old}", json={"is_active": True}, headers=admin)

    assert response.status_code == 409
    assert response.json() == {
        "detail": "Another active place has the same Wikidata ID; deactivate it first."
    }
    assert stored(db_session, old) == (False, DEC_1_0930_IST)


def test_an_unknown_place_gets_404(api_client: TestClient, admin: dict[str, str]) -> None:
    response = api_client.patch(f"{PLACES}/987654321", json={"is_active": False}, headers=admin)

    assert response.status_code == 404
    assert response.json() == {"detail": "Place not found"}


@pytest.mark.parametrize(
    ("body", "error_type"),
    [
        ({"is_active": False, "name": "Closed"}, "extra_forbidden"),
        ({}, "missing"),
        ({"is_active": "false"}, "bool_type"),
        ({"is_active": 0}, "bool_type"),
        ({"is_active": None}, "bool_type"),
    ],
    ids=["unknown field", "missing", "string", "number", "null"],
)
def test_an_invalid_body_gets_422_and_changes_nothing(
    api_client: TestClient,
    admin: dict[str, str],
    add_place: Any,
    db_session: Session,
    body: dict[str, Any],
    error_type: str,
) -> None:
    museum = add_place("Ayasofya")

    response = api_client.patch(f"{PLACES}/{museum}", json=body, headers=admin)

    assert response.status_code == 422
    assert [error["type"] for error in response.json()["detail"]] == [error_type]
    assert stored(db_session, museum) == (True, None)


@pytest.mark.parametrize("place_id", ["0", "-1", "9223372036854775808", "abc"])
def test_a_place_id_that_cannot_exist_gets_422(
    api_client: TestClient, admin: dict[str, str], place_id: str
) -> None:
    response = api_client.patch(f"{PLACES}/{place_id}", json={"is_active": False}, headers=admin)

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["path", "place_id"]


# --- Access (FR-16, FR-14) --------------------------------------------------------------------


def test_a_traveler_gets_403_and_the_place_does_not_change(
    api_client: TestClient, traveler: dict[str, str], add_place: Any, db_session: Session
) -> None:
    museum = add_place("Ayasofya")

    response = api_client.patch(f"{PLACES}/{museum}", json={"is_active": False}, headers=traveler)

    assert response.status_code == 403
    assert stored(db_session, museum) == (True, None)


def test_a_request_without_a_token_gets_401(
    api_client: TestClient, add_place: Any, db_session: Session
) -> None:
    museum = add_place("Ayasofya")

    patch = api_client.patch(f"{PLACES}/{museum}", json={"is_active": False})
    listing = api_client.get(PLACES, params={"deactivated": "true"})

    assert patch.status_code == 401
    assert patch.headers["WWW-Authenticate"] == "Bearer"
    assert listing.status_code == 401
    assert stored(db_session, museum) == (True, None)


def test_a_traveler_cannot_list_deactivated_places(
    api_client: TestClient, traveler: dict[str, str]
) -> None:
    response = api_client.get(PLACES, params={"deactivated": "true"}, headers=traveler)

    assert response.status_code == 403


# --- GET: the places an administrator deactivated (Q-48) --------------------------------------


def test_the_list_shows_only_places_an_administrator_deactivated_most_recent_first(
    api_client: TestClient, admin: dict[str, str], add_place: Any
) -> None:
    first = add_place("Ayasofya", is_active=False, deactivated_by_admin_at=DEC_1_0930_IST)
    latest = add_place(
        "Galata Kulesi",
        category="viewpoint",
        is_active=False,
        deactivated_by_admin_at=DEC_2_1015_IST,
    )
    add_place("Duplicate node", is_active=False)  # deactivated by a data load
    add_place("Topkapı Sarayı", category="palace")  # active

    response = api_client.get(PLACES, params={"deactivated": "true"}, headers=admin)

    assert response.status_code == 200
    assert response.json() == [
        {
            "id": latest,
            "name": "Galata Kulesi",
            "category_code": "viewpoint",
            "deactivated_by_admin_at": "2026-12-02T10:15:00+03:00",
        },
        {
            "id": first,
            "name": "Ayasofya",
            "category_code": "museum",
            "deactivated_by_admin_at": "2026-12-01T09:30:00+03:00",
        },
    ]


def test_the_list_is_empty_when_no_place_is_deactivated(
    api_client: TestClient, admin: dict[str, str], add_place: Any
) -> None:
    add_place("Ayasofya")

    response = api_client.get(PLACES, params={"deactivated": "true"}, headers=admin)

    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.parametrize(
    ("params", "error_type"),
    [({}, "missing"), ({"deactivated": "false"}, "value_not_supported")],
    ids=["missing", "false"],
)
def test_the_list_needs_deactivated_true(
    api_client: TestClient, admin: dict[str, str], params: dict[str, str], error_type: str
) -> None:
    response = api_client.get(PLACES, params=params, headers=admin)

    assert response.status_code == 422
    assert [error["type"] for error in response.json()["detail"]] == [error_type]
    assert response.json()["detail"][0]["loc"] == ["query", "deactivated"]
