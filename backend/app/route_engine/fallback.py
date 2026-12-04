"""Rotala's own route when no usable LLM answer comes (WBS-4.4 / WBS-5.3, Q-74).

Implements FR-26's "own ordering of the candidates": when neither LLM provider gives a usable
answer, the generation endpoint builds the visits of each day here and passes them to
`repair_route` like an LLM answer. The route has no explanations; the endpoint tells the traveler
so (`EXPLANATIONS_UNAVAILABLE`, Q-75).

- **Order:** the required places first (FR-23: every active required place is a candidate), then
  the candidates best first, as WBS-4.2 ranks them.
- **Days:** each day starts with the best place left and goes on to the nearest place left
  (nearest neighbor, legs chosen as in the timeline, FR-33), while the day's visits and travel
  stay within the pace's daily load (FR-36) and it has at most 13 visits (BR-04). Every later day
  keeps at least one place. While a required place is left, only required places are added.
- **Required places are never left out:** one that fits no day goes to the day with the least
  load that has room; the repair and the checks then report the overload (FR-39, FR-40).

Opening hours are not looked at here: the repair moves or replaces closed visits (FR-34, FR-39),
and the reordering orders each day (FR-38).
"""

from collections.abc import Sequence

from app.route_engine.reorder import day_travel_minutes
from app.route_engine.validate import PlaceData, TripRules
from app.schemas.route import MAX_DAYS

MAX_VISITS_PER_DAY = 13  # BR-04


def own_route(
    candidates: Sequence[int],
    data: PlaceData,
    rules: TripRules,
    day_count: int,
    *,
    required: set[int],
) -> list[list[int]]:
    """The visits of each day built from the candidates. Implements FR-26 (FR-23, BR-04, FR-36).

    `candidates` are best first; `data` must cover them and the required places. Raises
    ValueError for a day count outside 1 to 7 or fewer places than days (FR-22 gives no route
    then).
    """
    if not 1 <= day_count <= MAX_DAYS:
        raise ValueError(f"day_count must be 1 to {MAX_DAYS} (BR-04), got {day_count}")
    ranked = [p for p in candidates if p in required]
    ranked += sorted(required - set(candidates))
    ranked += candidates
    order = list(dict.fromkeys(ranked))
    if len(order) < day_count:
        raise ValueError(f"fewer places ({len(order)}) than days ({day_count}) (FR-22)")

    def load(day: list[int]) -> int:
        visits = sum(data.visit_minutes[p] for p in day)
        return visits + day_travel_minutes(day, data.travel, rules)

    def leg(a: int, b: int) -> int:
        return day_travel_minutes([a, b], data.travel, rules)

    left = list(order)
    days: list[list[int]] = []
    for index in range(day_count):
        later_days = day_count - index - 1
        day: list[int] = []
        while len(day) < MAX_VISITS_PER_DAY and len(left) > later_days:
            pool = [p for p in left if p in required] or left
            if not day:
                place = pool[0]  # the best place left
            else:
                place = min(pool, key=lambda p: (leg(day[-1], p), order.index(p)))
                if load([*day, place]) > rules.load_limit:
                    break
            day.append(place)
            left.remove(place)
        days.append(day)

    for place in [p for p in left if p in required]:  # never leave a required place out
        room = [day for day in days if len(day) < MAX_VISITS_PER_DAY]
        min(room, key=load).append(place)
    return days
