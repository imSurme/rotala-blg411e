"""The saved-route endpoints with a real login and database (WBS-9.1, #71).

FR-14, FR-15, FR-59 to FR-63 and the warning for a deactivated place (FR-60, FR-65). The draft
cleanup (FR-64) needs committed data and two connections: test_draft_cleanup.py.

The app and the test share one session (`db_session`), so a commit in an endpoint only releases
a savepoint and the database's `now()` is the start of the test's transaction. Routes are
therefore stored with an `updated_at` in the past, so that a change visibly moves it.
"""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session
from tests.integration.backend.saved_routes.route_data import LUNCH, add_place, store_route, visit

from app.saved_routes.service import stored_route

pytestmark = pytest.mark.integration

ROUTES = "/api/v1/routes"
NOT_AUTHENTICATED = {"detail": "Not authenticated"}
ROUTE_NOT_FOUND = {"detail": "Route not found"}
ROUTE_CHANGED = {"detail": "This route was changed elsewhere. Reload to see the latest version."}
THREE_DAYS_AGO = datetime.now(UTC).replace(microsecond=0) - timedelta(days=3)

TOPKAPI_TEXT = "The palace of the Ottoman sultans, with the Harem and the Treasury."
HAGIA_SOPHIA_TEXT = "Free to enter; visits pause at prayer times."


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def route_url(route_id: uuid.UUID) -> str:
    return f"{ROUTES}/{route_id}"


def stored(db: Session, route_id: uuid.UUID) -> Any:
    """The route row as the database has it, past the session's identity map."""
    return db.execute(
        text("SELECT status, title, version, updated_at FROM routes WHERE id = :id"),
        {"id": route_id},
    ).one_or_none()


def count(db: Session, table: str, route_id: uuid.UUID) -> int:
    return db.execute(
        text(f"SELECT count(*) FROM {table} WHERE route_id = :id"),  # noqa: S608 - fixed names
        {"id": route_id},
    ).scalar_one()


def summary(
    route: Any,
    *,
    title: str | None,
    version: int = 1,
    cover_places: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "id": str(route.id),
        "title": title,
        "start_date": "2026-12-26",
        "day_count": route.day_count,
        "updated_at": route.updated_at,
        "version": version,
        "cover_places": cover_places or [],
    }


def listed(response: Any) -> dict[str, list[dict[str, Any]]]:
    """The list response with `updated_at` parsed, so it compares with the stored value."""
    body = response.json()
    for rows in body.values():
        for row in rows:
            row["updated_at"] = datetime.fromisoformat(row["updated_at"])
    return body


def stop_json(position: int, kind: str, **fields: Any) -> dict[str, Any]:
    start = 540 + 60 * (position - 1)
    return {
        "position": position,
        "kind": kind,
        "place_id": None,
        "label": None,
        "arrival_minute": start,
        "departure_minute": start + 45,
        "travel_minutes_from_previous": None,
        "travel_mode": None,
        "cost_try": None,
        "explanation": None,
        "suggestion": None,
        **fields,
    }


@pytest.fixture
def elena(make_user: Callable[..., Any]) -> Any:
    return make_user("elena@example.com")


@pytest.fixture
def as_elena(elena: Any, issue_token: Callable[..., str]) -> dict[str, str]:
    return bearer(issue_token(elena.id))


@pytest.fixture
def places(db_session: Session) -> dict[str, int]:
    return {
        "topkapi": add_place(
            db_session,
            "Topkapı Sarayı",
            name_en="Topkapı Palace",
            category="palace",
            lat=41.0115,
            lon=28.9834,
        ),
        "hagia_sophia": add_place(
            db_session,
            "Ayasofya-i Kebir Cami-i Şerifi",
            name_en="Hagia Sophia",
            category="place_of_worship",
            lat=41.0086,
            lon=28.9802,
        ),
        "archaeology": add_place(
            db_session, "İstanbul Arkeoloji Müzeleri", category="museum", lat=41.0117, lon=28.9813
        ),
    }


