"""Places, a fake routing service and Elena's route for the manual edit tests (WBS-7.1, #73).

Elena's 3-day draft is stored as generation stores it (`store_route` of the saved-route tests).
Its places have known visit minutes, opening hours and fees, and the fake ORS gives each pair the
tests look at its own walking time. A test therefore knows every leg, every arrival before noon
and every planned cost after an edit, without the route engine's code (#46, #51) and without the
network (R-08).

The expected times follow the answered day plan rules, not an implementation:

- a day starts at 09:00 at its first visit, or at the accommodation when there is one (Q-19,
  FR-30); a visit arrives at the previous departure plus its leg and stays its visit minutes;
- a leg is walked when walking takes at most the traveler's limit, 15 minutes here, and driven
  otherwise (Q-21, FR-33); the leg after a meal break starts at the last visit;
- each day has a lunch and then a dinner break of 60 minutes at the budget level's estimate,
  starting in their windows, placed again after every change (Q-17, Q-20, FR-37).
"""

import json
import math
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from itertools import count
from typing import Any

from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session
from tests.integration.backend.saved_routes.route_data import LUNCH, store_route, visit

from app.models import Route, User
from app.route_engine.distance import OrsClient, OrsCooldown, OrsUnavailableError

ROUTES = "/api/v1/routes"
PLACE_SEARCH = "/api/v1/places/search"
NOT_AUTHENTICATED = {"detail": "Not authenticated"}
ROUTE_NOT_FOUND = {"detail": "Route not found"}
ROUTE_CHANGED = {"detail": "This route was changed elsewhere. Reload to see the latest version."}
# Stored routes were last changed three days ago, so a change visibly moves `updated_at`.
THREE_DAYS_AGO = datetime.now(UTC).replace(microsecond=0) - timedelta(days=3)

DINNER: dict[str, Any] = {"kind": "meal", "label": "Dinner", "cost_try": Decimal("1200.00")}

# BR-11 estimates of the route's budget level, mid_range (Q-17), per day.
LUNCH_TRY = Decimal("800.00")
DINNER_TRY = Decimal("1200.00")
TRANSPORT_TRY = Decimal("500.00")
DAY_START = 540  # 09:00 (Q-19)
MEAL_MINUTES = 60  # Q-20
LUNCH_STARTS = (720, 840)  # 12:00 to 14:00 (Q-20)
DINNER_STARTS = (1080, 1200)  # 18:00 to 20:00
WALKING_LIMIT = 15  # Elena's `max_walking_minutes` (BR-13)

FeeRow = tuple[str, str, str, bool]  # visitor type, amount, currency, synthetic


@dataclass(frozen=True)
class PlaceSpec:
    """A place as the data load stores it, with the hours and fees the checks read."""

    name: str
    name_en: str | None
    category: str
    lat: float
    lon: float
    visit_minutes: int = 60
    popularity: float = 0.5
    # (opens, closes, last entry) in minutes after midnight, the same on every weekday.
    hours: tuple[int, int, int | None] | None = (DAY_START, 1260, None)
    fees: tuple[FeeRow, ...] = ()
    active: bool = True
    extra_categories: tuple[str, ...] = ()


def _fee(amount: str, visitor_type: str = "standard", currency: str = "TRY") -> FeeRow:
    return (visitor_type, amount, currency, False)


