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


def day_plan_times_with_overrides(
    settings: Settings,
    *,
    day_start_minute: int | None = None,
    day_end_minute: int | None = None,
    lunch_minute: int | None = None,
    dinner_minute: int | None = None,
    meal_minutes: int | None = None,
) -> DayPlanTimes:
    """`day_plan_times(settings)` with optional per-route hour and meal overrides (CR-16)."""
    base = day_plan_times(settings)
    start = base.day_start if day_start_minute is None else day_start_minute
    end = base.day_end if day_end_minute is None else day_end_minute
    eff_meal = base.meal_minutes if meal_minutes is None else meal_minutes
    if lunch_minute is None:
        lunch = base.lunch
    else:
        lunch_early = max(start, lunch_minute - 30)
        lunch = MealWindow("Lunch", lunch_early, max(lunch_early, lunch_minute + 60))
    if dinner_minute is None:
        dinner = base.dinner
    else:
        dinner_early = max(lunch.earliest_start + eff_meal, dinner_minute - 30)
        dinner = MealWindow("Dinner", dinner_early, max(dinner_early, dinner_minute + 60))
    return replace(
        base,
        day_start=start,
        day_end=end,
        lunch=lunch,
        dinner=dinner,
        meal_minutes=eff_meal,
    )


def day_plan_times_by_day(
    settings: Settings,
    *,
    day_start_minute: int | None = None,
    day_end_minute: int | None = None,
    lunch_minute: int | None = None,
    dinner_minute: int | None = None,
    meal_minutes: int | None = None,
    day_hours_overrides: Mapping[int, Any] | None = None,
    meal_times_overrides: Mapping[int, Any] | None = None,
) -> tuple[DayPlanTimes, dict[int, DayPlanTimes]]:
    """Global `DayPlanTimes` and per-day overrides merged over the global settings (CR-16)."""
    base = day_plan_times_with_overrides(
        settings,
        day_start_minute=day_start_minute,
        day_end_minute=day_end_minute,
        lunch_minute=lunch_minute,
        dinner_minute=dinner_minute,
        meal_minutes=meal_minutes,
    )
    days = set(day_hours_overrides or ()) | set(meal_times_overrides or ())
    if not days:
        return base, {}
    per_day: dict[int, DayPlanTimes] = {}
    for day in sorted(days):
        h = None if day_hours_overrides is None else day_hours_overrides.get(day)
        m = None if meal_times_overrides is None else meal_times_overrides.get(day)
        per_day[day] = day_plan_times_with_overrides(
            settings,
            day_start_minute=(
                day_start_minute if h is None or h.start_minute is None else h.start_minute
            ),
            day_end_minute=(day_end_minute if h is None or h.end_minute is None else h.end_minute),
            lunch_minute=(lunch_minute if m is None or m.lunch_minute is None else m.lunch_minute),
            dinner_minute=(
                dinner_minute if m is None or m.dinner_minute is None else m.dinner_minute
            ),
            meal_minutes=(meal_minutes if m is None or m.meal_minutes is None else m.meal_minutes),
        )
    return base, per_day


@dataclass(frozen=True)
class DayAccommodationPlan:
    """Requested accommodation stops on one day (CR-16).

    `midday_minutes`: rest duration at the accommodation between visits (None = no midday break).
    `return_end`: whether to end the day with a return leg to the accommodation.
    """

    midday_minutes: int | None = None
    return_end: bool = False

    @property
    def active(self) -> bool:
        return self.midday_minutes is not None or self.return_end


def accommodation_days_from_constraints(
    stops: Sequence[Any],
) -> dict[int, DayAccommodationPlan]:
    """Build per-day accommodation plans from `RouteConstraints.accommodation_stops`."""
    midday: dict[int, int] = {}
    end_days: set[int] = set()
    for stop in stops:
        if stop.when == "midday":
            midday[stop.day] = stop.minutes or 60
        elif stop.when == "end":
            end_days.add(stop.day)
    return {
        day: DayAccommodationPlan(midday_minutes=midday.get(day), return_end=day in end_days)
        for day in sorted(set(midday) | end_days)
    }