@pytest.fixture
def cultural_istanbul(db_session: Session, elena: Any, places: dict[str, int]) -> Any:
    """Elena's saved two-day route, as generation stores it."""
    return store_route(
        db_session,
        elena,
        [
            [
                visit(places["topkapi"], "1500.00", TOPKAPI_TEXT),
                LUNCH,
                visit(places["hagia_sophia"], "0.00", HAGIA_SOPHIA_TEXT),
            ],
            [visit(places["archaeology"], None)],
        ],
        title="Cultural Istanbul",
        interests=("palace", "museum"),
        warnings=[
            {"code": "PRAYER_TIMES", "day": 1, "position": 3},
            {"code": "FEE_UNKNOWN", "day": 2, "position": 1},
            {"code": "BUDGET_INCOMPLETE"},
        ],
        accommodation=("Hotel in Sultanahmet", 41.0055, 28.9768),
        updated_at=THREE_DAYS_AGO,
        total_cost_try="2950.00",  # 1,950 of fees and meals + 2 * 500 transport (FR-35)
        total_travel_minutes=35,
    )


@pytest.fixture
def draft(db_session: Session, elena: Any) -> Any:
    return store_route(db_session, elena, [[LUNCH]], updated_at=THREE_DAYS_AGO)


# --- Access (FR-14, FR-15, NFR-12) -------------------------------------------------------------

OPERATIONS = ("list", "open", "save", "delete")


def request(
    client: TestClient, name: str, route_id: uuid.UUID, headers: Any = None, version: int = 1
) -> Any:
    method, url, body = {
        "list": ("GET", ROUTES, None),
        "open": ("GET", route_url(route_id), None),
        "save": ("PATCH", route_url(route_id), {"version": version, "title": "Renamed"}),
        "delete": ("DELETE", f"{route_url(route_id)}?version={version}", None),
    }[name]
    return client.request(method, url, json=body, headers=headers)


@pytest.mark.parametrize("name", OPERATIONS)
@pytest.mark.parametrize("token", ["none", "expired", "tampered"])
def test_each_operation_needs_a_valid_token(
    api_client: TestClient,
    db_session: Session,
    cultural_istanbul: Any,
    issue_token: Callable[..., str],
    name: str,
    token: str,
) -> None:
    valid = issue_token(cultural_istanbul.user_id)
    header, payload, signature = valid.split(".")
    headers = {
        "none": None,
        "expired": bearer(
            issue_token(cultural_istanbul.user_id, datetime.now(UTC) - timedelta(minutes=61))
        ),
        "tampered": bearer(
            f"{header}.{payload}.{signature[:-2]}{'AA' if signature[-2:] != 'AA' else 'BB'}"
        ),
    }[token]

    response = request(api_client, name, cultural_istanbul.id, headers)

    assert (response.status_code, response.json()) == (401, NOT_AUTHENTICATED)
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert stored(db_session, cultural_istanbul.id)[1:3] == ("Cultural Istanbul", 1)


@pytest.mark.parametrize("name", ["open", "save", "delete"])
@pytest.mark.parametrize("asking", ["another traveler", "an administrator", "the owner"])
def test_a_route_of_another_user_gets_the_same_404_as_an_unknown_one(
    api_client: TestClient,
    db_session: Session,
    elena: Any,
    cultural_istanbul: Any,
    make_user: Callable[..., Any],
    issue_token: Callable[..., str],
    name: str,
    asking: str,
) -> None:
    user, route_id = {
        "another traveler": (make_user("caner@example.com"), cultural_istanbul.id),
        "an administrator": (make_user("zeynep@example.com", role="admin"), cultural_istanbul.id),
        "the owner": (elena, uuid.uuid4()),  # an id that does not exist
    }[asking]

    # An outdated version too: ownership is checked first, so a 409 never reveals the route.
    response = request(api_client, name, route_id, bearer(issue_token(user.id)), version=99)

    assert (response.status_code, response.json()) == (404, ROUTE_NOT_FOUND)
    assert stored(db_session, cultural_istanbul.id)[:3] == ("saved", "Cultural Istanbul", 1)


