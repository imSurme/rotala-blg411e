"""Opening-hours check of the visits of a route (WBS-5.2a).

Implements FR-34 and the hours warnings of FR-42 (BR-02, BR-03; DatabaseSchema.md §3.1, §3.7 a).
A visit is:

- **unknown** when the place's `hours_status` is `unknown` or none of its rows is valid on the
  visit date (for example, a season not entered yet). Unknown is never treated as closed.
- **open** when one row valid on that date for that weekday, or the previous day's row that runs
  past midnight (valid on the previous day), contains the whole visit, and the arrival is not after
  the row's last entry.
- **closed** otherwise.

The result must match the SQL of DatabaseSchema.md §3.7 (a); an integration test compares them.
Weekdays are 0 = Monday (`date.weekday()`); minutes are after midnight, Istanbul time, and go above
1440 for the next night.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Place, PlaceOpeningHours
from app.route_engine.warning_codes import (
    HOURS_UNKNOWN,
    HOURS_UNVERIFIED,
    PLACE_CLOSED,
    PRAYER_TIMES,
)
from app.schemas.route import Route, RouteWarning

HoursResult = Literal["open", "closed", "unknown"]

MINUTES_PER_DAY = 1440
PLACE_OF_WORSHIP = "place_of_worship"


@dataclass(frozen=True)
class OpeningInterval:
    """One row of `place_opening_hours`."""

    weekday: int
    opens_minute: int
    closes_minute: int
    last_entry_minute: int | None = None
    valid_from: date | None = None  # both ends included; None = open-ended
    valid_to: date | None = None

    def valid_on(self, day: date) -> bool:
        return (self.valid_from is None or self.valid_from <= day) and (
            self.valid_to is None or day <= self.valid_to
        )


@dataclass(frozen=True)
class PlaceHours:
    """What the hours check needs to know about a place."""

    hours_status: str  # verified, osm, default, unknown
    category_code: str
    intervals: tuple[OpeningInterval, ...]


def _contains(opens: int, closes: int, last_entry: int | None, arrive: int, leave: int) -> bool:
    return opens <= arrive and leave <= closes and (last_entry is None or arrive <= last_entry)


def classify_visit(place: PlaceHours, day: date, arrive: int, leave: int) -> HoursResult:
    """Open, closed or unknown for a visit from `arrive` to `leave` on `day`. Implements FR-34."""
    if leave < arrive:
        raise ValueError(f"the visit leaves at {leave}, before it arrives at {arrive}")
    if place.hours_status == "unknown" or not any(row.valid_on(day) for row in place.intervals):
        return "unknown"

    previous = day - timedelta(days=1)
    for row in place.intervals:
        if (
            row.weekday == day.weekday()
            and row.valid_on(day)
            and _contains(row.opens_minute, row.closes_minute, row.last_entry_minute, arrive, leave)
        ):
            return "open"
        if (
            row.weekday == previous.weekday()
            and row.closes_minute > MINUTES_PER_DAY
            and row.valid_on(previous)
            and _contains(
                row.opens_minute - MINUTES_PER_DAY,
                row.closes_minute - MINUTES_PER_DAY,
                None if row.last_entry_minute is None else row.last_entry_minute - MINUTES_PER_DAY,
                arrive,
                leave,
            )
        ):
            return "open"
    return "closed"


def earliest_open_start(place: PlaceHours, day: date, arrive: int, minutes: int) -> int:
    """The earliest start, not before `arrive`, at which the visit is open. Implements FR-30.

    Waiting is allowed (FR-30): a visit that arrives before the place opens starts at the opening
    of the first interval that can hold it. If no start works (closed that day, after the last
    entry, too long) or the hours are unknown, `arrive` is returned and the hours check warns.
    """
    if classify_visit(place, day, arrive, arrive + minutes) != "closed":
        return arrive
    previous = day - timedelta(days=1)
    starts = sorted(
        {
            row.opens_minute
            for row in place.intervals
            if row.weekday == day.weekday() and row.valid_on(day)
        }
        | {
            row.opens_minute - MINUTES_PER_DAY
            for row in place.intervals
            if row.weekday == previous.weekday()
            and row.closes_minute > MINUTES_PER_DAY
            and row.valid_on(previous)
        }
    )
    for start in starts:
        if start > arrive and classify_visit(place, day, start, start + minutes) == "open":
            return start
    return arrive


def visit_hours_warnings(
    place: PlaceHours, day: date, arrive: int, leave: int, day_number: int, position: int
) -> list[RouteWarning]:
    """The hours warnings of one visit. Implements FR-34 and FR-42 (BR-03)."""
    codes = []
    result = classify_visit(place, day, arrive, leave)
    if result == "closed":
        codes.append(PLACE_CLOSED)
    elif result == "unknown":
        codes.append(HOURS_UNKNOWN)
    if place.hours_status == "default" and result != "unknown":
        codes.append(HOURS_UNVERIFIED)
    if place.category_code == PLACE_OF_WORSHIP:
        codes.append(PRAYER_TIMES)
    return [RouteWarning(code=code, day=day_number, position=position) for code in codes]


def check_opening_hours(
    route: Route, start_date: date, places: Mapping[int, PlaceHours]
) -> list[RouteWarning]:
    """Hours warnings for every visit of a route; day 1 is `start_date`. Implements FR-34, FR-42.

    Meal breaks have no place and are not checked. `places` must hold every visited place
    (`load_place_hours`); a missing one raises KeyError.
    """
    warnings: list[RouteWarning] = []
    for route_day in route.days:
        day = start_date + timedelta(days=route_day.day_number - 1)
        for stop in route_day.stops:
            if stop.kind != "visit" or stop.place_id is None:
                continue
            warnings += visit_hours_warnings(
                places[stop.place_id],
                day,
                stop.arrival_minute,
                stop.departure_minute,
                route_day.day_number,
                stop.position,
            )
    return warnings


def load_place_hours(session: Session, place_ids: Sequence[int]) -> dict[int, PlaceHours]:
    """Hours status, main category and opening rows of the given places, in two queries.

    Implements FR-34, FR-42 (the data both checks need). Raises LookupError for an unknown place id.
    """
    ids = list(dict.fromkeys(place_ids))
    if not ids:
        return {}
    places = session.execute(
        select(Place.id, Place.hours_status, Place.category_code).where(Place.id.in_(ids))
    ).all()
    missing = sorted(set(ids) - {place_id for place_id, _, _ in places})
    if missing:
        raise LookupError(f"unknown place ids: {missing}")

    rows: dict[int, list[OpeningInterval]] = {place_id: [] for place_id in ids}
    for row in session.scalars(
        select(PlaceOpeningHours).where(PlaceOpeningHours.place_id.in_(ids))
    ):
        rows[row.place_id].append(
            OpeningInterval(
                row.weekday,
                row.opens_minute,
                row.closes_minute,
                row.last_entry_minute,
                row.valid_from,
                row.valid_to,
            )
        )
    return {
        place_id: PlaceHours(status, category, tuple(rows[place_id]))
        for place_id, status, category in places
    }