PLACES: dict[str, PlaceSpec] = {
    # Elena's route
    "topkapi": PlaceSpec(
        "Topkapı Sarayı",
        "Topkapı Palace",
        "palace",
        41.0115,
        28.9834,
        visit_minutes=120,
        popularity=0.95,
        hours=(540, 1080, 1020),
        fees=(_fee("1500.00"),),
    ),
    "hagia_sophia": PlaceSpec(
        "Ayasofya-i Kebir Cami-i Şerifi",
        "Hagia Sophia",
        "place_of_worship",
        41.0086,
        28.9802,
        popularity=0.95,
        fees=(_fee("0.00"),),
    ),
    "hammam": PlaceSpec(
        "Süleymaniye Hamamı",
        "Süleymaniye Hammam",
        "historic",
        41.0151,
        28.9629,
        visit_minutes=90,
        hours=(540, 1380, None),
        fees=(("standard", "1000.00", "TRY", True),),  # an estimate, not a published price
    ),
    # Last entry at 10:00, open until 17:00: a visit that arrives later is closed (FR-34).
    "archaeology": PlaceSpec(
        "İstanbul Arkeoloji Müzeleri",
        "Istanbul Archaeology Museums",
        "museum",
        41.0117,
        28.9813,
        popularity=0.9,
        hours=(540, 1020, 600),
        fees=(_fee("600.00"),),
    ),
    "spice_bazaar": PlaceSpec(
        "Mısır Çarşısı",
        "Spice Bazaar",
        "market",
        41.0166,
        28.9706,
        visit_minutes=90,
        popularity=0.85,
        hours=(480, 1170, None),
        fees=(_fee("0.00"),),
    ),
    "galata": PlaceSpec(
        "Galata Kulesi",
        "Galata Tower",
        "viewpoint",
        41.0256,
        28.9744,
        popularity=0.9,
        hours=(510, 1380, None),
        fees=(_fee("25.00", "foreign", "EUR"),),
    ),
    # Not in the route
    "suleymaniye_mosque": PlaceSpec(
        "Süleymaniye Camii",
        "Süleymaniye Mosque",
        "place_of_worship",
        41.0162,
        28.9640,
        visit_minutes=45,
        popularity=0.8,
        fees=(_fee("0.00"),),
    ),
    "grand_bazaar": PlaceSpec(  # removed by Elena earlier (BR-06)
        "Kapalıçarşı",
        "Grand Bazaar",
        "market",
        41.0107,
        28.9681,
        visit_minutes=90,
        popularity=0.85,
        hours=(510, 1140, None),
        fees=(_fee("0.00"),),
    ),
    "pera": PlaceSpec(
        "Pera Müzesi",
        "Pera Museum",
        "museum",
        41.0318,
        28.9752,
        visit_minutes=75,
        popularity=0.6,
        hours=(540, 1140, None),
        fees=(_fee("600.00", "foreign"), _fee("200.00", "citizen")),
    ),
    "istanbul_modern": PlaceSpec(
        "İstanbul Modern",
        "Istanbul Modern",
        "museum",
        41.0266,
        28.9833,
        visit_minutes=90,
        popularity=0.6,
        fees=(_fee("800.00"),),
    ),
    "sabanci": PlaceSpec(
        "Sakıp Sabancı Müzesi",
        "Sakıp Sabancı Museum",
        "museum",
        41.1066,
        29.0573,
        popularity=0.65,  # inserted after Pera and İstanbul Modern, but more popular
        fees=(_fee("500.00"),),
    ),
    "rahmi_koc": PlaceSpec(
        "Rahmi M. Koç Müzesi",
        "Rahmi M. Koç Museum",
        "museum",
        41.0423,
        28.9490,
        popularity=0.7,
        active=False,
    ),
    "dolmabahce": PlaceSpec(  # a museum only as an extra category
        "Dolmabahçe Sarayı",
        "Dolmabahçe Palace",
        "palace",
        41.0391,
        29.0003,
        visit_minutes=90,
        popularity=0.9,
        fees=(_fee("1800.00"),),
        extra_categories=("museum",),
    ),
    # A five-hour walk: a day with it is longer than the relaxed pace allows (FR-36).
    "belgrad_forest": PlaceSpec(
        "Belgrad Ormanı",
        "Belgrade Forest",
        "park",
        41.1797,
        28.9858,
        visit_minutes=300,
        hours=(360, 1260, None),
        fees=(_fee("0.00"),),
    ),
    # No fee rows and `fee_status = 'unknown'`: the fee is unknown, not the category's 0 (Q-59).
    "camlica": PlaceSpec(
        "Büyük Çamlıca Tepesi",
        "Çamlıca Hill",
        "viewpoint",
        41.0274,
        29.0688,
        visit_minutes=45,
        hours=(360, 1380, None),
    ),
}

ROUTE_PLACES = ("topkapi", "hagia_sophia", "hammam", "archaeology", "spice_bazaar", "galata")

