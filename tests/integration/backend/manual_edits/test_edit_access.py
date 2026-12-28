"""Who may search and edit, and what an invalid edit gets (WBS-7.1, #73).

FR-14 (a valid token), FR-15 (another user's route gets the same 404 as a missing one, also with
an outdated version), FR-63 (any other version gets 409 and changes nothing) and NFR-12 (a 422
names the field; unknown body fields are rejected). Two edits sent at the same time with the same
version: test_edit_sessions.py.
"""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import text
from sqlalchemy.orm import Session
from tests.integration.backend.manual_edits.conftest import NO_LOGIN
from tests.integration.backend.manual_edits.edit_data import (
    NOT_AUTHENTICATED,
    ROUTE_CHANGED,
    ROUTE_NOT_FOUND,
    ROUTES,
    add_visit,
    assert_field_error,
    bearer,
    move_visit,
    remove_visit,
    search_places,
    snapshot,
)

from app.models import Route

pytestmark = pytest.mark.integration

BIGINT_MAX = 2**63 - 1  # places.id

OPERATIONS = ["search", "remove", "move", "add"]
EDITS = ["remove", "move", "add"]


def request(
    client: TestClient,
    name: str,
    route_id: uuid.UUID,
    places: dict[str, int],
    headers: dict[str, str] | None,
    version: int = 1,
) -> Response:
    """One valid request of each operation on `route_id`."""
    if name == "search":
        return search_places(client, headers, route_id=str(route_id), q="muze")
    if name == "remove":
        return remove_visit(client, route_id, places["hammam"], version, headers)
    if name == "move":
        return move_visit(client, route_id, places["spice_bazaar"], "up", version, headers)
    return add_visit(client, route_id, places["pera"], 2, version, headers)


@pytest.mark.parametrize("name", OPERATIONS)
@pytest.mark.parametrize("token", ["none", "expired", "tampered"])
def test_each_operation_needs_a_valid_token(
    client: TestClient,
    db_session: Session,
    route: Route,
    places: dict[str, int],
    issue_token: Callable[..., str],
    name: str,
    token: str,
) -> None:
    before = snapshot(db_session, route.id)
    valid = issue_token(route.user_id)
    header, payload, signature = valid.split(".")
    headers = {
        "none": None,
        "expired": bearer(issue_token(route.user_id, datetime.now(UTC) - timedelta(minutes=61))),
        "tampered": bearer(
            f"{header}.{payload}.{signature[:-2]}{'AA' if signature[-2:] != 'AA' else 'BB'}"
        ),
    }[token]

    response = request(client, name, route.id, places, headers)

    assert (response.status_code, response.json()) == (401, NOT_AUTHENTICATED)
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert snapshot(db_session, route.id) == before


@pytest.mark.parametrize("name", OPERATIONS)
@pytest.mark.parametrize("asking", ["another traveler", "an administrator", "the owner"])
@pytest.mark.parametrize("version", [1, 99], ids=["the current version", "an outdated version"])
def test_a_route_of_another_user_gets_the_same_404_as_an_unknown_one(
    client: TestClient,
    db_session: Session,
    elena: Any,
    route: Route,
    places: dict[str, int],
    make_user: Callable[..., Any],
    issue_token: Callable[..., str],
    name: str,
    asking: str,
    version: int,
) -> None:
    user, route_id = {
        "another traveler": (make_user("caner@example.com", password_hash=NO_LOGIN), route.id),
        "an administrator": (
            make_user("zeynep@example.com", role="admin", password_hash=NO_LOGIN),
            route.id,
        ),
        "the owner": (elena, uuid.uuid4()),  # an id that does not exist
    }[asking]
    before = snapshot(db_session, route.id)

    # With the route's real version, and with an outdated one: ownership is checked first, so a
    # 409 never reveals the route.
    response = request(
        client, name, route_id, places, bearer(issue_token(user.id)), version=version
    )

    assert (response.status_code, response.json()) == (404, ROUTE_NOT_FOUND)
    assert snapshot(db_session, route.id) == before


@pytest.mark.parametrize("name", EDITS)
@pytest.mark.parametrize("sent", ["an older version", "a newer version"])
def test_an_edit_based_on_another_version_gets_409_and_changes_nothing(
    client: TestClient,
    db_session: Session,
    route: Route,
    places: dict[str, int],
    as_elena: dict[str, str],
    name: str,
    sent: str,
) -> None:
    # Another tab changed the route meanwhile: it is at version 2.
    db_session.execute(text("UPDATE routes SET version = 2 WHERE id = :id"), {"id": route.id})
    before = snapshot(db_session, route.id)

    version = {"an older version": 1, "a newer version": 3}[sent]
    response = request(client, name, route.id, places, as_elena, version=version)

    assert (response.status_code, response.json()) == (409, ROUTE_CHANGED)
    assert snapshot(db_session, route.id) == before


