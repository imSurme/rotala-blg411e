"""Rotala's own route when no usable LLM answer comes (WBS-4.4 / WBS-5.3, Q-74).

Implements FR-26's "own ordering of the candidates": when neither LLM provider gives a usable
answer, the generation endpoint builds the visits of each day here and passes them to
`repair_route` like an LLM answer. The route has no explanations; the endpoint tells the traveler
so (`EXPLANATIONS_UNAVAILABLE`, Q-75).

- **Order:** the required places first (FR-23: every active required place is a candidate), then
  the candidates best first, as WBS-4.2 ranks them.
- **Days:** each day starts with the best place left and goes on to the nearest place left
  (nearest neighbor, legs chosen as in the timeline, FR-33), while the day's visits and travel
  stay within the pace's daily load (FR-36) and it has at most 13 visits (BR-04): when the
  nearest place does not fit, the nearest one that does. The first place of a day is not checked
  against the load, so a long visit or a long leg from the accommodation can overload it. Every
  later day keeps at least one place. While a required place is left, only required places are
  added.
- **Required places are never left out:** one that fits no day's load goes to the day with fewer
  than 13 visits whose load stays the least with it; the repair and the checks then report the
  overload (FR-39, FR-40). A required place that is not a candidate (no longer active) is the
  caller's to report (FR-23, FR-41).

Opening hours are not looked at here: the repair moves or replaces closed visits (FR-34, FR-39),
and the reordering orders each day (FR-38).
"""

from collections.abc import Sequence

from app.route_engine.reorder import day_travel_minutes
from app.route_engine.validate import PlaceData, TripRules
from app.schemas.route import MAX_DAYS

MAX_VISITS_PER_DAY = 13  # BR-04


class RequiredPlacesDoNotFitError(ValueError):
    """More required places than the trip's days can hold at 13 visits a day (BR-04)."""


def own_route(
    candidates: Sequence[int],
    data: PlaceData,
    rules: TripRules,
    day_count: int,
    *,
    required: set[int],
) -> list[list[int]]:
    """The visits of each day built from the candidates. Implements FR-26 (FR-23, BR-04, FR-36).

    `candidates` are best first and `data` must cover them. Of the required places, only those
    among the candidates are planned: one that is not a candidate (no longer active, FR-23) is
    left to the caller, which keeps the traveler's whole required set and reports it (FR-41). Raises
    ValueError for a day count outside 1 to 7 or fewer places than days (FR-22 gives no route
    then), and `RequiredPlacesDoNotFitError` when the required candidates are more than 13 a day.
    """
    if not 1 <= day_count <= MAX_DAYS:
        raise ValueError(f"day_count must be 1 to {MAX_DAYS} (BR-04), got {day_count}")
    order = list(dict.fromkeys([*(p for p in candidates if p in required), *candidates]))
    if len(order) < day_count:
        raise ValueError(f"fewer places ({len(order)}) than days ({day_count}) (FR-22)")
    planned_required = {p for p in order if p in required}
    if len(planned_required) > MAX_VISITS_PER_DAY * day_count:
        raise RequiredPlacesDoNotFitError(
            f"{len(planned_required)} required places do not fit {day_count} day(s) of "
            f"{MAX_VISITS_PER_DAY} visits (BR-04)"
        )

    def load(day: list[int]) -> int:
        visits = sum(data.visit_minutes[p] for p in day)
        return visits + day_travel_minutes(day, data.travel, rules)

    def leg(a: int, b: int) -> int:
        # with an accommodation this includes the leg to `a`, the same for every `b` compared
        return day_travel_minutes([a, b], data.travel, rules)

    left = list(order)
    days: list[list[int]] = []
    for index in range(day_count):
        later_days = day_count - index - 1
        day: list[int] = []
        while len(day) < MAX_VISITS_PER_DAY and len(left) > later_days:
            pool = [p for p in left if p in required] or left
            if not day:
                place: int | None = pool[0]  # the best place left
            else:
                # the nearest place that still fits; the nearest alone may not (review of #127)
                nearest = sorted(pool, key=lambda p: (leg(day[-1], p), order.index(p)))
                place = next((p for p in nearest if load([*day, p]) <= rules.load_limit), None)
                if place is None:
                    break
            day.append(place)
            left.remove(place)
        days.append(day)

    for place in [p for p in left if p in planned_required]:  # never leave a required place out
        room = [day for day in days if len(day) < MAX_VISITS_PER_DAY]
        min(room, key=lambda day: load([*day, place])).append(place)  # least load after it
    return days