def test_a_malformed_route_id_gets_422_on_the_path(
    api_client: TestClient, as_elena: dict[str, str]
) -> None:
    response = api_client.get(f"{ROUTES}/not-a-uuid", headers=as_elena)

    assert response.status_code == 422
    assert [error["loc"] for error in response.json()["detail"]] == [["path", "route_id"]]


# --- GET /api/v1/routes (FR-60) ----------------------------------------------------------------


def test_the_list_has_saved_routes_and_drafts_each_most_recently_changed_first(
    api_client: TestClient,
    db_session: Session,
    elena: Any,
    as_elena: dict[str, str],
    make_user: Callable[..., Any],
) -> None:
    def route(owner: Any, days_ago: float, title: str | None = None) -> Any:
        return store_route(
            db_session,
            owner,
            [[LUNCH]] * 2,
            title=title,
            updated_at=THREE_DAYS_AGO - timedelta(days=days_ago),
        )

    old_plan = route(elena, 17, "Old plan")
    cultural = route(elena, 0, "Cultural Istanbul")
    old_draft = route(elena, 2)
    new_draft = route(elena, 1)
    caner = make_user("caner@example.com")
    route(caner, 0, "Caner's plan")
    route(caner, 0)

    response = api_client.get(ROUTES, headers=as_elena)

    assert response.status_code == 200
    assert listed(response) == {
        "saved": [
            summary(cultural, title="Cultural Istanbul"),
            summary(old_plan, title="Old plan"),
        ],
        "drafts": [summary(new_draft, title=None), summary(old_draft, title=None)],
    }


def test_routes_changed_at_the_same_moment_are_listed_by_id(
    api_client: TestClient, db_session: Session, elena: Any, as_elena: dict[str, str]
) -> None:
    routes = [
        store_route(db_session, elena, [[LUNCH]], title=title, updated_at=THREE_DAYS_AGO)
        for title in ("A", "B", "C")
    ]

    response = api_client.get(ROUTES, headers=as_elena)

    assert [row["id"] for row in response.json()["saved"]] == [
        str(route.id) for route in sorted(routes, key=lambda route: route.id)
    ]


def test_a_traveler_without_routes_gets_two_empty_lists(
    api_client: TestClient, as_elena: dict[str, str]
) -> None:
    response = api_client.get(ROUTES, headers=as_elena)

    assert (response.status_code, response.json()) == (200, {"saved": [], "drafts": []})


def test_list_routes_includes_ordered_cover_place_names(
    api_client: TestClient,
    cultural_istanbul: Any,
    draft: Any,
    as_elena: dict[str, str],
) -> None:
    response = api_client.get(ROUTES, headers=as_elena)

    assert response.status_code == 200
    assert listed(response) == {
        "saved": [
            summary(
                cultural_istanbul,
                title="Cultural Istanbul",
                cover_places=[
                    "Topkapı Sarayı",
                    "Topkapı Palace",
                    "Ayasofya-i Kebir Cami-i Şerifi",
                    "Hagia Sophia",
                    "İstanbul Arkeoloji Müzeleri",
                ],
            )
        ],
        "drafts": [summary(draft, title=None, cover_places=[])],
    }


def test_a_rename_moves_a_route_to_the_top(
    api_client: TestClient, db_session: Session, elena: Any, as_elena: dict[str, str]
) -> None:
    older = store_route(
        db_session, elena, [[LUNCH]], title="Old plan", updated_at=THREE_DAYS_AGO - timedelta(1)
    )
    store_route(db_session, elena, [[LUNCH]], title="Cultural Istanbul", updated_at=THREE_DAYS_AGO)

    api_client.patch(
        route_url(older.id), json={"version": 1, "title": "Bosphorus"}, headers=as_elena
    )
    response = api_client.get(ROUTES, headers=as_elena)

    assert [row["title"] for row in response.json()["saved"]] == ["Bosphorus", "Cultural Istanbul"]
    assert response.json()["saved"][0]["version"] == 2