TEXTS = {
    "topkapi": "The palace of the Ottoman sultans, with the Harem and the Treasury.",
    "hagia_sophia": "Free to enter; visits pause at prayer times.",
    "hammam": "A sixteenth-century bath by Mimar Sinan.",
    "archaeology": "Three museums in one garden next to Topkapı.",
    "spice_bazaar": "Spices, sweets and dried fruit since 1664.",
    "galata": "The view over the Golden Horn from the tower.",
}

# Planned costs as stored: known fees, free, unknown (the museums) and a synthetic estimate (the
# hammam) (BR-01, FR-35).
PLANNED_COSTS: dict[str, str | None] = {
    "topkapi": "1500.00",
    "hagia_sophia": "0.00",
    "hammam": "1000.00",
    "archaeology": None,
    "spice_bazaar": "0.00",
    "galata": "950.00",
}

# At the stored positions (`store_elena_route`).
STORED_WARNINGS: list[dict[str, Any]] = [
    {"code": "PRAYER_TIMES", "day": 1, "position": 3},
    {"code": "FEE_SYNTHETIC", "day": 1, "position": 4},
    {"code": "FEE_UNKNOWN", "day": 2, "position": 1},
    # Stored before the bazaar's hours were corrected; it no longer applies. Its position is
    # neither of the two visits of day 2 after a move, so keeping it cannot pass for a new one.
    {"code": "PLACE_CLOSED", "day": 2, "position": 3},
    {"code": "BUDGET_INCOMPLETE"},
]

ACCOMMODATION = ("Grand Hotel de Londres", 41.0319, 28.9747)  # name, lat, lon

# Walking minutes of the fake ORS; driving takes half, rounded up. Hagia Sophia to the hammam is
# within the default 20 minutes but above Elena's 15, so that leg is driven (FR-33).
LEG_MINUTES: dict[frozenset[str], int] = {
    frozenset({"topkapi", "hagia_sophia"}): 6,
    frozenset({"topkapi", "hammam"}): 13,
    frozenset({"hagia_sophia", "hammam"}): 17,
    frozenset({"archaeology", "spice_bazaar"}): 11,
}
OTHER_LEG_MINUTES = 8
ACCOMMODATION_LEG_MINUTES = 12


def expected_leg(minutes: int, limit: int = WALKING_LIMIT) -> tuple[int, str]:
    """The minutes and mode of a leg of `minutes` on foot: walked up to `limit`, else driven."""
    if minutes <= limit:
        return minutes, "walking"
    return math.ceil(minutes / 2), "driving"


def leg_minutes(a: str, b: str) -> int:
    """Walking minutes the fake ORS gives between two places (or "accommodation"), by key."""
    if a == b:
        return 0
    if "accommodation" in (a, b):
        return ACCOMMODATION_LEG_MINUTES
    return LEG_MINUTES.get(frozenset({a, b}), OTHER_LEG_MINUTES)


def _point(lon: float, lat: float) -> tuple[float, float]:
    return (round(lon, 5), round(lat, 5))


_KEYS = {_point(spec.lon, spec.lat): key for key, spec in PLACES.items()} | {
    _point(ACCOMMODATION[2], ACCOMMODATION[1]): "accommodation"
}


def place_key(lon: float, lat: float) -> str:
    """The key of the place at a point; another point (a filler place) is its own key."""
    return _KEYS.get(_point(lon, lat), f"{lon:.5f},{lat:.5f}")


@dataclass
class FakeOrs:
    """The ORS matrix API (EI-03) without the network: walking times from `leg_minutes`.

    `fail_with` makes every request fail; pairs in `unroutable` get no route (null), as ORS answers
    a pair it cannot route. `calls` records the mode and the body of each request.
    """

    fail_with: OrsUnavailableError | None = None
    unroutable: set[frozenset[str]] = field(default_factory=set)
    calls: list[dict[str, Any]] = field(default_factory=list)

    def __call__(self, url: str, headers: dict[str, str], body: bytes, timeout: float) -> bytes:
        payload = json.loads(body)
        mode = "walking" if url.endswith("/foot-walking") else "driving"
        self.calls.append({"mode": mode, "payload": payload})
        if self.fail_with is not None:
            raise self.fail_with
        keys = [place_key(lon, lat) for lon, lat in payload["locations"]]
        durations = [
            [self._seconds(keys[s], keys[d], mode) for d in payload["destinations"]]
            for s in payload["sources"]
        ]
        distances = [[None if v is None else v * 1.25 for v in row] for row in durations]
        return json.dumps({"durations": durations, "distances": distances}).encode()

    def _seconds(self, a: str, b: str, mode: str) -> float | None:
        if frozenset({a, b}) in self.unroutable:
            return None
        minutes = leg_minutes(a, b)
        return 60.0 * (minutes if mode == "walking" else math.ceil(minutes / 2))


