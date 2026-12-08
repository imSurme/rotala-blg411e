"""Stored routes for the saved-route tests (WBS-9.1, #71), inserted as generation will store them.

`store_route` writes a route with its interests, stops and totals; `updated_at` can be set at
insert time, because the `BEFORE UPDATE` trigger only runs on updates.
"""

from collections.abc import Sequence
from datetime import date, datetime
from decimal import Decimal
from itertools import count
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models import Route, RouteInterest, RouteStop

_osm_ids = count(800_001)

LUNCH: dict[str, Any] = {"kind": "meal", "label": "Lunch", "cost_try": Decimal("450.00")}


def add_place(
    db: Session,
    name: str,
    *,
    name_en: str | None = None,
    category: str = "museum",
    lon: float = 28.9802,
    lat: float = 41.0086,
    active: bool = True,
) -> int:
    place_id = db.scalar(
        text(
            "INSERT INTO places"
            " (osm_type, osm_id, name, name_en, category_code, location, is_active)"
            " VALUES ('node', :osm_id, :name, :name_en, :category,"
            " ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography, :active) RETURNING id"
        ),
        {
            "osm_id": next(_osm_ids),
            "name": name,
            "name_en": name_en,
            "category": category,
            "lon": lon,
            "lat": lat,
            "active": active,
        },
    )
    assert place_id is not None
    return place_id


def visit(
    place_id: int, cost: str | None = "300.00", explanation: str | None = None
) -> dict[str, Any]:
    return {
        "kind": "visit",
        "place_id": place_id,
        "cost_try": None if cost is None else Decimal(cost),
        "explanation": explanation,
    }


def store_route(
    db: Session,
    user: Any,
    days: Sequence[Sequence[dict[str, Any]]],
    *,
    title: str | None = None,
    start_date: date = date(2026, 12, 26),
    interests: Sequence[str] = ("museum",),
    warnings: Sequence[dict[str, Any]] = (),
    accommodation: tuple[str | None, float, float] | None = None,
    updated_at: datetime | None = None,
    total_cost_try: str | None = None,
    transport_try_per_day: str = "500.00",
    total_travel_minutes: int = 20,
    constraints: dict[str, Any] | None = None,
) -> Route:
    """A route of `user` with one list of stops per day, each stop one hour after the last.

    Without `total_cost_try`, the total is built as FR-35 builds it: the stops' known costs plus
    `transport_try_per_day` for each day (the mid-range estimate by default).

    `constraints` is stored with the insert (an update afterwards would change `version`).
    """
    if total_cost_try is None:
        known = sum(
            (
                stop["cost_try"]
                for stops in days
                for stop in stops
                if stop.get("cost_try") is not None
            ),
            Decimal("0.00"),
        )
        total_cost_try = str(known + Decimal(transport_try_per_day) * len(days))
    route = Route(
        user_id=user.id,
        status="saved" if title else "draft",
        title=title,
        start_date=start_date,
        day_count=len(days),
        budget_try=Decimal("15000.00"),
        budget_level="mid_range",
        pace="relaxed",
        warnings=list(warnings),
        total_cost_try=Decimal(total_cost_try),
        total_travel_minutes=total_travel_minutes,
        constraints=dict(constraints or {}),
    )
    if accommodation is not None:
        name, lat, lon = accommodation
        route.accommodation_name = name
        route.accommodation_location = f"SRID=4326;POINT({lon} {lat})"
    if updated_at is not None:
        route.created_at = updated_at
        route.updated_at = updated_at
    db.add(route)
    db.flush()
    for code in interests:
        db.add(RouteInterest(route_id=route.id, category_code=code))
    for day_number, stops in enumerate(days, start=1):
        for position, stop in enumerate(stops, start=1):
            start = 540 + 60 * (position - 1)
            db.add(
                RouteStop(
                    route_id=route.id,
                    day_number=day_number,
                    position=position,
                    arrival_minute=start,
                    departure_minute=start + 45,
                    **stop,
                )
            )
    db.flush()
    db.refresh(route)
    return route