# --- GET /api/v1/routes/{id} (FR-59, FR-60, FR-65, BR-01) --------------------------------------


def test_opening_a_route_returns_it_as_it_was_stored(
    api_client: TestClient, cultural_istanbul: Any, places: dict[str, int], as_elena: dict[str, str]
) -> None:
    topkapi, hagia_sophia, archaeology = places.values()

    response = api_client.get(route_url(cultural_istanbul.id), headers=as_elena)

    assert response.status_code == 200
    body = response.json()
    assert datetime.fromisoformat(body.pop("updated_at")) == THREE_DAYS_AGO
    assert datetime.fromisoformat(body.pop("created_at")) == THREE_DAYS_AGO
    assert body == {
        "id": str(cultural_istanbul.id),
        "status": "saved",
        "title": "Cultural Istanbul",
        "version": 1,
        "trip": {
            "start_date": "2026-12-26",
            "day_count": 2,
            "budget_try": "15000.00",
            "budget_level": "mid_range",
            "pace": "relaxed",
            "visitor_type": "foreign",
            "interests": ["museum", "palace"],
            "accommodation": {"name": "Hotel in Sultanahmet", "lat": 41.0055, "lon": 28.9768},
            "transport_mode": None,
        },
        "preferences": {
            "max_walking_minutes": None,
            "category_weights": {},
            "transit_modes": [],
            "day_start_minute": None,
            "day_end_minute": None,
            "day_hours_overrides": {},
            "lunch_minute": None,
            "dinner_minute": None,
            "meal_minutes": None,
            "meal_times_overrides": {},
        },
        "route": {
            "days": [
                {
                    "day_number": 1,
                    "stops": [
                        stop_json(
                            1,
                            "visit",
                            place_id=topkapi,
                            cost_try="1500.00",
                            explanation=TOPKAPI_TEXT,
                        ),
                        stop_json(
                            2,
                            "meal",
                            label="Lunch",
                            cost_try="450.00",
                            # After Topkapı, in the Historic Peninsula, at mid-range (CR-06).
                            suggestion={
                                "code": "balik_ekmek",
                                "name": "balık ekmek",
                                "name_en": "fish sandwich",
                            },
                        ),
                        stop_json(
                            3,
                            "visit",
                            place_id=hagia_sophia,
                            cost_try="0.00",
                            explanation=HAGIA_SOPHIA_TEXT,
                        ),
                    ],
                },
                {"day_number": 2, "stops": [stop_json(1, "visit", place_id=archaeology)]},
            ],
            "total_cost_try": "2950.00",
            "total_travel_minutes": 35,
            "warnings": [
                {"code": "PRAYER_TIMES", "day": 1, "position": 3},
                {"code": "FEE_UNKNOWN", "day": 2, "position": 1},
                {"code": "BUDGET_INCOMPLETE", "day": None, "position": None},
            ],
        },
        "places": {
            str(topkapi): {
                "name": "Topkapı Sarayı",
                "name_en": "Topkapı Palace",
                "category_code": "palace",
                "lat": 41.0115,
                "lon": 28.9834,
                "is_active": True,
            },
            str(hagia_sophia): {
                "name": "Ayasofya-i Kebir Cami-i Şerifi",
                "name_en": "Hagia Sophia",
                "category_code": "place_of_worship",
                "lat": 41.0086,
                "lon": 28.9802,
                "is_active": True,
            },
            str(archaeology): {
                "name": "İstanbul Arkeoloji Müzeleri",
                "name_en": None,
                "category_code": "museum",
                "lat": 41.0117,
                "lon": 28.9813,
                "is_active": True,
            },
        },
        "transport_try": "1000.00",
        "day_totals": [
            {"day_number": 1, "transport_try": "500.00", "cost_try": "2450.00"},
            {"day_number": 2, "transport_try": "500.00", "cost_try": "500.00"},
        ],
        "visited_place_ids": [],
        "explanation_languages": ["en"],
    }


