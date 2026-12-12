"""Acceptance tests: the @SC-04 scenarios of tests/acceptance/features/saved_routes.feature.

Covered here (WBS-9.1, #71): the API steps of FR-59 to FR-64; "A change from an outdated tab
is rejected" removes and moves a visit with the manual edits (WBS-7.1, #73); "Old drafts are
deleted at the next generation" generates a route through `POST /api/v1/routes` (WBS-4.4, Q-55)
with a scripted LLM. Completed later:
- "Cancelling the confirmation keeps a saved route" and the note on drafts are page steps of
  "My routes" (WBS-9.2): cancelling sends no request.
"""

from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session
from tests.integration.backend.generation.support import (
    ScriptedLLM,
    insert_places,
    offline,
    route_from_prompt,
    share_sessions,
    use_llm,
)
from tests.integration.backend.manual_edits.edit_data import FakeOrs, ors_client
from tests.integration.backend.saved_routes.route_data import LUNCH, add_place, store_route, visit

from app.api.deps import get_app_settings, get_ors_client

pytestmark = pytest.mark.integration

LOGIN = "/api/v1/auth/login"
ROUTES = "/api/v1/routes"
ELENA = {"email": "elena@example.com", "password": "correct horse battery"}
NOW = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)  # the app's clock in the FR-64 scenario
ONE_DAY_TRIP: dict[str, Any] = {
    "start_date": "2026-12-18",
    "day_count": 1,
    "budget_try": "6000.00",
    "budget_level": "mid_range",
    "pace": "normal",
    "interests": ["museum"],
}


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def log_in(client: TestClient) -> dict[str, str]:
    response = client.post(LOGIN, json=ELENA)
    assert response.status_code == 200
    return bearer(response.json()["access_token"])


def titles(client: TestClient, headers: dict[str, str]) -> list[str]:
    return [row["title"] for row in client.get(ROUTES, headers=headers).json()["saved"]]


def test_SC04_elena_saves_her_route_and_opens_it_on_her_phone(
    api_client: TestClient,
    client_from: Callable[[str], TestClient],
    db_session: Session,
    make_user: Callable[..., Any],
) -> None:
    # Given Elena is logged in and has a draft route
    elena = make_user(**ELENA)
    laptop = log_in(api_client)
    museum = add_place(db_session, "İstanbul Arkeoloji Müzeleri", category="museum")
    palace = add_place(db_session, "Topkapı Sarayı", category="palace", lat=41.0115, lon=28.9834)
    draft = store_route(
        db_session,
        elena,
        [
            [visit(palace, "1500.00", "The palace of the Ottoman sultans."), LUNCH],
            [visit(museum, None, "Three museums in one garden.")],
        ],
        warnings=[{"code": "FEE_UNKNOWN", "day": 2, "position": 1}],
    )
    opened_on_laptop = api_client.get(f"{ROUTES}/{draft.id}", headers=laptop).json()
    # And she has no other saved route
    assert titles(api_client, laptop) == []

    # When she saves it with the title "Cultural Istanbul"
    response = api_client.patch(
        f"{ROUTES}/{draft.id}",
        json={"version": opened_on_laptop["version"], "title": "Cultural Istanbul"},
        headers=laptop,
    )
    assert response.status_code == 200
    # And later logs in on her phone and opens "My routes"
    phone = client_from("10.0.0.7")
    on_phone = log_in(phone)
    my_routes = phone.get(ROUTES, headers=on_phone).json()

    # Then "Cultural Istanbul" is listed under the saved routes
    assert [(row["id"], row["title"]) for row in my_routes["saved"]] == [
        (str(draft.id), "Cultural Istanbul")
    ]
    assert my_routes["drafts"] == []
    # And opening it shows the same stops, costs and explanations
    opened_on_phone = phone.get(f"{ROUTES}/{draft.id}", headers=on_phone).json()
    assert opened_on_phone["route"] == opened_on_laptop["route"]
    stops = [stop for day in opened_on_phone["route"]["days"] for stop in day["stops"]]
    assert [(stop["cost_try"], stop["explanation"]) for stop in stops] == [
        ("1500.00", "The palace of the Ottoman sultans."),
        ("450.00", None),
        (None, "Three museums in one garden."),
    ]


def test_SC04_saved_routes_are_listed_with_the_most_recently_changed_first(
    api_client: TestClient, db_session: Session, make_user: Callable[..., Any]
) -> None:
    elena = make_user(**ELENA)
    # Given Elena's saved route "Old plan" was last changed on 2026-11-20
    # and "Cultural Istanbul" on 2026-12-01
    for title, changed in [
        ("Old plan", date(2026, 11, 20)),
        ("Cultural Istanbul", date(2026, 12, 1)),
    ]:
        moment = datetime(changed.year, changed.month, changed.day, 10, tzinfo=UTC)
        store_route(db_session, elena, [[LUNCH]], title=title, updated_at=moment)

    # When she opens "My routes"
    saved = titles(api_client, log_in(api_client))

    # Then "Cultural Istanbul" is listed before "Old plan"
    assert saved == ["Cultural Istanbul", "Old plan"]


