"""Reordering the visits of each day (WBS-5.3b, issue #52).

Implements FR-38 (R-04): the visits of a day are reordered to shorten the day's travel time, with
nearest neighbor and then 2-opt; an optimal order is not required.

- **Travel time** of a day is the sum of its legs as the timeline chooses them (FR-33: walk up to
  the walking limit, otherwise drive), with the leg from the accommodation when there is one.
  Legs are directed, so a reversed part of the day is measured again, never assumed equal.
- **Never longer, never closed:** an order is taken only when its travel time is shorter and its
  timeline closes no visit that was not already closed in the original order (FR-34, BR-02) and
  still fits the day (`DAY_DOES_NOT_FIT`). When the original order does not fit the day, the
  first shorter order that fits is taken even with a closed visit (the repair deals with it,
  FR-39), and its closed visits are the baseline from then on (review of #125). Otherwise the
  original order stays, so for the same visits the travel time after reordering is never longer
  than before.
- **Nearest neighbor** starts at the accommodation, or, without one, at each visit in turn; ties
  go to the visit that came first in the original order. **2-opt** then reverses the part of the
  day that shortens it most, until no reversal helps.
- **R-04:** after `deadline` (a `clock()` value), no 2-opt check starts, and an order whose check
  ends after it is not taken (review of #125); nearest neighbor still runs, as the plan's
  fallback.

Meal breaks are not reordered: the timeline places them again for every order (FR-37).
"""

import time
from collections.abc import Callable, Sequence
from datetime import date, timedelta

from app.route_engine.hours import check_opening_hours
from app.route_engine.timeline import (
    DayCache,
    TravelTimes,
    build_timeline,
    choose_leg,
    walking_limit,
)
from app.route_engine.validate import PlaceData, TripRules
from app.route_engine.warning_codes import PLACE_CLOSED


def day_travel_minutes(visits: Sequence[int], travel: TravelTimes, rules: TripRules) -> int:
    """The day's travel time in minutes, legs chosen as in the timeline. Implements FR-33, FR-38."""
    limit = walking_limit(rules.max_walking_minutes, rules.times.walking_limit)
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
            car_extra = 0 if travel.transit else rules.times.car_ride_minutes
            total += choose_leg(walking, driving, limit, car_extra)[1].minutes
        previous = place_id
    return total


def _closed(
    visits: Sequence[int],
    day: date,
    data: PlaceData,
    rules: TripRules,
    cache: DayCache | None,
) -> set[int] | None:
    """The closed visits of the day in this order; None when the day does not fit."""
    route, _ = build_timeline(
        [visits],
        start_date=day,
        visit_minutes=data.visit_minutes,
        travel=data.travel,
        hours=data.hours,
        plan=rules.plan,
        max_walking_minutes=rules.max_walking_minutes,
        times=rules.times,
        cache=cache,
    )
    if route is None:
        return None
    place_at = {stop.position: stop.place_id for stop in route.days[0].stops}
    return {
        place_at[warning.position]  # type: ignore[index, misc]
        for warning in check_opening_hours(route, day, data.hours)
        if warning.code == PLACE_CLOSED
    }


def _nearest_neighbor(
    visits: Sequence[int], first: int | None, travel: TravelTimes, rules: TripRules
) -> list[int]:
    order = [] if first is None else [first]
    left = [v for v in visits if v != first]
    while left:
        # the cheapest next visit; `min` keeps the first of equal ones (original order)
        best = min(left, key=lambda v: day_travel_minutes([*order[-1:], v], travel, rules))
        order.append(best)
        left.remove(best)
    return order


def reorder_day(
    visits: Sequence[int],
    day: date,
    data: PlaceData,
    rules: TripRules,
    *,
    deadline: float | None = None,
    clock: Callable[[], float] = time.monotonic,
    cache: DayCache | None = None,
) -> list[int]:
    """The day's visits in an order with no longer travel time and no new closed visit.

    Implements FR-38 (R-04). `day` is the date of the day (for the opening hours). When the
    original order does not fit the day, the first shorter order that fits may have closed visits;
    those are the baseline from then on (review of #125).
    `cache` is `build_timeline`'s, for one `data` and `rules`.
    """
    original = list(visits)
    if len(original) < 2:
        return original
    allowed = _closed(original, day, data, rules, cache)

    def cost(order: Sequence[int]) -> int:
        return day_travel_minutes(order, data.travel, rules)

    def check(order: Sequence[int]) -> set[int] | None:
        """The order's closed visits when it may be taken; None when it may not.

        While no order fits the day, there are no closed visits to compare with: a shorter order
        that fits is taken even with a closed visit, and the repair (FR-39) deals with it. From
        then on, that order's closed visits are the baseline (review of #125).
        """
        closed = _closed(order, day, data, rules, cache)
        if closed is None or (allowed is not None and not closed <= allowed):
            return None
        return closed

    def time_left() -> bool:
        return deadline is None or clock() < deadline

    best, best_cost = original, cost(original)

    def take(order: list[int], closed: set[int]) -> None:
        nonlocal best, best_cost, allowed
        if allowed is None:
            allowed = closed  # checked already: no second timeline (review of #125)
        best, best_cost = order, cost(order)

    # legs from the accommodation in both modes, as the timeline needs them
    has_start = bool(data.travel.walking_from_start) and bool(data.travel.driving_from_start)
    # from the accommodation only one start; without, `day_travel_minutes` of [v] is 0 for all
    firsts: list[int | None] = [None] if has_start else list(original)
    for first in firsts:
        order = _nearest_neighbor(original, first, data.travel, rules)
        if cost(order) < best_cost and (closed := check(order)) is not None:
            take(order, closed)

    while time_left():
        moves = sorted(
            (
                (cost(order), index, order)
                for index, order in enumerate(
                    best[:i] + best[i : j + 1][::-1] + best[j + 1 :]
                    for i in range(len(best) - 1)
                    for j in range(i + 1, len(best))
                )
            ),
            key=lambda move: (move[0], move[1]),
        )
        improved: tuple[list[int], set[int]] | None = None
        for c, _, order in moves:
            if c >= best_cost:
                break  # sorted: no shorter order is left
            # R-04 (review of #125): no check starts after the deadline, and an order whose check
            # ends after it is not taken
            if not time_left():
                return best
            closed = check(order)
            if not time_left():
                return best
            if closed is not None:
                improved = (order, closed)
                break
        if improved is None:
            break
        take(*improved)
    return best


def reorder_route(
    visits_by_day: Sequence[Sequence[int]],
    data: PlaceData,
    rules: TripRules,
    *,
    deadline: float | None = None,
    clock: Callable[[], float] = time.monotonic,
    cache: DayCache | None = None,
) -> list[list[int]]:
    """Reorder each day on its own date; the visits of each day stay the same. Implements FR-38."""
    return [
        reorder_day(
            visits,
            rules.start_date + timedelta(days=index),
            data,
            rules,
            deadline=deadline,
            clock=clock,
            cache=cache,
        )
        for index, visits in enumerate(visits_by_day)
    ]