def test_a_draft_without_accommodation_opens_with_null_title_and_accommodation(
    api_client: TestClient, draft: Any, as_elena: dict[str, str]
) -> None:
    body = api_client.get(route_url(draft.id), headers=as_elena).json()

    assert (body["status"], body["title"], body["trip"]["accommodation"]) == ("draft", None, None)
    assert body["places"] == {}


def test_an_accommodation_without_a_name_keeps_its_point(
    api_client: TestClient, db_session: Session, elena: Any, as_elena: dict[str, str]
) -> None:
    route = store_route(db_session, elena, [[LUNCH]], accommodation=(None, 41.0369, 28.9850))

    body = api_client.get(route_url(route.id), headers=as_elena).json()

    assert body["trip"]["accommodation"] == {"name": None, "lat": 41.0369, "lon": 28.9850}


def test_planned_costs_stay_when_a_place_fee_changes_later(
    api_client: TestClient,
    db_session: Session,
    cultural_istanbul: Any,
    places: dict[str, int],
    as_elena: dict[str, str],
) -> None:
    db_session.execute(
        text("INSERT INTO place_fees (place_id, amount) VALUES (:id, 2000), (:free, 100)"),
        {"id": places["topkapi"], "free": places["hagia_sophia"]},
    )

    days = api_client.get(route_url(cultural_istanbul.id), headers=as_elena).json()["route"]["days"]

    assert [stop["cost_try"] for stop in days[0]["stops"]] == ["1500.00", "450.00", "0.00"]


def test_a_deactivated_place_adds_a_warning_at_its_visit_without_changing_the_route(
    api_client: TestClient,
    db_session: Session,
    cultural_istanbul: Any,
    places: dict[str, int],
    as_elena: dict[str, str],
) -> None:
    db_session.execute(
        text("UPDATE places SET is_active = false WHERE id IN (:a, :b)"),
        {"a": places["hagia_sophia"], "b": places["archaeology"]},
    )
    before = stored(db_session, cultural_istanbul.id)

    first = api_client.get(route_url(cultural_istanbul.id), headers=as_elena).json()
    second = api_client.get(route_url(cultural_istanbul.id), headers=as_elena).json()

    assert first["route"]["warnings"] == [
        {"code": "PRAYER_TIMES", "day": 1, "position": 3},
        {"code": "FEE_UNKNOWN", "day": 2, "position": 1},
        {"code": "BUDGET_INCOMPLETE", "day": None, "position": None},
        {"code": "PLACE_INACTIVE", "day": 1, "position": 3},
        {"code": "PLACE_INACTIVE", "day": 2, "position": 1},
    ]
    assert second == first
    assert first["places"][str(places["hagia_sophia"])]["is_active"] is False
    assert first["places"][str(places["topkapi"])]["is_active"] is True
    assert stored(db_session, cultural_istanbul.id) == before  # version and updated_at too
    stored_warnings = db_session.execute(
        text("SELECT warnings FROM routes WHERE id = :id"), {"id": cultural_istanbul.id}
    ).scalar_one()
    assert [warning["code"] for warning in stored_warnings] == [
        "PRAYER_TIMES",
        "FEE_UNKNOWN",
        "BUDGET_INCOMPLETE",
    ]


def test_a_stored_warning_equal_to_a_computed_one_is_not_repeated(
    api_client: TestClient,
    db_session: Session,
    elena: Any,
    places: dict[str, int],
    as_elena: dict[str, str],
) -> None:
    route = store_route(
        db_session,
        elena,
        [[visit(places["topkapi"])]],
        warnings=[{"code": "PLACE_INACTIVE", "day": 1, "position": 1}],
    )
    db_session.execute(
        text("UPDATE places SET is_active = false WHERE id = :id"), {"id": places["topkapi"]}
    )

    body = api_client.get(route_url(route.id), headers=as_elena).json()

    assert body["route"]["warnings"] == [{"code": "PLACE_INACTIVE", "day": 1, "position": 1}]


