"""WBS-2.1 (#7): the example queries of DatabaseSchema.md §3.7 give the right answers.

Sample data are test values, not verified facts. The SQL is the same as in the document, so the
validator (WBS-5.2) and the candidate query (WBS-4.2) can compare their results with these tests.
"""

from collections.abc import Iterator
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import Connection, Engine, text

pytestmark = pytest.mark.integration

HOURS_CHECK = """
WITH intervals AS (
  SELECT h.opens_minute AS o, h.closes_minute AS c, h.last_entry_minute AS le
  FROM place_opening_hours h
  WHERE h.place_id = :place_id
    AND h.weekday = EXTRACT(ISODOW FROM CAST(:day AS date))::int - 1
    AND daterange(h.valid_from, h.valid_to, '[]') @> CAST(:day AS date)
  UNION ALL
  SELECT h.opens_minute - 1440, h.closes_minute - 1440, h.last_entry_minute - 1440
  FROM place_opening_hours h
  WHERE h.place_id = :place_id
    AND h.weekday = EXTRACT(ISODOW FROM CAST(:day AS date) - 1)::int - 1
    AND h.closes_minute > 1440
    AND daterange(h.valid_from, h.valid_to, '[]') @> (CAST(:day AS date) - 1)
)
SELECT CASE
  WHEN p.hours_status = 'unknown'
    OR NOT EXISTS (SELECT 1 FROM place_opening_hours h
                   WHERE h.place_id = p.id
                     AND daterange(h.valid_from, h.valid_to, '[]') @> CAST(:day AS date))
    THEN 'unknown'
  WHEN EXISTS (SELECT 1 FROM intervals i
               WHERE i.o <= :arrive AND :leave <= i.c AND (i.le IS NULL OR :arrive <= i.le))
    THEN 'open'
  ELSE 'closed'
END
FROM places p WHERE p.id = :place_id
"""

FEE_TRY = """
SELECT COALESCE(
  (SELECT round(f.amount * CASE f.currency WHEN 'EUR' THEN CAST(:eur_try_rate AS numeric)
                                ELSE 1 END, 2)
   FROM place_fees f
   WHERE f.place_id = p.id AND f.visitor_type IN (:visitor_type, 'standard')
   ORDER BY f.visitor_type = 'standard'
   LIMIT 1),
  CASE
    WHEN p.fee_status = 'default' THEN COALESCE(c.default_fee_try, CAST(0.00 AS numeric(10, 2)))
    WHEN p.fee_status <> 'unknown' THEN c.default_fee_try
  END) AS fee_try
FROM places p JOIN categories c ON c.code = p.category_code
WHERE p.id = :place_id
"""

CANDIDATES = """
SELECT p.name
FROM routes r JOIN places p ON p.is_active
WHERE r.id = :route_id
  AND (p.category_code IN (SELECT category_code FROM route_interests WHERE route_id = r.id)
       OR EXISTS (SELECT 1 FROM place_extra_categories e
                  JOIN route_interests i ON i.route_id = r.id AND i.category_code = e.category_code
                  WHERE e.place_id = p.id))
  AND (r.accommodation_location IS NULL OR ST_DWithin(p.location, r.accommodation_location, 5000))
  AND NOT COALESCE(r.constraints -> 'removed_place_ids' @> to_jsonb(p.id), false)
ORDER BY p.popularity_score DESC
LIMIT 60
"""

