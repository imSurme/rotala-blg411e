"""WBS-5.2b: the Python fee lookup gives the same amount as the SQL of DatabaseSchema.md §3.7 (b).

The SQL is the tested copy in `test_schema_queries.py`. Every test runs in a rolled-back
transaction.
"""

from collections.abc import Iterator
from decimal import Decimal
from itertools import product

import pytest
from sqlalchemy import Connection, Engine, text
from sqlalchemy.orm import Session
from tests.integration.backend.test_schema_queries import FEE_TRY

from app.route_engine.costs import load_place_fees, lookup_fee

pytestmark = pytest.mark.integration

# name, category, fee rows (visitor type, amount, currency, synthetic)
PLACES = [
    (
        "Topkapı",
        "palace",
        [("foreign", "2750.00", "TRY", False), ("standard", "600.00", "TRY", False)],
    ),
    (
        "Museum A",
        "museum",
        [("foreign", "20.00", "EUR", False), ("citizen", "300.00", "TRY", False)],
    ),
    ("Odd euros", "museum", [("standard", "12.35", "EUR", False)]),
    ("Synthetic", "museum", [("standard", "150.00", "TRY", True)]),
    ("Only foreign", "palace", [("foreign", "10.00", "TRY", False)]),
    ("Park", "park", []),  # category default 0 = free
    ("Market", "market", []),  # category default 0 = free
    ("Monument", "historic", []),  # CR-14: gateless open-air monument -> default 0 = free
    ("Attraction", "attraction", []),  # category default null = unknown
]
RATES = [Decimal("38.30"), Decimal("38.47"), Decimal("38.50"), Decimal("40.00")]  # 38.30: x.xx5


@pytest.fixture
def conn(engine: Engine) -> Iterator[Connection]:
    with engine.connect() as connection:
        transaction = connection.begin()
        yield connection
        transaction.rollback()


def _fee_status(name: str, category: str, rows: list[tuple[str, str, str, bool]]) -> str:
    """Loader status: synthetic, own rows, default (free category / CR-14 monument), or unknown."""
    if any(synthetic for *_, synthetic in rows):
        return "synthetic"
    if rows:
        return "osm"
    if name == "Monument" or category in ("park", "market", "viewpoint", "place_of_worship"):
        return "default"
    return "unknown"


@pytest.fixture
def ids(conn: Connection) -> dict[str, int]:
    result = {}
    for osm_id, (name, category, rows) in enumerate(PLACES, start=1):
        place = conn.execute(
            text(
                "INSERT INTO places (osm_type, osm_id, name, category_code, location, fee_status)"
                " VALUES ('node', :i, :n, :c, 'SRID=4326;POINT(28.98 41.01)', :s) RETURNING id"
            ),
            {"i": osm_id, "n": name, "c": category, "s": _fee_status(name, category, rows)},
        ).scalar_one()
        for visitor_type, amount, currency, synthetic in rows:
            conn.execute(
                text(
                    "INSERT INTO place_fees (place_id, visitor_type, amount, currency,"
                    " is_synthetic) VALUES (:p, :v, :a, :c, :s)"
                ),
                {"p": place, "v": visitor_type, "a": amount, "c": currency, "s": synthetic},
            )
        result[name] = place
    return result


@pytest.fixture
def session(conn: Connection) -> Iterator[Session]:
    with Session(bind=conn, join_transaction_mode="create_savepoint") as session:
        yield session


def test_python_and_sql_agree_on_every_place_visitor_type_and_rate(
    conn: Connection, session: Session, ids: dict[str, int]
) -> None:
    places = load_place_fees(session, list(ids.values()))
    mismatches = []
    for (name, place_id), visitor_type, rate in product(ids.items(), ("foreign", "citizen"), RATES):
        sql = conn.execute(
            text(FEE_TRY),
            {"place_id": place_id, "visitor_type": visitor_type, "eur_try_rate": str(rate)},
        ).scalar_one()
        python = lookup_fee(places[place_id], visitor_type, rate).amount_try
        if sql != python:
            mismatches.append((name, visitor_type, rate, sql, python))

    assert mismatches == []


def test_load_place_fees_reads_rows_synthetic_flag_and_category_default(
    session: Session, ids: dict[str, int]
) -> None:
    places = load_place_fees(
        session, [ids["Synthetic"], ids["Park"], ids["Monument"], ids["Attraction"]]
    )

    assert lookup_fee(places[ids["Synthetic"]], "foreign", Decimal("40")).synthetic
    assert places[ids["Park"]].rows == ()
    assert places[ids["Park"]].default_fee_try == Decimal("0.00")
    assert places[ids["Monument"]].default_fee_try is None
    assert places[ids["Monument"]].fee_status == "default"
    assert lookup_fee(places[ids["Monument"]], "foreign", Decimal("40")).amount_try == Decimal(
        "0.00"
    )
    assert places[ids["Attraction"]].default_fee_try is None
    assert places[ids["Attraction"]].fee_status == "unknown"
    assert lookup_fee(places[ids["Attraction"]], "foreign", Decimal("40")).amount_try is None


def test_load_place_fees_rejects_an_unknown_place(session: Session, ids: dict[str, int]) -> None:
    missing = max(ids.values()) + 1000
    with pytest.raises(LookupError, match=str(missing)):
        load_place_fees(session, [missing])


def test_no_places_needs_no_query(session: Session) -> None:
    assert load_place_fees(session, []) == {}


def test_fee_status_unknown_means_an_unknown_fee_not_the_category_default(
    conn: Connection, session: Session
) -> None:
    """Q-59 (PO, 18 Nov): a paid viewpoint marked `unknown` must not count as the park's 0 TL.

    The SQL of §3.7 (b) agrees since DatabaseSchema v1.5 (#40): both give an unknown fee.
    """
    place = conn.execute(
        text(
            "INSERT INTO places (osm_type, osm_id, name, category_code, location, fee_status)"
            " VALUES ('node', 99, 'Paid viewpoint', 'viewpoint',"
            " 'SRID=4326;POINT(28.98 41.01)', 'unknown') RETURNING id"
        )
    ).scalar_one()

    fee = lookup_fee(load_place_fees(session, [place])[place], "foreign", Decimal("40"))
    sql_fee = conn.execute(
        text(FEE_TRY), {"place_id": place, "visitor_type": "foreign", "eur_try_rate": Decimal("40")}
    ).scalar_one()

    assert fee.amount_try is None
    assert not fee.assumed_free
    assert sql_fee is None


def test_load_place_fees_reads_the_fee_status(session: Session, ids: dict[str, int]) -> None:
    places = load_place_fees(session, [ids["Park"], ids["Synthetic"], ids["Topkapı"]])
    assert [places[ids[n]].fee_status for n in ("Park", "Synthetic", "Topkapı")] == [
        "default",
        "synthetic",
        "osm",
    ]
