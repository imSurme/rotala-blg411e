"""WBS-5.1: the travel-time cache in `travel_times` (DatabaseSchema.md §3.4, Q-09b, R-08).

ORS is a fake HTTP function (never the real service). Every test runs in a transaction that is
rolled back, so the tests do not see each other's rows.
"""

import json
import logging
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

import pytest
from sqlalchemy import Connection, Engine, text
from sqlalchemy.orm import Session

from app.route_engine.distance import (
    Coordinate,
    OrsClient,
    OrsCooldown,
    OrsUnavailableError,
    StraightLine,
    TravelEstimate,
    _store,
    get_travel_from_point,
    get_travel_matrix,
    straight_line_estimate,
)

pytestmark = pytest.mark.integration

API_KEY = "test-key-not-real-456"

# name, lat, lon
PLACES = [
    ("Ayasofya", 41.0086, 28.9802),
    ("Topkapı Sarayı", 41.0115, 28.9834),
    ("Galata Kulesi", 41.0256, 28.9744),
    ("Dolmabahçe Sarayı", 41.0391, 29.0003),
]


@dataclass
class FakeOrs:
    """Answers like the ORS matrix API: duration = 100 s * (source + destination index + 1)."""

    fail_with: OrsUnavailableError | None = None
    unroutable: set[tuple[int, int]] = field(default_factory=set)  # (source, destination) indexes
    calls: list[dict[str, Any]] = field(default_factory=list)

    def __call__(self, url: str, headers: dict[str, str], body: bytes, timeout: float) -> bytes:
        payload = json.loads(body)
        self.calls.append({"url": url, "payload": payload})
        if self.fail_with is not None:
            raise self.fail_with
        durations = [
            [
                None if (s, d) in self.unroutable else 100.0 * (s + d + 1)
                for d in payload["destinations"]
            ]
            for s in payload["sources"]
        ]
        distances = [[None if v is None else v * 10 for v in row] for row in durations]
        return json.dumps({"durations": durations, "distances": distances}).encode()

    def requested_pairs(self) -> set[tuple[tuple[float, float], tuple[float, float]]]:
        """Every (origin [lon, lat], destination [lon, lat]) pair sent to ORS."""
        pairs = set()
        for call in self.calls:
            locations = call["payload"]["locations"]
            for s in call["payload"]["sources"]:
                for d in call["payload"]["destinations"]:
                    pairs.add((tuple(locations[s]), tuple(locations[d])))
        return pairs


@pytest.fixture
def conn(engine: Engine) -> Iterator[Connection]:
    with engine.connect() as connection:
        transaction = connection.begin()
        yield connection
        transaction.rollback()


@pytest.fixture
def session(conn: Connection) -> Iterator[Session]:
    with Session(bind=conn, join_transaction_mode="create_savepoint") as session:
        yield session


@pytest.fixture
def ids(conn: Connection) -> list[int]:
    result = []
    for osm_id, (name, lat, lon) in enumerate(PLACES, start=1):
        result.append(
            conn.execute(
                text(
                    "INSERT INTO places (osm_type, osm_id, name, category_code, location)"
                    " VALUES ('node', :osm_id, :name, 'historic',"
                    " ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography) RETURNING id"
                ),
                {"osm_id": osm_id, "name": name, "lat": lat, "lon": lon},
            ).scalar_one()
        )
    return result


def coordinate(index: int) -> Coordinate:
    _, lat, lon = PLACES[index]
    return Coordinate(lat=lat, lon=lon)


def lonlat(index: int) -> tuple[float, float]:
    _, lat, lon = PLACES[index]
    return (lon, lat)


def cached(conn: Connection, mode: str = "walking") -> dict[tuple[int, int], tuple[int, int, str]]:
    rows = conn.execute(
        text(
            "SELECT origin_place_id, destination_place_id, duration_seconds, distance_meters,"
            " source FROM travel_times WHERE mode = :mode"
        ),
        {"mode": mode},
    )
    return {(o, d): (sec, m, src) for o, d, sec, m, src in rows}