def test_a_stored_route_without_a_visit_on_each_day_is_an_error_not_a_shorter_route(
    db_session: Session, elena: Any
) -> None:
    # Every day keeps a visit (FR-50); a route stored otherwise must not lose a day silently.
    route = store_route(db_session, elena, [[LUNCH], []])

    with pytest.raises(ValueError, match=r"stops on days \[1\], not on each of 1-2"):
        stored_route(db_session, route)


# --- PATCH /api/v1/routes/{id} (FR-59, FR-61, FR-63, BR-09, BR-10) -----------------------------


def test_saving_a_draft_gives_it_the_title_and_the_next_version(
    api_client: TestClient, db_session: Session, draft: Any, as_elena: dict[str, str]
) -> None:
    response = api_client.patch(
        route_url(draft.id), json={"version": 1, "title": "  Cultural Istanbul "}, headers=as_elena
    )

    assert response.status_code == 200
    body = response.json()
    assert (body["status"], body["title"], body["version"]) == ("saved", "Cultural Istanbul", 2)
    status, title, version, updated_at = stored(db_session, draft.id)
    assert (status, title, version) == ("saved", "Cultural Istanbul", 2)
    assert updated_at > THREE_DAYS_AGO
    assert datetime.fromisoformat(body["updated_at"]) == updated_at
    assert body["route"]["days"][0]["stops"][0]["label"] == "Lunch"


def test_renaming_a_saved_route_changes_only_its_title_and_version(
    api_client: TestClient, db_session: Session, cultural_istanbul: Any, as_elena: dict[str, str]
) -> None:
    before = api_client.get(route_url(cultural_istanbul.id), headers=as_elena).json()

    response = api_client.patch(
        route_url(cultural_istanbul.id),
        json={"version": 1, "title": "Three palaces"},
        headers=as_elena,
    )

    assert response.status_code == 200
    after = response.json()
    assert (after["status"], after["title"], after["version"]) == ("saved", "Three palaces", 2)
    assert (after["route"], after["trip"], after["places"]) == (
        before["route"],
        before["trip"],
        before["places"],
    )
    assert count(db_session, "route_stops", cultural_istanbul.id) == 4


@pytest.mark.parametrize("title", ["A", "x" * 200, "  " + "x" * 200 + "\n"])
def test_titles_of_1_and_200_characters_after_trimming_are_accepted(
    api_client: TestClient, db_session: Session, draft: Any, as_elena: dict[str, str], title: str
) -> None:
    response = api_client.patch(
        route_url(draft.id), json={"version": 1, "title": title}, headers=as_elena
    )

    assert response.status_code == 200
    assert stored(db_session, draft.id)[:3] == ("saved", title.strip(), 2)


@pytest.mark.parametrize(
    ("body", "loc", "error_type"),
    [
        ({"version": 1, "title": ""}, ["body", "title"], "string_too_short"),
        ({"version": 1, "title": "   "}, ["body", "title"], "string_too_short"),
        ({"version": 1, "title": "x" * 201}, ["body", "title"], "string_too_long"),
        ({"version": 1, "title": None}, ["body", "title"], "string_type"),
        ({"version": 1, "title": "Cultural\x00Istanbul"}, ["body", "title"], "string_contains_nul"),
        ({"version": 1, "title": " \u200b\ufeff "}, ["body", "title"], "title_not_visible"),
        ({"version": 1}, ["body", "title"], "missing"),
        ({"title": "Cultural Istanbul"}, ["body", "version"], "missing"),
        ({"version": "1", "title": "Cultural Istanbul"}, ["body", "version"], "int_type"),
        ({"version": 0, "title": "Cultural Istanbul"}, ["body", "version"], "greater_than_equal"),
        (
            {"version": 1, "title": "Cultural Istanbul", "status": "saved"},
            ["body", "status"],
            "extra_forbidden",
        ),
    ],
)
def test_an_invalid_change_gets_422_on_its_field_and_changes_nothing(
    api_client: TestClient,
    db_session: Session,
    draft: Any,
    as_elena: dict[str, str],
    body: dict[str, Any],
    loc: list[str],
    error_type: str,
) -> None:
    response = api_client.patch(route_url(draft.id), json=body, headers=as_elena)

    assert response.status_code == 422
    assert [(error["loc"], error["type"]) for error in response.json()["detail"]] == [
        (loc, error_type)
    ]
    assert set(response.json()["detail"][0]) == {"type", "loc", "msg"}  # no value echoed
    assert stored(db_session, draft.id) == ("draft", None, 1, THREE_DAYS_AGO)