PLACES = [
    # name, osm, category, lon, lat, popularity, hours_status, active
    ("Topkapı Sarayı", ("relation", 1), "palace", 28.9834, 41.0115, 0.97, "verified", True),
    ("Galata Kulesi", ("node", 2), "viewpoint", 28.9741, 41.0256, 0.90, "osm", True),
    ("Arkeoloji Müzeleri", ("way", 3), "museum", 28.9813, 41.0117, 0.80, "unknown", True),
    ("Gülhane Parkı", ("way", 4), "park", 28.9810, 41.0130, 0.70, "default", True),
    ("Night viewpoint", ("node", 5), "viewpoint", 28.9900, 41.0300, 0.30, "osm", True),
    ("Duplicate museum", ("node", 6), "museum", 28.9770, 41.0060, 0.95, "unknown", False),
    ("Sabancı Müzesi", ("way", 7), "museum", 29.0560, 41.1080, 0.60, "unknown", True),
    ("Removed museum", ("way", 8), "museum", 28.9750, 41.0100, 0.50, "unknown", True),
]


@pytest.fixture
def conn(engine: Engine) -> Iterator[Connection]:
    with engine.connect() as connection:
        transaction = connection.begin()
        yield connection
        transaction.rollback()


@pytest.fixture
def data(conn: Connection) -> dict[str, Any]:
    def run(sql: str, **params: Any) -> Any:
        return conn.execute(text(sql), params)

    # The categories come from migration 0003. The fee tests need one free and one unknown default,
    # so they are set here: a later change to the real defaults must not break these tests.
    run("UPDATE categories SET default_fee_try = 0 WHERE code = 'park'")
    run("UPDATE categories SET default_fee_try = NULL WHERE code = 'viewpoint'")
    ids: dict[str, Any] = {}
    for name, (osm_type, osm_id), category, lon, lat, popularity, status, active in PLACES:
        ids[name] = run(
            "INSERT INTO places (osm_type, osm_id, name, category_code, location,"
            " popularity_score, hours_status, hours_source_url, hours_checked_at, is_active)"
            " VALUES (:t, :i, :n, :c, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography,"
            " :pop, :s, CASE WHEN :s = 'verified' THEN :url END,"
            " CASE WHEN :s = 'verified' THEN DATE '2026-11-01' END, :a) RETURNING id",
            t=osm_type,
            i=osm_id,
            n=name,
            c=category,
            lon=lon,
            lat=lat,
            pop=popularity,
            s=status,
            url="https://www.millisaraylar.gov.tr",
            a=active,
        ).scalar_one()
    run(
        "INSERT INTO place_extra_categories VALUES (:t, 'museum'), (:g, 'historic')",
        t=ids["Topkapı Sarayı"],
        g=ids["Galata Kulesi"],
    )

    hours = (
        "INSERT INTO place_opening_hours (place_id, weekday, opens_minute, closes_minute,"
        " last_entry_minute, valid_from, valid_to)"
        " SELECT :p, d, :o, :c, :le, CAST(:vf AS date), CAST(:vt AS date)"
        " FROM unnest(CAST(:days AS int[])) AS d"
    )
    open_days = [0, 2, 3, 4, 5, 6]  # Topkapı is closed on Tuesdays (weekday 1)
    run(
        hours,
        p=ids["Topkapı Sarayı"],
        days=open_days,
        o=540,
        c=1005,
        le=960,
        vf="2026-10-30",
        vt="2027-04-14",
    )
    run(
        hours,
        p=ids["Topkapı Sarayı"],
        days=open_days,
        o=540,
        c=1125,
        le=1080,
        vf="2027-04-15",
        vt="2027-10-29",
    )
    every_day = list(range(7))
    run(hours, p=ids["Galata Kulesi"], days=every_day, o=510, c=1380, le=None, vf=None, vt=None)
    run(hours, p=ids["Gülhane Parkı"], days=every_day, o=0, c=1440, le=None, vf=None, vt=None)
    run(hours, p=ids["Night viewpoint"], days=[4], o=1200, c=1560, le=None, vf=None, vt=None)

    fee = (
        "INSERT INTO place_fees (place_id, visitor_type, amount, currency) VALUES (:p, :v, :a, :c)"
    )
    run(fee, p=ids["Topkapı Sarayı"], v="foreign", a=2750, c="TRY")
    run(fee, p=ids["Topkapı Sarayı"], v="standard", a=600, c="TRY")
    run(fee, p=ids["Galata Kulesi"], v="foreign", a=30, c="EUR")
    # Q-59: Gülhane Parkı has no fee rows and the status the loader writes for it, 'default', so it
    # takes the park default 0; a paid park marked 'unknown' stays unknown although that default
    # is 0. Only 'unknown' suppresses the category fallback; own fee rows always win.
    run("UPDATE places SET fee_status = 'default' WHERE id = :g", g=ids["Gülhane Parkı"])
    ids["Paid park"] = run(
        "INSERT INTO places (osm_type, osm_id, name, category_code, location, fee_status)"
        " VALUES ('way', 9, 'Paid park', 'park',"
        " ST_SetSRID(ST_MakePoint(28.9900, 41.0200), 4326)::geography, 'unknown') RETURNING id"
    ).scalar_one()
    # CR-14 (#195): historic has default_fee_try=NULL; a gateless monument with fee_status='default'
    # resolves to 0.00, while a gated historic site with fee_status='unknown' stays NULL.
    ids["Gateless monument"] = run(
        "INSERT INTO places (osm_type, osm_id, name, category_code, location, fee_status)"
        " VALUES ('way', 10, 'Gateless monument', 'historic',"
        " ST_SetSRID(ST_MakePoint(28.9755, 41.0065), 4326)::geography, 'default') RETURNING id"
    ).scalar_one()
    ids["Gated historic"] = run(
        "INSERT INTO places (osm_type, osm_id, name, category_code, location, fee_status)"
        " VALUES ('way', 11, 'Gated historic', 'historic',"
        " ST_SetSRID(ST_MakePoint(28.9765, 41.0075), 4326)::geography, 'unknown') RETURNING id"
    ).scalar_one()

    user = run(
        "INSERT INTO users (email, password_hash) VALUES ('u@example.com', 'h') RETURNING id"
    ).scalar_one()
    route = (
        "INSERT INTO routes (user_id, title, status, start_date, day_count, budget_try,"
        " budget_level, pace, accommodation_location, constraints, updated_at)"
        " VALUES (:u, :title, :status, '2026-12-26', 1, 3000, 'economy', 'relaxed',"
        " CAST(:hotel AS geography), CAST(:constraints AS jsonb),"
        " now() - make_interval(days => :age))"
        " RETURNING id"
    )
    removed = '{"removed_place_ids": [%d]}' % ids["Removed museum"]  # noqa: UP031
    for title, status, hotel, constraints, age in [
        ("Near", "draft", "SRID=4326;POINT(28.9768 41.0055)", removed, 0),
        ("Anywhere", "draft", None, "{}", 0),
        ("Old draft", "draft", None, "{}", 8),
        ("Old saved", "saved", None, "{}", 8),
    ]:
        ids[title] = run(
            route, u=user, title=title, status=status, hotel=hotel, constraints=constraints, age=age
        ).scalar_one()
        run("INSERT INTO route_interests VALUES (:r, 'museum')", r=ids[title])
    return ids