def test_SC04_a_change_from_an_outdated_tab_is_rejected(
    api_app: Any, api_client: TestClient, db_session: Session, make_user: Callable[..., Any]
) -> None:
    api_app.dependency_overrides[get_ors_client] = lambda: ors_client(FakeOrs())  # no network
    # Given Elena has her route open in two browser tabs at version 3
    elena = make_user(**ELENA)
    museums = [
        add_place(db_session, name, lat=41.0086 + 0.002 * number, lon=28.9802)
        for number, name in enumerate(["Museum A", "Museum B", "Museum C"])
    ]
    route = store_route(
        db_session, elena, [[*(visit(place) for place in museums), LUNCH]], title="Museums"
    )
    db_session.execute(text("UPDATE routes SET version = 3 WHERE id = :id"), {"id": route.id})
    db_session.expire(route)  # the app shares this session; its own sessions start empty
    headers = log_in(api_client)
    first_tab = api_client.get(f"{ROUTES}/{route.id}", headers=headers).json()
    second_tab = api_client.get(f"{ROUTES}/{route.id}", headers=headers).json()
    assert first_tab["version"] == second_tab["version"] == 3
    # And she removes a visit in the first tab, so the route is at version 4
    response = api_client.delete(
        f"{ROUTES}/{route.id}/visits/{museums[2]}", params={"version": 3}, headers=headers
    )
    assert response.json()["version"] == 4

    # When she moves a visit in the second tab
    response = api_client.post(
        f"{ROUTES}/{route.id}/visits/{museums[1]}/move",
        json={"version": second_tab["version"], "direction": "up"},
        headers=headers,
    )

    # Then the change is rejected with "This route was changed elsewhere. Reload to see the
    # latest version."
    assert response.status_code == 409
    assert response.json() == {
        "detail": "This route was changed elsewhere. Reload to see the latest version."
    }
    # And the route stays at version 4
    reloaded = api_client.get(f"{ROUTES}/{route.id}", headers=headers).json()
    visited = [stop["place_id"] for stop in reloaded["route"]["days"][0]["stops"]]
    assert reloaded["version"] == 4
    assert [place for place in visited if place is not None] == museums[:2]


def test_SC04_old_drafts_are_deleted_at_the_next_generation_saved_routes_are_kept(
    api_app: FastAPI,
    api_client: TestClient,
    api_settings: Any,
    db_session: Session,
    make_user: Callable[..., Any],
    issue_token: Callable[..., str],
    set_clock: Callable[[datetime], None],
) -> None:
    # Given Elena has a draft unchanged for 8 days, a draft unchanged for 6 days
    # and a saved route unchanged for 30 days
    set_clock(NOW)
    elena = make_user(**ELENA)
    eight, six, thirty = (
        store_route(
            db_session, elena, [[LUNCH]], title=title, updated_at=NOW - timedelta(days=days)
        )
        for title, days in [(None, 8), (None, 6), ("Old plan", 30)]
    )

    # When any traveler generates a new route: here another traveler, through the endpoint
    murat = make_user("murat@example.com")
    insert_places(db_session, 2, "museum")
    api_app.dependency_overrides[get_app_settings] = lambda: offline(api_settings)
    share_sessions(api_app, db_session)
    use_llm(api_app, ScriptedLLM(route_from_prompt()))
    generated = api_client.post(ROUTES, json=ONE_DAY_TRIP, headers=bearer(issue_token(murat.id)))
    assert generated.status_code == 201

    # Then the draft unchanged for 8 days no longer exists, in the database too
    stored = db_session.execute(
        text("SELECT id FROM routes WHERE user_id = :u"), {"u": elena.id}
    ).scalars()
    assert set(stored) == {six.id, thirty.id}
    my_routes = api_client.get(ROUTES, headers=log_in(api_client)).json()
    assert str(eight.id) not in {row["id"] for row in my_routes["drafts"]}
    # And the draft unchanged for 6 days and the saved route still exist
    assert [row["id"] for row in my_routes["drafts"]] == [str(six.id)]
    assert [row["id"] for row in my_routes["saved"]] == [str(thirty.id)]


def test_SC04_confirming_the_deletion_deletes_a_saved_route(
    api_client: TestClient, db_session: Session, make_user: Callable[..., Any]
) -> None:
    # Given Elena has the saved route "Old plan"
    elena = make_user(**ELENA)
    old_plan = store_route(db_session, elena, [[LUNCH]], title="Old plan")
    headers = log_in(api_client)
    row = api_client.get(ROUTES, headers=headers).json()["saved"][0]

    # When she chooses to delete "Old plan" and confirms
    response = api_client.delete(
        f"{ROUTES}/{old_plan.id}?version={row['version']}", headers=headers
    )

    # Then "Old plan" is no longer in her list
    assert response.status_code == 204
    assert titles(api_client, headers) == []


def test_SC04_confirming_the_deletion_deletes_a_draft(
    api_client: TestClient, db_session: Session, make_user: Callable[..., Any]
) -> None:
    # Given Elena has a draft route
    elena = make_user(**ELENA)
    draft = store_route(db_session, elena, [[LUNCH]])
    headers = log_in(api_client)
    row = api_client.get(ROUTES, headers=headers).json()["drafts"][0]

    # When she chooses to delete the draft and confirms
    response = api_client.delete(f"{ROUTES}/{draft.id}?version={row['version']}", headers=headers)

    # Then the draft is no longer in her list of drafts
    assert response.status_code == 204
    assert api_client.get(ROUTES, headers=headers).json()["drafts"] == []
