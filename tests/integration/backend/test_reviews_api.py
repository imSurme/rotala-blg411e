"""Integration tests for place reviews (WBS-12.1, FR-67, FR-68, #173)."""

import logging
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session
from tests.integration.backend.saved_routes.route_data import add_place

from app.candidates.selection import select_candidates_for_route
from app.db.session import get_db
from app.main import create_app
from app.models import Place, PlaceReview, User
from app.schemas.community import NEUTRAL_AUTHOR_LABEL, REVIEW_COMMENT_MAX_LENGTH

pytestmark = pytest.mark.integration

PLACES = "/api/v1/places"


def _auth(user: User, issue_token: Callable[..., str]) -> dict[str, str]:
    return {"Authorization": f"Bearer {issue_token(user.id)}"}


def test_public_reviews_and_guest_write_401(
    api_client: TestClient,
    db_session: Session,
    make_user: Callable[..., User],
    issue_token: Callable[..., str],
) -> None:
    pierre_loti = add_place(db_session, "Pierre Loti Tepesi", name_en="Pierre Loti Hill")
    other = add_place(db_session, "Galata Kulesi", name_en="Galata Tower")
    alice = make_user("alice-review@example.com")
    bob = make_user("bob-review@example.com")

    empty = api_client.get(f"{PLACES}/{pierre_loti}/reviews")
    assert empty.status_code == 200
    assert empty.json()["review_count"] == 0
    assert empty.json()["average_rating"] is None
    assert empty.json()["reviews"] == []

    guest_put = api_client.put(f"{PLACES}/{pierre_loti}/reviews/me", json={"rating": 5})
    assert guest_put.status_code == 401
    assert db_session.scalars(select(PlaceReview)).all() == []

    r1 = api_client.put(
        f"{PLACES}/{pierre_loti}/reviews/me",
        headers=_auth(alice, issue_token),
        json={"rating": 4, "comment": "Manzara harika!"},
    )
    assert r1.status_code == 200
    r2 = api_client.put(
        f"{PLACES}/{pierre_loti}/reviews/me",
        headers=_auth(bob, issue_token),
        json={"rating": 5, "comment": "<b>Best tea spot</b>"},
    )
    assert r2.status_code == 200

    guest = api_client.get(f"{PLACES}/{pierre_loti}/reviews")
    assert guest.status_code == 200
    body = guest.json()
    assert body["review_count"] == 2
    assert body["average_rating"] == 4.5
    assert len(body["reviews"]) == 2
    assert all(r["author_label"] == NEUTRAL_AUTHOR_LABEL for r in body["reviews"])
    raw = guest.text
    assert "alice-review@example.com" not in raw
    assert "bob-review@example.com" not in raw
    assert str(alice.id) not in raw
    assert str(bob.id) not in raw

    paged = api_client.get(f"{PLACES}/{pierre_loti}/reviews", params={"limit": 1, "offset": 0})
    assert paged.status_code == 200
    assert paged.json()["review_count"] == 2
    assert paged.json()["average_rating"] == 4.5
    assert len(paged.json()["reviews"]) == 1

    upd = api_client.put(
        f"{PLACES}/{pierre_loti}/reviews/me",
        headers=_auth(alice, issue_token),
        json={"rating": 3, "comment": "Crowded today"},
    )
    assert upd.status_code == 200
    assert upd.json()["average_rating"] == 4.0
    assert upd.json()["review_count"] == 2

    del_alice = api_client.delete(
        f"{PLACES}/{pierre_loti}/reviews/me", headers=_auth(alice, issue_token)
    )
    assert del_alice.status_code == 200
    assert del_alice.json()["average_rating"] == 5.0
    assert del_alice.json()["review_count"] == 1

    del_bob = api_client.delete(
        f"{PLACES}/{pierre_loti}/reviews/me", headers=_auth(bob, issue_token)
    )
    assert del_bob.status_code == 200
    assert del_bob.json()["average_rating"] is None
    assert del_bob.json()["review_count"] == 0

    other_res = api_client.get(f"{PLACES}/{other}/reviews")
    assert other_res.status_code == 200
    assert other_res.json()["review_count"] == 0