def ors_client(fake: FakeOrs) -> OrsClient:
    """A real ORS client whose HTTP call is the fake, with a pause of its own after a failure."""
    return OrsClient(api_key="test-key-not-real-731", post=fake, cooldown=OrsCooldown())


# --- Stored data --------------------------------------------------------------------------------

_osm_ids = count(700_001)


def add_spec(db: Session, spec: PlaceSpec) -> int:
    """Insert a place with its opening hours, fees and extra categories; its id."""
    place_id = db.scalar(
        text(
            "INSERT INTO places (osm_type, osm_id, name, name_en, category_code, location,"
            " popularity_score, visit_minutes, hours_status, fee_status, is_active)"
            " VALUES ('node', :osm_id, :name, :name_en, :category,"
            " ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography,"
            " :popularity, :visit_minutes, :hours_status, :fee_status, :active) RETURNING id"
        ),
        {
            "osm_id": next(_osm_ids),
            "name": spec.name,
            "name_en": spec.name_en,
            "category": spec.category,
            "lon": spec.lon,
            "lat": spec.lat,
            "popularity": spec.popularity,
            "visit_minutes": spec.visit_minutes,
            "hours_status": "osm" if spec.hours else "unknown",
            "fee_status": (
                "synthetic"
                if any(row[3] for row in spec.fees)
                else ("osm" if spec.fees else "unknown")
            ),
            "active": spec.active,
        },
    )
    assert place_id is not None
    if spec.hours is not None:
        opens, closes, last_entry = spec.hours
        db.execute(
            text(
                "INSERT INTO place_opening_hours"
                " (place_id, weekday, opens_minute, closes_minute, last_entry_minute)"
                " VALUES (:place_id, :weekday, :opens, :closes, :last_entry)"
            ),
            [
                {
                    "place_id": place_id,
                    "weekday": weekday,
                    "opens": opens,
                    "closes": closes,
                    "last_entry": last_entry,
                }
                for weekday in range(7)
            ],
        )
    for visitor_type, amount, currency, synthetic in spec.fees:
        db.execute(
            text(
                "INSERT INTO place_fees (place_id, visitor_type, amount, currency, is_synthetic)"
                " VALUES (:place_id, :visitor_type, :amount, :currency, :synthetic)"
            ),
            {
                "place_id": place_id,
                "visitor_type": visitor_type,
                "amount": Decimal(amount),
                "currency": currency,
                "synthetic": synthetic,
            },
        )
    for code in spec.extra_categories:
        db.execute(
            text("INSERT INTO place_extra_categories (place_id, category_code) VALUES (:p, :c)"),
            {"p": place_id, "c": code},
        )
    return place_id


def add_places(db: Session, keys: Iterable[str] = PLACES) -> dict[str, int]:
    """The places of `PLACES` by key."""
    return {key: add_spec(db, PLACES[key]) for key in keys}


def add_filler(
    db: Session, number: int, *, visit_minutes: int = 15, category: str = "historic"
) -> int:
    """A small place of its own at a point of its own (the fake gives it `OTHER_LEG_MINUTES`)."""
    return add_spec(
        db,
        PlaceSpec(
            f"Tarihi Yer {number}",
            None,
            category,
            41.0 + number * 0.001,
            28.93 + number * 0.001,
            visit_minutes=visit_minutes,
            popularity=0.1,
            fees=(_fee("0.00"),),
        ),
    )


def planned_visit(places: Mapping[str, int], key: str) -> dict[str, Any]:
    return visit(places[key], PLANNED_COSTS[key], TEXTS[key])


def elena_constraints(places: Mapping[str, int]) -> dict[str, Any]:
    """Weights, a walking limit, two required places and one removed place (DatabaseSchema §3.3)."""
    return {
        "category_weights": {"museum": 2},
        "max_walking_minutes": WALKING_LIMIT,
        "required_place_ids": [places["topkapi"], places["archaeology"]],
        "removed_place_ids": [places["grand_bazaar"]],
    }


