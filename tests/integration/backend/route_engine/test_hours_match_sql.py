"""WBS-5.2a: the Python hours rule gives the same answer as the SQL of DatabaseSchema.md §3.7 (a).

The schema says the validator may implement the rule in Python, but the results must match. The
SQL is the tested copy in `test_schema_queries.py`. Every test runs in a rolled-back transaction.
"""

from collections.abc import Iterator
from datetime import date, timedelta
from itertools import product

import pytest
from sqlalchemy import Connection, Engine, text
from sqlalchemy.orm import Session
from tests.integration.backend.test_schema_queries import HOURS_CHECK

from app.route_engine.hours import classify_visit, load_place_hours

pytestmark = pytest.mark.integration

# name, category, hours_status, rows (weekdays, opens, closes, last_entry, valid_from, valid_to)
PLACES = [
    (
        "Topkapı Sarayı",
        "palace",
        "verified",
        [
            ((0, 2, 3, 4, 5, 6), 540, 1005, 960, "2026-10-30", "2027-04-14"),
            ((0, 2, 3, 4, 5, 6), 540, 1125, 1080, "2027-04-15", "2027-10-29"),
        ],
    ),
    ("Night viewpoint", "viewpoint", "osm", [((4,), 1200, 1560, 1500, None, None)]),
    ("Late season", "viewpoint", "osm", [((4,), 1200, 1560, None, "2026-12-26", None)]),
    (
        "Two intervals",
        "museum",
        "verified",
        [((2,), 540, 720, None, None, None), ((2,), 780, 1020, 990, None, None)],
    ),
    ("Park", "park", "default", [(tuple(range(7)), 540, 1320, None, None, None)]),
    ("Status unknown", "museum", "unknown", [(tuple(range(7)), 540, 1020, None, None, None)]),
    ("No rows", "attraction", "unknown", []),
]

DAYS = (
    [date(2026, 10, 29) + timedelta(days=n) for n in range(0, 7)]
    + [date(2026, 12, 24) + timedelta(days=n) for n in range(0, 8)]
    + [date(2027, 4, 14), date(2027, 4, 15), date(2027, 7, 10), date(2027, 12, 4)]
)
VISITS = [
    (0, 30),
    (60, 90),
    (100, 130),
    (530, 600),
    (600, 700),
    (660, 750),
    (930, 990),
    (960, 1000),
    (970, 1000),
    (990, 1020),
    (1000, 1100),
    (1300, 1400),
    (1500, 1530),
]


@pytest.fixture
def conn(engine: Engine) -> Iterator[Connection]:
    with engine.connect() as connection:
        transaction = connection.begin()
        yield connection
        transaction.rollback()


@pytest.fixture
def ids(conn: Connection) -> dict[str, int]:
    result = {}
    for osm_id, (name, category, status, rows) in enumerate(PLACES, start=1):
        place = conn.execute(
            text(
                "INSERT INTO places (osm_type, osm_id, name, category_code, location,"
                " hours_status, hours_source_url, hours_checked_at)"
                " VALUES ('node', :i, :n, :c, 'SRID=4326;POINT(28.98 41.01)',"
                " :s, CASE WHEN :s = 'verified' THEN 'https://example.org' END,"
                " CASE WHEN :s = 'verified' THEN DATE '2026-11-01' END) RETURNING id"
            ),
            {"i": osm_id, "n": name, "c": category, "s": status},
        ).scalar_one()
        for weekdays, opens, closes, last_entry, valid_from, valid_to in rows:
            conn.execute(
                text(
                    "INSERT INTO place_opening_hours (place_id, weekday, opens_minute,"
                    " closes_minute, last_entry_minute, valid_from, valid_to)"
                    " SELECT :p, d, :o, :c, :le, CAST(:vf AS date), CAST(:vt AS date)"
                    " FROM unnest(CAST(:days AS int[])) AS d"
                ),
                {
                    "p": place,
                    "days": list(weekdays),
                    "o": opens,
                    "c": closes,
                    "le": last_entry,
                    "vf": valid_from,
                    "vt": valid_to,
                },
            )
        result[name] = place
    return result


@pytest.fixture
def session(conn: Connection) -> Iterator[Session]:
    with Session(bind=conn, join_transaction_mode="create_savepoint") as session:
        yield session


def test_python_and_sql_agree_on_every_case(
    conn: Connection, session: Session, ids: dict[str, int]
) -> None:
    hours = load_place_hours(session, list(ids.values()))
    mismatches = []
    results = set()
    for (name, place_id), day, (arrive, leave) in product(ids.items(), DAYS, VISITS):
        sql = conn.execute(
            text(HOURS_CHECK),
            {"place_id": place_id, "day": day.isoformat(), "arrive": arrive, "leave": leave},
        ).scalar_one()
        python = classify_visit(hours[place_id], day, arrive, leave)
        results.add(sql)
        if sql != python:
            mismatches.append((name, day.isoformat(), arrive, leave, sql, python))

    assert mismatches == []
    assert results == {"open", "closed", "unknown"}  # the grid reaches every answer


def test_load_place_hours_reads_status_category_and_rows(
    session: Session, ids: dict[str, int]
) -> None:
    hours = load_place_hours(session, [ids["Topkapı Sarayı"], ids["No rows"]])

    topkapi = hours[ids["Topkapı Sarayı"]]
    assert (topkapi.hours_status, topkapi.category_code) == ("verified", "palace")
    assert len(topkapi.intervals) == 12
    assert hours[ids["No rows"]].intervals == ()
    assert set(hours) == {ids["Topkapı Sarayı"], ids["No rows"]}


def test_load_place_hours_rejects_an_unknown_place(session: Session, ids: dict[str, int]) -> None:
    missing = max(ids.values()) + 1000
    with pytest.raises(LookupError, match=str(missing)):
        load_place_hours(session, [missing])


def test_no_places_needs_no_query(session: Session) -> None:
    assert load_place_hours(session, []) == {}
