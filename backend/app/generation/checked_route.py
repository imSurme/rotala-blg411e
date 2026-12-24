"""The repair and FR-26 step of a generated or regenerated route (WBS-4.4 B2, #108).

One step for route generation (`POST /api/v1/routes`) and for WBS-6.2's text edits that
regenerate the route (#144 step 5, Q-82: more days and a category weight of 2 use Rotala's own
route with the kept places as required places when no usable LLM answer comes):

- **An LLM answer** (its visits per day) is reordered and repaired (`repair_route`, FR-38 to
  FR-40); the violations the repair cannot remove stay as warnings (FR-42).
- **No usable LLM answer:** Rotala builds its own route from the candidates (`own_route`, FR-26,
  Q-74) and repairs it the same way, so it passes the same checks. The route gets the route-level
  warning `EXPLANATIONS_UNAVAILABLE` (Q-75), which is stored with it. An LLM answer that still has
  a day ending after 48:00 after the repair (FR-36) is not a usable answer either (Q-87): its
  route is dropped and Rotala's own route is built and repaired instead, with the same deadline.
- **Time:** one `deadline` on one `clock` (the caller's `time.monotonic()` value, GENERATION_SECONDS
  after the request started) bounds the whole repair (BR-12, Q-77 (a)); after it the route is
  still checked once and returned with its warnings. Generation ends its LLM calls
  `REPAIR_SECONDS` earlier, so the repair has time left (Q-77).
- **LLM corrections (FR-39, BR-12):** `correct`, if given, may be asked at most twice for new
  visits when violations remain in the LLM's route. Only route generation gives it (CR-16);
  Rotala's own route is repaired without the LLM.
- **No route** is a typed result, never an exception: `DayDoesNotFit` when a day of Rotala's own
  route still ends after 48:00 after the repair (FR-36), `RequiredPlacesDoNotFit` when the
  required places are more than the days hold at 13 visits (BR-04). A trip request has at most
  10 required places (CR-19), so generation never gets the second one; WBS-6.2 turns it into a
  422 for edits.

Explanations are the caller's to attach (Q-78): this step works on place ids only. Required
places that cannot be scheduled at all (FR-41) are reported by the route engine (#52), not here.
"""

import time
from collections.abc import Callable, Sequence, Set
from dataclasses import dataclass

from app.route_engine.fallback import RequiredPlacesDoNotFitError, own_route
from app.route_engine.repair import Correct, Repair, repair_route
from app.route_engine.validate import PlaceData, TripRules
from app.route_engine.warning_codes import DAY_DOES_NOT_FIT, EXPLANATIONS_UNAVAILABLE
from app.schemas.route import Route, RouteWarning


@dataclass(frozen=True)
class RepairedRoute:
    """A checked route with its warnings; `own_ordering` when it is Rotala's own (FR-26)."""

    route: Route
    own_ordering: bool
    llm_calls: int  # how often the repair asked `correct`


@dataclass(frozen=True)
class DayDoesNotFit:
    """Days of Rotala's own route that still end after 48:00 after the repair (FR-36), so no
    route can be stored. The LLM's answer, if any, was tried first and did not fit either (Q-87).
    """

    days: list[int]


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
    fixed: Set[int] = frozenset(),
    deadline: float,
    clock: Callable[[], float] = time.monotonic,
    arrange: Callable[[list[list[int]]], list[list[int]]] | None = None,
    correct: Correct | None = None,
) -> RepairOutcome:
    """Repair the LLM's visits, or build and repair Rotala's own route without them.

    Implements FR-26, FR-38 to FR-40 and FR-42 (BR-04, BR-12; Q-74, Q-75, Q-77, Q-87).
    `visits_by_day` is the LLM's answer (place ids per day, `day_count` days) or None when no
    usable answer came; an answer with a day that still does not fit after the repair is replaced
    by Rotala's own route too (Q-87). `candidates` are best first and `data` covers them and the
    visits; `required` are the places the route must keep (for a trip request, the places the
    traveler chose, CR-19); `fixed` are the visits that stay on their day when a meal is late
    (FR-81). `deadline` is a `clock()` value and bounds both repairs. `arrange`, if given,
    changes Rotala's own route before its repair (a text edit puts additions on their named days,
    Q-91). Raises ValueError for an answer with another number of days than `day_count`.
    """
    if visits_by_day is not None and len(visits_by_day) != day_count:
        raise ValueError(f"the answer has {len(visits_by_day)} days, the trip {day_count}")

    def repaired(visits: Sequence[Sequence[int]], *, allow_llm: bool) -> Repair:
        return repair_route(
            visits,
            data,
            rules,
            required=required,
            candidates=candidates,
            fixed=fixed,
            correct=correct if allow_llm else None,
            deadline=deadline,
            clock=clock,
        )

    llm_calls = 0
    if visits_by_day is not None:
        repair = repaired(visits_by_day, allow_llm=True)
        if repair.validation.route is not None:
            return RepairedRoute(
                route=repair.validation.route, own_ordering=False, llm_calls=repair.llm_calls
            )
        llm_calls = repair.llm_calls  # a day still does not fit: not a usable answer (Q-87)

    try:
        own = own_route(candidates, data, rules, day_count, required=required)
    except RequiredPlacesDoNotFitError:
        return RequiredPlacesDoNotFit(
            required=sum(place in required for place in dict.fromkeys(candidates)),
            day_count=day_count,
        )
    repair = repaired(own if arrange is None else arrange(own), allow_llm=False)
    route = repair.validation.route
    if route is None:
        days = {w.day for w in repair.validation.warnings if w.code == DAY_DOES_NOT_FIT and w.day}
        return DayDoesNotFit(days=sorted(days))
    notice = RouteWarning(code=EXPLANATIONS_UNAVAILABLE)
    route = route.model_copy(update={"warnings": [*route.warnings, notice]})
    return RepairedRoute(route=route, own_ordering=True, llm_calls=llm_calls + repair.llm_calls)