def hours(conn: Connection, place: int, day: str, arrive: int, leave: int) -> str:
    params = {"place_id": place, "day": day, "arrive": arrive, "leave": leave}
    return conn.execute(text(HOURS_CHECK), params).scalar_one()


@pytest.mark.parametrize(
    ("place", "day", "arrive", "leave", "expected"),
    [
        ("Topkapı Sarayı", "2026-12-26", 600, 750, "open"),  # winter Saturday
        ("Topkapı Sarayı", "2026-12-29", 600, 660, "closed"),  # Tuesday
        ("Topkapı Sarayı", "2026-12-26", 930, 990, "open"),  # arrives before last entry 16:00
        ("Topkapı Sarayı", "2026-12-26", 970, 1000, "closed"),  # arrives after last entry
        ("Topkapı Sarayı", "2026-12-26", 900, 1020, "closed"),  # leaves after 16:45
        ("Topkapı Sarayı", "2027-07-10", 1020, 1110, "open"),  # summer rows
        ("Topkapı Sarayı", "2027-12-04", 600, 700, "unknown"),  # no hours entered for winter 2027
        ("Night viewpoint", "2026-12-26", 60, 90, "open"),  # Friday's row past midnight
        ("Night viewpoint", "2026-12-26", 180, 210, "closed"),
        ("Night viewpoint", "2026-12-25", 1300, 1400, "open"),
        ("Arkeoloji Müzeleri", "2026-12-26", 600, 700, "unknown"),  # hours_status unknown
        ("Gülhane Parkı", "2026-12-29", 600, 700, "open"),  # 24/7 on a Tuesday
    ],
)
def test_hours_check(
    conn: Connection,
    data: dict[str, Any],
    place: str,
    day: str,
    arrive: int,
    leave: int,
    expected: str,
) -> None:
    assert hours(conn, data[place], day, arrive, leave) == expected


