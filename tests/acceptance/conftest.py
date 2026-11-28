"""Fixtures for the acceptance tests: places inserted into the test database (rolled back)."""

from collections.abc import Callable, Sequence
from itertools import count

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

# (weekday 0 = Monday, opens, closes, last entry) in minutes after midnight, all year.
HoursRow = tuple[int, int, int, int | None]
# (visitor type, amount, currency) as published.
FeeRow = tuple[str, str, str]


@pytest.fixture
def make_place(db_session: Session) -> Callable[..., int]:
    """Insert a place with its opening hours and fees; returns its id."""
    osm_ids = count(1)

    def make(
        name: str,
        category: str,
        *,
        hours_status: str = "unknown",
        hours: Sequence[HoursRow] = (),
        fees: Sequence[FeeRow] = (),
        visit_minutes: int | None = None,
    ) -> int:
        osm_id = next(osm_ids)
        place_id = db_session.execute(
            text(
                "INSERT INTO places (osm_type, osm_id, name, category_code, location,"
                " hours_status, visit_minutes)"
                " VALUES ('node', :i, :n, :c, ST_SetSRID(ST_MakePoint(:lon, 41.01), 4326),"
                " :s, :v) RETURNING id"
            ),
            {
                "i": osm_id,
                "n": name,
                "c": category,
                "lon": 28.97 + osm_id / 1000,  # about 85 m apart
                "s": hours_status,
                "v": visit_minutes,
            },
        ).scalar_one()
        for weekday, opens, closes, last_entry in hours:
            db_session.execute(
                text(
                    "INSERT INTO place_opening_hours (place_id, weekday, opens_minute,"
                    " closes_minute, last_entry_minute) VALUES (:p, :d, :o, :c, :le)"
                ),
                {"p": place_id, "d": weekday, "o": opens, "c": closes, "le": last_entry},
            )
        for visitor_type, amount, currency in fees:
            db_session.execute(
                text(
                    "INSERT INTO place_fees (place_id, visitor_type, amount, currency)"
                    " VALUES (:p, :v, :a, :c)"
                ),
                {"p": place_id, "v": visitor_type, "a": amount, "c": currency},
            )
        return place_id

    return make