@pytest.mark.parametrize("name", ["move", "add"])
def test_an_unknown_body_field_is_rejected(
    client: TestClient,
    db_session: Session,
    route: Route,
    places: dict[str, int],
    as_elena: dict[str, str],
    name: str,
) -> None:
    before = snapshot(db_session, route.id)
    url, body = {
        "move": (
            f"{ROUTES}/{route.id}/visits/{places['spice_bazaar']}/move",
            {"version": 1, "direction": "up"},
        ),
        "add": (
            f"{ROUTES}/{route.id}/visits",
            {"version": 1, "place_id": places["pera"], "day": 2},
        ),
    }[name]

    response = client.post(url, json={**body, "note": "after lunch"}, headers=as_elena)

    assert_field_error(response, ["body", "note"], "extra_forbidden")
    assert snapshot(db_session, route.id) == before


INVALID_REQUESTS: dict[str, tuple[Callable[..., Response], list[Any]]] = {
    "a direction other than up or down": (
        lambda c, r, p, h: move_visit(c, r.id, p["spice_bazaar"], "left", 1, h),
        ["body", "direction"],
    ),
    "a version of 0": (
        lambda c, r, p, h: move_visit(c, r.id, p["spice_bazaar"], "up", 0, h),
        ["body", "version"],
    ),
    "a version sent as text": (
        lambda c, r, p, h: move_visit(c, r.id, p["spice_bazaar"], "up", "1", h),
        ["body", "version"],
    ),
    "no version in the body": (
        lambda c, r, p, h: c.post(
            f"{ROUTES}/{r.id}/visits/{p['spice_bazaar']}/move", json={"direction": "up"}, headers=h
        ),
        ["body", "version"],
    ),
    "a day that is not a number": (
        lambda c, r, p, h: add_visit(c, r.id, p["pera"], "two", 1, h),
        ["body", "day"],
    ),
    "no place to add": (
        lambda c, r, p, h: c.post(
            f"{ROUTES}/{r.id}/visits", json={"version": 1, "day": 2}, headers=h
        ),
        ["body", "place_id"],
    ),
    "no day to add to": (
        lambda c, r, p, h: c.post(
            f"{ROUTES}/{r.id}/visits", json={"version": 1, "place_id": p["pera"]}, headers=h
        ),
        ["body", "day"],
    ),
    "no version in the query": (
        lambda c, r, p, h: c.delete(f"{ROUTES}/{r.id}/visits/{p['hammam']}", headers=h),
        ["query", "version"],
    ),
    "a version of 0 in the query": (
        lambda c, r, p, h: remove_visit(c, r.id, p["hammam"], 0, h),
        ["query", "version"],
    ),
    "a place id that is not a number": (
        lambda c, r, p, h: remove_visit(c, r.id, "hammam", 1, h),
        ["path", "place_id"],
    ),
    "a route id that is not a UUID": (
        lambda c, r, p, h: move_visit(c, "not-a-uuid", p["spice_bazaar"], "up", 1, h),
        ["path", "route_id"],
    ),
    # Place ids that cannot exist (places.id is a bigint) are refused before the route is locked,
    # so even an outdated version (99) gets 422, never 409 or a 500 from the database.
    "a place id of 0 to remove": (
        lambda c, r, p, h: remove_visit(c, r.id, 0, 99, h),
        ["path", "place_id"],
    ),
    "a place id above bigint to move": (
        lambda c, r, p, h: move_visit(c, r.id, BIGINT_MAX + 1, "up", 99, h),
        ["path", "place_id"],
    ),
    "a place id above bigint to add": (
        lambda c, r, p, h: add_visit(c, r.id, BIGINT_MAX + 1, 2, 99, h),
        ["body", "place_id"],
    ),
}


@pytest.mark.parametrize("case", INVALID_REQUESTS)
def test_a_422_names_the_field_and_changes_nothing(
    client: TestClient,
    db_session: Session,
    route: Route,
    places: dict[str, int],
    as_elena: dict[str, str],
    case: str,
) -> None:
    before = snapshot(db_session, route.id)
    send, loc = INVALID_REQUESTS[case]

    response = send(client, route, places, as_elena)

    assert_field_error(response, loc)
    assert snapshot(db_session, route.id) == before
