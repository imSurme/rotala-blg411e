"""Timeline of a route: arrival times, travel mode per leg and meal breaks (WBS-5.2c).

Implements FR-30, FR-33 and FR-37 (BR-04, BR-11). The input is the ordered visits of each day (the
LLM's order, or the traveler's after an edit); meal breaks are always placed again, so building a
route twice never adds meals (FR-37).

- **Timeline (FR-30):** a day starts at 09:00, at the accommodation when there is one. A visit
  arrives at the previous stop's departure plus the travel time of its leg and, if the place is not
  open yet, waits for the opening (`earliest_open_start`). It lasts the place's visit time.
- **Travel mode (FR-33):** walk when walking takes at most the walking limit (20 minutes, or the
  lower limit the traveler set by an edit), otherwise drive. A straight-line leg is flagged
  `TRAVEL_ESTIMATED` (FR-32).
- **Meal breaks (FR-37):** 60 minutes each, costing the budget level's estimate. Lunch goes at the
  first point of the day, between two visits or after the last, that is at 12:00 or later; dinner
  likewise from 18:00. A meal break has no place, so the leg after it starts at the last visit
  (BR-04). A meal that can only start after the latest start of its window (14:00 / 20:00) gets
  `MEAL_OUTSIDE_WINDOW`; reordering or repairing such a day is WBS-5.3's job.

The day window's end and the daily load are checked in `load.py` (WBS-5.2d).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Category, Place
from app.route_engine.costs import DayPlanCosts
from app.route_engine.distance import Mode, TravelEstimate
from app.route_engine.hours import PlaceHours, earliest_open_start
from app.route_engine.warning_codes import MEAL_OUTSIDE_WINDOW, TRAVEL_ESTIMATED
from app.schemas.route import Route, RouteDay, RouteStop, RouteWarning

# BR-11 (PO, 6 Nov, Q-19 to Q-21).
DAY_START_MINUTE = 9 * 60
WALKING_LIMIT_MINUTES = 20
MEAL_MINUTES = 60


@dataclass(frozen=True)
class MealWindow:
    label: str
    earliest_start: int
    latest_start: int


LUNCH = MealWindow("Lunch", 12 * 60, 14 * 60)
DINNER = MealWindow("Dinner", 18 * 60, 20 * 60)


@dataclass(frozen=True)
class TravelTimes:
    """Leg times for the places of a route (`get_travel_matrix`, `get_travel_from_point`)."""

    walking: Mapping[tuple[int, int], TravelEstimate]
    driving: Mapping[tuple[int, int], TravelEstimate]
    # Legs from the accommodation; empty when the traveler gave none (then a day's first visit
    # has no leg).
    walking_from_start: Mapping[int, TravelEstimate] = field(default_factory=dict)
    driving_from_start: Mapping[int, TravelEstimate] = field(default_factory=dict)


def walking_limit(max_walking_minutes: int | None) -> int:
    """20 minutes, or the traveler's lower limit; a higher one is ignored. Implements FR-33."""
    if max_walking_minutes is None:
        return WALKING_LIMIT_MINUTES
    return min(WALKING_LIMIT_MINUTES, max_walking_minutes)


def choose_leg(
    walking: TravelEstimate, driving: TravelEstimate, limit: int
) -> tuple[Mode, TravelEstimate]:
    """Walk when walking takes at most `limit` minutes, otherwise drive. Implements FR-33."""
    if walking.minutes <= limit:
        return "walking", walking
    return "driving", driving


def _meal(window: MealWindow, position: int, start: int, plan: DayPlanCosts) -> RouteStop:
    cost: Decimal = plan.lunch_try if window is LUNCH else plan.dinner_try
    return RouteStop(
        position=position,
        kind="meal",
        label=window.label,
        arrival_minute=start,
        departure_minute=start + MEAL_MINUTES,
        cost_try=cost,
    )


