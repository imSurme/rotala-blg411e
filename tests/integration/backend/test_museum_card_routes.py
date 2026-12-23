"""Routes with museum cards end to end: the real places, the production catalog, the API
(CR-07, #231, #176; FR-35, FR-43, FR-70, NFR-28).

`test_admission_catalog.py` checks prices for given visits and `test_admission_pricing_api.py` the
API with a test tariff. Here the loaded dataset, the engine's own planning and repair, the edits
and the stored snapshot work together with `ADMISSION_PRICING_ENABLED` on. Every total is compared
with `expected_admissions`, which applies the Product Owner's rules by trying every option and
uses nothing of `app.route_engine`:

- a citizen's visit to a MüzeKart-only museum needs one MüzeKart (300 TL), which then also covers
  the other MüzeKart places; without such a visit the card is bought only when it is cheaper;
- a foreign visitor's MuseumPass (105 EUR, five calendar days) is bought only when it is cheaper,
  from the best start day;
- a card opens no place after its cutoff or from 19:00; a card-only visit then has no known price;
- the Topkapı ticket pays for Hagia Irene on the same day, the Dolmabahçe ticket for the Painting
  Museum anywhere in the route (#167);
- the boat to the Maiden's Tower (110 TL) is always paid.
"""

import json
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, select, tuple_, update
from sqlalchemy.orm import Session
from tests.integration.backend.generation.support import (
    ScriptedLLM,
    answer,
    offline,
    prompt_data,
    rate_limited,
    share_sessions,
    use_llm,
)

from app.models import Place
from data.scripts.load_places import load_places_to_db

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[3]
DATASET = json.loads((ROOT / "data/processed/cleaned_places.json").read_text(encoding="utf-8"))
TRIPS = json.loads((ROOT / "tests/performance/sample_trips.json").read_text(encoding="utf-8"))
ROUTES = "/api/v1/routes"
D = Decimal
RATE = D("40")
MONDAY = date(2027, 1, 4)
WEDNESDAY = date(2027, 1, 6)  # every museum of the chosen routes is open Wednesday to Sunday

Osm = tuple[str, int]
GALATA_TOWER: Osm = ("way", 23236783)
ARCHAEOLOGY: Osm = ("way", 335374188)
ISLAMIC_ARTS: Osm = ("node", 5113500256)
RUMELI: Osm = ("relation", 7318154)
MEVLEVI: Osm = ("way", 165718178)
SCIENCE: Osm = ("node", 5113620695)
MAIDENS_TOWER: Osm = ("relation", 4429796)
CISTERN: Osm = ("way", 1184924695)
TOPKAPI: Osm = ("way", 335415778)
HAGIA_IRENE: Osm = ("relation", 4742554)
DOLMABAHCE: Osm = ("way", 24826707)
PAINTING: Osm = ("way", 175523076)
BEYLERBEYI: Osm = ("way", 61736367)
PALACE_COLLECTIONS: Osm = ("node", 6180706492)

# As published (Q-96); written out here on purpose, so a wrong catalog entry fails a test.
CARD_ONLY = {GALATA_TOWER, ARCHAEOLOGY, ISLAMIC_ARTS, RUMELI, MEVLEVI, SCIENCE, MAIDENS_TOWER}
MUZEKART_TOO = {
    CISTERN,
    PAINTING,
    BEYLERBEYI,
    PALACE_COLLECTIONS,
    ("node", 4477143891),
    ("way", 312484207),
    ("way", 230687140),
    ("way", 48733129),
    ("node", 3254396169),
}
MUSEUMPASS = CARD_ONLY | {TOPKAPI, HAGIA_IRENE}
CARD_PLACES = MUSEUMPASS | MUZEKART_TOO
CUTOFFS = {
    "foreign": {GALATA_TOWER: 1094, ARCHAEOLOGY: 1125, ISLAMIC_ARTS: 1125},
    "citizen": {GALATA_TOWER: 1094},
}
PRICE = {"foreign": D("105") * RATE, "citizen": D("300")}
BOAT = D("110")


