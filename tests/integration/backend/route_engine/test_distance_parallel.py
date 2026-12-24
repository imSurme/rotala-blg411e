"""Requests that store travel times at the same time (WBS-5.1, FR-31, NFR-04; #151).

A request stores walking and driving times in several statements and keeps the row locks until it
commits, so two of them could lock the same rows in opposite order: PostgreSQL then stops one with
a deadlock and that traveler got a 503. Here each request has its own session, as in the app.
"""

from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.route_engine.distance import get_travel_matrix

pytestmark = pytest.mark.integration

LOCATIONS = [(41.0086, 28.9802), (41.0115, 28.9834), (41.0256, 28.9744), (41.0391, 29.0003)]


@pytest.fixture
def place_ids(engine: Engine) -> Iterator[list[int]]:
    """Four committed places; their travel times are deleted with them after the test."""
    with engine.begin() as connection:
        ids = [
            connection.execute(
                text(
                    "INSERT INTO places (osm_type, osm_id, name, category_code, location)"
                    " VALUES ('node', :osm_id, 'Parallel', 'historic',"
                    " ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography) RETURNING id"
                ),
                {"osm_id": 990_000 + number, "lat": lat, "lon": lon},
            ).scalar_one()
            for number, (lat, lon) in enumerate(LOCATIONS)
        ]
    yield ids
    with engine.begin() as connection:
        connection.execute(text("DELETE FROM places WHERE id = ANY(:ids)"), {"ids": ids})


@pytest.fixture
def request_session(engine: Engine) -> Iterator[Callable[[], Session]]:
    """A session per request. A statement that waits 5 s for a lock fails, so no test can hang."""
    opened: list[Session] = []

    def make() -> Session:
        session = Session(engine)
        session.execute(text("SET lock_timeout = '5s'"))
        session.commit()
        opened.append(session)
        return session

    yield make
    for session in opened:
        session.rollback()
        session.execute(text("RESET lock_timeout"))
        session.commit()
        session.close()


def stored(engine: Engine, ids: list[int], mode: str) -> int:
    with engine.connect() as connection:
        return connection.execute(
            text(
                "SELECT count(*) FROM travel_times WHERE origin_place_id = ANY(:ids) AND mode = :m"
            ),
            {"ids": ids, "m": mode},
        ).scalar_one()


def test_two_requests_that_need_each_others_rows_both_succeed(
    engine: Engine, place_ids: list[int], request_session: Callable[[], Session]
) -> None:
    """One has stored the walking times and needs the driving times; the other the reverse."""
    first, second = request_session(), request_session()
    get_travel_matrix(first, place_ids, "walking", None)
    get_travel_matrix(second, place_ids, "driving", None)

    with ThreadPoolExecutor(2) as pool:
        driving = pool.submit(get_travel_matrix, first, place_ids, "driving", None)
        walking = pool.submit(get_travel_matrix, second, place_ids, "walking", None)
        assert len(driving.result(timeout=20)) == len(place_ids) ** 2
        assert len(walking.result(timeout=20)) == len(place_ids) ** 2
    first.commit()
    second.commit()

    assert stored(engine, place_ids, "walking") == stored(engine, place_ids, "driving") == 12


def test_a_request_does_not_wait_for_another_one_that_stores_travel_times(
    engine: Engine, place_ids: list[int], request_session: Callable[[], Session]
) -> None:
    """It gets every time at once, and a later request stores what it left out."""
    first, second, later = (request_session() for _ in range(3))
    get_travel_matrix(first, place_ids[:3], "walking", None)

    second.execute(text("SET LOCAL lock_timeout = '200ms'"))
    times = get_travel_matrix(second, list(reversed(place_ids)), "walking", None)
    assert len(times) == len(place_ids) ** 2
    second.commit()
    first.commit()
    assert stored(engine, place_ids, "walking") == 6

    get_travel_matrix(later, place_ids, "walking", None)
    later.commit()
    assert stored(engine, place_ids, "walking") == 12
