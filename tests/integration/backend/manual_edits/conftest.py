"""Fixtures of the manual edit tests (WBS-7.1, #73): Elena, her places and route, the fake ORS.

`client` is the app on the shared, rolled-back `db_session` (tests/conftest.py) with the fake
ORS as its routing client, so no test calls the network. The edit endpoints get their routing
client from the dependency `get_ors_client` in `app.api.deps` (WBS-7.1); the search needs none
and uses `api_client`.
"""

from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from tests.integration.backend.manual_edits.edit_data import (
    PLACES,
    FakeOrs,
    add_places,
    bearer,
    ors_client,
    store_elena_route,
)

from app.models import Route

NO_LOGIN = "not a password hash"


@pytest.fixture
def fake_ors() -> FakeOrs:
    return FakeOrs()


@pytest.fixture
def client(api_app: Any, fake_ors: FakeOrs) -> Iterator[TestClient]:
    """The app on `db_session` whose routing client is the fake ORS."""
    from app.api.deps import get_ors_client

    api_app.dependency_overrides[get_ors_client] = lambda: ors_client(fake_ors)
    with TestClient(api_app) as test_client:
        yield test_client


@pytest.fixture
def elena(make_user: Callable[..., Any]) -> Any:
    """Elena; she never logs in here (tokens are issued directly), so no Argon2 hash is needed."""
    return make_user("elena@example.com", password_hash=NO_LOGIN)


@pytest.fixture
def as_elena(elena: Any, issue_token: Callable[..., str]) -> dict[str, str]:
    return bearer(issue_token(elena.id))


@pytest.fixture
def places(db_session: Session) -> dict[str, int]:
    """Every place of `PLACES` by key."""
    return add_places(db_session)


@pytest.fixture
def keys(places: dict[str, int]) -> dict[int, str]:
    """The key of each place by id."""
    return {place_id: key for key, place_id in places.items()}


@pytest.fixture
def minutes(places: dict[str, int]) -> dict[int, int]:
    """The visit minutes of each place by id."""
    return {place_id: PLACES[key].visit_minutes for key, place_id in places.items()}


@pytest.fixture
def route(db_session: Session, elena: Any, places: dict[str, int]) -> Route:
    """Elena's 3-day draft (`store_elena_route`), at version 1."""
    return store_elena_route(db_session, elena, places)
