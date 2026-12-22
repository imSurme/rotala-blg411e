"""Manual edits and FR-41's warnings (Q-37): a stored warning that names a required place left out
of the timeline stays with every edit, until the traveler adds that place by hand."""

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session
from tests.integration.backend.manual_edits.edit_data import add_visit, ok, visits

from app.models import Route

pytestmark = pytest.mark.integration


def _left_out(db: Session, route: Route, *warnings: dict[str, Any]) -> None:
    db.execute(
        text("UPDATE routes SET warnings = warnings || CAST(:w AS jsonb) WHERE id = :id"),
        {"w": json.dumps(list(warnings)), "id": route.id},
    )
    db.expire(route)


def test_a_required_place_added_by_hand_loses_its_warning_and_the_others_stay(
    client: TestClient,
    db_session: Session,
    route: Route,
    places: dict[str, int],
    as_elena: dict[str, str],
) -> None:
    _left_out(
        db_session,
        route,
        {"code": "REQUIRED_PLACE_NOT_SCHEDULED", "place_id": places["pera"]},
        {"code": "REQUIRED_PLACE_CLOSED", "place_id": places["belgrad_forest"]},
    )

    body = ok(add_visit(client, route.id, places["pera"], 2, 1, as_elena))

    assert places["pera"] in visits(body)[1]
    named = [(w["code"], w["place_id"]) for w in body["route"]["warnings"] if w.get("place_id")]
    assert named == [("REQUIRED_PLACE_CLOSED", places["belgrad_forest"])]
    stored = db_session.scalar(text("SELECT warnings FROM routes WHERE id = :id"), {"id": route.id})
    assert {"code": "REQUIRED_PLACE_CLOSED", "place_id": places["belgrad_forest"]} in stored
    assert all(w.get("place_id") != places["pera"] for w in stored)
