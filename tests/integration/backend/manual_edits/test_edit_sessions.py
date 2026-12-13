"""Edits with one database session per request, as in the app (WBS-7.1, #73).

The other edit tests share one rolled-back session with the app, so they cannot show what another
request sees. Here the data is committed and each request gets its own session, so the tests show
that a successful edit is committed for every later request, that an edit is one transaction
(NFR-05) and that two edits sent at the same time with the same version give exactly one success
(FR-63, the row lock of `lock_route_for_change`).
"""

import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session
from tests.integration.backend.manual_edits.edit_data import (
    ROUTES,
    THREE_DAYS_AGO,
    FakeOrs,
    add_places,
    add_visit,
    bearer,
    move_visit,
    ok,
    ors_client,
    remove_visit,
    snapshot,
    store_elena_route,
    stored_visits,
    visits,
    wait_for_route_lock_waiters,
)

from app.models import Route, User

pytestmark = pytest.mark.integration


@dataclass
class Committed:
    user: User
    places: dict[str, int]
    route: Route


@dataclass
class Sessions:
    """How each request's session is made; a test may replace it."""

    make: Callable[[], Session]


@pytest.fixture
def committed(engine: Engine) -> Iterator[Committed]:
    """Elena, the places and her route, committed; deleted after the test."""
    with Session(engine, expire_on_commit=False) as db:
        user = User(
            email=f"manual-edits-{uuid.uuid4().hex[:12]}@example.com",
            password_hash="not a hash",  # noqa: S106 - never logs in
        )
        db.add(user)
        db.flush()
        places = add_places(db)
        route = store_elena_route(db, user, places)
        db.commit()
    yield Committed(user, places, route)
    with engine.begin() as connection:
        # The route and its stops go with the user; hours, fees and travel times with the places.
        connection.execute(text("DELETE FROM users WHERE id = :id"), {"id": user.id})
        connection.execute(
            text("DELETE FROM places WHERE id = ANY(:ids)"), {"ids": list(places.values())}
        )


@pytest.fixture
def sessions(engine: Engine) -> Sessions:
    return Sessions(lambda: Session(engine, autoflush=False, expire_on_commit=False))


@pytest.fixture
def client(api_settings: Any, sessions: Sessions, fake_ors: FakeOrs) -> Iterator[TestClient]:
    """The app with its own session for every request and the fake ORS."""
    from app.api.deps import get_ors_client
    from app.db.session import get_db
    from app.main import create_app

    app = create_app(api_settings)

    def one_session_per_request() -> Iterator[Session]:
        with sessions.make() as db:
            yield db

    app.dependency_overrides[get_db] = one_session_per_request
    app.dependency_overrides[get_ors_client] = lambda: ors_client(fake_ors)
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture
def headers(committed: Committed, issue_token: Callable[..., str]) -> dict[str, str]:
    return bearer(issue_token(committed.user.id))


def travel_time_rows(engine: Engine, places: dict[str, int]) -> int:
    with Session(engine) as other:
        return other.execute(
            text("SELECT count(*) FROM travel_times WHERE origin_place_id = ANY(:ids)"),
            {"ids": list(places.values())},
        ).scalar_one()


EDITS: dict[str, Callable[[TestClient, Route, dict[str, int], dict[str, str]], Response]] = {
    "remove": lambda c, r, p, h: remove_visit(c, r.id, p["hammam"], 1, h),
    "move": lambda c, r, p, h: move_visit(c, r.id, p["spice_bazaar"], "up", 1, h),
    "add": lambda c, r, p, h: add_visit(c, r.id, p["pera"], 2, 1, h),
}


@pytest.mark.parametrize("edit", EDITS)
def test_a_successful_edit_is_there_for_every_later_request(
    engine: Engine,
    client: TestClient,
    committed: Committed,
    headers: dict[str, str],
    edit: str,
) -> None:
    route, places = committed.route, committed.places

    body = ok(EDITS[edit](client, route, places, headers))

    stored = snapshot(engine, route.id)
    assert stored["route"]["version"] == 2
    assert stored["route"]["updated_at"] > THREE_DAYS_AGO
    assert stored_visits(engine, route.id) == visits(body)
    constraints = stored["route"]["constraints"]
    if edit == "remove":
        assert places["hammam"] in constraints["removed_place_ids"]
    if edit == "add":
        assert places["pera"] in constraints["required_place_ids"]
    assert ok(client.get(f"{ROUTES}/{route.id}", headers=headers)) == body


def test_a_failure_before_the_commit_leaves_everything_as_it_was(
    engine: Engine,
    client: TestClient,
    committed: Committed,
    headers: dict[str, str],
    sessions: Sessions,
) -> None:
    """The commit fails after the new stops, route row and travel times were flushed (NFR-05)."""
    route, places = committed.route, committed.places
    before = snapshot(engine, route.id)
    assert travel_time_rows(engine, places) == 0
    seen: dict[str, Any] = {}

    class CommitFails(Session):
        def commit(self) -> None:
            self.flush()
            seen["day 1"] = (
                self.execute(
                    text(
                        "SELECT place_id FROM route_stops WHERE route_id = :id AND day_number = 1"
                        " AND kind = 'visit' ORDER BY position"
                    ),
                    {"id": route.id},
                )
                .scalars()
                .all()
            )
            seen["travel times"] = self.execute(
                text("SELECT count(*) FROM travel_times WHERE origin_place_id = ANY(:ids)"),
                {"ids": list(places.values())},
            ).scalar_one()
            raise RuntimeError("the connection was lost before the commit")

    sessions.make = lambda: CommitFails(engine, autoflush=False, expire_on_commit=False)

    response = remove_visit(client, route.id, places["hammam"], 1, headers)

    assert response.status_code == 500
    # The edit had written its stops and travel times in its transaction ...
    assert seen["day 1"] == [places["topkapi"], places["hagia_sophia"]]
    assert seen["travel times"] > 0
    # ... and a new session sees none of it.
    assert snapshot(engine, route.id) == before
    assert travel_time_rows(engine, places) == 0


def test_two_edits_with_the_same_version_give_exactly_one_success(
    engine: Engine,
    client: TestClient,
    committed: Committed,
    headers: dict[str, str],
) -> None:
    """Both wait for the route's row lock; the second then finds version 2 and gets 409."""
    route, places = committed.route, committed.places

    both_waited = False
    with Session(engine) as other_tab:
        other_tab.execute(text("SELECT id FROM routes WHERE id = :id FOR UPDATE"), {"id": route.id})
        with ThreadPoolExecutor(max_workers=2) as pool:
            try:
                moved = pool.submit(
                    move_visit, client, route.id, places["spice_bazaar"], "up", 1, headers
                )
                removed = pool.submit(remove_visit, client, route.id, places["hammam"], 1, headers)
                both_waited = wait_for_route_lock_waiters(engine, 2)
            finally:
                other_tab.rollback()  # always, or the edits would wait for ever
            responses = [moved.result(), removed.result()]

    statuses = sorted(response.status_code for response in responses)
    assert both_waited, f"the edits did not wait for the route's row lock: {statuses}"
    assert statuses == [200, 409]
    winner = next(response.json() for response in responses if response.status_code == 200)
    assert snapshot(engine, route.id)["route"]["version"] == 2
    # Only the winner's stops are stored: nothing of the refused edit leaked in.
    assert stored_visits(engine, route.id) == visits(winner)
    assert ok(client.get(f"{ROUTES}/{route.id}", headers=headers)) == winner
