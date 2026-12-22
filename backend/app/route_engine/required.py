"""Required places left out of the timeline (WBS-5.3d, #52).

Implements FR-41 (Q-37, PO 5 Dec on #108; Q-90). A required place that cannot be scheduled stays
among the required places (`routes.constraints`, BR-06) and the route names it in a warning without
a stop, with its `place_id` and one code per reason:

- `REQUIRED_PLACE_INACTIVE`: the place is no longer active (FR-65);
- `REQUIRED_PLACE_CLOSED`: it is closed on every weekday of the trip by its real hours (`osm` or
  `verified`; default or unknown hours never make it closed, BR-02, BR-03, issue #26);
- `REQUIRED_PLACE_NOT_SCHEDULED`: any other reason, e.g. no day with room for it (BR-04).

The warnings are stored with the route like the others, so they show again when it is opened. A
text edit computes them again, so a place that is planned again or no longer required loses its
warning. A manual edit only drops the warning of a place that is in the route again; the stored
reason of the others can be out of date until the next text edit (e.g. a place activated again).
"""

from collections.abc import Iterable, Sequence
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.candidates.selection import resolve_closed_weekdays
from app.models import Place, PlaceOpeningHours
from app.route_engine.warning_codes import (
    REQUIRED_PLACE_CLOSED,
    REQUIRED_PLACE_INACTIVE,
    REQUIRED_PLACE_NOT_SCHEDULED,
)
from app.schemas.candidate import WEEKDAY_NAMES
from app.schemas.route import Route, RouteWarning

REQUIRED_PLACE_CODES = frozenset(
    {REQUIRED_PLACE_INACTIVE, REQUIRED_PLACE_CLOSED, REQUIRED_PLACE_NOT_SCHEDULED}
)


def required_place_reasons(
    db: Session, place_ids: Sequence[int], start_date: date, day_count: int
) -> dict[int, str]:
    """Why each of the given places cannot be planned on the trip's days, as a warning code, in
    the given order. Implements FR-41 (FR-65, Q-90)."""
    ids = list(dict.fromkeys(place_ids))
    if not ids:
        return {}
    rows = db.execute(
        select(
            Place.id,
            Place.is_active,
            Place.hours_status,
            select(func.array_agg(PlaceOpeningHours.weekday.distinct()))
            .where(PlaceOpeningHours.place_id == Place.id)
            .scalar_subquery(),
        ).where(Place.id.in_(ids))
    ).all()
    trip_weekdays = {
        WEEKDAY_NAMES[(start_date + timedelta(days=n)).weekday()] for n in range(day_count)
    }
    reasons = {}
    for place_id, active, hours_status, open_weekdays in rows:
        if not active:
            reasons[place_id] = REQUIRED_PLACE_INACTIVE
        elif trip_weekdays <= set(resolve_closed_weekdays(hours_status, open_weekdays)):
            reasons[place_id] = REQUIRED_PLACE_CLOSED
        else:
            reasons[place_id] = REQUIRED_PLACE_NOT_SCHEDULED
    return {place_id: reasons[place_id] for place_id in ids if place_id in reasons}


def with_required_warnings(
    db: Session, plan: Route, required: Iterable[int], start_date: date, day_count: int
) -> Route:
    """`plan` with a warning for each required place it does not visit, after its other warnings.

    Implements FR-41. Required-place warnings `plan` already has (stored ones a recalculation
    kept) are replaced, so only the places still required and still left out are named.
    """
    visited = {stop.place_id for day in plan.days for stop in day.stops}
    missing = [place_id for place_id in dict.fromkeys(required) if place_id not in visited]
    warnings = [w for w in plan.warnings if w.code not in REQUIRED_PLACE_CODES]
    warnings += [
        RouteWarning(code=code, place_id=place_id)
        for place_id, code in required_place_reasons(db, missing, start_date, day_count).items()
    ]
    return plan.model_copy(update={"warnings": warnings})
