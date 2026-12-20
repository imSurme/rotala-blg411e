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
- **Meal breaks (FR-37):** 60 minutes each, costing the budget level's estimate. Lunch goes after
  one of the day's visits, or before the first one at the accommodation when there is one, and
  starts at 12:00 at the earliest, dinner likewise from 18:00; every such place is tried and the
  best day kept (`_build_day`): it fits, then the fewest closed visits, then the fewest meals
  outside their windows, then the earliest end. A meal break has no place, so the leg after it
  starts at the last visit (BR-04). A meal that can only start after the latest start of its
  window (14:00 / 20:00) gets `MEAL_OUTSIDE_WINDOW`; reordering or repairing such a day is
  WBS-5.3's job.

A day that ends after 48:00 (`MAX_MINUTE`) gives no route and `DAY_DOES_NOT_FIT` (FR-36,
FR-39). The day window's end and the daily load are checked in `load.py` (WBS-5.2d).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, time, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import Category, Place
from app.route_engine.costs import DayPlanCosts
from app.route_engine.distance import Mode, TravelEstimate
from app.route_engine.hours import PlaceHours, classify_visit, earliest_open_start
from app.route_engine.warning_codes import (
    DAY_DOES_NOT_FIT,
    MEAL_OUTSIDE_WINDOW,
    TRAVEL_ESTIMATED,
)
from app.schemas.route import MAX_MINUTE, Route, RouteDay, RouteStop, RouteWarning


@dataclass(frozen=True)
class MealWindow:
    label: str
    earliest_start: int
    latest_start: int


@dataclass(frozen=True)
class DayPlanTimes:
    """The times of BR-11's day plan in minutes after midnight (PO, 6 Nov, Q-18 to Q-21).

    The defaults are BR-11's values; `day_plan_times` reads them from the settings, where the PO
    can change them before the demo without a release (review of #51).
    """

    day_start: int = 9 * 60
    day_end: int = 22 * 60
    lunch: MealWindow = MealWindow("Lunch", 12 * 60, 14 * 60)
    dinner: MealWindow = MealWindow("Dinner", 18 * 60, 20 * 60)
    meal_minutes: int = 60
    walking_limit: int = 20
    # CR-08 (#166): minutes added to every car ride for getting in and out; 0 until the staging
    # test sets the value
    car_ride_minutes: int = 0


BR_11_TIMES = DayPlanTimes()


def _minute(value: time) -> int:
    return value.hour * 60 + value.minute


def day_plan_times(settings: Settings) -> DayPlanTimes:
    """The day window, meal windows, meal length, walking limit and extra minutes per car ride
    from the settings (BR-11, CR-08)."""
    return DayPlanTimes(
        day_start=_minute(settings.day_window_start),
        day_end=_minute(settings.day_window_end),
        lunch=MealWindow(
            "Lunch",
            _minute(settings.lunch_earliest_start),
            _minute(settings.lunch_latest_start),
        ),
        dinner=MealWindow(
            "Dinner",
            _minute(settings.dinner_earliest_start),
            _minute(settings.dinner_latest_start),
        ),
        meal_minutes=settings.meal_minutes,
        walking_limit=settings.walking_limit_minutes,
        car_ride_minutes=settings.car_ride_extra_minutes,
    )


@dataclass(frozen=True)
class TravelTimes:
    """Leg times for the places of a route (`get_travel_matrix`, `get_travel_from_point`)."""

    walking: Mapping[tuple[int, int], TravelEstimate]
    driving: Mapping[tuple[int, int], TravelEstimate]
    # Legs from the accommodation; empty when the traveler gave none (then a day's first visit
    # has no leg).
    walking_from_start: Mapping[int, TravelEstimate] = field(default_factory=dict)
    driving_from_start: Mapping[int, TravelEstimate] = field(default_factory=dict)


def walking_limit(max_walking_minutes: int | None, limit: int = DayPlanTimes.walking_limit) -> int:
    """`limit` (20 minutes), or the traveler's lower limit; a higher one is ignored.

    Implements FR-33 (BR-11, BR-13).
    """
    if max_walking_minutes is None:
        return limit
    return min(limit, max_walking_minutes)


def choose_leg(
    walking: TravelEstimate, driving: TravelEstimate, limit: int, car_ride_minutes: int = 0
) -> tuple[Mode, TravelEstimate]:
    """Walk when walking takes at most `limit` minutes, otherwise drive. Implements FR-33, CR-08.

    A car ride counts `car_ride_minutes` more for getting in and out (CR-08, #166); a walk does
    not. Everything that compares or adds up legs goes through here, so the ordering, the repair,
    the legs from the accommodation, both kinds of edit and the daily load use the same time.
    """
    if walking.minutes <= limit:
        return "walking", walking
    if car_ride_minutes:
        extra = car_ride_minutes * 60
        return "driving", replace(driving, duration_seconds=driving.duration_seconds + extra)
    return "driving", driving