def ticket(osm: Osm, visitor_type: str) -> Decimal | None:
    """The place's own ticket in the dataset, without the boat; None when unknown."""
    record = FEES[osm]
    fees = {f["visitor_type"]: f for f in record["fees"] or []}
    fee = fees.get(visitor_type) or fees.get("standard")
    if fee is None:
        return D(0) if record["fee_status"] == "default" else None
    if osm == MAIDENS_TOWER and visitor_type == "citizen":
        return D(0)  # the stored 110 TL is the boat
    amount = D(str(fee["amount"]))
    return (amount * RATE if fee["currency"] == "EUR" else amount).quantize(D("0.01"))


FEES = {(p["osm_type"], int(p["osm_id"])): p for p in DATASET}


def expected_admissions(
    visits: list[tuple[Osm, int, int]], visitor_type: str
) -> tuple[Decimal, bool, bool]:
    """(known cost of all admissions and the card, everything known, card bought) for visits given
    as (place, day, arrival minute)."""
    day_of = {osm: day for osm, day, _ in visits}
    boat = BOAT * (MAIDENS_TOWER in day_of)
    card_only = CARD_ONLY if visitor_type == "citizen" else set()
    accepted = CARD_ONLY | MUZEKART_TOO if visitor_type == "citizen" else MUSEUMPASS
    opened = {
        osm
        for osm, _, minute in visits
        if osm in accepted
        and minute < 19 * 60
        and minute <= CUTOFFS[visitor_type].get(osm, 24 * 60)
        and (osm in card_only or ticket(osm, visitor_type) != 0)
    }

    def cost(covered: set[Osm]) -> tuple[Decimal, int]:
        total, unknown = D(0), 0
        for osm, day, _ in visits:
            parent = {HAGIA_IRENE: TOPKAPI, PAINTING: DOLMABAHCE}.get(osm)
            paid_by_parent = (
                parent in day_of
                and parent not in covered
                and (osm != HAGIA_IRENE or day_of[parent] == day)
            )
            if osm in covered or paid_by_parent:
                continue
            price = None if osm in card_only else ticket(osm, visitor_type)
            unknown += price is None
            total += price or D(0)
        return total, unknown

    single, single_unknown = cost(set())
    if visitor_type == "citizen":
        with_card, card_unknown = cost(opened)
        with_card += PRICE["citizen"]
        if opened & card_only:
            return with_card + boat, card_unknown == 0, True
        options = [(with_card, card_unknown)] if opened else []
    else:
        options = []
        for start in sorted({day_of[osm] for osm in opened}):
            total, unknown = cost({osm for osm in opened if start <= day_of[osm] < start + 5})
            options.append((total + PRICE["foreign"], unknown))
    # An unknown ticket the card does not open is unknown in every option, so it proves nothing.
    cheaper = [o for o in options if o[0] < single and o[1] <= single_unknown]
    if cheaper:
        total, unknown = min(cheaper, key=lambda o: (o[1], o[0]))
        return total + boat, unknown == 0, True
    return single + boat, single_unknown == 0, False


@pytest.fixture
def api_settings(api_settings: Any) -> Any:
    return offline(api_settings).model_copy(
        update={
            "admission_pricing_enabled": True,
            "eur_try_rate": RATE,
            "gemini_api_key": None,
            "groq_api_key": None,
            "route_generations_per_day": 1000,
        }
    )