@dataclass(frozen=True)
class TravelTimes:
    """Leg times for the places of a route (`get_travel_matrix`, `get_travel_from_point`)."""

    walking: Mapping[tuple[int, int], TravelEstimate]
    driving: Mapping[tuple[int, int], TravelEstimate]
    # Legs from the accommodation; empty when the traveler gave none (then a day's first visit
    # has no leg).
    walking_from_start: Mapping[int, TravelEstimate] = field(default_factory=dict)
    driving_from_start: Mapping[int, TravelEstimate] = field(default_factory=dict)
    # Legs to the accommodation, for midday hotel breaks and end-of-day returns (CR-16).
    walking_to_start: Mapping[int, TravelEstimate] = field(default_factory=dict)
    driving_to_start: Mapping[int, TravelEstimate] = field(default_factory=dict)
    # True when motorized legs already carry public-transport durations (CR-16): car-ride
    # boarding overhead (CR-08) does not apply on top of transit times.
    transit: bool = False


# Calibrated Stage-1 Istanbul public-transport overhead over raw driving time: covers walking to
# the station/stop, waiting and transfers so `repair_route` never overpacks a transit day (CR-16).
TRANSIT_DRIVING_MULTIPLIER = 1.8
TRANSIT_OVERHEAD_MINUTES = 10


def estimate_transit_minutes(driving_minutes: int) -> int:
    """Calibrated Istanbul public-transport estimate from raw driving minutes (CR-16)."""
    if driving_minutes <= 0:
        return 0
    return max(
        driving_minutes + TRANSIT_OVERHEAD_MINUTES,
        round(driving_minutes * TRANSIT_DRIVING_MULTIPLIER) + TRANSIT_OVERHEAD_MINUTES,
    )


def _as_transit_estimate(est: TravelEstimate, actual_minutes: int | None) -> TravelEstimate:
    if actual_minutes is not None:
        return TravelEstimate(
            duration_seconds=max(0, actual_minutes) * 60,
            distance_meters=est.distance_meters,
            source="ors",  # exact transit duration from Google Routes (not straight-line)
        )
    scaled = estimate_transit_minutes(est.minutes)
    return TravelEstimate(
        duration_seconds=scaled * 60,
        distance_meters=est.distance_meters,
        source=est.source,
    )


def with_transit_travel_times(
    travel: TravelTimes,
    *,
    actual_transit: Mapping[tuple[int, int], int] | None = None,
    actual_from_start: Mapping[int, int] | None = None,
    actual_to_start: Mapping[int, int] | None = None,
) -> TravelTimes:
    """Return `TravelTimes` for `transport_mode == 'transit'` (CR-16).

    Walking legs stay untouched (legs within the walking limit are still walked). Motorized legs
    use exact Google Transit durations when provided (Stage 2) and fall back to the calibrated
    Istanbul transit estimate otherwise (Stage 1 / offline fallback).
    """
    pairs = actual_transit or {}
    from_start = actual_from_start or {}
    to_start = actual_to_start or {}
    return TravelTimes(
        walking=travel.walking,
        driving={
            key: _as_transit_estimate(est, pairs.get(key)) for key, est in travel.driving.items()
        },
        walking_from_start=travel.walking_from_start,
        driving_from_start={
            pid: _as_transit_estimate(est, from_start.get(pid))
            for pid, est in travel.driving_from_start.items()
        },
        walking_to_start=travel.walking_to_start,
        driving_to_start={
            pid: _as_transit_estimate(est, to_start.get(pid))
            for pid, est in travel.driving_to_start.items()
        },
        transit=True,
    )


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


def _accommodation_stop(
    label: str, position: int, arrival: int, duration: int, leg: "_Leg"
) -> dict[str, Any]:
    return {
        "position": position,
        "kind": "accommodation",
        "label": label,
        "arrival_minute": arrival,
        "departure_minute": arrival + duration,
        "travel_minutes_from_previous": leg.minutes,
        "travel_mode": leg.mode,
        "cost_try": Decimal("0.00"),
    }


MIDDAY_TARGET_MINUTE = 14 * 60 + 30  # 14:30: natural mid-afternoon hotel rest tiebreaker


@dataclass(frozen=True)
class _Leg:
    mode: Mode | None
    minutes: int | None
    estimated: bool


@dataclass
class _DayPlan:
    stops: list[dict[str, Any]]
    warnings: list[RouteWarning]
    travel_total: int
    # (ends after 48:00, closed visits, meals outside their windows, end of the day, then per meal
    # the minutes waited before it and its start, plus midday distance): lower is better.
    score: tuple[bool | int, ...]


