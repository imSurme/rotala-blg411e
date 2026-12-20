"""Integration tests for place reviews (FR-67, FR-68, #173) and favorite places."""

import logging
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from tests.integration.backend.saved_routes.route_data import add_place

from app.models import Place, PlaceFavorite, PlaceReview, User
from app.schemas.community import NEUTRAL_AUTHOR_LABEL, REVIEW_COMMENT_MAX_LENGTH

pytestmark = pytest.mark.integration

PLACES = "/api/v1/places"
FAVORITES = "/api/v1/favorites"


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

    # Empty state for guest
    empty = api_client.get(f"{PLACES}/{pierre_loti}/reviews")
    assert empty.status_code == 200
    assert empty.json()["review_count"] == 0
    assert empty.json()["average_rating"] is None
    assert empty.json()["reviews"] == []

    # Guest write rejected with 401 and zero stored change
    guest_put = api_client.put(f"{PLACES}/{pierre_loti}/reviews/me", json={"rating": 5})
    assert guest_put.status_code == 401
    assert db_session.scalars(select(PlaceReview)).all() == []

    # Alice (4) and Bob (5) review Pierre Loti Hill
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

    # Guest sees both reviews and 4.5 average, with zero PII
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

    # Pagination keeps overall count and average
    paged = api_client.get(f"{PLACES}/{pierre_loti}/reviews", params={"limit": 1, "offset": 0})
    assert paged.status_code == 200
    assert paged.json()["review_count"] == 2
    assert paged.json()["average_rating"] == 4.5
    assert len(paged.json()["reviews"]) == 1

    # Updating 4 -> 3 changes average to 4.0; deleting 3 leaves 5.0; deleting last restores empty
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

    # Other place is unaffected
    other_res = api_client.get(f"{PLACES}/{other}/reviews")
    assert other_res.status_code == 200
    assert other_res.json()["review_count"] == 0


def test_review_validation_ownership_and_no_log_leak(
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

    sentinel = "PRIVATE_REVIEW_SENTINEL_98765"
    with caplog.at_level(logging.DEBUG):
        res = api_client.put(
            f"{PLACES}/{place}/reviews/me",
            headers=alice_h,
            json={"rating": 5, "comment": sentinel},
        )
    assert res.status_code == 200
    assert all(sentinel not in record.getMessage() for record in caplog.records)

    # Bob cannot delete Alice's review (he has none -> 404) and Alice's review remains
    assert api_client.delete(f"{PLACES}/{place}/reviews/me", headers=bob_h).status_code == 404
    assert (
        api_client.get(f"{PLACES}/{place}/reviews/me", headers=alice_h).json()["review"] is not None
    )

    # Extra author_id / user_id rejected
    bad_owner = api_client.put(
        f"{PLACES}/{place}/reviews/me",
        headers=bob_h,
        json={"rating": 1, "user_id": str(alice.id)},
    )
    assert bad_owner.status_code == 422

    # Invalid ratings, NUL char, and >1000 chars rejected without changing average
    for payload in [
        {"rating": 0},
        {"rating": 6},
        {"rating": 4.5},
        {"rating": 5, "comment": "bad\x00comment"},
        {"rating": 5, "comment": "ğ" * (REVIEW_COMMENT_MAX_LENGTH + 1)},
    ]:
        bad = api_client.put(f"{PLACES}/{place}/reviews/me", headers=bob_h, json=payload)
        assert bad.status_code == 422

    # Oversized BIGINT path/query params return 422 instead of 500
    too_big = 2**63
    assert api_client.get(f"{PLACES}/{too_big}/reviews").status_code == 422
    assert (
        api_client.get(f"{PLACES}/{place}/reviews", params={"offset": too_big}).status_code == 422
    )

    # Repeated upserts by same user produce exactly one row
    for rating in (1, 5, 4):
        ok = api_client.put(
            f"{PLACES}/{place}/reviews/me", headers=alice_h, json={"rating": rating}
        )
        assert ok.status_code == 200
    rows = db_session.scalars(select(PlaceReview).where(PlaceReview.place_id == place)).all()
    assert len(rows) == 1
    assert rows[0].rating == 4


def test_inactive_place_and_favorites_lifecycle_and_account_delete_cascade(
    api_client: TestClient,
    db_session: Session,
    make_user: Callable[..., User],
    issue_token: Callable[..., str],
) -> None:
    active_place = add_place(db_session, "Ayasofya", name_en="Hagia Sophia")
    inactive_place = add_place(db_session, "Kapalı Yer", name_en="Closed Place")
    db_session.get(Place, inactive_place).is_active = False  # type: ignore[union-attr]
    db_session.flush()

    alice = make_user("alice-fav@example.com", password="Correct-Password-123!")  # noqa: S106
    bob = make_user("bob-fav@example.com")
    alice_h = _auth(alice, issue_token)
    bob_h = _auth(bob, issue_token)

    # Inactive place -> 404 for public reads, posting/editing reviews, and adding favorites,
    # but a traveler can still delete their own existing review (Q-96 / FR-17)
    db_session.get(Place, inactive_place).is_active = True  # type: ignore[union-attr]
    db_session.flush()
    assert (
        api_client.put(
            f"{PLACES}/{inactive_place}/reviews/me", headers=alice_h, json={"rating": 4}
        ).status_code
        == 200
    )
    db_session.get(Place, inactive_place).is_active = False  # type: ignore[union-attr]
    db_session.flush()
    assert api_client.get(f"{PLACES}/{inactive_place}/reviews").status_code == 404
    assert (
        api_client.put(
            f"{PLACES}/{inactive_place}/reviews/me", headers=alice_h, json={"rating": 5}
        ).status_code
        == 404
    )
    assert api_client.put(f"{FAVORITES}/{inactive_place}", headers=alice_h).status_code == 404
    assert (
        api_client.delete(f"{PLACES}/{inactive_place}/reviews/me", headers=alice_h).status_code
        == 200
    )
    assert (
        db_session.scalars(select(PlaceReview).where(PlaceReview.place_id == inactive_place)).all()
        == []
    )

    # Guest favorites -> 401
    assert api_client.get(FAVORITES).status_code == 401
    assert api_client.put(f"{FAVORITES}/{active_place}").status_code == 401

    # Add & idempotent re-add favorite, isolated per user
    assert api_client.put(f"{FAVORITES}/{active_place}", headers=alice_h).json() == {
        "place_id": active_place,
        "is_favorite": True,
    }
    assert api_client.put(f"{FAVORITES}/{active_place}", headers=alice_h).status_code == 200
    alice_favs = api_client.get(FAVORITES, headers=alice_h).json()["favorites"]
    assert [f["place_id"] for f in alice_favs] == [active_place]
    assert api_client.get(FAVORITES, headers=bob_h).json()["favorites"] == []

    # Remove favorite (idempotent)
    removed = api_client.delete(f"{FAVORITES}/{active_place}", headers=alice_h)
    assert removed.status_code == 200
    assert removed.json() == {"place_id": active_place, "is_favorite": False}
    assert api_client.delete(f"{FAVORITES}/{active_place}", headers=alice_h).status_code == 200
    assert api_client.get(FAVORITES, headers=alice_h).json()["favorites"] == []

    # Re-add favorite and add a review too, then delete account -> both cascade away
    assert api_client.put(f"{FAVORITES}/{active_place}", headers=alice_h).status_code == 200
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
        db_session.scalars(select(PlaceFavorite).where(PlaceFavorite.user_id == alice.id)).all()
        == []
    )
    assert (
        db_session.scalars(select(PlaceReview).where(PlaceReview.user_id == alice.id)).all() == []
    )