def _meal(
    window: MealWindow, position: int, start: int, minutes: int, cost: Decimal
) -> dict[str, Any]:
    return {
        "position": position,
        "kind": "meal",
        "label": window.label,
        "arrival_minute": start,
        "departure_minute": start + minutes,
        "cost_try": cost,
    }


@dataclass(frozen=True)
class _Leg:
    mode: Mode | None
    minutes: int | None
    estimated: bool


@dataclass
class _DayPlan:
    stops: list[dict[str, Any]]
    warnings: list[RouteWarning]
    # (ends after 48:00, closed visits, meals outside their windows, end of the day, then per meal
    # the minutes waited before it and its start): lower is better.
    score: tuple[bool | int, ...]


def _legs(
    visits: Sequence[int], travel: TravelTimes, limit: int, car_ride_minutes: int = 0
) -> tuple[list[_Leg], int]:
    """The leg to each visit (none for the first one without an accommodation) and their sum."""
    legs: list[_Leg] = []
    total = 0
    previous: int | None = None
    for place_id in visits:
        if previous is None:
            walking = travel.walking_from_start.get(place_id)
            driving = travel.driving_from_start.get(place_id)
        else:
            walking = travel.walking[(previous, place_id)]
            driving = travel.driving[(previous, place_id)]
        if walking is not None and driving is not None:
            mode, leg = choose_leg(walking, driving, limit, car_ride_minutes)
            legs.append(_Leg(mode, leg.minutes, leg.estimated))
            total += leg.minutes
        else:
            legs.append(_Leg(None, None, False))
        previous = place_id
    return legs, total


def _plan_day(
    day_number: int,
    day: date,
    visits: Sequence[int],
    legs: Sequence[_Leg],
    meal_slots: tuple[int, int],
    *,
    visit_minutes: Mapping[int, int],
    hours: Mapping[int, PlaceHours],
    plan: DayPlanCosts,
    times: DayPlanTimes,
) -> _DayPlan:
    """The day with lunch after visit `meal_slots[0]` and dinner after visit `meal_slots[1]`.

    Visits count from 1; slot 0 is before the first visit, at the accommodation. A meal starts
    when the previous stop ends, or waits for its window to open; the leg after it starts at the
    last visit, or at the accommodation (BR-04). Each visit waits for its opening if needed
    (FR-30).
    """
    stops: list[dict[str, Any]] = []
    warnings: list[RouteWarning] = []
    now = times.day_start
    closed = outside = 0
    meal_waits: list[int] = []

    def add_meals(slot: int) -> None:
        nonlocal now, outside
        meals = ((times.lunch, plan.lunch_try), (times.dinner, plan.dinner_try))
        for (window, cost), meal_slot in zip(meals, meal_slots, strict=True):
            if meal_slot != slot:
                continue
            start = max(now, window.earliest_start)
            meal_waits.extend((start - now, start))
            stops.append(_meal(window, len(stops) + 1, start, times.meal_minutes, cost))
            if start > window.latest_start:
                outside += 1
                warnings.append(
                    RouteWarning(code=MEAL_OUTSIDE_WINDOW, day=day_number, position=len(stops))
                )
            now = start + times.meal_minutes

    add_meals(0)
    for slot, (place_id, leg) in enumerate(zip(visits, legs, strict=True), start=1):
        place = hours[place_id]
        duration = visit_minutes[place_id]
        arrival = earliest_open_start(place, day, now + (leg.minutes or 0), duration)
        if classify_visit(place, day, arrival, arrival + duration) == "closed":
            closed += 1
        stops.append(
            {
                "position": len(stops) + 1,
                "kind": "visit",
                "place_id": place_id,
                "arrival_minute": arrival,
                "departure_minute": arrival + duration,
                "travel_minutes_from_previous": leg.minutes,
                "travel_mode": leg.mode,
            }
        )
        if leg.estimated:
            warnings.append(
                RouteWarning(code=TRAVEL_ESTIMATED, day=day_number, position=len(stops))
            )
        now = arrival + duration
        add_meals(slot)

    return _DayPlan(stops, warnings, (now > MAX_MINUTE, closed, outside, now, *meal_waits))


# (day number, date, visits) -> what `_build_day` returned for them (`build_timeline`).
DayCache = dict[tuple[int, date, tuple[int, ...]], tuple[RouteDay | None, list[RouteWarning], int]]