def _build_day(
    day_number: int,
    day: date,
    visits: Sequence[int],
    *,
    visit_minutes: Mapping[int, int],
    travel: TravelTimes,
    hours: Mapping[int, PlaceHours],
    plan: DayPlanCosts,
    limit: int,
) -> tuple[RouteDay, list[RouteWarning], int]:
    if not visits:
        raise ValueError(f"day {day_number} has no visit; every day needs at least one (BR-04)")
    stops: list[RouteStop] = []
    warnings: list[RouteWarning] = []
    meals = [LUNCH, DINNER]
    now = DAY_START_MINUTE
    travel_total = 0

    def place_meals_due() -> None:
        nonlocal now
        while meals and now >= meals[0].earliest_start:
            window = meals.pop(0)
            stops.append(_meal(window, len(stops) + 1, now, plan))
            if now > window.latest_start:
                warnings.append(
                    RouteWarning(code=MEAL_OUTSIDE_WINDOW, day=day_number, position=len(stops))
                )
            now += MEAL_MINUTES

    previous: int | None = None
    for place_id in visits:
        place_meals_due()
        if previous is None:
            walking = travel.walking_from_start.get(place_id)
            driving = travel.driving_from_start.get(place_id)
        else:
            walking = travel.walking[(previous, place_id)]
            driving = travel.driving[(previous, place_id)]

        mode: Mode | None = None
        leg_minutes: int | None = None
        estimated = False
        if walking is not None and driving is not None:
            mode, leg = choose_leg(walking, driving, limit)
            leg_minutes, estimated = leg.minutes, leg.estimated
            travel_total += leg.minutes

        duration = visit_minutes[place_id]
        arrival = earliest_open_start(hours[place_id], day, now + (leg_minutes or 0), duration)
        stops.append(
            RouteStop(
                position=len(stops) + 1,
                kind="visit",
                place_id=place_id,
                arrival_minute=arrival,
                departure_minute=arrival + duration,
                travel_minutes_from_previous=leg_minutes,
                travel_mode=mode,
            )
        )
        if estimated:
            warnings.append(
                RouteWarning(code=TRAVEL_ESTIMATED, day=day_number, position=len(stops))
            )
        now = arrival + duration
        previous = place_id

    # Meals still missing at the end of the day wait for their window to open.
    for window in list(meals):
        now = max(now, window.earliest_start)
        place_meals_due()

    return RouteDay(day_number=day_number, stops=stops), warnings, travel_total


def build_timeline(
    visits_by_day: Sequence[Sequence[int]],
    *,
    start_date: date,
    visit_minutes: Mapping[int, int],
    travel: TravelTimes,
    hours: Mapping[int, PlaceHours],
    plan: DayPlanCosts,
    max_walking_minutes: int | None = None,
) -> tuple[Route, list[RouteWarning]]:
    """Times, legs and meal breaks for the visits of each day. Implements FR-30, FR-33, FR-37.

    Day 1 is `start_date`. The returned route's `total_cost_try` is 0 until `check_costs` prices
    it; `total_travel_minutes` is the sum of all legs. Warnings are in route order.
    """
    limit = walking_limit(max_walking_minutes)
    days: list[RouteDay] = []
    warnings: list[RouteWarning] = []
    travel_total = 0
    for index, visits in enumerate(visits_by_day):
        day, day_warnings, minutes = _build_day(
            index + 1,
            start_date + timedelta(days=index),
            visits,
            visit_minutes=visit_minutes,
            travel=travel,
            hours=hours,
            plan=plan,
            limit=limit,
        )
        days.append(day)
        warnings += day_warnings
        travel_total += minutes
    route = Route(days=days, total_cost_try=Decimal("0.00"), total_travel_minutes=travel_total)
    return route, warnings


def load_visit_minutes(session: Session, place_ids: Sequence[int]) -> dict[int, int]:
    """Each place's visit time, or its category's default. Implements FR-30 (§3.1).

    Raises LookupError for an unknown place id.
    """
    ids = list(dict.fromkeys(place_ids))
    if not ids:
        return {}
    rows = session.execute(
        select(Place.id, func.coalesce(Place.visit_minutes, Category.default_visit_minutes))
        .join(Category, Category.code == Place.category_code)
        .where(Place.id.in_(ids))
    ).all()
    minutes = {place_id: int(value) for place_id, value in rows}
    missing = sorted(set(ids) - set(minutes))
    if missing:
        raise LookupError(f"unknown place ids: {missing}")
    return minutes
