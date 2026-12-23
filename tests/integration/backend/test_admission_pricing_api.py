"""R16 snapshots through the real API and disposable PostGIS, with scripted providers."""

import json
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import select, update
from tests.integration.backend.generation.support import (
    ScriptedLLM,
    answer,
    insert_places,
    offline,
    prompt_data,
    share_sessions,
    use_llm,
)
from tests.integration.backend.saved_routes.route_data import store_route, visit
from tests.unit.backend.edit_cases import budget, changes, days

from app.api.routes import visits as visits_api
from app.models import Place, PlaceFee, Route
from app.route_engine import admission_catalog as catalogs
from app.route_engine.admission_catalog import (
    MUSEUMPASS_VALIDITY,
    AdmissionCatalog,
    CardPolicy,
    Coverage,
    ValidityPolicy,
)
from app.schemas.admission_pricing import AdditionalCharge, FeeQuote, SourceEvidence

pytestmark = pytest.mark.integration
ROUTES = "/api/v1/routes"
D = Decimal
DAY = date(2026, 12, 20)
SOURCE = SourceEvidence(source_url="https://example.test/tariffs", checked_at=DAY)


@pytest.fixture
def api_settings(api_settings):
    return offline(api_settings).model_copy(
        update={
            "admission_pricing_enabled": True,
            "eur_try_rate": D("40"),
            "gemini_api_key": None,
            "groq_api_key": None,
        }
    )


@pytest.fixture
def setup(api_app, api_client, db_session, make_user, issue_token, set_clock, monkeypatch):
    set_clock(datetime(2026, 12, 19, 12, tzinfo=UTC))
    share_sessions(api_app, db_session)
    user = make_user("museum-traveler@example.test")
    headers = {"Authorization": f"Bearer {issue_token(user.id)}"}
    places = insert_places(db_session, 8, visit_minutes=45)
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
    tariff = AdmissionCatalog(cards={"foreign": card})
    monkeypatch.setattr(catalogs, "PRODUCTION_CATALOG", tariff)
    return api_client, user, headers, places, tariff


