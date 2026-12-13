"""The repair and FR-26 step of a generated or regenerated route (WBS-4.4 B2, #108).

One step for route generation (`POST /api/v1/routes`) and for WBS-6.2's text edits that
regenerate the route (#144 step 5, Q-82: more days and a category weight of 2 use Rotala's own
route with the kept places as required places when no usable LLM answer comes):

- **An LLM answer** (its visits per day) is reordered and repaired (`repair_route`, FR-38 to
  FR-40); the violations the repair cannot remove stay as warnings (FR-42).
- **No usable LLM answer:** Rotala builds its own route from the candidates (`own_route`, FR-26,
  Q-74) and repairs it the same way, so it passes the same checks. The route gets the route-level
  warning `EXPLANATIONS_UNAVAILABLE` (Q-75), which is stored with it.
- **Time:** one `deadline` on one `clock` (the caller's `time.monotonic()` value, GENERATION_SECONDS
  after the request started) bounds the whole repair (BR-12, Q-77 (a)); after it the route is
  still checked once and returned with its warnings. No LLM corrections yet (`correct=None`,
  Q-77, a later PR C).
- **No route** is a typed result, never an exception: `DayDoesNotFit` when a day still ends after
  48:00 after the repair (FR-36), `RequiredPlacesDoNotFit` when the required places are more than
  the days hold at 13 visits (BR-04). A trip request has no required places, so generation never
  gets the second one; WBS-6.2 turns it into a 422 for edits.

Explanations are the caller's to attach (Q-78): this step works on place ids only. Required
places that cannot be scheduled at all (FR-41) are reported by the route engine (#52), not here.
"""

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from app.route_engine.fallback import RequiredPlacesDoNotFitError, own_route
from app.route_engine.repair import repair_route
from app.route_engine.validate import PlaceData, TripRules
from app.route_engine.warning_codes import DAY_DOES_NOT_FIT, EXPLANATIONS_UNAVAILABLE
from app.schemas.route import Route, RouteWarning


@dataclass(frozen=True)
class RepairedRoute:
    """A checked route with its warnings; `own_ordering` when it is Rotala's own (FR-26)."""

    route: Route
    own_ordering: bool
    llm_calls: int  # the repair's LLM corrections (none until PR C)


@dataclass(frozen=True)
class DayDoesNotFit:
    """Days that still end after 48:00 after the repair (FR-36), so no route can be stored."""

    days: list[int]
    own_ordering: bool


@dataclass(frozen=True)
class RequiredPlacesDoNotFit:
    """More required candidates than the days hold at 13 visits a day (BR-04)."""

    required: int
    day_count: int


RepairOutcome = RepairedRoute | DayDoesNotFit | RequiredPlacesDoNotFit


def repair_or_own_route(
    visits_by_day: Sequence[Sequence[int]] | None,
    data: PlaceData,
    rules: TripRules,
    *,
    day_count: int,
    candidates: Sequence[int],
    required: set[int],
    deadline: float,
    clock: Callable[[], float] = time.monotonic,
) -> RepairOutcome:
    """Repair the LLM's visits, or build and repair Rotala's own route without them.

    Implements FR-26, FR-38 to FR-40 and FR-42 (BR-04, BR-12; Q-74, Q-75, Q-77). `visits_by_day`
    is the LLM's answer (place ids per day, `day_count` days) or None when no usable answer came.
    `candidates` are best first and `data` covers them and the visits; `required` are the places
    the route must keep (empty for a trip request). `deadline` is a `clock()` value. Raises
    ValueError for an answer with another number of days than `day_count`.
    """
    own_ordering = visits_by_day is None
    if visits_by_day is None:
        try:
            visits_by_day = own_route(candidates, data, rules, day_count, required=required)
        except RequiredPlacesDoNotFitError:
            return RequiredPlacesDoNotFit(
                required=sum(place in required for place in dict.fromkeys(candidates)),
                day_count=day_count,
            )
    elif len(visits_by_day) != day_count:
        raise ValueError(f"the answer has {len(visits_by_day)} days, the trip {day_count}")

    repair = repair_route(
        visits_by_day,
        data,
        rules,
        required=required,
        candidates=candidates,
        correct=None,
        deadline=deadline,
        clock=clock,
    )
    route = repair.validation.route
    if route is None:
        days = {w.day for w in repair.validation.warnings if w.code == DAY_DOES_NOT_FIT and w.day}
        return DayDoesNotFit(days=sorted(days), own_ordering=own_ordering)
    if own_ordering:
        notice = RouteWarning(code=EXPLANATIONS_UNAVAILABLE)
        route = route.model_copy(update={"warnings": [*route.warnings, notice]})
    return RepairedRoute(route=route, own_ordering=own_ordering, llm_calls=repair.llm_calls)