class Traveler:
    """The API as one traveler uses it, with places named by their OSM identity."""

    def __init__(self, app: Any, client: TestClient, headers: dict[str, str], ids: dict[Osm, int]):
        self.app, self.client, self.headers, self.ids = app, client, headers, ids
        self.osm = {place_id: osm for osm, place_id in ids.items()}

    def generate(self, llm: Callable[..., str] | str | None, **trip: Any) -> dict[str, Any]:
        """A new draft; without `llm`, Rotala's own route (FR-26)."""
        use_llm(self.app, ScriptedLLM(llm or rate_limited("test")))
        response = self.client.post(
            ROUTES,
            headers=self.headers,
            json={
                "start_date": WEDNESDAY.isoformat(),
                "interests": ["museum", "palace", "historic", "viewpoint", "attraction"],
                "pace": "intensive",
                "budget_try": "200000",
                "budget_level": "economy",
                **trip,
            },
        )
        assert response.status_code == 201, response.text
        return response.json()

    def plan(self, days: list[list[Osm]], visitor_type: str, **trip: Any) -> dict[str, Any]:
        """A route with exactly these visits, as the LLM's answer."""
        route = self.generate(
            answer(*[[self.ids[osm] for osm in day] for day in days]),
            day_count=len(days),
            visitor_type=visitor_type,
            **trip,
        )
        planned = [{v for v, d, _ in self.visits(route) if d == n + 1} for n in range(len(days))]
        assert planned == [set(day) for day in days]
        return route

    def remove(self, route: dict[str, Any], osm: Osm) -> dict[str, Any]:
        response = self.client.delete(
            f"{ROUTES}/{route['id']}/visits/{self.ids[osm]}",
            params={"version": route["version"]},
            headers=self.headers,
        )
        assert response.status_code == 200, response.text
        return response.json()

    def add(self, route: dict[str, Any], osm: Osm, day: int) -> dict[str, Any]:
        response = self.client.post(
            f"{ROUTES}/{route['id']}/visits",
            json={"version": route["version"], "place_id": self.ids[osm], "day": day},
            headers=self.headers,
        )
        assert response.status_code == 200, response.text
        return response.json()

    def reopen(self, route: dict[str, Any]) -> dict[str, Any]:
        response = self.client.get(f"{ROUTES}/{route['id']}", headers=self.headers)
        assert response.status_code == 200, response.text
        return response.json()

    def ask(self, route: dict[str, Any]) -> dict[str, Any]:
        """The data the assistant gets with a question about the route (CR-16)."""
        llm = ScriptedLLM(json.dumps({"kind": "reply", "reply": "Tamam."}))
        use_llm(self.app, llm)
        response = self.client.post(
            f"{ROUTES}/{route['id']}/text-edits",
            json={
                "version": route["version"],
                "text": "Müze kartı almalı mıyım?",
                "language": "tr",
            },
            headers=self.headers,
        )
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "reply"
        return json.loads(llm.calls[0][1][-1]["content"])

    def visits(self, route: dict[str, Any]) -> list[tuple[Osm, int, int]]:
        return [
            (self.osm[stop["place_id"]], day["day_number"], stop["arrival_minute"])
            for day in route["route"]["days"]
            for stop in day["stops"]
            if stop["kind"] == "visit"
        ]

    def check(self, route: dict[str, Any]) -> bool:
        """Compare the route's money with the rules; True when it has a card."""
        plan, pricing = route["route"], route["route"]["admission_pricing"]
        visitor_type = route["trip"]["visitor_type"]
        visits = self.visits(route)
        admissions, complete, has_card = expected_admissions(visits, visitor_type)
        meals = sum(
            D(stop["cost_try"])
            for day in plan["days"]
            for stop in day["stops"]
            if stop["kind"] == "meal"
        )
        total = admissions + meals + D(route["transport_try"])

        assert D(plan["total_cost_try"]) == total, visits
        assert D(pricing["total"]["known_try"]) == total
        assert pricing["total"]["complete"] is complete
        assert (pricing["purchase"] is not None) is has_card
        # The days the traveler sees add up to the total, the card on the day it is first used.
        assert sum(D(day["cost_try"]) for day in route["day_totals"]) == total
        charged = [d["day_number"] for d in pricing["days"] if D(d["card_charge_try"])]
        assert charged == ([pricing["purchase"]["charge_day"]] if has_card else [])
        # FR-35: the budget check uses the same total.
        codes = {w["code"] for w in plan["warnings"]}
        over = total > D(route["trip"]["budget_try"])
        assert ("BUDGET_EXCEEDED" in codes) is over
        assert ("BUDGET_INCOMPLETE" in codes) is (not complete and not over)
        assert self.reopen(route)["route"] == plan
        return has_card