def insert_cached(
    conn: Connection,
    origin: int,
    destination: int,
    seconds: int,
    source: str,
    mode: str = "walking",
) -> None:
    conn.execute(
        text(
            "INSERT INTO travel_times (origin_place_id, destination_place_id, mode,"
            " duration_seconds, distance_meters, source)"
            " VALUES (:o, :d, :mode, :s, :s * 10, :src)"
        ),
        {"o": origin, "d": destination, "mode": mode, "s": seconds, "src": source},
    )


def ors(fake: FakeOrs) -> OrsClient:
    return OrsClient(api_key=API_KEY, post=fake)


def test_first_request_asks_ors_for_every_ordered_pair_and_caches_them(
    session: Session, conn: Connection, ids: list[int]
) -> None:
    fake = FakeOrs()
    places = ids[:3]

    matrix = get_travel_matrix(session, places, "walking", ors(fake))

    assert len(fake.calls) == 1
    assert fake.calls[0]["url"].endswith("/v2/matrix/foot-walking")
    pairs = {(o, d) for o in places for d in places if o != d}
    assert set(cached(conn)) == pairs
    assert all(source == "ors" for _, _, source in cached(conn).values())
    for pair in pairs:
        seconds, meters, _ = cached(conn)[pair]
        assert matrix[pair] == TravelEstimate(seconds, meters, "ors")


def test_the_same_place_is_zero_minutes_and_never_stored(
    session: Session, conn: Connection, ids: list[int]
) -> None:
    matrix = get_travel_matrix(session, ids[:2], "walking", ors(FakeOrs()))

    assert matrix[(ids[0], ids[0])] == TravelEstimate(0, 0, "ors")
    assert matrix[(ids[0], ids[0])].minutes == 0
    assert not any(o == d for o, d in cached(conn))


def test_a_fully_cached_matrix_does_not_call_ors(
    session: Session, conn: Connection, ids: list[int]
) -> None:
    insert_cached(conn, ids[0], ids[1], 300, "ors")
    insert_cached(conn, ids[1], ids[0], 320, "ors")
    fake = FakeOrs()

    matrix = get_travel_matrix(session, [ids[0], ids[1]], "walking", ors(fake))

    assert fake.calls == []
    assert matrix[(ids[0], ids[1])] == TravelEstimate(300, 3000, "ors")
    assert matrix[(ids[1], ids[0])] == TravelEstimate(320, 3200, "ors")


def test_only_the_origins_and_destinations_of_missing_pairs_are_requested(
    session: Session, conn: Connection, ids: list[int]
) -> None:
    places = ids[:3]
    # Everything is cached except the legs from place 0 to places 1 and 2.
    for o in places:
        for d in places:
            if o != d and o != places[0]:
                insert_cached(conn, o, d, 111, "ors")
    fake = FakeOrs()

    matrix = get_travel_matrix(session, places, "walking", ors(fake))

    # One request (the free tier counts requests), limited to the missing pairs' rectangle.
    assert len(fake.calls) == 1
    assert fake.requested_pairs() == {(lonlat(0), lonlat(1)), (lonlat(0), lonlat(2))}
    assert matrix[(ids[1], ids[2])] == TravelEstimate(111, 1110, "ors")  # cached value kept
    assert matrix[(ids[0], ids[1])].source == "ors"
    assert len(cached(conn)) == 6


def test_cached_ors_rows_inside_the_requested_rectangle_are_not_overwritten(
    session: Session, conn: Connection, ids: list[int]
) -> None:
    places = ids[:3]
    # Places 0 and 1 are cached among themselves; the legs to and from place 2 are new, so the
    # request covers all three places, including the two cached pairs.
    insert_cached(conn, ids[0], ids[1], 111, "ors")
    insert_cached(conn, ids[1], ids[0], 111, "ors")
    fake = FakeOrs()

    matrix = get_travel_matrix(session, places, "walking", ors(fake))

    assert len(fake.calls) == 1
    assert matrix[(ids[0], ids[1])] == TravelEstimate(111, 1110, "ors")
    assert cached(conn)[(ids[0], ids[1])] == (111, 1110, "ors")
    assert len(cached(conn)) == 6