def store_elena_route(
    db: Session,
    user: User,
    places: Mapping[str, int],
    *,
    title: str | None = None,
    accommodation: tuple[str | None, float, float] | None = None,
) -> Route:
    """Elena's 3-day route as generation stores it, last changed three days ago.

    Day 1: Topkapı, lunch, Hagia Sophia, the hammam, dinner. Day 2: the Archaeology Museums,
    lunch, the Spice Bazaar, dinner. Day 3: Galata Tower, lunch, dinner.
    """
    return store_route(
        db,
        user,
        [
            [
                planned_visit(places, "topkapi"),
                LUNCH,
                planned_visit(places, "hagia_sophia"),
                planned_visit(places, "hammam"),
                DINNER,
            ],
            [
                planned_visit(places, "archaeology"),
                LUNCH,
                planned_visit(places, "spice_bazaar"),
                DINNER,
            ],
            [planned_visit(places, "galata"), LUNCH, DINNER],
        ],
        title=title,
        warnings=STORED_WARNINGS,
        accommodation=accommodation,
        updated_at=THREE_DAYS_AGO,
        total_cost_try="11050.00",  # as stored; every edit computes it again
        total_travel_minutes=31,
        constraints=elena_constraints(places),
    )


def store_balanced_route(db: Session, user: User, places: Mapping[str, int]) -> Route:
    """A 1-day draft of Pera and İstanbul Modern stored exactly as an edit computes it.

    Both are open all day with known fees and the leg is 8 minutes either way, so swapping them
    changes the stops but not the route row's totals, warnings or constraints.
    """
    lunch = {**LUNCH, "cost_try": LUNCH_TRY}
    return store_route(
        db,
        user,
        [
            [
                visit(places["pera"], "600.00"),
                visit(places["istanbul_modern"], "800.00"),
                lunch,
                DINNER,
            ]
        ],
        updated_at=THREE_DAYS_AGO,
        total_cost_try="3900.00",  # 600 + 800 + 800 + 1200 + 500
        total_travel_minutes=OTHER_LEG_MINUTES,
        constraints={"max_walking_minutes": WALKING_LIMIT},
    )


def store_one_day_route(db: Session, user: User, place_ids: Iterable[int]) -> Route:
    """A 1-day draft with the given visits, then lunch and dinner."""
    return store_route(
        db,
        user,
        [[*(visit(place_id, "0.00") for place_id in place_ids), LUNCH, DINNER]],
        updated_at=THREE_DAYS_AGO,
        constraints={"max_walking_minutes": WALKING_LIMIT},
    )


def cache_travel_times(db: Session, place_ids: Mapping[str, int]) -> None:
    """Routed times between every two of the places in both modes, as the fake would give them."""
    rows = [
        {
            "origin": place_ids[a],
            "destination": place_ids[b],
            "mode": mode,
            "seconds": 60 * (minutes if mode == "walking" else math.ceil(minutes / 2)),
        }
        for a in place_ids
        for b in place_ids
        if a != b
        for minutes in [leg_minutes(a, b)]
        for mode in ("walking", "driving")
    ]
    db.execute(
        text(
            "INSERT INTO travel_times"
            " (origin_place_id, destination_place_id, mode, duration_seconds, distance_meters,"
            " source) VALUES (:origin, :destination, :mode, :seconds, :seconds, 'ors')"
        ),
        rows,
    )


# --- Requests -----------------------------------------------------------------------------------


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def search_places(client: TestClient, headers: dict[str, str] | None, **params: Any) -> Response:
    return client.get(PLACE_SEARCH, params=params, headers=headers)


def remove_visit(
    client: TestClient,
    route_id: Any,
    place_id: Any,
    version: Any,
    headers: dict[str, str] | None,
) -> Response:
    return client.delete(
        f"{ROUTES}/{route_id}/visits/{place_id}", params={"version": version}, headers=headers
    )


def move_visit(
    client: TestClient,
    route_id: Any,
    place_id: Any,
    direction: str,
    version: Any,
    headers: dict[str, str] | None,
) -> Response:
    return client.post(
        f"{ROUTES}/{route_id}/visits/{place_id}/move",
        json={"version": version, "direction": direction},
        headers=headers,
    )