@pytest.fixture(scope="module")
def loaded(engine: Engine) -> Iterator[Connection]:
    """The card places and the 40 most popular active places of each category, loaded once by the
    project's loader in a transaction that is rolled back after the module."""
    active = [p for p in DATASET if p["is_active"]]
    taken: dict[str, int] = {}
    places = []
    for place in sorted(active, key=lambda p: -p["popularity_score"]):
        category = place["category_code"]
        taken[category] = taken.get(category, 0) + 1
        if taken[category] <= 40 or (place["osm_type"], int(place["osm_id"])) in CARD_PLACES:
            places.append(place)
    with engine.connect() as connection:
        transaction = connection.begin()
        with Session(connection, join_transaction_mode="create_savepoint") as session:
            load_places_to_db(places, session)
            session.commit()
        yield connection
        transaction.rollback()


@pytest.fixture
def db_session(loaded: Connection) -> Iterator[Session]:
    """A session on the loaded places; the test's own changes are rolled back."""
    savepoint = loaded.begin_nested()
    with Session(loaded, join_transaction_mode="create_savepoint") as session:
        yield session
    savepoint.rollback()


@pytest.fixture
def traveler(
    api_app: Any,
    api_client: TestClient,
    db_session: Session,
    make_user: Callable[..., Any],
    issue_token: Callable[..., str],
    set_clock: Callable[[datetime], None],
) -> Traveler:
    set_clock(datetime(2027, 1, 1, 9, tzinfo=UTC))
    share_sessions(api_app, db_session)
    ids = {
        (osm_type, osm_id): place_id
        for place_id, osm_type, osm_id in db_session.execute(
            select(Place.id, Place.osm_type, Place.osm_id).where(Place.is_active)
        )
    }
    headers = {"Authorization": f"Bearer {issue_token(make_user('cards@example.test').id)}"}
    return Traveler(api_app, api_client, headers, ids)


@pytest.fixture
def card_traveler(traveler: Traveler, db_session: Session) -> Traveler:
    """Only the card places are active, so each of them is a candidate of every trip."""
    db_session.execute(
        update(Place)
        .where(tuple_(Place.osm_type, Place.osm_id).not_in(CARD_PLACES | {DOLMABAHCE}))
        .values(is_active=False)
    )
    db_session.flush()
    return traveler