def test_modes_are_cached_separately(session: Session, conn: Connection, ids: list[int]) -> None:
    insert_cached(conn, ids[0], ids[1], 300, "ors", mode="walking")
    insert_cached(conn, ids[1], ids[0], 300, "ors", mode="walking")
    fake = FakeOrs()

    get_travel_matrix(session, ids[:2], "driving", ors(fake))

    assert len(fake.calls) == 1
    assert fake.calls[0]["url"].endswith("/v2/matrix/driving-car")
    assert set(cached(conn, "driving")) == {(ids[0], ids[1]), (ids[1], ids[0])}


@pytest.mark.parametrize("reason", ["timeout", "HTTP 429", "HTTP 500"])
def test_when_ors_fails_straight_line_estimates_are_used_and_stored(
    session: Session,
    conn: Connection,
    ids: list[int],
    reason: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    fake = FakeOrs(fail_with=OrsUnavailableError(reason))

    matrix = get_travel_matrix(session, ids[:2], "walking", ors(fake))

    expected = straight_line_estimate(coordinate(0), coordinate(1), "walking")
    assert matrix[(ids[0], ids[1])] == expected
    assert matrix[(ids[0], ids[1])].estimated
    assert cached(conn)[(ids[0], ids[1])] == (
        expected.duration_seconds,
        expected.distance_meters,
        "straight_line",
    )
    assert reason in caplog.text
    assert API_KEY not in caplog.text


def test_straight_line_rows_are_asked_again_and_replaced_by_ors(
    session: Session, conn: Connection, ids: list[int]
) -> None:
    insert_cached(conn, ids[0], ids[1], 999, "straight_line")
    insert_cached(conn, ids[1], ids[0], 999, "straight_line")
    fake = FakeOrs()

    matrix = get_travel_matrix(session, ids[:2], "walking", ors(fake))

    assert len(fake.calls) == 1
    assert matrix[(ids[0], ids[1])].source == "ors"
    assert {source for _, _, source in cached(conn).values()} == {"ors"}
    assert len(cached(conn)) == 2  # replaced, not duplicated


def test_an_estimate_never_replaces_a_stored_ors_time(
    session: Session, conn: Connection, ids: list[int]
) -> None:
    # A parallel request stored the ORS time after this one found the pair missing.
    insert_cached(conn, ids[0], ids[1], 300, "ors")

    _store(session, {(ids[0], ids[1]): TravelEstimate(999, 9990, "straight_line")}, "walking")

    assert cached(conn)[(ids[0], ids[1])] == (300, 3000, "ors")


def test_a_newer_estimate_replaces_an_older_estimate(
    session: Session, conn: Connection, ids: list[int]
) -> None:
    insert_cached(conn, ids[0], ids[1], 999, "straight_line")

    _store(session, {(ids[0], ids[1]): TravelEstimate(500, 5000, "straight_line")}, "walking")

    assert cached(conn)[(ids[0], ids[1])] == (500, 5000, "straight_line")


def test_a_new_ors_time_replaces_an_older_ors_time(
    session: Session, conn: Connection, ids: list[int]
) -> None:
    insert_cached(conn, ids[0], ids[1], 300, "ors")

    _store(session, {(ids[0], ids[1]): TravelEstimate(320, 3200, "ors")}, "walking")

    assert cached(conn)[(ids[0], ids[1])] == (320, 3200, "ors")


def test_an_unchanged_failure_keeps_one_straight_line_row_per_pair(
    session: Session, conn: Connection, ids: list[int]
) -> None:
    failing = FakeOrs(fail_with=OrsUnavailableError("HTTP 503"))

    get_travel_matrix(session, ids[:2], "walking", ors(failing))
    get_travel_matrix(session, ids[:2], "walking", ors(failing))

    assert len(failing.calls) == 2  # the temporary rows are asked again every time
    assert len(cached(conn)) == 2


def test_a_pair_ors_cannot_route_falls_back_to_straight_line(
    session: Session, conn: Connection, ids: list[int]
) -> None:
    fake = FakeOrs(unroutable={(0, 1)})  # positions in the request: place 0 -> place 1

    matrix = get_travel_matrix(session, ids[:2], "walking", ors(fake))

    assert matrix[(ids[0], ids[1])] == straight_line_estimate(
        coordinate(0), coordinate(1), "walking"
    )
    assert matrix[(ids[1], ids[0])].source == "ors"
    assert cached(conn)[(ids[0], ids[1])][2] == "straight_line"


def test_without_an_ors_client_straight_line_estimates_are_used(
    session: Session, conn: Connection, ids: list[int]
) -> None:
    matrix = get_travel_matrix(session, ids[:2], "driving", None)

    assert matrix[(ids[0], ids[1])] == straight_line_estimate(
        coordinate(0), coordinate(1), "driving"
    )
    assert cached(conn, "driving")[(ids[0], ids[1])][2] == "straight_line"


def test_duplicate_ids_are_requested_once(session: Session, ids: list[int]) -> None:
    fake = FakeOrs()

    matrix = get_travel_matrix(session, [ids[0], ids[1], ids[0]], "walking", ors(fake))

    assert len(fake.calls[0]["payload"]["locations"]) == 2
    assert set(matrix) == {(o, d) for o in ids[:2] for d in ids[:2]}


def test_one_place_or_none_needs_no_request(session: Session, ids: list[int]) -> None:
    fake = FakeOrs()

    assert get_travel_matrix(session, [], "walking", ors(fake)) == {}
    assert get_travel_matrix(session, [ids[0]], "walking", ors(fake)) == {
        (ids[0], ids[0]): TravelEstimate(0, 0, "ors")
    }
    assert fake.calls == []


def test_an_unknown_place_id_is_an_error(session: Session, ids: list[int]) -> None:
    with pytest.raises(LookupError, match=str(max(ids) + 1000)):
        get_travel_matrix(session, [ids[0], max(ids) + 1000], "walking", ors(FakeOrs()))


def test_the_cached_time_is_refreshed_when_a_row_is_replaced(
    session: Session, conn: Connection, ids: list[int]
) -> None:
    insert_cached(conn, ids[0], ids[1], 999, "straight_line")
    conn.execute(text("UPDATE travel_times SET fetched_at = now() - interval '2 days'"))

    get_travel_matrix(session, ids[:2], "walking", ors(FakeOrs()))

    age = conn.execute(
        text(
            "SELECT now() - fetched_at < interval '1 hour' FROM travel_times"
            " WHERE origin_place_id = :o AND destination_place_id = :d"
        ),
        {"o": ids[0], "d": ids[1]},
    ).scalar_one()
    assert age


# --- Legs from the accommodation: never cached ---------------------------------------------


ACCOMMODATION = Coordinate(lat=41.0082, lon=28.9784)


def test_legs_from_the_accommodation_come_from_ors_and_are_not_cached(
    session: Session, conn: Connection, ids: list[int]
) -> None:
    fake = FakeOrs()

    legs = get_travel_from_point(session, ACCOMMODATION, ids[:3], "walking", ors(fake))

    assert set(legs) == set(ids[:3])
    assert all(leg.source == "ors" for leg in legs.values())
    payload = fake.calls[0]["payload"]
    assert payload["locations"][payload["sources"][0]] == [ACCOMMODATION.lon, ACCOMMODATION.lat]
    assert cached(conn) == {}


def test_legs_from_the_accommodation_fall_back_to_straight_line(
    session: Session, conn: Connection, ids: list[int]
) -> None:
    fake = FakeOrs(fail_with=OrsUnavailableError("timeout"))

    legs = get_travel_from_point(session, ACCOMMODATION, ids[:2], "driving", ors(fake))

    assert legs[ids[1]] == straight_line_estimate(ACCOMMODATION, coordinate(1), "driving")
    assert cached(conn, "driving") == {}


SLOW = StraightLine(detour=2.0, walking_kmh=2.5, driving_kmh=10.0)


def test_the_matrix_uses_the_given_straight_line_values(
    session: Session, conn: Connection, ids: list[int]
) -> None:
    """BR-11 values from the settings reach the fallback (FR-32)."""
    matrix = get_travel_matrix(session, ids[:2], "driving", None, straight_line=SLOW)

    expected = straight_line_estimate(coordinate(0), coordinate(1), "driving", SLOW)
    assert matrix[(ids[0], ids[1])] == expected
    assert cached(conn, "driving")[(ids[0], ids[1])][0] == expected.duration_seconds


def test_legs_from_the_accommodation_use_the_given_straight_line_values(
    session: Session, ids: list[int]
) -> None:
    legs = get_travel_from_point(
        session, ACCOMMODATION, ids[:1], "walking", None, straight_line=SLOW
    )

    assert legs[ids[0]] == straight_line_estimate(ACCOMMODATION, coordinate(0), "walking", SLOW)


def test_no_places_from_the_accommodation_needs_no_request(session: Session) -> None:
    fake = FakeOrs()
    assert get_travel_from_point(session, ACCOMMODATION, [], "walking", ors(fake)) == {}
    assert fake.calls == []


def test_a_hanging_ors_costs_one_timeout_per_validation(
    session: Session, conn: Connection, ids: list[int]
) -> None:
    """#25 (NFR-01): the four ORS requests of one validation share the pause after a timeout."""
    fake = FakeOrs(fail_with=OrsUnavailableError("timeout"))
    cooldown = OrsCooldown()
    client = OrsClient(api_key=API_KEY, post=fake, cooldown=cooldown)

    walking = get_travel_matrix(session, ids[:3], "walking", client)
    driving = get_travel_matrix(session, ids[:3], "driving", client)
    walk_legs = get_travel_from_point(session, ACCOMMODATION, ids[:3], "walking", client)
    drive_legs = get_travel_from_point(session, ACCOMMODATION, ids[:3], "driving", client)

    assert len(fake.calls) == 1
    legs = [*walking.values(), *driving.values(), *walk_legs.values(), *drive_legs.values()]
    assert all(leg.estimated for leg in legs if leg.duration_seconds > 0)


# --- Princes' Islands (FR-22, Q-38, Q-79) ------------------------------------------------------
# A leg between the islands and the mainland is a ferry; ORS knows only walking and driving, so
# such a leg is always a straight-line estimate, marked estimated (FR-22, FR-32).

BUYUKADA = Coordinate(lat=40.8580, lon=29.1200)


@pytest.fixture
def island(conn: Connection) -> int:
    return conn.execute(
        text(
            "INSERT INTO places (osm_type, osm_id, name, category_code, location)"
            " VALUES ('node', 99, 'Aya Yorgi', 'historic',"
            " ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography) RETURNING id"
        ),
        {"lat": BUYUKADA.lat, "lon": BUYUKADA.lon},
    ).scalar_one()


def test_legs_to_and_from_the_islands_are_straight_line_estimates(
    session: Session, conn: Connection, ids: list[int], island: int
) -> None:
    fake = FakeOrs()

    matrix = get_travel_matrix(session, [ids[0], ids[1], island], "walking", ors(fake))

    assert matrix[(ids[0], island)] == straight_line_estimate(coordinate(0), BUYUKADA, "walking")
    assert matrix[(island, ids[1])] == straight_line_estimate(BUYUKADA, coordinate(1), "walking")
    assert matrix[(ids[0], island)].estimated
    assert matrix[(ids[0], ids[1])].source == "ors"
    # ORS is asked only for the mainland pairs
    asked = {point for pair in fake.requested_pairs() for point in pair}
    assert (BUYUKADA.lon, BUYUKADA.lat) not in asked
    # the matrix request is a grid, so ORS also gets each mainland place to itself
    assert {pair for pair in fake.requested_pairs() if pair[0] != pair[1]} == {
        (lonlat(0), lonlat(1)),
        (lonlat(1), lonlat(0)),
    }
    # an island leg is never stored as a travel time
    assert (ids[0], island) not in cached(conn)
    assert (island, ids[1]) not in cached(conn)


def test_a_stored_ors_time_of_an_island_leg_is_not_used(
    session: Session, conn: Connection, ids: list[int], island: int
) -> None:
    insert_cached(conn, ids[0], island, 600, "ors")
    fake = FakeOrs()

    matrix = get_travel_matrix(session, [ids[0], island], "walking", ors(fake))

    assert matrix[(ids[0], island)] == straight_line_estimate(coordinate(0), BUYUKADA, "walking")
    assert fake.calls == []


def test_island_legs_use_the_given_straight_line_values(
    session: Session, ids: list[int], island: int
) -> None:
    matrix = get_travel_matrix(
        session, [ids[0], island], "driving", ors(FakeOrs()), straight_line=SLOW
    )

    assert matrix[(island, ids[0])] == straight_line_estimate(
        BUYUKADA, coordinate(0), "driving", SLOW
    )


def test_legs_between_the_accommodation_and_the_islands_are_estimates(
    session: Session, conn: Connection, ids: list[int], island: int
) -> None:
    fake = FakeOrs()

    from_mainland = get_travel_from_point(
        session, ACCOMMODATION, [ids[0], island], "walking", ors(fake)
    )
    from_island = get_travel_from_point(session, BUYUKADA, [ids[0], island], "walking", ors(fake))

    assert from_mainland[island] == straight_line_estimate(ACCOMMODATION, BUYUKADA, "walking")
    assert from_mainland[ids[0]].source == "ors"
    assert from_island[ids[0]] == straight_line_estimate(BUYUKADA, coordinate(0), "walking")
    asked = {(origin, destination) for origin, destination in fake.requested_pairs()}
    assert ((ACCOMMODATION.lon, ACCOMMODATION.lat), (BUYUKADA.lon, BUYUKADA.lat)) not in asked
    assert ((BUYUKADA.lon, BUYUKADA.lat), lonlat(0)) not in asked


HEYBELIADA = Coordinate(lat=40.8770, lon=29.0920)


@pytest.fixture
def second_island(conn: Connection) -> int:
    return conn.execute(
        text(
            "INSERT INTO places (osm_type, osm_id, name, category_code, location)"
            " VALUES ('node', 98, 'Heybeliada Ruhban Okulu', 'historic',"
            " ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography) RETURNING id"
        ),
        {"lat": HEYBELIADA.lat, "lon": HEYBELIADA.lon},
    ).scalar_one()


def test_mainland_and_island_pairs_go_to_ors_in_separate_requests(
    session: Session, conn: Connection, ids: list[int], island: int, second_island: int
) -> None:
    """Review of #126: with two mainland and two island places, no request mixes the groups, so
    no crossing goes to ORS; the pairs inside each group are still routed."""
    fake = FakeOrs()
    places = [ids[0], ids[1], island, second_island]

    matrix = get_travel_matrix(session, places, "walking", ors(fake))

    island_points = {(BUYUKADA.lon, BUYUKADA.lat), (HEYBELIADA.lon, HEYBELIADA.lat)}
    for call in fake.calls:
        points = {tuple(point) for point in call["payload"]["locations"]}
        assert points <= island_points or not points & island_points
    assert len(fake.calls) == 2
    assert matrix[(ids[0], ids[1])].source == "ors"
    assert matrix[(island, second_island)].source == "ors"
    for mainland in ids[:2]:
        for on_island in (island, second_island):
            assert matrix[(mainland, on_island)].estimated
            assert matrix[(on_island, mainland)].estimated
            assert (mainland, on_island) not in cached(conn)
            assert (on_island, mainland) not in cached(conn)