def add_visit(
    client: TestClient,
    route_id: Any,
    place_id: Any,
    day: Any,
    version: Any,
    headers: dict[str, str] | None,
) -> Response:
    return client.post(
        f"{ROUTES}/{route_id}/visits",
        json={"version": version, "place_id": place_id, "day": day},
        headers=headers,
    )


def ok(response: Response) -> dict[str, Any]:
    """The body of a successful edit or search."""
    assert response.status_code == 200, (response.status_code, response.text)
    body: dict[str, Any] = response.json()
    return body


def assert_field_error(response: Response, loc: list[Any], error_type: str | None = None) -> None:
    """A 422 that names the field with its full `loc`, never echoing the value (NFR-07)."""
    assert response.status_code == 422, (response.status_code, response.text)
    detail = response.json()["detail"]
    locs = [error["loc"] for error in detail]
    assert loc in locs, detail
    assert len({tuple(each[:2]) for each in locs}) == len(locs), "one error per field"
    if error_type is not None:
        assert {"type": error_type, "loc": loc} in [
            {"type": error["type"], "loc": error["loc"]} for error in detail
        ], detail
    assert all(set(error) == {"type", "loc", "msg"} for error in detail), detail


# --- Reading an answer --------------------------------------------------------------------------


def visits(body: Mapping[str, Any]) -> list[list[int]]:
    """The visited place ids of each day, in order; meal breaks left out."""
    return [
        [stop["place_id"] for stop in day["stops"] if stop["kind"] == "visit"]
        for day in body["route"]["days"]
    ]


def stop_of(body: Mapping[str, Any], place_id: int) -> tuple[int, dict[str, Any]]:
    """The day number and the stop of a visit."""
    for day in body["route"]["days"]:
        for stop in day["stops"]:
            if stop["place_id"] == place_id:
                return day["day_number"], stop
    raise AssertionError(f"place {place_id} is not visited")


def warnings_by_place(body: Mapping[str, Any]) -> dict[int | None, set[str]]:
    """The stop warnings by the place of their stop (None for a meal break)."""
    stops = {
        (day["day_number"], stop["position"]): stop["place_id"]
        for day in body["route"]["days"]
        for stop in day["stops"]
    }
    found: dict[int | None, set[str]] = {}
    for warning in body["route"]["warnings"]:
        if warning["position"] is not None:
            place = stops[(warning["day"], warning["position"])]
            found.setdefault(place, set()).add(warning["code"])
    return found


def day_warnings(body: Mapping[str, Any]) -> set[tuple[str, int]]:
    return {
        (warning["code"], warning["day"])
        for warning in body["route"]["warnings"]
        if warning["day"] is not None and warning["position"] is None
    }


def assert_warning_order(body: Mapping[str, Any]) -> None:
    """Stop warnings in route order, then day warnings, then route warnings."""
    keys = [
        (2, 0, 0)
        if warning["day"] is None
        else (1, warning["day"], 0)
        if warning["position"] is None
        else (0, warning["day"], warning["position"])
        for warning in body["route"]["warnings"]
    ]
    assert keys == sorted(keys), body["route"]["warnings"]


def route_warnings(body: Mapping[str, Any]) -> set[str]:
    return {warning["code"] for warning in body["route"]["warnings"] if warning["day"] is None}