def generate(api_app, setup, *, fallback=False, visits_by_day=None):
    client, _, headers, places, _ = setup
    visits_by_day = visits_by_day or [places[:2]]
    if not fallback:
        use_llm(api_app, ScriptedLLM(answer(*visits_by_day)))
    response = client.post(
        ROUTES,
        headers=headers,
        json={
            "start_date": DAY.isoformat(),
            "day_count": len(visits_by_day),
            "visitor_type": "foreign",
            "interests": ["museum"],
            "pace": "normal",
            "budget_try": str(15000 * len(visits_by_day)),
            "budget_level": "mid_range",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def pricing(body):
    return body["route"].get("admission_pricing")


@pytest.mark.parametrize("fallback", [False, True])
def test_generation_and_fallback_persist_card_quote_and_day_totals(
    api_app, setup, fallback, db_session
):
    client, _, headers, _, _ = setup
    route = generate(api_app, setup, fallback=fallback)
    snapshot = pricing(route)
    assert snapshot["purchase"]["quote"]["price_try"] == "2000.00"
    assert snapshot["purchase"]["quote"]["source"]["checked_at"] == DAY.isoformat()
    assert snapshot["purchase"]["charge_day"] == 1
    assert snapshot["days"][0]["card_charge_try"] == "2000.00"
    assert route["transport_try"] == "500.00"
    assert route["route"]["total_cost_try"] == snapshot["total"]["known_try"]
    assert all(v["original_fee"]["status"] == "verified" for v in snapshot["visits"])
    assert all(v["effective_admission_try"] == "0.00" for v in snapshot["visits"])
    assert (
        db_session.scalar(select(Route.admission_pricing).where(Route.id == route["id"]))
        == snapshot
    )
    assert client.get(f"{ROUTES}/{route['id']}", headers=headers).json() == route


def test_museumpass_start_day_is_repriced_after_edit_with_retained_quotes(
    api_app, api_settings, setup, db_session, monkeypatch
):
    client, _, headers, places, tariff = setup
    early, _, _, _, first_scan, _, late_a, late_b = places
    covered = db_session.execute(
        select(Place.osm_type, Place.osm_id).where(
            Place.id.in_([early, first_scan, late_a, late_b])
        )
    )
    card = replace(
        tariff.cards["foreign"],
        code="museum_pass_istanbul",
        validity=MUSEUMPASS_VALIDITY,
        coverage={tuple(identity): Coverage(source=SOURCE) for identity in covered},
    )
    monkeypatch.setattr(catalogs, "PRODUCTION_CATALOG", replace(tariff, cards={"foreign": card}))
    visits_by_day = [[p] for p in places[:4]] + [places[4:6], places[6:]]
    draft = generate(api_app, setup, visits_by_day=visits_by_day)
    initial = pricing(draft)
    assert initial["purchase"]["charge_day"] == 5
    assert initial["purchase"]["quote"]["price_try"] == "2000.00"
    assert initial["days"][4]["card_charge_try"] == "2000.00"

    monkeypatch.setattr(
        catalogs,
        "PRODUCTION_CATALOG",
        replace(tariff, cards={"foreign": replace(card, amount=D("100"))}),
    )
    api_settings.eur_try_rate = D("41")
    db_session.execute(
        update(PlaceFee)
        .where(PlaceFee.place_id.in_([early, late_a, late_b]), PlaceFee.visitor_type == "foreign")
        .values(amount=D("1"))
    )
    db_session.flush()
    url = f"{ROUTES}/{draft['id']}"
    edited = client.delete(
        f"{url}/visits/{first_scan}", headers=headers, params={"version": draft["version"]}
    )
    assert edited.status_code == 200, edited.text
    updated = pricing(edited.json())
    assert updated["purchase"]["charge_day"] == 6
    assert updated["purchase"]["quote"] == initial["purchase"]["quote"]
    assert updated["days"][4]["card_charge_try"] == "0.00"
    assert updated["days"][5]["card_charge_try"] == "2000.00"
    assert {v["place_id"]: v["original_fee"] for v in updated["visits"]} == {
        v["place_id"]: v["original_fee"] for v in initial["visits"] if v["place_id"] != first_scan
    }
    early_visit = next(v for v in updated["visits"] if v["place_id"] == early)
    assert early_visit["effective_admission_try"] == "1600.00"
    assert client.get(url, headers=headers).json() == edited.json()


def test_legacy_save_rename_manual_repricing_and_tariff_changes(
    api_app, api_settings, setup, db_session, monkeypatch
):
    client, user, headers, places, tariff = setup
    first, second, third, *_ = places
    legacy = store_route(db_session, user, [[visit(first, "1500.00")]])
    legacy_response = client.get(f"{ROUTES}/{legacy.id}", headers=headers).json()
    assert "admission_pricing" not in legacy_response["route"]
    assert legacy_response["transport_try"] == "500.00"

    draft = generate(api_app, setup)
    url = f"{ROUTES}/{draft['id']}"
    original = pricing(draft)
    card = tariff.cards["foreign"]
    monkeypatch.setattr(
        catalogs,
        "PRODUCTION_CATALOG",
        replace(tariff, cards={"foreign": replace(card, amount=D("51"))}),
    )
    api_settings.eur_try_rate = D("41")
    api_settings.admission_pricing_enabled = False
    db_session.execute(
        update(PlaceFee)
        .where(PlaceFee.place_id == first, PlaceFee.visitor_type == "foreign")
        .values(amount=D("500"))
    )
    db_session.flush()

    saved = client.patch(
        url, json={"version": draft["version"], "title": "Museum day"}, headers=headers
    )
    assert saved.status_code == 200, saved.text
    named = client.patch(
        url, json={"version": saved.json()["version"], "title": "Palace day"}, headers=headers
    )
    assert named.status_code == 200, named.text
    assert pricing(named.json()) == original
    assert client.get(url, headers=headers).json() == named.json()

    move_url = f"{url}/visits/{first}/move"
    current = named.json()["version"]
    first_in_route = original["visits"][0]["place_id"] == first
    direction = "down" if first_in_route else "up"
    moved = client.post(
        move_url, headers=headers, json={"version": current, "direction": direction}
    )
    assert moved.status_code == 200, moved.text
    kept = pricing(moved.json())
    assert kept["purchase"]["quote"] == original["purchase"]["quote"]
    assert {v["place_id"]: v["original_fee"] for v in kept["visits"]} == {
        v["place_id"]: v["original_fee"] for v in original["visits"]
    }
    assert (
        client.post(
            move_url, headers=headers, json={"version": current, "direction": direction}
        ).status_code
        == 409
    )

    removed = client.delete(
        f"{url}/visits/{second}", headers=headers, params={"version": moved.json()["version"]}
    )
    assert removed.status_code == 200, removed.text
    assert pricing(removed.json())["purchase"] is None
    assert pricing(removed.json())["visits"][0]["effective_admission_try"] == "1600.00"

    added = client.post(
        f"{url}/visits",
        headers=headers,
        json={
            "version": removed.json()["version"],
            "place_id": third,
            "day": 1,
        },
    )
    assert added.status_code == 200, added.text
    assert pricing(added.json())["purchase"]["quote"]["price_try"] == "2091.00"
    assert pricing(added.json())["purchase"]["quote"]["eur_try_rate"] == "41"
    assert client.get(url, headers=headers).json() == added.json()


def test_direct_regenerated_unchanged_and_rejected_text_edits(api_app, setup):
    client, _, headers, places, _ = setup
    draft = generate(api_app, setup)
    url = f"{ROUTES}/{draft['id']}/text-edits"

    script = ScriptedLLM(json.dumps(changes(budget(14000))))
    use_llm(api_app, script)
    direct = client.post(
        url,
        headers=headers,
        json={
            "version": draft["version"],
            "text": "Set the budget to 14000 TL",
        },
    )
    assert direct.status_code == 200, direct.text
    assert direct.json()["status"] == "applied"
    before = direct.json()["route"]
    assert pricing(before) == pricing(draft)
    assert len(script.calls) == 1

    script = ScriptedLLM(json.dumps(changes(days(2))), answer(places[:2], places[2:4]))
    use_llm(api_app, script)
    regenerated = client.post(
        url,
        headers=headers,
        json={
            "version": before["version"],
            "text": "Add one day",
        },
    )
    assert regenerated.status_code == 200, regenerated.text
    assert regenerated.json()["status"] == "applied"
    assert len(script.calls) == 2
    current = regenerated.json()["route"]
    snapshot = pricing(current)
    assert len(snapshot["days"]) == 2
    assert snapshot["purchase"]["quote"] == pricing(draft)["purchase"]["quote"]
    assert sum(D(day["transport_try"]) for day in current["day_totals"]) == D("1000")

    for payload, sentence, status in [
        (changes(days(2)), "Keep exactly two days", "unchanged"),
        ({"kind": "unsupported"}, "Book me a hotel", "rejected"),
    ]:
        use_llm(api_app, ScriptedLLM(json.dumps(payload)))
        response = client.post(
            url,
            headers=headers,
            json={
                "version": current["version"],
                "text": sentence,
            },
        )
        assert response.status_code == 200, response.text
        assert response.json()["status"] == status
        assert "admission_pricing" not in response.json()
    assert client.get(f"{ROUTES}/{draft['id']}", headers=headers).json() == current


def test_prompt_shows_a_covered_place_at_most_at_the_card_price(
    api_app, setup, api_settings, monkeypatch
):
    """FR-24, FR-70 (#176): generation and regeneration cap the fee; the engine keeps its own."""
    client, _, headers, places, tariff = setup
    card = replace(tariff.cards["foreign"], amount=D("30"))  # 1,200 TL; a ticket is 1,600 TL
    monkeypatch.setattr(catalogs, "PRODUCTION_CATALOG", replace(tariff, cards={"foreign": card}))

    def sent_fees(script):
        return {c["fee_try"] for c in prompt_data(script.calls[-1][1])["candidates"]}

    script = ScriptedLLM(answer(places[:2]))
    use_llm(api_app, script)
    draft = generate(api_app, setup, fallback=True)  # `fallback` leaves the script above in place
    assert sent_fees(script) == {1200}
    snapshot = pricing(draft)
    assert [D(v["original_fee"]["amount_try"]) for v in snapshot["visits"]] == [D("1600")] * 2
    assert D(snapshot["purchase"]["quote"]["price_try"]) == D("1200")

    # A later tariff: the route keeps the price of its own card, in the prompt too (FR-43).
    card = replace(card, amount=D("35"))
    monkeypatch.setattr(catalogs, "PRODUCTION_CATALOG", replace(tariff, cards={"foreign": card}))
    script = ScriptedLLM(json.dumps(changes(days(2))), answer(places[:2], places[2:4]))
    use_llm(api_app, script)
    edited = client.post(
        f"{ROUTES}/{draft['id']}/text-edits",
        headers=headers,
        json={"version": draft["version"], "text": "Add one day"},
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["status"] == "applied"
    assert sent_fees(script) == {1200}
    route = edited.json()["route"]
    assert {D(v["original_fee"]["amount_try"]) for v in pricing(route)["visits"]} == {D("1600")}
    stops = [stop for day in route["route"]["days"] for stop in day["stops"]]
    assert {D(s["cost_try"]) for s in stops if s["kind"] == "visit"} == {D("1600")}

    api_settings.admission_pricing_enabled = False
    script = ScriptedLLM(answer(places[:2]))
    use_llm(api_app, script)
    assert pricing(generate(api_app, setup, fallback=True)) is None
    assert sent_fees(script) == {1600}


def test_snapshot_stays_atomic_and_protected(
    api_app, setup, db_session, make_user, issue_token, monkeypatch
):
    client, _, headers, places, _ = setup
    draft = generate(api_app, setup)
    route_url = f"{ROUTES}/{draft['id']}"
    url = f"{route_url}/visits/{places[0]}"
    params = {"version": draft["version"]}
    other = make_user("other-museum-visitor@example.test")
    other_headers = {"Authorization": f"Bearer {issue_token(other.id)}"}
    assert client.delete(url, params=params).status_code == 401
    assert client.delete(url, headers=other_headers, params=params).status_code == 404

    def failed_response(*_args):
        raise RuntimeError("response construction failed")

    monkeypatch.setattr(visits_api, "stored_route", failed_response)
    with pytest.raises(RuntimeError, match="response construction failed"):
        client.delete(url, headers=headers, params=params)
    db_session.rollback()  # the test overrides get_db; production closes and rolls back here
    assert client.get(route_url, headers=headers).json() == draft


def test_legacy_planned_boat_fee_does_not_gain_or_lose_a_charge_on_edit(
    setup, db_session, monkeypatch
):
    client, user, headers, places, tariff = setup
    first, second, *_ = places
    identity = tuple(
        db_session.execute(select(Place.osm_type, Place.osm_id).where(Place.id == first)).one()
    )
    extra = AdditionalCharge(
        code="boat",
        quote=FeeQuote(amount_try=D("110"), status="verified", source=SOURCE),
        included_in_original_fee=True,
    )
    card = tariff.cards["foreign"]
    monkeypatch.setattr(
        catalogs,
        "PRODUCTION_CATALOG",
        replace(
            tariff,
            cards={
                "foreign": replace(
                    card,
                    coverage=card.coverage
                    | {
                        identity: Coverage("mandatory", source=SOURCE),
                    },
                )
            },
            additional_charges={"foreign": {identity: (extra,)}},
        ),
    )
    legacy = store_route(db_session, user, [[visit(first, "110"), visit(second, "0")]])
    url = f"{ROUTES}/{legacy.id}/visits/{first}/move"
    for version, direction in [(legacy.version, "down"), (legacy.version + 1, "up")]:
        response = client.post(
            url, json={"version": version, "direction": direction}, headers=headers
        )
        assert response.status_code == 200, response.text
        snapshot = pricing(response.json())
        kept = next(v for v in snapshot["visits"] if v["place_id"] == first)
        assert kept["effective_admission_try"] == "110.00"
        assert kept["additional_charges"] == []
        assert snapshot["purchase"] is None


@pytest.mark.parametrize("invalid", ["visit", "day", "total"])
def test_reopen_detects_pricing_snapshot_out_of_sync_with_stops(
    api_app, setup, db_session, invalid
):
    client, _, headers, _, _ = setup
    draft = generate(api_app, setup)
    snapshot = pricing(draft)
    if invalid == "visit":
        snapshot["visits"][0]["position"] += 1
    elif invalid == "day":
        snapshot["days"][0]["total"]["known_try"] = "1.00"
    else:
        snapshot["total"]["known_try"] = "1.00"
    db_session.execute(
        update(Route).where(Route.id == draft["id"]).values(admission_pricing=snapshot)
    )
    db_session.flush()
    with pytest.raises(ValueError, match="admission pricing"):
        client.get(f"{ROUTES}/{draft['id']}", headers=headers)


def test_kept_quotes_keep_their_ferry_classification_while_new_visits_use_current_catalog(
    api_app, setup, db_session, monkeypatch
):
    client, _, headers, places, tariff = setup
    first, _, third, *_ = places
    identities = {
        p: (osm_type, osm_id)
        for p, osm_type, osm_id in db_session.execute(
            select(Place.id, Place.osm_type, Place.osm_id).where(Place.id.in_([first, third]))
        )
    }
    initial = AdditionalCharge(
        code="boat",
        quote=FeeQuote(amount_try=D("110"), status="verified", source=SOURCE),
        included_in_original_fee=True,
    )
    changed = AdditionalCharge(
        code="boat", quote=FeeQuote(amount_try=D("160"), status="verified", source=SOURCE)
    )
    monkeypatch.setattr(
        catalogs,
        "PRODUCTION_CATALOG",
        replace(tariff, additional_charges={"foreign": {identities[first]: (initial,)}}),
    )
    draft = generate(api_app, setup)
    earlier = next(v for v in pricing(draft)["visits"] if v["place_id"] == first)
    monkeypatch.setattr(
        catalogs,
        "PRODUCTION_CATALOG",
        replace(
            tariff,
            additional_charges={
                "foreign": {
                    identities[first]: (changed,),
                    identities[third]: (changed,),
                }
            },
        ),
    )
    db_session.execute(
        update(PlaceFee)
        .where(PlaceFee.place_id == first, PlaceFee.visitor_type == "foreign")
        .values(amount=D("300"))
    )
    response = client.post(
        f"{ROUTES}/{draft['id']}/visits",
        headers=headers,
        json={
            "version": draft["version"],
            "place_id": third,
            "day": 1,
        },
    )
    assert response.status_code == 200, response.text
    visits = {v["place_id"]: v for v in pricing(response.json())["visits"]}
    assert visits[first]["additional_charges"] == earlier["additional_charges"]
    assert visits[first]["original_fee"] == earlier["original_fee"]
    assert visits[third]["additional_charges"][0]["quote"]["amount_try"] == "160"