@pytest.mark.parametrize(
    ("place", "visitor_type", "expected"),
    [
        ("Topkapı Sarayı", "foreign", "2750.00"),
        ("Topkapı Sarayı", "citizen", "600.00"),  # falls back to the standard row
        ("Galata Kulesi", "foreign", "1670.10"),  # EUR 30 at 55.67
        ("Galata Kulesi", "citizen", None),  # no row, category default null = unknown
        ("Gülhane Parkı", "foreign", "0.00"),  # category default 0 = free
        ("Paid park", "foreign", None),  # Q-59: fee_status unknown, not the park's 0
        ("Gateless monument", "foreign", "0.00"),  # CR-14: historic default -> 0.00
        ("Gated historic", "foreign", None),  # CR-14: historic unknown -> NULL
    ],
)
def test_fee_try(
    conn: Connection, data: dict[str, Any], place: str, visitor_type: str, expected: str | None
) -> None:
    params = {
        "place_id": data[place],
        "visitor_type": visitor_type,
        "eur_try_rate": Decimal("55.67"),
    }
    fee = conn.execute(text(FEE_TRY), params).scalar_one()
    assert (None if fee is None else f"{fee:.2f}") == expected


def test_candidates_near_the_hotel(conn: Connection, data: dict[str, Any]) -> None:
    names = conn.execute(text(CANDIDATES), {"route_id": data["Near"]}).scalars().all()
    # Topkapı through its extra category; not inactive, not 13 km away, not removed
    assert names == ["Topkapı Sarayı", "Arkeoloji Müzeleri"]


def test_candidates_without_hotel_or_removed_places(conn: Connection, data: dict[str, Any]) -> None:
    names = conn.execute(text(CANDIDATES), {"route_id": data["Anywhere"]}).scalars().all()
    assert names == ["Topkapı Sarayı", "Arkeoloji Müzeleri", "Sabancı Müzesi", "Removed museum"]


def test_without_coalesce_a_missing_key_hides_every_place(
    conn: Connection, data: dict[str, Any]
) -> None:
    without = CANDIDATES.replace(
        "NOT COALESCE(r.constraints -> 'removed_place_ids' @> to_jsonb(p.id), false)",
        "NOT (r.constraints -> 'removed_place_ids' @> to_jsonb(p.id))",
    )
    assert conn.execute(text(without), {"route_id": data["Anywhere"]}).scalars().all() == []


def test_draft_cleanup_deletes_only_old_drafts(conn: Connection, data: dict[str, Any]) -> None:
    conn.execute(
        text("DELETE FROM routes WHERE status = 'draft' AND updated_at < now() - interval '7 days'")
    )
    titles = conn.execute(text("SELECT title FROM routes ORDER BY title")).scalars().all()
    assert titles == ["Anywhere", "Near", "Old saved"]
