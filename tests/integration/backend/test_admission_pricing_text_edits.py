"""The smart assistant's actions on routes priced by admission pricing (CR-16 with CR-07; FR-43,
FR-45, FR-70; review of PR #230).

Each test runs with admission pricing on (a synthetic catalog) and off: a visitor-type change
reprices and re-chooses the card, a new start date moves the card's window, kept visits keep their
planned fee (FR-43) while a new visit gets the current tariff, and an accommodation stop keeps the
snapshot's positions in step with the visits.
"""

import json
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import select, update
from tests.integration.backend.generation.support import (
    ScriptedLLM,
    answer,
    insert_places,
    offline,
    share_sessions,
    use_llm,
)

from app.models import Place, PlaceFee, Route
from app.route_engine import admission_catalog as catalogs
from app.route_engine.admission_catalog import (
    AdmissionCatalog,
    CardPolicy,
    Coverage,
    ValidityPolicy,
)
from app.schemas.admission_pricing import SourceEvidence

pytestmark = pytest.mark.integration
ROUTES = "/api/v1/routes"
D = Decimal
DAY = date(2026, 12, 20)
SOURCE = SourceEvidence(source_url="https://example.test/tariffs", checked_at=DAY)
Setup = tuple[Any, dict[str, str], list[int]]
STAY = {"lat": 41.0050, "lon": 28.9760, "name": "Test stay"}


@pytest.fixture(params=[True, False], ids=["pricing_on", "pricing_off"])
def enabled(request: pytest.FixtureRequest) -> bool:
    return request.param


@pytest.fixture
def api_settings(api_settings: Any, enabled: bool) -> Any:
    return offline(api_settings).model_copy(
        update={
            "admission_pricing_enabled": enabled,
            "eur_try_rate": D("40"),
            "gemini_api_key": None,
            "groq_api_key": None,
        }
    )


