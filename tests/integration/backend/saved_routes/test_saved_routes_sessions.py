"""The saved-route endpoints with one database session per request, as in the app (WBS-9.1, #71).

The other API tests share one session between the app and the test (`db_session`), so they
cannot show what another request or another tab sees. Here each request gets its own session
and the data is committed (conftest.py), so the tests show that a saved title is there for a
later request (FR-59), that a failure while the answer is built changes nothing, that a stale
copy of a route never passes the version check, and that a route being read or changed is held
against other changes (FR-63).
"""

from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from tests.integration.backend.saved_routes.route_data import LUNCH, store_route

from app.api.deps import get_owned_route_or_404, lock_route_for_change
from app.api.routes import routes as routes_module
from app.models import Route, User

pytestmark = pytest.mark.integration

ROUTES = "/api/v1/routes"
THREE_DAYS_AGO = datetime.now(UTC).replace(microsecond=0) - timedelta(days=3)


@pytest.fixture
def client(engine: Engine, api_settings: Any) -> Iterator[TestClient]:
    """The app with its own session for every request, closed after the response."""
    from app.db.session import get_db
    from app.main import create_app

    app = create_app(api_settings)

    def one_session_per_request() -> Iterator[Session]:
        with Session(engine, autoflush=False, expire_on_commit=False) as db:
            yield db

    app.dependency_overrides[get_db] = one_session_per_request
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


@pytest.fixture
def elena(session: Session, make_traveler: Callable[[], User]) -> User:
    user = make_traveler()
    session.commit()
    return user


@pytest.fixture
def headers(elena: User, issue_token: Callable[..., str]) -> dict[str, str]:
    return {"Authorization": f"Bearer {issue_token(elena.id)}"}


def committed_route(session: Session, user: User, title: str | None = None) -> Route:
    route = store_route(session, user, [[LUNCH]], title=title, updated_at=THREE_DAYS_AGO)
    session.commit()
    return route


def as_stored(engine: Engine, route: Route) -> Any:
    """The route row as a new session sees it."""
    with Session(engine) as other:
        return other.execute(
            text("SELECT status, title, version, updated_at FROM routes WHERE id = :id"),
            {"id": route.id},
        ).one()


def test_a_saved_draft_is_there_for_every_later_request(
    engine: Engine,
    client: TestClient,
    session: Session,
    elena: User,
    headers: dict[str, str],
) -> None:
    draft = committed_route(session, elena)

    response = client.patch(
        f"{ROUTES}/{draft.id}", json={"version": 1, "title": "Cultural Istanbul"}, headers=headers
    )

    assert response.status_code == 200
    status, title, version, updated_at = as_stored(engine, draft)
    assert (status, title, version) == ("saved", "Cultural Istanbul", 2)
    assert updated_at > THREE_DAYS_AGO
    assert datetime.fromisoformat(response.json()["updated_at"]) == updated_at
    listed = client.get(ROUTES, headers=headers).json()["saved"]
    assert [(row["id"], row["version"]) for row in listed] == [(str(draft.id), 2)]


def test_a_failure_while_the_answer_is_built_changes_nothing(
    engine: Engine,
    client: TestClient,
    session: Session,
    elena: User,
    headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    draft = committed_route(session, elena)

    def broken(db: Session, route: Route) -> None:
        raise RuntimeError("the answer could not be built")

    monkeypatch.setattr(routes_module, "stored_route", broken)

    response = client.patch(
        f"{ROUTES}/{draft.id}", json={"version": 1, "title": "Cultural Istanbul"}, headers=headers
    )

    assert response.status_code == 500
    assert as_stored(engine, draft) == ("draft", None, 1, THREE_DAYS_AGO)


def test_a_stale_copy_of_the_route_never_passes_the_version_check(
    engine: Engine,
    client: TestClient,
    session: Session,
    elena: User,
    headers: dict[str, str],
) -> None:
    route = committed_route(session, elena, "Old plan")

    with Session(engine, autoflush=False) as first_tab:
        stale = first_tab.get(Route, route.id)  # kept, so the session keeps this copy
        assert stale is not None
        assert stale.version == 1
        renamed = client.patch(
            f"{ROUTES}/{route.id}", json={"version": 1, "title": "Renamed"}, headers=headers
        )
        assert renamed.json()["version"] == 2

        with pytest.raises(HTTPException) as conflict:
            lock_route_for_change(first_tab, route.id, elena, 1)
        first_tab.rollback()
        locked = lock_route_for_change(first_tab, route.id, elena, 2)

        assert conflict.value.status_code == 409
        assert (locked.version, locked.title) == (2, "Renamed")
        first_tab.rollback()


@pytest.mark.parametrize("held_by", ["a request that opens it", "a request that changes it"])
def test_a_route_being_read_or_changed_is_held_against_other_changes(
    engine: Engine, session: Session, elena: User, held_by: str
) -> None:
    route = committed_route(session, elena, "Old plan")

    with Session(engine) as first:
        if held_by == "a request that opens it":
            get_owned_route_or_404(first, route.id, elena, lock_for_reading=True)
        else:
            lock_route_for_change(first, route.id, elena, 1)

        with engine.connect() as second:
            second.execute(text("SET LOCAL lock_timeout = '1s'"))
            with pytest.raises(OperationalError, match="lock timeout"):
                second.execute(
                    text("UPDATE routes SET title = 'Other tab' WHERE id = :id"), {"id": route.id}
                )
        first.rollback()

    assert as_stored(engine, route)[1:3] == ("Old plan", 1)
