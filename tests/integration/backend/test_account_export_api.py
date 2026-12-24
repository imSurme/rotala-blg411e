"""The download of the traveler's account, routes and reviews (CR-19, KVKK Art. 11)."""

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from tests.integration.backend.saved_routes.route_data import LUNCH, add_place, store_route, visit

from app.models import PlaceReview

pytestmark = pytest.mark.integration


def test_the_download_holds_my_data_and_nobody_elses(
    api_client: TestClient,
    db_session: Session,
    make_user: Callable[..., Any],
    issue_token: Callable[..., str],
) -> None:
    elena, caner = make_user("elena@example.com"), make_user("caner@example.com")
    tower = add_place(db_session, "Galata Kulesi")
    saved = store_route(
        db_session,
        elena,
        [[visit(tower), LUNCH]],
        title="Winter",
        accommodation=("Hotel", 41.01, 28.97),
    )
    draft = store_route(db_session, elena, [[visit(tower)]])
    store_route(db_session, caner, [[visit(tower)]], title="Caner's trip")
    db_session.add_all(
        PlaceReview(user_id=user.id, place_id=tower, rating=4, comment=comment)
        for user, comment in [(elena, "Go early"), (caner, "Caner's words")]
    )
    db_session.flush()
    headers = {"Authorization": f"Bearer {issue_token(elena.id)}"}

    response = api_client.get("/api/v1/account/export", headers=headers)

    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    body = response.json()
    assert body["account"]["email"] == "elena@example.com"
    assert body["account"]["role"] == "traveler"
    assert {route["id"] for route in body["routes"]} == {str(saved.id), str(draft.id)}
    by_id = {route["id"]: route for route in body["routes"]}
    assert (
        by_id[str(saved.id)] == api_client.get(f"/api/v1/routes/{saved.id}", headers=headers).json()
    )
    assert by_id[str(saved.id)]["trip"]["accommodation"]["name"] == "Hotel"
    assert [review["comment"] for review in body["reviews"]] == ["Go early"]
    assert "Caner" not in response.text
    assert "caner" not in response.text


def test_the_password_hash_is_never_part_of_the_download(
    api_client: TestClient, make_user: Callable[..., Any], issue_token: Callable[..., str]
) -> None:
    user = make_user("elena@example.com")

    response = api_client.get(
        "/api/v1/account/export", headers={"Authorization": f"Bearer {issue_token(user.id)}"}
    )

    assert user.password_hash not in response.text
    assert "password" not in response.text
    assert "argon2" not in response.text