# --- Planned routes -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("day_count", "llm", "first"),
    [(3, False, 0), (7, False, 5), (3, True, 10), (7, True, 15)],
    ids=["own-route-3", "own-route-7", "llm-3", "llm-7"],
)
def test_planned_routes_cost_what_the_card_rules_say(
    traveler: Traveler, day_count: int, llm: bool, first: int
) -> None:
    """The 20 sample trips of #151, five in each case, planned and repaired by the engine: every
    total, day and budget warning follows the rules, with and without a card. The scripted LLM
    chooses card places first."""

    def prefer_card_places(messages: list[dict[str, str]]) -> str:
        ids = [c["id"] for c in prompt_data(messages)["candidates"]]
        ids.sort(key=lambda place_id: traveler.osm[place_id] not in CARD_PLACES)
        return answer(*[ids[day::day_count][:3] for day in range(day_count)])

    cards = 0
    for sample in TRIPS[first : first + 5]:
        trip = {k: v for k, v in sample.items() if k != "start_in_days"}
        trip["start_date"] = (MONDAY + timedelta(days=sample["start_in_days"])).isoformat()
        trip["day_count"] = day_count
        trip["budget_try"] = str(D(sample["budget_try"]) * day_count // 3)
        cards += traveler.check(traveler.generate(prefer_card_places if llm else None, **trip))

    assert cards > 0


# --- Chosen routes --------------------------------------------------------------------------------


def test_one_card_only_museum_adds_one_muzekart(card_traveler: Traveler) -> None:
    route = card_traveler.plan([[ARCHAEOLOGY, SCIENCE], [GALATA_TOWER]], "citizen")

    assert card_traveler.check(route)
    pricing = route["route"]["admission_pricing"]
    assert pricing["mandatory"] is True
    assert D(pricing["purchase"]["quote"]["price_try"]) == 300
    assert D(pricing["purchase"]["quote"]["amount"]) == 300
    assert pricing["comparison"] is None  # no claimed saving
    assert {v["admission"] for v in pricing["visits"]} == {"card"}
    # The 100 TL estimates of these museums are gone, with their warning.
    assert not {"FEE_SYNTHETIC", "FEE_UNKNOWN"} & {w["code"] for w in route["route"]["warnings"]}


def test_the_card_follows_the_visits_through_manual_edits(card_traveler: Traveler) -> None:
    """The MüzeKart goes with the last visit that needs it and comes back with the next one."""
    route = card_traveler.plan([[ARCHAEOLOGY, DOLMABAHCE], [BEYLERBEYI]], "citizen")
    assert card_traveler.check(route)
    before = D(route["route"]["total_cost_try"])

    without = card_traveler.remove(route, ARCHAEOLOGY)
    assert not card_traveler.check(without)  # 250 + 200 in tickets; no card for one covered palace
    assert D(without["route"]["total_cost_try"]) == before + 200 - 300

    again = card_traveler.add(without, GALATA_TOWER, 1)
    assert card_traveler.check(again)
    assert again["version"] == route["version"] + 2


def test_a_foreign_visitor_buys_the_museumpass_only_when_it_is_cheaper(
    card_traveler: Traveler,
) -> None:
    """Topkapı 2,750 + Archaeology 600 + Islamic Arts 680 = 4,030 < 4,200; with Galata Tower
    (1,200) the pass is cheaper."""
    route = card_traveler.plan([[TOPKAPI, ARCHAEOLOGY], [DOLMABAHCE, ISLAMIC_ARTS]], "foreign")
    assert not card_traveler.check(route)

    with_tower = card_traveler.add(route, GALATA_TOWER, 1)

    assert card_traveler.check(with_tower)
    comparison = with_tower["route"]["admission_pricing"]["comparison"]
    assert D(comparison["verified_saving_try"]) == 4030 + 1200 - 4200


@pytest.mark.parametrize("visitor_type", ["foreign", "citizen"])
def test_a_visit_paid_by_a_palace_ticket_is_never_charged_again(
    card_traveler: Traveler, visitor_type: str
) -> None:
    route = card_traveler.plan(
        [[TOPKAPI, HAGIA_IRENE], [DOLMABAHCE, BEYLERBEYI], [PAINTING]],
        visitor_type,
    )
    card_traveler.check(route)
    admission = {
        card_traveler.osm[v["place_id"]]: v["admission"]
        for v in route["route"]["admission_pricing"]["visits"]
    }
    assert admission[HAGIA_IRENE] == admission[PAINTING] == "shared_ticket"

    alone = card_traveler.remove(route, TOPKAPI)

    card_traveler.check(alone)
    irene = next(
        v
        for v in alone["route"]["admission_pricing"]["visits"]
        if v["place_id"] == card_traveler.ids[HAGIA_IRENE]
    )
    assert irene["admission"] == "single_ticket"


@pytest.mark.parametrize("visitor_type", ["foreign", "citizen"])
def test_the_boat_to_the_maidens_tower_is_paid_beside_the_card(
    card_traveler: Traveler, visitor_type: str
) -> None:
    places = [[MAIDENS_TOWER, GALATA_TOWER], [TOPKAPI, ARCHAEOLOGY]]
    route = card_traveler.plan(places, visitor_type)

    assert card_traveler.check(route)
    tower = next(
        v
        for v in route["route"]["admission_pricing"]["visits"]
        if v["place_id"] == card_traveler.ids[MAIDENS_TOWER]
    )
    assert (
        D(tower["effective_admission_try"])
        + sum(D(charge["quote"]["amount_try"]) for charge in tower["additional_charges"])
        == BOAT
    )


def test_hagia_irene_on_another_day_than_topkapi_palace_has_its_own_ticket(
    card_traveler: Traveler,
) -> None:
    route = card_traveler.plan([[TOPKAPI], [HAGIA_IRENE]], "citizen")

    assert not card_traveler.check(route)
    assert {v["admission"] for v in route["route"]["admission_pricing"]["visits"]} == {
        "single_ticket"
    }


@pytest.mark.parametrize(
    ("visitor_type", "admission"),
    [("citizen", PRICE["citizen"] + BOAT), ("foreign", 27 * RATE + BOAT)],
)
def test_the_maidens_tower_alone(
    card_traveler: Traveler, visitor_type: str, admission: Decimal
) -> None:
    """A citizen needs the MüzeKart, a foreign visitor buys the ticket; both pay the boat."""
    route = card_traveler.plan([[MAIDENS_TOWER]], visitor_type)

    assert card_traveler.check(route) is (visitor_type == "citizen")
    pricing = route["route"]["admission_pricing"]
    visit = pricing["visits"][0]
    paid = D(visit["effective_admission_try"]) + D(pricing["days"][0]["card_charge_try"])
    assert paid + sum(D(c["quote"]["amount_try"]) for c in visit["additional_charges"]) == admission


def test_a_card_only_museum_after_its_cutoff_has_no_known_price(card_traveler: Traveler) -> None:
    """Galata Tower is open until 22:00, but the MüzeKart opens it only until 18:14."""
    route = card_traveler.plan([[TOPKAPI, DOLMABAHCE]], "citizen")
    for osm in (PALACE_COLLECTIONS, BEYLERBEYI, GALATA_TOWER):
        route = card_traveler.add(route, osm, 1)
    late = {osm: minute for osm, _, minute in card_traveler.visits(route)}
    # After the tower's own cutoff and before 19:00, when no card opens any place.
    assert 18 * 60 + 14 < late[GALATA_TOWER] < 19 * 60, late

    assert not card_traveler.check(route)

    pricing = route["route"]["admission_pricing"]
    assert pricing["total"]["complete"] is False
    tower = next(v for v in pricing["visits"] if v["place_id"] == card_traveler.ids[GALATA_TOWER])
    assert tower["admission"] == "unknown"
    # No card is forced for the tower it cannot open, and 80 + 200 TL in tickets need none.
    assert pricing["purchase"] is None


def test_a_seven_day_trip_starts_the_museumpass_on_its_best_day(card_traveler: Traveler) -> None:
    """One cheap museum on day 1 and four expensive ones on days 6 and 7: a pass from day 1 would
    miss them (CR-07, Option B)."""
    route = card_traveler.plan(
        [
            [MEVLEVI],
            [CISTERN],
            [BEYLERBEYI],
            [DOLMABAHCE],
            [PAINTING],
            [TOPKAPI, GALATA_TOWER],
            [MAIDENS_TOWER, ARCHAEOLOGY],
        ],
        "foreign",
    )

    assert card_traveler.check(route)
    purchase = route["route"]["admission_pricing"]["purchase"]
    assert purchase["charge_day"] == 6
    assert purchase["valid_from"].startswith((WEDNESDAY + timedelta(days=5)).isoformat())


def test_turning_the_flag_off_keeps_the_cards_of_stored_routes(
    card_traveler: Traveler, api_settings: Any
) -> None:
    """The rollback of the rollout: old routes keep their card, new routes have no snapshot."""
    route = card_traveler.plan([[ARCHAEOLOGY, SCIENCE]], "citizen")
    api_settings.admission_pricing_enabled = False

    assert card_traveler.reopen(route)["route"] == route["route"]
    assert card_traveler.check(card_traveler.add(route, DOLMABAHCE, 1))
    assert "admission_pricing" not in card_traveler.plan([[ARCHAEOLOGY]], "citizen")["route"]


# --- The assistant (CR-16) ------------------------------------------------------------------------


def test_the_assistant_gets_the_card_figures_of_the_route_page(card_traveler: Traveler) -> None:
    """FR-70, NFR-27: the amounts are the stored ones, and they follow an edit."""
    ids = card_traveler.ids
    planned = card_traveler.plan([[TOPKAPI, ARCHAEOLOGY], [DOLMABAHCE, ISLAMIC_ARTS]], "foreign")
    route = card_traveler.add(planned, GALATA_TOWER, 1)
    shown = route["route"]["admission_pricing"]["explanation"]
    assert shown["code"] == "card_cheaper"

    data = card_traveler.ask(route)

    card = data["museum_card"]
    assert card["card"] == "MuseumPass İstanbul"
    assert (card["card_price_try"], card["card_price_eur"]) == (4200, 105)
    assert card["single_tickets_try"] == D(shown["verified_single_tickets_try"]) == 5230
    assert card["with_card_try"] == D(shown["verified_card_option_try"]) == 4200
    assert card["saving_try"] == D(shown["verified_saving_try"]) == 1030
    assert (card["buy_on_day"], card["valid_on_trip_days"]) == (1, [1, 2])
    covered = {ids[osm] for osm in (TOPKAPI, ARCHAEOLOGY, ISLAMIC_ARTS, GALATA_TOWER)}
    assert {v["id"] for v in card["visits"]} == covered
    assert {v["pays_try"] for v in card["visits"]} == {0}
    # A covered visit's cost is only in the figures; the palace keeps its ticket price.
    fees = {p["id"]: p.get("fee_try") for p in data["route"]["places"]}
    assert {place_id for place_id, fee in fees.items() if fee is None} == covered

    without = card_traveler.remove(route, GALATA_TOWER)
    card = card_traveler.ask(without)["museum_card"]

    assert (card["single_tickets_try"], card["with_card_try"]) == (4030, 4200)
    assert "saving_try" not in card
    assert "buy_on_day" not in card


def test_the_assistant_knows_no_price_of_a_card_only_museum_after_its_cutoff(
    card_traveler: Traveler,
) -> None:
    route = card_traveler.plan([[TOPKAPI, DOLMABAHCE]], "citizen")
    for osm in (PALACE_COLLECTIONS, BEYLERBEYI, GALATA_TOWER):
        route = card_traveler.add(route, osm, 1)
    tower = card_traveler.ids[GALATA_TOWER]

    data = card_traveler.ask(route)

    assert {"id": tower, "entry": "opens only with the card, cost not known"} in data[
        "museum_card"
    ]["visits"]
    assert "fee_try" not in next(p for p in data["route"]["places"] if p["id"] == tower)


def test_the_assistant_gets_no_figures_after_the_cards_are_turned_off(
    card_traveler: Traveler, api_settings: Any
) -> None:
    route = card_traveler.plan([[ARCHAEOLOGY, SCIENCE]], "citizen")
    api_settings.admission_pricing_enabled = False

    data = card_traveler.ask(route)

    assert data["museum_card"].startswith("museum card prices, coverage and savings are not in")
    assert all("fee_try" in place for place in data["route"]["places"])
