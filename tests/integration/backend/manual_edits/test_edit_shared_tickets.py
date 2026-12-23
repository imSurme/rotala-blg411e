"""Manual edits and the palace tickets of Q-54 (#167, PO 15 Dec): the traveler never pays twice.

Hagia Irene costs 0 TL on Topkapı Palace's day. A visit that stays keeps its planned cost (FR-43),
but a covered visit is priced again with every edit, so it is charged once its palace is gone.
"""

from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session
from tests.integration.backend.manual_edits.edit_data import (
    add_filler,
    add_visit,
    assert_totals,
    ok,
    remove_visit,
    stop_of,
    visits,
    warnings_by_place,
)

from app.models import Route

pytestmark = pytest.mark.integration


def _as(db: Session, place_id: int, osm_type: str, osm_id: int, fee: str | None) -> None:
    db.execute(
        text("UPDATE places SET osm_type = :t, osm_id = :i WHERE id = :p"),
        {"t": osm_type, "i": osm_id, "p": place_id},
    )
    if fee is not None:
        db.execute(
            text("UPDATE place_fees SET amount = :a WHERE place_id = :p"),
            {"a": Decimal(fee), "p": place_id},
        )


@pytest.fixture
def hagia_irene(db_session: Session, places: dict[str, int]) -> int:
    _as(db_session, places["topkapi"], "way", 335415778, None)
    irene = add_filler(db_session, 41)
    _as(db_session, irene, "relation", 4742554, "1050.00")
    return irene


def test_hagia_irene_added_on_topkapi_palaces_day_costs_nothing(
    client: TestClient,
    route: Route,
    places: dict[str, int],
    hagia_irene: int,
    as_elena: dict[str, str],
) -> None:
    body = ok(add_visit(client, route.id, hagia_irene, 1, 1, as_elena))

    assert hagia_irene in visits(body)[0]
    assert places["topkapi"] in visits(body)[0]
    assert stop_of(body, hagia_irene)[1]["cost_try"] == "0.00"
    assert stop_of(body, places["topkapi"])[1]["cost_try"] == "1500.00"  # planned (FR-43)
    assert hagia_irene not in warnings_by_place(body)
    assert_totals(body)


def test_hagia_irene_added_on_another_day_costs_its_ticket(
    client: TestClient, route: Route, hagia_irene: int, as_elena: dict[str, str]
) -> None:
    body = ok(add_visit(client, route.id, hagia_irene, 2, 1, as_elena))

    assert stop_of(body, hagia_irene)[1]["cost_try"] == "1050.00"
    assert_totals(body)


def test_removing_topkapi_palace_charges_hagia_irene_its_ticket(
    client: TestClient,
    route: Route,
    places: dict[str, int],
    hagia_irene: int,
    as_elena: dict[str, str],
) -> None:
    ok(add_visit(client, route.id, hagia_irene, 1, 1, as_elena))

    body: dict[str, Any] = ok(remove_visit(client, route.id, places["topkapi"], 2, as_elena))

    assert stop_of(body, hagia_irene)[1]["cost_try"] == "1050.00"
    assert_totals(body)