def _leg_from_point(
    place_id: int, travel: TravelTimes, limit: int, car_ride_minutes: int = 0
) -> _Leg:
    walking = travel.walking_from_start.get(place_id)
    driving = travel.driving_from_start.get(place_id)
    if walking is not None and driving is not None:
        mode, leg = choose_leg(walking, driving, limit, car_ride_minutes)
        return _Leg(mode, leg.minutes, leg.estimated)
    return _Leg(None, None, False)


def _leg_to_point(
    place_id: int, travel: TravelTimes, limit: int, car_ride_minutes: int = 0
) -> _Leg | None:
    walking = travel.walking_to_start.get(place_id)
    driving = travel.driving_to_start.get(place_id)
    if walking is not None and driving is not None:
        mode, leg = choose_leg(walking, driving, limit, car_ride_minutes)
        return _Leg(mode, leg.minutes, leg.estimated)
    return None


def _legs(
    visits: Sequence[int],
    travel: TravelTimes,
    limit: int,
    car_ride_minutes: int = 0,
    *,
    midday_slot: int | None = None,
) -> tuple[list[_Leg], int]:
    """The leg to each visit (none for the first one without an accommodation) and their sum.

    When `midday_slot` is set, the visit immediately after that slot departs from the
    accommodation instead of the previous visit (CR-16).
    """
    legs: list[_Leg] = []
    total = 0
    previous: int | None = None
    for index, place_id in enumerate(visits):
        if previous is None or (midday_slot is not None and index == midday_slot):
            leg = _leg_from_point(place_id, travel, limit, car_ride_minutes)
        else:
            walking = travel.walking[(previous, place_id)]
            driving = travel.driving[(previous, place_id)]
            mode, est = choose_leg(walking, driving, limit, car_ride_minutes)
            leg = _Leg(mode, est.minutes, est.estimated)
        legs.append(leg)
        total += leg.minutes or 0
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
    midday_slot: int | None = None,
    midday_minutes: int | None = None,
    midday_leg: _Leg | None = None,
    end_leg: _Leg | None = None,
) -> _DayPlan:
    """The day with lunch after visit `meal_slots[0]` and dinner after visit `meal_slots[1]`.

    Visits count from 1; slot 0 is before the first visit, at the accommodation. A meal starts
    when the previous stop ends, or waits for its window to open; the leg after it starts at the
    last visit, or at the accommodation (BR-04). Each visit waits for its opening if needed
    (FR-30). When `midday_slot` / `end_leg` are given, accommodation stops are placed (CR-16).
    """
    stops: list[dict[str, Any]] = []
    warnings: list[RouteWarning] = []
    now = times.day_start
    closed = outside = 0
    meal_waits: list[int] = []
    midday_distance = 0

    def add_meal(window: MealWindow, cost: Decimal) -> None:
        nonlocal now, outside
        start = max(now, window.earliest_start)
        meal_waits.extend((start - now, start))
        stops.append(_meal(window, len(stops) + 1, start, times.meal_minutes, cost))
        if start > window.latest_start:
            outside += 1
            warnings.append(
                RouteWarning(code=MEAL_OUTSIDE_WINDOW, day=day_number, position=len(stops))
            )
        now = start + times.meal_minutes

    def add_slot_events(slot: int) -> None:
        nonlocal now, midday_distance
        if meal_slots[0] == slot:
            add_meal(times.lunch, plan.lunch_try)
        if midday_slot == slot and midday_minutes is not None and midday_leg is not None:
            arrival = now + (midday_leg.minutes or 0)
            midday_distance = abs(arrival - MIDDAY_TARGET_MINUTE)
            stops.append(
                _accommodation_stop(
                    "Accommodation break", len(stops) + 1, arrival, midday_minutes, midday_leg
                )
            )
            if midday_leg.estimated:
                warnings.append(
                    RouteWarning(code=TRAVEL_ESTIMATED, day=day_number, position=len(stops))
                )
            now = arrival + midday_minutes
        if meal_slots[1] == slot:
            add_meal(times.dinner, plan.dinner_try)

    add_slot_events(0)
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
        add_slot_events(slot)

    if end_leg is not None:
        arrival = now + (end_leg.minutes or 0)
        stops.append(
            _accommodation_stop("Return to accommodation", len(stops) + 1, arrival, 0, end_leg)
        )
        if end_leg.estimated:
            warnings.append(
                RouteWarning(code=TRAVEL_ESTIMATED, day=day_number, position=len(stops))
            )
        now = arrival

    travel_total = sum(stop.get("travel_minutes_from_previous") or 0 for stop in stops)
    score: tuple[bool | int, ...] = (
        now > MAX_MINUTE,
        closed,
        outside,
        now,
        *meal_waits,
        midday_distance,
    )
    return _DayPlan(stops, warnings, travel_total, score)


