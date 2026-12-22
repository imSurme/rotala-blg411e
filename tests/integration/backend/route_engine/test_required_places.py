"""FR-41: a required place left out of the timeline is named with its reason (Q-37, Q-90).

The trip starts on Tuesday 29 Dec 2026. Reasons: no longer active, closed on every trip day by its
real hours, or not scheduled for another reason (no day with room, BR-04).
"""

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.route_engine.required import required_place_reasons, with_required_warnings
from app.route_engine.warning_codes import (
    REQUIRED_PLACE_CLOSED,
    REQUIRED_PLACE_INACTIVE,
    REQUIRED_PLACE_NOT_SCHEDULED,
)
from app.schemas.route import Route, RouteWarning

pytestmark = pytest.mark.integration

TUESDAY = date(2026, 12, 29)
_osm_ids = iter(range(910_001, 920_000))


def place(
    db: Session, *, active: bool = True, weekdays: range | tuple[int, ...] = range(7), status="osm"
) -> int:
    place_id = db.execute(
        text(
            "INSERT INTO places (osm_type, osm_id, name, category_code, location, hours_status,"
            " is_active) VALUES ('node', :i, 'P', 'museum', ST_GeogFromText('SRID=4326;"
            "POINT(28.97 41.01)'), :s, :a) RETURNING id"
        ),
        {"i": next(_osm_ids), "s": status, "a": active},
    ).scalar_one()
    for weekday in weekdays:
        db.execute(
            text(
                "INSERT INTO place_opening_hours (place_id, weekday, opens_minute, closes_minute)"
                " VALUES (:p, :w, 540, 1080)"
            ),
            {"p": place_id, "w": weekday},
        )
    return place_id


def plan(place_id: int, warnings: list[RouteWarning] | None = None) -> Route:
    return Route.model_validate(
        {
            "days": [
                {
                    "day_number": 1,
                    "stops": [
                        {
                            "position": 1,
                            "kind": "visit",
                            "place_id": place_id,
                            "arrival_minute": 600,
                            "departure_minute": 660,
                            "cost_try": "0.00",
                        }
                    ],
                }
            ],
            "total_cost_try": Decimal("0.00"),
            "total_travel_minutes": 0,
            "warnings": warnings or [],
        }
    )


def test_each_reason_has_its_code_in_the_given_order(db_session: Session) -> None:
    inactive = place(db_session, active=False)
    closed = place(db_session, weekdays=(0, 3, 4, 5, 6))  # closed on Tuesday and Wednesday
    open_place = place(db_session)

    reasons = required_place_reasons(db_session, [open_place, closed, inactive], TUESDAY, 2)

    assert list(reasons.items()) == [
        (open_place, REQUIRED_PLACE_NOT_SCHEDULED),
        (closed, REQUIRED_PLACE_CLOSED),
        (inactive, REQUIRED_PLACE_INACTIVE),
    ]


def test_a_place_open_on_one_trip_day_or_with_unknown_hours_is_not_closed(
    db_session: Session,
) -> None:
    open_wednesday = place(db_session, weekdays=(0, 2, 3, 4, 5, 6))
    unknown = place(db_session, weekdays=(), status="unknown")

    reasons = required_place_reasons(db_session, [open_wednesday, unknown], TUESDAY, 2)

    assert set(reasons.values()) == {REQUIRED_PLACE_NOT_SCHEDULED}


def test_two_required_places_that_cannot_be_scheduled_give_two_warnings_that_name_them(
    db_session: Session,
) -> None:
    """FR-41's unit test: different reasons, one warning each, after the other warnings."""
    visited = place(db_session)
    inactive = place(db_session, active=False)
    closed = place(db_session, weekdays=(0, 2, 3, 4, 5, 6))
    budget = RouteWarning(code="BUDGET_EXCEEDED")

    result = with_required_warnings(
        db_session, plan(visited, [budget]), [inactive, visited, closed], TUESDAY, 1
    )

    assert result.warnings == [
        budget,
        RouteWarning(code=REQUIRED_PLACE_INACTIVE, place_id=inactive),
        RouteWarning(code=REQUIRED_PLACE_CLOSED, place_id=closed),
    ]


def test_old_required_place_warnings_are_replaced(db_session: Session) -> None:
    """A place now in the timeline, or no longer required, loses its stored warning."""
    visited = place(db_session)
    gone = place(db_session, active=False)
    stale = [
        RouteWarning(code=REQUIRED_PLACE_CLOSED, place_id=visited),
        RouteWarning(code=REQUIRED_PLACE_INACTIVE, place_id=gone),
    ]

    result = with_required_warnings(db_session, plan(visited, stale), [visited], TUESDAY, 1)

    assert result.warnings == []
