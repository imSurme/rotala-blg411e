"""The draft cleanup with committed data and two connections (WBS-9.1, #71; FR-64, BR-07).

`delete_expired_drafts` runs in the transaction of route generation (WBS-4.4, Q-55), so these
tests call it directly. The data is committed, because a row lock held by another transaction
is only visible across connections (`session` and `make_traveler` in conftest.py).
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session
from tests.integration.backend.saved_routes.route_data import LUNCH, store_route

from app.api.deps import get_owned_route_or_404
from app.models import User
from app.saved_routes.service import delete_expired_drafts

pytestmark = pytest.mark.integration

WEEK = timedelta(days=7)
MICROSECOND = timedelta(microseconds=1)


def remaining(session: Session, routes: dict[str, Any]) -> set[str]:
    ids = session.execute(
        text("SELECT id FROM routes WHERE id = ANY(:ids)"),
        {"ids": [route.id for route in routes.values()]},
    ).scalars()
    found = set(ids)
    return {name for name, route in routes.items() if route.id in found}


def updated_at(session: Session, route: Any) -> datetime:
    return session.execute(
        text("SELECT updated_at FROM routes WHERE id = :id"), {"id": route.id}
    ).scalar_one()


def test_drafts_unchanged_for_7_days_are_deleted_and_saved_routes_kept(
    session: Session, make_traveler: Callable[[], User]
) -> None:
    now = datetime.now(UTC)
    elena, caner = make_traveler(), make_traveler()

    def route(owner: User, age: timedelta, title: str | None = None) -> Any:
        return store_route(session, owner, [[LUNCH]], title=title, updated_at=now - age)

    routes = {
        "draft 8 days": route(elena, timedelta(days=8)),
        "draft 1 µs over 7 days": route(elena, WEEK + MICROSECOND),
        "draft exactly 7 days": route(elena, WEEK),
        "draft 1 µs short of 7 days": route(elena, WEEK - MICROSECOND),
        "draft 6 days": route(elena, timedelta(days=6)),
        "saved 30 days": route(elena, timedelta(days=30), "Old plan"),
        "another traveler's draft 8 days": route(caner, timedelta(days=8)),
    }
    session.commit()

    deleted = delete_expired_drafts(session, now)
    session.commit()

    assert deleted == 4
    assert remaining(session, routes) == {
        "draft 1 µs short of 7 days",
        "draft 6 days",
        "saved 30 days",
    }
    stops = session.execute(
        text("SELECT count(*) FROM route_stops WHERE route_id = :id"),
        {"id": routes["draft 8 days"].id},
    ).scalar_one()
    assert stops == 0


def test_the_cleanup_runs_in_the_callers_transaction(
    session: Session, make_traveler: Callable[[], User]
) -> None:
    now = datetime.now(UTC)
    routes = {"old draft": store_route(session, make_traveler(), [[LUNCH]], updated_at=now - WEEK)}
    session.commit()

    assert delete_expired_drafts(session, now) == 1
    session.rollback()  # e.g. the generation failed

    assert remaining(session, routes) == {"old draft"}


def test_a_draft_that_another_transaction_is_changing_is_not_deleted(
    engine: Engine, session: Session, make_traveler: Callable[[], User]
) -> None:
    now = datetime.now(UTC)
    elena = make_traveler()
    routes = {
        name: store_route(session, elena, [[LUNCH]], updated_at=now - timedelta(days=8))
        for name in ("being edited", "untouched")
    }
    session.commit()

    with engine.connect() as other_tab:
        # Elena edits one old draft; her transaction holds its row until it commits.
        other_tab.execute(
            text("UPDATE routes SET version = version + 1 WHERE id = :id"),
            {"id": routes["being edited"].id},
        )
        session.execute(text("SET LOCAL lock_timeout = '5s'"))  # fail instead of waiting

        deleted = delete_expired_drafts(session, now)
        session.commit()

        assert deleted == 1
        assert remaining(session, routes) == {"being edited"}
        other_tab.commit()

    # Her change counts as a change: the draft is new again, until it is a week old by the
    # database's clock, which set its `updated_at`.
    edited = updated_at(session, routes["being edited"])
    assert delete_expired_drafts(session, now) == 0
    assert delete_expired_drafts(session, edited + WEEK - MICROSECOND) == 0
    assert delete_expired_drafts(session, edited + WEEK) == 1
    session.commit()
    assert remaining(session, routes) == set()


def test_a_draft_that_is_being_opened_is_not_deleted(
    engine: Engine, session: Session, make_traveler: Callable[[], User]
) -> None:
    now = datetime.now(UTC)
    elena = make_traveler()
    routes = {"open in a tab": store_route(session, elena, [[LUNCH]], updated_at=now - WEEK)}
    session.commit()

    with Session(engine) as opening:
        # GET /api/v1/routes/{id} holds the row FOR SHARE while it reads the route.
        get_owned_route_or_404(opening, routes["open in a tab"].id, elena, lock_for_reading=True)
        session.execute(text("SET LOCAL lock_timeout = '5s'"))

        assert delete_expired_drafts(session, now) == 0
        session.commit()
        opening.rollback()

    assert delete_expired_drafts(session, now) == 1
    session.commit()