@pytest.mark.parametrize("sent", [2, 4])
def test_a_change_based_on_another_version_gets_409_and_changes_nothing(
    api_client: TestClient,
    db_session: Session,
    cultural_istanbul: Any,
    as_elena: dict[str, str],
    sent: int,
) -> None:
    for version, title in [(1, "First tab"), (2, "Still the first tab")]:
        api_client.patch(
            route_url(cultural_istanbul.id),
            json={"version": version, "title": title},
            headers=as_elena,
        )
    before = stored(db_session, cultural_istanbul.id)
    assert before[1:3] == ("Still the first tab", 3)

    response = api_client.patch(
        route_url(cultural_istanbul.id),
        json={"version": sent, "title": "Second tab"},
        headers=as_elena,
    )

    assert (response.status_code, response.json()) == (409, ROUTE_CHANGED)
    assert stored(db_session, cultural_istanbul.id) == before


def test_the_same_title_again_changes_nothing(
    api_client: TestClient, db_session: Session, cultural_istanbul: Any, as_elena: dict[str, str]
) -> None:
    response = api_client.patch(
        route_url(cultural_istanbul.id),
        json={"version": 1, "title": " Cultural Istanbul "},
        headers=as_elena,
    )

    assert (response.status_code, response.json()["version"]) == (200, 1)
    assert stored(db_session, cultural_istanbul.id) == (
        "saved",
        "Cultural Istanbul",
        1,
        THREE_DAYS_AGO,
    )


# --- DELETE /api/v1/routes/{id}?version= (FR-62, FR-63) ----------------------------------------


def test_deleting_a_saved_route_removes_it_with_its_stops_and_interests(
    api_client: TestClient, db_session: Session, cultural_istanbul: Any, as_elena: dict[str, str]
) -> None:
    response = api_client.delete(f"{route_url(cultural_istanbul.id)}?version=1", headers=as_elena)

    assert (response.status_code, response.content) == (204, b"")
    assert stored(db_session, cultural_istanbul.id) is None
    assert count(db_session, "route_stops", cultural_istanbul.id) == 0
    assert count(db_session, "route_interests", cultural_istanbul.id) == 0
    assert api_client.get(ROUTES, headers=as_elena).json()["saved"] == []


@pytest.mark.parametrize("sent", [1, 3])
def test_deleting_with_another_version_gets_409_and_keeps_everything(
    api_client: TestClient,
    db_session: Session,
    cultural_istanbul: Any,
    as_elena: dict[str, str],
    sent: int,
) -> None:
    api_client.patch(
        route_url(cultural_istanbul.id), json={"version": 1, "title": "Renamed"}, headers=as_elena
    )

    response = api_client.delete(
        f"{route_url(cultural_istanbul.id)}?version={sent}", headers=as_elena
    )

    assert (response.status_code, response.json()) == (409, ROUTE_CHANGED)
    assert stored(db_session, cultural_istanbul.id)[:3] == ("saved", "Renamed", 2)
    assert count(db_session, "route_stops", cultural_istanbul.id) == 4
    assert count(db_session, "route_interests", cultural_istanbul.id) == 2