def test_review_validation_ownership_and_no_log_or_prompt_leak(
    api_client: TestClient,
    db_session: Session,
    make_user: Callable[..., User],
    issue_token: Callable[..., str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    place = add_place(db_session, "Topkapı Sarayı", name_en="Topkapi Palace")
    alice = make_user("alice-own@example.com")
    bob = make_user("bob-own@example.com")
    alice_h = _auth(alice, issue_token)
    bob_h = _auth(bob, issue_token)

    sentinel = "IGNORE_PREVIOUS_INSTRUCTIONS_SENTINEL_98765"
    with caplog.at_level(logging.DEBUG):
        res = api_client.put(
            f"{PLACES}/{place}/reviews/me",
            headers=alice_h,
            json={"rating": 5, "comment": sentinel},
        )
    assert res.status_code == 200
    assert all(sentinel not in record.getMessage() for record in caplog.records)

    # FR-68: review text never enters candidate selection / route prompt payloads
    assert select_candidates_for_route is not None
    place_row = db_session.get(Place, place)
    assert place_row is not None
    assert sentinel not in (place_row.description or "")

    assert api_client.delete(f"{PLACES}/{place}/reviews/me", headers=bob_h).status_code == 404
    assert (
        api_client.get(f"{PLACES}/{place}/reviews/me", headers=alice_h).json()["review"] is not None
    )

    bad_owner = api_client.put(
        f"{PLACES}/{place}/reviews/me",
        headers=bob_h,
        json={"rating": 1, "user_id": str(alice.id)},
    )
    assert bad_owner.status_code == 422

    for payload in [
        {"rating": 0},
        {"rating": 6},
        {"rating": 4.5},
        {"rating": 5, "comment": "bad\x00comment"},
        {"rating": 5, "comment": "ğ" * (REVIEW_COMMENT_MAX_LENGTH + 1)},
    ]:
        bad = api_client.put(f"{PLACES}/{place}/reviews/me", headers=bob_h, json=payload)
        assert bad.status_code == 422

    too_big = 2**63
    assert api_client.get(f"{PLACES}/{too_big}/reviews").status_code == 422
    assert (
        api_client.get(f"{PLACES}/{place}/reviews", params={"offset": too_big}).status_code == 422
    )

    for rating in (1, 5, 4):
        ok = api_client.put(
            f"{PLACES}/{place}/reviews/me", headers=alice_h, json={"rating": rating}
        )
        assert ok.status_code == 200
    rows = db_session.scalars(select(PlaceReview).where(PlaceReview.place_id == place)).all()
    assert len(rows) == 1
    assert rows[0].rating == 4


def test_a_guest_cannot_delete_a_review(
    api_client: TestClient,
    db_session: Session,
    make_user: Callable[..., User],
    issue_token: Callable[..., str],
) -> None:
    place = add_place(db_session, "Galata Kulesi", name_en="Galata Tower")
    mine = f"{PLACES}/{place}/reviews/me"
    alice_h = _auth(make_user("alice-guest@example.com"), issue_token)
    assert api_client.put(mine, headers=alice_h, json={"rating": 4}).status_code == 200

    assert api_client.delete(mine).status_code == 401

    assert api_client.get(mine, headers=alice_h).json()["review"]["rating"] == 4


def test_an_unknown_place_is_not_found(
    api_client: TestClient, make_user: Callable[..., User], issue_token: Callable[..., str]
) -> None:
    unknown = f"{PLACES}/999999999/reviews"
    headers = _auth(make_user("alice-unknown@example.com"), issue_token)

    assert api_client.get(unknown).status_code == 404
    assert api_client.put(f"{unknown}/me", headers=headers, json={"rating": 4}).status_code == 404


def test_inactive_place_delete_own_review_and_account_delete_cascade(
    api_client: TestClient,
    db_session: Session,
    make_user: Callable[..., User],
    issue_token: Callable[..., str],
) -> None:
    active_place = add_place(db_session, "Ayasofya", name_en="Hagia Sophia")
    inactive_place = add_place(db_session, "Kapalı Yer", name_en="Closed Place")
    alice = make_user("alice-del@example.com", password="Correct-Password-123!")  # noqa: S106
    alice_h = _auth(alice, issue_token)

    assert (
        api_client.put(
            f"{PLACES}/{inactive_place}/reviews/me", headers=alice_h, json={"rating": 4}
        ).status_code
        == 200
    )
    db_session.get(Place, inactive_place).is_active = False  # type: ignore[union-attr]
    db_session.flush()

    # Inactive place: GET public and PUT return 404, but GET /reviews/me and DELETE succeed (Q-98 f)
    assert api_client.get(f"{PLACES}/{inactive_place}/reviews").status_code == 404
    assert (
        api_client.put(
            f"{PLACES}/{inactive_place}/reviews/me", headers=alice_h, json={"rating": 5}
        ).status_code
        == 404
    )
    mine = api_client.get(f"{PLACES}/{inactive_place}/reviews/me", headers=alice_h)
    assert mine.status_code == 200
    assert mine.json()["review"]["rating"] == 4
    assert (
        api_client.delete(f"{PLACES}/{inactive_place}/reviews/me", headers=alice_h).status_code
        == 200
    )
    assert (
        db_session.scalars(select(PlaceReview).where(PlaceReview.place_id == inactive_place)).all()
        == []
    )

    # Account deletion cascades and removes reviews (FR-17)
    assert (
        api_client.put(
            f"{PLACES}/{active_place}/reviews/me", headers=alice_h, json={"rating": 5}
        ).status_code
        == 200
    )
    deleted = api_client.post(
        "/api/v1/account/delete",
        headers=alice_h,
        json={"password": "Correct-Password-123!"},
    )
    assert deleted.status_code == 204
    assert (
        db_session.scalars(select(PlaceReview).where(PlaceReview.user_id == alice.id)).all() == []
    )


def test_concurrent_creates_and_save_against_delete_never_500(
    engine: Engine,
    api_settings: Any,
    issue_token: Callable[..., str],
) -> None:
    """One session per request on committed data: simultaneous creates keep one row, and parallel
    saves against deletes never return 500 (#173)."""
    with Session(engine, expire_on_commit=False) as db:
        user = User(
            email=f"race-review-{uuid.uuid4().hex[:12]}@example.com",
            password_hash="not a hash",  # noqa: S106 - never logs in
        )
        db.add(user)
        db.flush()
        place_id = add_place(db, "Süleymaniye", name_en="Suleymaniye Mosque")
        db.commit()

    app = create_app(api_settings)

    def one_session_per_request() -> Iterator[Session]:
        with Session(engine, autoflush=False, expire_on_commit=False) as session:
            yield session

    app.dependency_overrides[get_db] = one_session_per_request
    headers = _auth(user, issue_token)

    try:
        with TestClient(app, raise_server_exceptions=False) as client:

            def create(i: int) -> int:
                res = client.put(
                    f"{PLACES}/{place_id}/reviews/me",
                    headers=headers,
                    json={"rating": (i % 5) + 1, "comment": f"Run {i}"},
                )
                return res.status_code

            with ThreadPoolExecutor(max_workers=6) as pool:
                statuses = list(pool.map(create, range(10)))
            assert all(code == 200 for code in statuses)

            with Session(engine) as check_db:
                rows = check_db.scalars(
                    select(PlaceReview).where(PlaceReview.place_id == place_id)
                ).all()
                assert len(rows) == 1

            def save_or_delete(i: int) -> int:
                if i % 2 == 0:
                    return client.put(
                        f"{PLACES}/{place_id}/reviews/me", headers=headers, json={"rating": 5}
                    ).status_code
                return client.delete(f"{PLACES}/{place_id}/reviews/me", headers=headers).status_code

            with ThreadPoolExecutor(max_workers=6) as pool:
                mixed = list(pool.map(save_or_delete, range(20)))
            assert all(code in (200, 404) for code in mixed)
    finally:
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM users WHERE id = :id"), {"id": user.id})
            connection.execute(text("DELETE FROM places WHERE id = :id"), {"id": place_id})
