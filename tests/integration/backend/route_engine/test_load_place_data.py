"""WBS-5.3a: `load_place_data` reads what `validate_route` needs, without ORS (FR-31, FR-32)."""

from collections.abc import Iterator
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import Connection, Engine, text
from sqlalchemy.orm import Session

from app.route_engine.costs import DayPlanCosts
from app.route_engine.distance import BR_11_STRAIGHT_LINE, Coordinate
from app.route_engine.validate import TripRules, load_place_data, validate_route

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


def place(conn: Connection, osm_id: int, lon: float) -> int:
    place_id = conn.execute(
        text(
            "INSERT INTO places (osm_type, osm_id, name, category_code, location, visit_minutes,"
            " hours_status, fee_status)"
            " VALUES ('node', :i, 'P', 'museum', ST_GeogFromText(:point), 60, 'osm', 'osm')"
            " RETURNING id"
        ),
        {"i": osm_id, "point": f"SRID=4326;POINT({lon} 41.01)"},
    ).scalar_one()
    for weekday in range(7):
        conn.execute(
            text(
                "INSERT INTO place_opening_hours (place_id, weekday, opens_minute, closes_minute)"
                " VALUES (:p, :w, 540, 1080)"
            ),
            {"p": place_id, "w": weekday},
        )
    conn.execute(
        text(
            "INSERT INTO place_fees (place_id, visitor_type, amount, currency)"
            " VALUES (:p, 'standard', 150.00, 'TRY')"
        ),
        {"p": place_id},
    )
    return place_id


def test_the_loaded_data_validates_a_route(conn: Connection, session: Session) -> None:
    a, b = place(conn, 1, 28.970), place(conn, 2, 28.975)

    data = load_place_data(
        session,
        [a, b, a],
        ors=None,
        straight_line=BR_11_STRAIGHT_LINE,
        accommodation=Coordinate(lat=41.01, lon=28.96),
    )

    assert set(data.hours) == set(data.fees) == set(data.visit_minutes) == {a, b}
    assert set(data.travel.walking) == {(a, a), (a, b), (b, a), (b, b)}
    assert set(data.travel.driving_from_start) == {a, b}
    # each mode from the accommodation is its own estimate (driving is faster on a straight line)
    assert data.travel.driving_from_start[b].minutes < data.travel.walking_from_start[b].minutes
    assert data.travel.driving[(a, b)].minutes < data.travel.walking[(a, b)].minutes
    assert data.travel.walking[(a, b)].estimated  # no ORS key: straight line (FR-32)

    result = validate_route(
        [[a, b]],
        data,
        TripRules(
            start_date=date(2026, 12, 26),
            visitor_type="foreign",
            budget_try=Decimal("5000.00"),
            plan=DayPlanCosts(Decimal("800.00"), Decimal("1200.00"), Decimal("500.00")),
            eur_try_rate=Decimal("40.00"),
            load_limit=420,
        ),
    )
    assert result.route is not None
    assert result.total_try == Decimal("2800.00")
    assert result.violations == 0


def test_without_an_accommodation_no_legs_from_it(conn: Connection, session: Session) -> None:
    a = place(conn, 1, 28.970)

    data = load_place_data(session, [a], ors=None, straight_line=BR_11_STRAIGHT_LINE)

    assert data.travel.walking_from_start == {}
    assert data.travel.driving_from_start == {}


def test_an_unknown_place_is_an_error(conn: Connection, session: Session) -> None:
    a = place(conn, 1, 28.970)
    with pytest.raises(LookupError):
        load_place_data(session, [a, a + 1000], ors=None, straight_line=BR_11_STRAIGHT_LINE)