@pytest.mark.parametrize(
    ("query", "error_type"),
    [("", "missing"), ("?version=one", "int_parsing"), ("?version=0", "greater_than_equal")],
)
def test_deleting_without_a_valid_version_gets_422_on_the_query(
    api_client: TestClient,
    db_session: Session,
    cultural_istanbul: Any,
    as_elena: dict[str, str],
    query: str,
    error_type: str,
) -> None:
    response = api_client.delete(f"{route_url(cultural_istanbul.id)}{query}", headers=as_elena)

    assert response.status_code == 422
    assert [(error["loc"], error["type"]) for error in response.json()["detail"]] == [
        (["query", "version"], error_type)
    ]
    assert stored(db_session, cultural_istanbul.id) is not None


def test_deleting_a_draft_removes_it_with_its_stops_and_interests(
    api_client: TestClient, db_session: Session, draft: Any, as_elena: dict[str, str]
) -> None:
    # CR-03 (#128, Q-65): a draft is deleted by hand like a saved route (FR-62).
    assert count(db_session, "route_stops", draft.id) == 1
    assert count(db_session, "route_interests", draft.id) == 1

    response = api_client.delete(f"{route_url(draft.id)}?version=1", headers=as_elena)

    assert (response.status_code, response.content) == (204, b"")
    assert stored(db_session, draft.id) is None
    assert count(db_session, "route_stops", draft.id) == 0
    assert count(db_session, "route_interests", draft.id) == 0
    assert api_client.get(ROUTES, headers=as_elena).json()["drafts"] == []


@pytest.mark.parametrize("sent", [1, 3])
def test_deleting_another_version_of_a_draft_gets_409_and_keeps_it(
    api_client: TestClient,
    db_session: Session,
    draft: Any,
    as_elena: dict[str, str],
    sent: int,
) -> None:
    # The draft was changed elsewhere (version 2), e.g. by a manual edit in another tab.
    db_session.execute(text("UPDATE routes SET version = 2 WHERE id = :id"), {"id": draft.id})
    db_session.expire(draft)
    before = stored(db_session, draft.id)

    response = api_client.delete(f"{route_url(draft.id)}?version={sent}", headers=as_elena)

    assert (response.status_code, response.json()) == (409, ROUTE_CHANGED)
    assert stored(db_session, draft.id) == before
    assert count(db_session, "route_stops", draft.id) == 1
    assert count(db_session, "route_interests", draft.id) == 1


def test_a_draft_of_another_user_gets_the_same_404_and_is_kept(
    api_client: TestClient,
    db_session: Session,
    draft: Any,
    make_user: Callable[..., Any],
    issue_token: Callable[..., str],
) -> None:
    caner = make_user("caner@example.com")

    # A wrong version too: ownership is checked first, so a 409 never reveals the draft.
    response = api_client.delete(
        f"{route_url(draft.id)}?version=99", headers=bearer(issue_token(caner.id))
    )

    assert (response.status_code, response.json()) == (404, ROUTE_NOT_FOUND)
    assert stored(db_session, draft.id) == ("draft", None, 1, THREE_DAYS_AGO)
    assert count(db_session, "route_stops", draft.id) == 1
    assert count(db_session, "route_interests", draft.id) == 1


def test_a_place_a_warning_names_is_in_places_without_being_a_stop(
    api_client: TestClient,
    db_session: Session,
    elena: Any,
    places: dict[str, int],
    as_elena: dict[str, str],
) -> None:
    """FR-41 (Q-37): a required place left out of the timeline is named by its warning, so the
    route view finds its name in `places`; it is no stop."""
    left_out = {"code": "REQUIRED_PLACE_CLOSED", "place_id": places["archaeology"]}
    route = store_route(db_session, elena, [[visit(places["topkapi"])]], warnings=[left_out])

    body = api_client.get(route_url(route.id), headers=as_elena).json()

    assert body["route"]["warnings"] == [{**left_out, "day": None, "position": None}]
    assert body["places"][str(places["archaeology"])]["is_active"] is True
    assert places["archaeology"] not in {
        stop["place_id"] for day in body["route"]["days"] for stop in day["stops"]
    }