# (day number, date, visits[, accommodation plan]) -> what `_build_day` returned (`build_timeline`).
DayCache = dict[tuple[Any, ...], tuple[RouteDay | None, list[RouteWarning], int]]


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
    accommodation: DayAccommodationPlan | None = None,
) -> tuple[RouteDay | None, list[RouteWarning], int]:
    """One day's stops, warnings and travel minutes; no day when it ends after `MAX_MINUTE`.

    Lunch and dinner are tried at every point of the day after a visit (between two visits or
    after the last) and, when the day starts at the accommodation, also before the first visit
    (fourth review of #46: lunch at the hotel before a museum that opens at 15:00); without an
    accommodation there is nowhere to eat first, so the day never starts with a meal. Then
    the best day is kept (third review of #46): one that ends by 48:00, then the fewest closed
    visits (FR-34), then the fewest meals outside their windows (FR-37), then the earliest end;
    among equal days, the shortest wait before lunch, the earliest lunch, and the same for
    dinner. When `accommodation` requests a midday break or end-of-day return (CR-16), legs to
    and from the accommodation are included. The stops are planned as plain values first and only
    made `RouteStop`s when the day fits, so a day that is too long is reported
    (`DAY_DOES_NOT_FIT`) instead of failing validation.
    """
    if not visits:
        raise ValueError(f"day {day_number} has no visit; every day needs at least one (BR-04)")
    car_extra = 0 if travel.transit else times.car_ride_minutes
    acc = accommodation if accommodation is not None and accommodation.active else None
    midday_slots: list[int | None] = [None]
    if acc is not None and acc.midday_minutes is not None:
        # Between visits when 2+ visits exist; after the sole visit when only 1 visit exists.
        candidates = list(range(1, len(visits))) if len(visits) >= 2 else [1]
        valid = [
            s
            for s in candidates
            if _leg_to_point(visits[s - 1], travel, limit, car_extra) is not None
        ]
        if valid:
            midday_slots = list(valid)

    end_leg = (
        _leg_to_point(visits[-1], travel, limit, car_extra)
        if acc is not None and acc.return_end
        else None
    )

    best: _DayPlan | None = None
    for midday_slot in midday_slots:
        legs, _ = _legs(visits, travel, limit, car_extra, midday_slot=midday_slot)
        first_slot = 0 if legs[0].minutes is not None else 1  # 0: at the accommodation
        midday_leg = (
            _leg_to_point(visits[midday_slot - 1], travel, limit, car_extra)
            if midday_slot is not None
            else None
        )
        # If the sole visit already ended at the hotel for a midday break, skip a duplicate return.
        effective_end = None if midday_slot == len(visits) else end_leg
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
                    midday_slot=midday_slot,
                    midday_minutes=None if acc is None else acc.midday_minutes,
                    midday_leg=midday_leg,
                    end_leg=effective_end,
                )
                if best is None or candidate.score < best.score:
                    best = candidate
    if best is None:  # pragma: no cover - at least one visit gives at least one candidate
        raise AssertionError("no day plan")
    if best.score[0]:
        return None, [RouteWarning(code=DAY_DOES_NOT_FIT, day=day_number)], best.travel_total
    route_day = RouteDay(day_number=day_number, stops=[RouteStop(**stop) for stop in best.stops])
    return route_day, best.warnings, best.travel_total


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
    day_times: Mapping[int, DayPlanTimes] | None = None,
    cache: DayCache | None = None,
    accommodation_days: Mapping[int, DayAccommodationPlan] | None = None,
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
        day_number = index + 1
        trip_date = start_date + timedelta(days=index)
        acc = None if accommodation_days is None else accommodation_days.get(day_number)
        if acc is not None and not acc.active:
            acc = None
        effective_times = times if day_times is None else day_times.get(day_number, times)
        key_parts: list[Any] = [day_number, trip_date, tuple(visits)]
        if acc is not None:
            key_parts.append(acc)
        if effective_times != times:
            key_parts.append(effective_times)
        key: tuple[Any, ...] = tuple(key_parts)
        built = None if cache is None else cache.get(key)
        if built is None:
            built = _build_day(
                day_number,
                trip_date,
                visits,
                visit_minutes=visit_minutes,
                travel=travel,
                hours=hours,
                plan=plan,
                times=effective_times,
                limit=limit,
                accommodation=acc,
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