def _build_day(
    day_number: int,
    day: date,
    visits: Sequence[int],
    *,
    visit_minutes: Mapping[int, int],
    travel: TravelTimes,
    hours: Mapping[int, PlaceHours],
    plan: DayPlanCosts,
    times: DayPlanTimes,
    limit: int,
) -> tuple[RouteDay | None, list[RouteWarning], int]:
    """One day's stops, warnings and travel minutes; no day when it ends after `MAX_MINUTE`.

    Lunch and dinner are tried at every point of the day after a visit (between two visits or
    after the last) and, when the day starts at the accommodation, also before the first visit
    (fourth review of #46: lunch at the hotel before a museum that opens at 15:00); without an
    accommodation there is nowhere to eat first, so the day never starts with a meal. Then
    the best day is kept (third review of #46): one that ends by 48:00, then the fewest closed
    visits (FR-34), then the fewest meals outside their windows (FR-37), then the earliest end;
    among equal days, the shortest wait before lunch, the earliest lunch, and the same for
    dinner. So a meal never closes a later visit or moves it to a later interval when another
    place avoids it, and a meal waits for its window when that keeps it inside. The stops are
    planned as plain values first and only made `RouteStop`s when the day fits, so a day that is
    too long is reported (`DAY_DOES_NOT_FIT`) instead of failing validation.
    """
    if not visits:
        raise ValueError(f"day {day_number} has no visit; every day needs at least one (BR-04)")
    legs, travel_total = _legs(visits, travel, limit, times.car_ride_minutes)
    best: _DayPlan | None = None
    first_slot = 0 if legs[0].minutes is not None else 1  # 0: at the accommodation
    for lunch in range(first_slot, len(visits) + 1):
        for dinner in range(lunch, len(visits) + 1):
            candidate = _plan_day(
                day_number,
                day,
                visits,
                legs,
                (lunch, dinner),
                visit_minutes=visit_minutes,
                hours=hours,
                plan=plan,
                times=times,
            )
            if best is None or candidate.score < best.score:
                best = candidate
    if best is None:  # pragma: no cover - at least one visit gives at least one candidate
        raise AssertionError("no day plan")
    if best.score[0]:
        return None, [RouteWarning(code=DAY_DOES_NOT_FIT, day=day_number)], travel_total
    route_day = RouteDay(day_number=day_number, stops=[RouteStop(**stop) for stop in best.stops])
    return route_day, best.warnings, travel_total


def build_timeline(
    visits_by_day: Sequence[Sequence[int]],
    *,
    start_date: date,
    visit_minutes: Mapping[int, int],
    travel: TravelTimes,
    hours: Mapping[int, PlaceHours],
    plan: DayPlanCosts,
    max_walking_minutes: int | None = None,
    times: DayPlanTimes = BR_11_TIMES,
    cache: DayCache | None = None,
) -> tuple[Route | None, list[RouteWarning]]:
    """Times, legs and meal breaks for the visits of each day. Implements FR-30, FR-33, FR-37.

    Day 1 is `start_date`. `times` are BR-11's day plan times (`day_plan_times(settings)`; the
    default is BR-11's values). The returned route's `total_cost_try` is 0 until `check_costs`
    prices it; `total_travel_minutes` is the sum of all legs. Warnings are in route order.

    A day whose stops end after `MAX_MINUTE` (48:00) cannot be a `Route` (FR-36). Then the route
    is None, such a day gets only `DAY_DOES_NOT_FIT` (its other warnings would point at stops that
    are not built) and the days that fit keep their warnings, for the repair (FR-39, WBS-5.3;
    review of #46). Times are never clamped and visits never shortened or dropped here.

    `cache` lets the repair (WBS-5.3c), which builds many routes that share days, build each day
    only once. One cache belongs to one set of the other arguments; callers that change them use
    a new cache.
    """
    limit = walking_limit(max_walking_minutes, times.walking_limit)
    days: list[RouteDay] = []
    warnings: list[RouteWarning] = []
    fits = True
    travel_total = 0
    for index, visits in enumerate(visits_by_day):
        key = (index + 1, start_date + timedelta(days=index), tuple(visits))
        built = None if cache is None else cache.get(key)
        if built is None:
            built = _build_day(
                *key[:2],
                visits,
                visit_minutes=visit_minutes,
                travel=travel,
                hours=hours,
                plan=plan,
                times=times,
                limit=limit,
            )
            if cache is not None:
                cache[key] = built
        day, day_warnings, minutes = built
        if day is None:
            fits = False
        else:
            days.append(day)
        warnings += day_warnings
        travel_total += minutes
    if not fits:
        return None, warnings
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