@pytest.fixture
def setup(
    api_app: Any,
    api_client: Any,
    db_session: Any,
    make_user: Any,
    issue_token: Any,
    set_clock: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> Setup:
    set_clock(datetime(2026, 12, 19, 12, tzinfo=UTC))
    share_sessions(api_app, db_session)
    user = make_user("assistant-pricing@example.test")
    headers = {"Authorization": f"Bearer {issue_token(user.id)}"}
    places = insert_places(db_session, 6, visit_minutes=45)
    identities = tuple(
        db_session.execute(select(Place.osm_type, Place.osm_id).where(Place.id.in_(places)))
    )
    for place_id in places:
        db_session.add_all(
            [
                PlaceFee(
                    place_id=place_id,
                    visitor_type="foreign",
                    amount=D("40"),
                    currency="EUR",
                    is_synthetic=False,
                    source_url=SOURCE.source_url,
                    checked_at=DAY,
                ),
                PlaceFee(
                    place_id=place_id,
                    visitor_type="citizen",
                    amount=D("100"),
                    currency="TRY",
                    is_synthetic=True,
                ),
            ]
        )
    db_session.execute(update(Place).where(Place.id.in_(places)).values(fee_status="synthetic"))
    db_session.flush()
    card = CardPolicy(
        code="test_pass",
        amount=D("50"),
        currency="EUR",
        source=SOURCE,
        validity=ValidityPolicy("calendar_days", 5),
        coverage={tuple(identity): Coverage(source=SOURCE) for identity in identities},
    )
    monkeypatch.setattr(catalogs, "PRODUCTION_CATALOG", AdmissionCatalog(cards={"foreign": card}))
    return api_client, headers, places


def generate(api_app: Any, setup: Setup, *, days: int = 1, stay: bool = False) -> Any:
    client, headers, places = setup
    plan = [places[:2], places[2:4]][:days]
    use_llm(api_app, ScriptedLLM(answer(*plan)))
    body = {
        "start_date": DAY.isoformat(),
        "day_count": days,
        "visitor_type": "foreign",
        "interests": ["museum"],
        "pace": "normal",
        "budget_try": "15000",
        "budget_level": "mid_range",
    }
    if stay:
        body["accommodation"] = STAY
    response = client.post(ROUTES, headers=headers, json=body)
    assert response.status_code == 201, response.text
    return response.json()


def edit(api_app: Any, setup: Setup, route: Any, *changes_: dict[str, Any]) -> Any:
    client, headers, _ = setup
    use_llm(api_app, ScriptedLLM(json.dumps({"kind": "changes", "changes": list(changes_)})))
    response = client.post(
        f"{ROUTES}/{route['id']}/text-edits",
        headers=headers,
        json={"version": route["version"], "text": "edit", "language": "en"},
    )
    assert response.status_code == 200, response.text
    return response.json()


def visit_costs(route: Any) -> list[Decimal | None]:
    return [
        D(stop["cost_try"]) if stop["cost_try"] is not None else None
        for day in route["route"]["days"]
        for stop in day["stops"]
        if stop["kind"] == "visit"
    ]


def test_a_visitor_type_round_trip_reprices_and_rechooses_the_card(
    api_app: Any, setup: Setup, enabled: bool
) -> None:
    draft = generate(api_app, setup)
    if enabled:
        assert draft["route"]["admission_pricing"]["selected_option"] == "card"
    citizen = edit(api_app, setup, draft, {"type": "set_visitor_type", "visitor_type": "citizen"})
    assert citizen["status"] == "applied", citizen
    route = citizen["route"]
    assert route["trip"]["visitor_type"] == "citizen"
    assert visit_costs(route) == [D("100.00"), D("100.00")]
    snapshot = route["route"].get("admission_pricing")
    if enabled:
        assert snapshot["visitor_type"] == "citizen"
        assert snapshot["purchase"] is None
        assert snapshot["selected_option"] == "single_tickets"
    else:
        assert snapshot is None
    back = edit(api_app, setup, route, {"type": "set_visitor_type", "visitor_type": "foreign"})
    assert back["status"] == "applied", back
    assert visit_costs(back["route"]) == [D("1600.00"), D("1600.00")]
    if enabled:
        assert back["route"]["route"]["admission_pricing"]["selected_option"] == "card"


def test_a_new_start_date_moves_the_card_window(api_app: Any, setup: Setup, enabled: bool) -> None:
    draft = generate(api_app, setup)
    moved = edit(api_app, setup, draft, {"type": "set_start_date", "start_date": "2026-12-23"})
    assert moved["status"] == "applied", moved
    assert moved["route"]["trip"]["start_date"] == "2026-12-23"
    snapshot = moved["route"]["route"].get("admission_pricing")
    if enabled:
        assert snapshot["purchase"]["valid_from"].startswith("2026-12-23"), snapshot["purchase"]


def test_kept_visits_keep_their_planned_fee_and_a_new_visit_gets_the_current_one(
    api_app: Any, setup: Setup, db_session: Any, enabled: bool
) -> None:
    draft = generate(api_app, setup, days=2)
    db_session.execute(
        update(PlaceFee).where(PlaceFee.visitor_type == "foreign").values(amount=D("60"))
    )
    db_session.flush()
    swapped = edit(api_app, setup, draft, {"type": "swap_days", "day_a": 1, "day_b": 2})
    assert swapped["status"] == "applied", swapped
    assert visit_costs(swapped["route"]) == [D("1600.00")] * 4  # FR-43: planned fees kept
    _, _, places = setup
    replaced = edit(
        api_app,
        setup,
        swapped["route"],
        {
            "type": "replace_place",
            "remove_place_name": "museum 0",
            "add_place_name": "museum 5",
            "add_place_id": places[5],
        },
    )
    assert replaced["status"] == "applied", replaced
    costs = visit_costs(replaced["route"])
    assert D("2400.00") in costs, costs  # the new visit at the current tariff


def test_a_midday_accommodation_stop_keeps_the_snapshot_positions_in_step(
    api_app: Any, setup: Setup, enabled: bool
) -> None:
    client, headers, _ = setup
    draft = generate(api_app, setup, stay=True)
    stopped = edit(
        api_app,
        setup,
        draft,
        {"type": "set_accommodation_stop", "enabled": True, "when": "midday", "day": 1},
    )
    assert stopped["status"] == "applied", stopped
    kinds = [s["kind"] for s in stopped["route"]["route"]["days"][0]["stops"]]
    assert "accommodation" in kinds, kinds
    reread = client.get(f"{ROUTES}/{draft['id']}", headers=headers)
    assert reread.status_code == 200, reread.text
    snapshot = reread.json()["route"].get("admission_pricing")
    if enabled:
        positions = {
            s["position"]
            for s in reread.json()["route"]["days"][0]["stops"]
            if s["kind"] == "visit"
        }
        assert {v["position"] for v in snapshot["visits"]} == positions


def undo(setup: Setup, route: Any) -> Any:
    client, headers, _ = setup
    response = client.post(
        f"{ROUTES}/{route['id']}/text-edits/undo",
        headers=headers,
        json={"version": route["version"]},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_undo_brings_the_card_and_the_planned_fees_back(
    api_app: Any, setup: Setup, db_session: Any, enabled: bool
) -> None:
    """CR-16 (#229), BR-01: the old fees and card come back, although the tariff has changed."""
    draft = generate(api_app, setup)
    db_session.execute(update(PlaceFee).values(amount=D("70")))
    db_session.flush()
    citizen = edit(api_app, setup, draft, {"type": "set_visitor_type", "visitor_type": "citizen"})

    restored = undo(setup, citizen["route"])

    assert restored["route"] == draft["route"]
    assert visit_costs(restored) == [D("1600.00"), D("1600.00")]
    if enabled:
        assert restored["route"]["admission_pricing"]["selected_option"] == "card"


def test_undo_to_a_route_from_before_admission_pricing(
    api_app: Any, setup: Setup, db_session: Any, enabled: bool
) -> None:
    """A route planned before pricing was turned on has no snapshot; the edit adds one."""
    draft = generate(api_app, setup)
    tickets = sum(D(s["cost_try"]) for day in draft["route"]["days"] for s in day["stops"])
    db_session.execute(
        update(Route)
        .where(Route.id == draft["id"])
        .values(
            admission_pricing=None,
            warnings=[],
            total_cost_try=tickets + D(draft["transport_try"]),  # single tickets, no card
        )
    )
    db_session.expire_all()
    client, headers, _ = setup
    legacy = client.get(f"{ROUTES}/{draft['id']}", headers=headers).json()
    citizen = edit(api_app, setup, legacy, {"type": "set_visitor_type", "visitor_type": "citizen"})
    assert bool(citizen["route"]["route"].get("admission_pricing")) is enabled

    assert undo(setup, citizen["route"])["route"] == legacy["route"]
