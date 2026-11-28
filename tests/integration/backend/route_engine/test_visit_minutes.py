"""WBS-5.2c: a visit lasts the place's visit time, or its category's default (FR-30, §3.1)."""

from collections.abc import Iterator

import pytest
from sqlalchemy import Connection, Engine, text
from sqlalchemy.orm import Session

from app.route_engine.timeline import load_visit_minutes

pytestmark = pytest.mark.integration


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


def place(conn: Connection, osm_id: int, category: str, minutes: int | None) -> int:
    return conn.execute(
        text(
            "INSERT INTO places (osm_type, osm_id, name, category_code, location, visit_minutes)"
            " VALUES ('node', :i, 'P', :c, 'SRID=4326;POINT(28.98 41.01)', :m) RETURNING id"
        ),
        {"i": osm_id, "c": category, "m": minutes},
    ).scalar_one()


def test_own_visit_time_else_the_category_default(conn: Connection, session: Session) -> None:
    own = place(conn, 1, "museum", 45)
    museum = place(conn, 2, "museum", None)  # museum default: 90 minutes (migration 0003)
    palace = place(conn, 3, "palace", None)  # palace default: 120 minutes

    assert load_visit_minutes(session, [own, museum, palace]) == {own: 45, museum: 90, palace: 120}


def test_an_unknown_place_is_an_error(conn: Connection, session: Session) -> None:
    own = place(conn, 1, "park", None)
    with pytest.raises(LookupError, match=str(own + 1000)):
        load_visit_minutes(session, [own, own + 1000])


def test_no_places_needs_no_query(session: Session) -> None:
    assert load_visit_minutes(session, []) == {}