def assert_day_plan(
    body: Mapping[str, Any],
    minutes: Mapping[int, int],
    keys: Mapping[int, str],
    *,
    accommodation: bool = False,
) -> None:
    """Every day follows the day plan rules of this module's docstring with the fake's legs."""
    for day in body["route"]["days"]:
        stops = day["stops"]
        where = f"day {day['day_number']}"
        meals = [stop for stop in stops if stop["kind"] == "meal"]
        assert [Decimal(meal["cost_try"]) for meal in meals] == [LUNCH_TRY, DINNER_TRY], where
        for meal, (earliest, latest) in zip(meals, (LUNCH_STARTS, DINNER_STARTS), strict=True):
            assert earliest <= meal["arrival_minute"] <= latest, where
        assert stops[0]["kind"] == "visit", f"{where}: a meal break before the first visit"
        previous: dict[str, Any] | None = None
        last_visit: str | None = "accommodation" if accommodation else None
        for stop in stops:
            here = f"{where}, position {stop['position']}"
            if stop["kind"] == "meal":
                assert stop["departure_minute"] - stop["arrival_minute"] == MEAL_MINUTES, here
                assert stop["travel_minutes_from_previous"] is None, here
            else:
                key = keys.get(stop["place_id"], str(stop["place_id"]))
                stay = stop["departure_minute"] - stop["arrival_minute"]
                assert stay == minutes[stop["place_id"]], here
                if last_visit is None:
                    assert stop["travel_minutes_from_previous"] is None, here
                    assert stop["arrival_minute"] == DAY_START, here
                else:
                    leg = expected_leg(leg_minutes(last_visit, key))
                    assert (stop["travel_minutes_from_previous"], stop["travel_mode"]) == leg, here
                    if previous is None:  # the first visit, from the accommodation
                        assert stop["arrival_minute"] == DAY_START + leg[0], here
                last_visit = key
            if previous is not None:
                earliest = previous["departure_minute"] + (
                    stop["travel_minutes_from_previous"] or 0
                )
                assert stop["arrival_minute"] >= earliest, here
            previous = stop


def assert_totals(body: Mapping[str, Any]) -> None:
    """The totals are those of the stops: legs, planned visit costs, meals and transport (FR-35)."""
    days = body["route"]["days"]
    stops = [stop for day in days for stop in day["stops"]]
    legs = sum(stop["travel_minutes_from_previous"] or 0 for stop in stops)
    visit_costs = sum(
        (Decimal(s["cost_try"]) for s in stops if s["kind"] == "visit" and s["cost_try"]),
        Decimal("0.00"),
    )
    per_day = LUNCH_TRY + DINNER_TRY + TRANSPORT_TRY
    assert body["route"]["total_travel_minutes"] == legs
    assert Decimal(body["route"]["total_cost_try"]) == visit_costs + len(days) * per_day


# --- Reading the database -----------------------------------------------------------------------


def snapshot(db: Session | Engine, route_id: Any) -> dict[str, Any]:
    """The route row and its stops as the database has them (a new connection for an engine)."""
    if isinstance(db, Engine):
        with Session(db) as other:
            return snapshot(other, route_id)
    route = db.execute(
        text(
            "SELECT status, title, version, updated_at, constraints, warnings, total_cost_try,"
            " total_travel_minutes FROM routes WHERE id = :id"
        ),
        {"id": route_id},
    ).mappings()
    stops = db.execute(
        text(
            "SELECT day_number, position, kind, place_id, label, arrival_minute,"
            " departure_minute, travel_minutes_from_previous, travel_mode, cost_try, explanation"
            " FROM route_stops WHERE route_id = :id ORDER BY day_number, position"
        ),
        {"id": route_id},
    ).mappings()
    return {"route": dict(route.one()), "stops": [dict(stop) for stop in stops]}


def stored_visits(db: Session | Engine, route_id: Any) -> list[list[int]]:
    """The visited place ids of each day as stored, like `visits` of an answer."""
    days: dict[int, list[int]] = {}
    for stop in snapshot(db, route_id)["stops"]:
        if stop["kind"] == "visit":
            days.setdefault(stop["day_number"], []).append(stop["place_id"])
    return [days[number] for number in sorted(days)]


def stored_constraints(db: Session, route_id: Any) -> dict[str, Any]:
    constraints: dict[str, Any] = db.execute(
        text("SELECT constraints FROM routes WHERE id = :id"), {"id": route_id}
    ).scalar_one()
    return constraints


def wait_for_route_lock_waiters(engine: Engine, expected: int, seconds: float = 5.0) -> bool:
    """True once `expected` connections wait to lock a `routes` row, False after `seconds`."""
    deadline = time.monotonic() + seconds
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        while time.monotonic() < deadline:
            waiting = connection.execute(
                text(
                    "SELECT count(*) FROM pg_stat_activity"
                    " WHERE datname = current_database() AND wait_event_type = 'Lock'"
                    " AND query ILIKE '%FROM routes%FOR UPDATE%'"
                )
            ).scalar_one()
            if waiting >= expected:
                return True
            time.sleep(0.05)
    return False
