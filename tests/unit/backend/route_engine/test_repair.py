"""WBS-5.3c: repairing a generated or text-edited route (FR-39, FR-40; no database).

The repair moves visits (within or between days), replaces a visit that is not required with an
unused candidate, or removes such a visit; it may ask the LLM for a correction, at most twice
(BR-12). Required places are never replaced or removed. The route kept is the best one found by
FR-40's order of goals.
"""

import math
from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from itertools import count
from typing import Any

import pytest

from app.route_engine import reorder as reorder_module
from app.route_engine import repair as repair_module
from app.route_engine.costs import DayPlanCosts, FeeRow, PlaceFees
from app.route_engine.distance import TravelEstimate
from app.route_engine.hours import OpeningInterval, PlaceHours
from app.route_engine.repair import Repair
from app.route_engine.timeline import TravelTimes
from app.route_engine.validate import PlaceData, TripRules
from app.route_engine.warning_codes import (
    BUDGET_BELOW_ESTIMATES,
    BUDGET_EXCEEDED,
    DAY_OVERLOADED,
    DAY_WINDOW_EXCEEDED,
    MEAL_OUTSIDE_WINDOW,
    PLACE_CLOSED,
)
from app.schemas.route import RouteWarning

SATURDAY = date(2026, 12, 26)  # day 1; day 2 is a Sunday
PLAN = DayPlanCosts(Decimal("800.00"), Decimal("1200.00"), Decimal("500.00"))  # 2500 per day

OPEN = PlaceHours("osm", "park", tuple(OpeningInterval(d, 0, 1440) for d in range(7)))
SUNDAY_ONLY = PlaceHours("verified", "museum", (OpeningInterval(6, 0, 1440),))
MONDAY_ONLY = PlaceHours("verified", "museum", (OpeningInterval(0, 0, 1440),))


def repair_route(*args: Any, deadline: float = math.inf, **kwargs: Any) -> Repair:
    """The repair with no time limit unless a test gives one; the caller's deadline is required
    (Q-77)."""
    return repair_module.repair_route(*args, deadline=deadline, **kwargs)


def leg(minutes: int) -> TravelEstimate:
    return TravelEstimate(minutes * 60, minutes * 80, "ors")


def fee(amount: str) -> PlaceFees:
    return PlaceFees((FeeRow("standard", Decimal(amount), "TRY"),), None)


def data(
    ids: Sequence[int],
    *,
    hours: dict[int, PlaceHours] | None = None,
    fees: dict[int, PlaceFees] | None = None,
    minutes: dict[int, int] | None = None,
    leg_minutes: int = 10,
) -> PlaceData:
    legs = {(a, b): leg(0 if a == b else leg_minutes) for a in ids for b in ids}
    return PlaceData(
        hours={p: (hours or {}).get(p, OPEN) for p in ids},
        fees={p: (fees or {}).get(p, fee("0.00")) for p in ids},
        visit_minutes={p: (minutes or {}).get(p, 60) for p in ids},
        travel=TravelTimes(walking=legs, driving=legs),
    )


def rules(budget: str = "100000.00", load_limit: int = 420) -> TripRules:
    return TripRules(
        start_date=SATURDAY,
        visitor_type="foreign",
        budget_try=Decimal(budget),
        plan=PLAN,
        eur_try_rate=Decimal("40.00"),
        load_limit=load_limit,
    )


def codes(result: Repair) -> set[str]:
    return {w.code for w in result.validation.warnings}


def places(result: Repair) -> list[int]:
    return sorted(p for day in result.visits_by_day for p in day)


# --- no violation ------------------------------------------------------------------------------


def test_a_route_without_violations_is_only_reordered() -> None:
    def never(visits: list[list[int]], warnings: list[RouteWarning], seconds_left: float) -> None:
        raise AssertionError("the LLM is asked only when a violation remains")

    result = repair_route(
        [[1, 2, 3]], data([1, 2, 3, 4]), rules(), required=set(), candidates=[4], correct=never
    )

    assert result.validation.violations == 0
    assert places(result) == [1, 2, 3]
    assert result.llm_calls == 0


def test_the_days_are_reordered_to_shorten_travel() -> None:
    """FR-38 comes first: places at 0, 10 and 1 minutes on a line; 1-3-2 travels 10, 1-2-3 19."""
    at = {1: 0, 2: 10, 3: 1}
    legs = {(a, b): leg(abs(x - y)) for a, x in at.items() for b, y in at.items()}
    d = PlaceData(
        hours=dict.fromkeys(at, OPEN),
        fees=dict.fromkeys(at, fee("0.00")),
        visit_minutes=dict.fromkeys(at, 60),
        travel=TravelTimes(walking=legs, driving=legs),
    )

    result = repair_route([[1, 2, 3]], d, rules(), required=set(), candidates=[])

    assert result.validation.route is not None
    assert result.validation.route.total_travel_minutes == 10


# --- FR-34: closed visits ----------------------------------------------------------------------


def test_a_visit_closed_on_its_day_moves_to_a_day_it_is_open() -> None:
    """@SC-01 "No place is planned on a day it is closed": place 9 opens on Sundays only."""
    d = data([1, 2, 9], hours={9: SUNDAY_ONLY})

    result = repair_route([[1, 9], [2]], d, rules(), required=set(), candidates=[])

    assert PLACE_CLOSED not in codes(result)
    assert 9 in result.visits_by_day[1]
    assert places(result) == [1, 2, 9]


def test_a_required_place_is_moved_but_never_replaced_or_removed() -> None:
    d = data([1, 2, 9, 5], hours={9: SUNDAY_ONLY})

    result = repair_route([[1, 9], [2]], d, rules(), required={9}, candidates=[5])

    assert 9 in result.visits_by_day[1]
    assert result.validation.violations == 0


def test_a_visit_closed_on_every_trip_day_is_replaced_by_a_candidate() -> None:
    """FR-39: replacing comes before removing."""
    d = data([1, 9, 5], hours={9: MONDAY_ONLY})

    result = repair_route([[1, 9]], d, rules(), required=set(), candidates=[5])

    assert places(result) == [1, 5]
    assert result.validation.violations == 0


def test_a_candidate_that_does_not_pass_the_checks_is_not_used() -> None:
    d = data([1, 9, 5, 6], hours={9: MONDAY_ONLY, 5: MONDAY_ONLY})

    result = repair_route([[1, 9]], d, rules(), required=set(), candidates=[5, 6])

    assert places(result) == [1, 6]


def test_without_a_candidate_the_closed_visit_is_removed() -> None:
    d = data([1, 9], hours={9: MONDAY_ONLY})

    result = repair_route([[1, 9]], d, rules(), required=set(), candidates=[])

    assert places(result) == [1]
    assert result.validation.violations == 0


def test_a_day_keeps_at_least_one_visit() -> None:
    """BR-04: a lone closed visit is replaced if it can be, never removed."""
    d = data([9], hours={9: MONDAY_ONLY})

    result = repair_route([[9]], d, rules(), required=set(), candidates=[])

    assert result.visits_by_day == [[9]]
    assert PLACE_CLOSED in codes(result)


def test_a_required_place_closed_on_every_trip_day_keeps_its_warning() -> None:
    """FR-40: the violation cannot be repaired, so the route keeps it with its warning."""
    d = data([1, 9, 5], hours={9: MONDAY_ONLY})

    result = repair_route([[1, 9]], d, rules(), required={9}, candidates=[5])

    assert 9 in result.visits_by_day[0]
    assert PLACE_CLOSED in codes(result)


def test_a_visit_is_moved_inside_its_day_to_an_open_time() -> None:
    """Place 9 is open 09:00-10:00 only; after place 1 it would arrive at 10:10."""
    early = PlaceHours("verified", "museum", tuple(OpeningInterval(w, 540, 600) for w in range(7)))
    d = data([1, 9], hours={9: early})

    result = repair_route([[1, 9]], d, rules(), required={9}, candidates=[])

    assert result.visits_by_day == [[9, 1]]
    assert result.validation.violations == 0


# --- FR-35: budget ----------------------------------------------------------------------------


def test_a_paid_visit_over_budget_is_replaced_by_a_free_candidate() -> None:
    """@SC-05 "A route over budget is repaired with free places": 2500 + 300 > 2600."""
    d = data([1, 2, 3], fees={2: fee("300.00")})

    result = repair_route([[1, 2]], d, rules(budget="2600.00"), required=set(), candidates=[3])

    assert places(result) == [1, 3]
    assert BUDGET_EXCEEDED not in codes(result)
    assert result.validation.total_try is not None
    assert result.validation.total_try <= Decimal("2600.00")


def test_several_paid_visits_are_replaced_when_one_is_not_enough() -> None:
    """2500 + 300 + 300 = 3100 > 2700: both paid visits must go."""
    d = data([1, 2, 3, 4, 5], fees={1: fee("300.00"), 2: fee("300.00")})

    result = repair_route(
        [[1, 2, 3]], d, rules(budget="2700.00"), required=set(), candidates=[4, 5]
    )

    assert places(result) == [3, 4, 5]
    assert BUDGET_EXCEEDED not in codes(result)


def test_a_required_paid_place_is_kept_over_budget() -> None:
    d = data([1, 2, 3], fees={2: fee("300.00")})

    result = repair_route([[1, 2]], d, rules(budget="2600.00"), required={2}, candidates=[3])

    assert places(result) == [1, 2]
    assert BUDGET_EXCEEDED in codes(result)


def test_a_budget_below_the_estimates_keeps_the_visits_and_warns() -> None:
    """@SC-05 "A budget that cannot be met gives a warning" (FR-40): no fee change helps, so the
    paid visits are not swapped for nothing.
    """
    d = data([1, 2, 3, 4], fees={1: fee("300.00"), 2: fee("300.00")})

    result = repair_route([[1, 2]], d, rules(budget="2000.00"), required=set(), candidates=[3, 4])

    assert places(result) == [1, 2]
    assert {BUDGET_BELOW_ESTIMATES, BUDGET_EXCEEDED} <= codes(result)
    assert result.validation.route is not None
    assert [s.label for s in result.validation.route.days[0].stops if s.kind == "meal"] == [
        "Lunch",
        "Dinner",
    ]


def test_a_replacement_that_only_saves_travel_is_kept_when_the_budget_cannot_be_met() -> None:
    """FR-40's last goal (review of #95): the budget is below the meal and transport estimates,
    so no fee change ends BUDGET_EXCEEDED. Replacing the paid place 2 (20 minutes away) with the
    free place 3 (1 minute away) leaves the same violations and cuts the travel."""
    at = {1: 0, 2: 20, 3: 1}
    legs = {(a, b): leg(abs(x - y)) for a, x in at.items() for b, y in at.items()}
    d = PlaceData(
        hours=dict.fromkeys(at, OPEN),
        fees={1: fee("0.00"), 2: fee("300.00"), 3: fee("0.00")},
        visit_minutes=dict.fromkeys(at, 60),
        travel=TravelTimes(walking=legs, driving=legs),
    )

    result = repair_route([[1, 2]], d, rules(budget="2000.00"), required=set(), candidates=[3])

    assert places(result) == [1, 3]
    assert result.validation.route is not None
    assert result.validation.route.total_travel_minutes == 1


def test_a_visit_is_not_removed_only_to_save_travel() -> None:
    """The budget cannot be met and removing place 2 would save 10 minutes, but a removal is
    taken only when it ends a violation."""
    d = data([1, 2], fees={2: fee("300.00")})

    result = repair_route([[1, 2]], d, rules(budget="2000.00"), required=set(), candidates=[])

    assert places(result) == [1, 2]


# --- FR-36: daily load and day window ----------------------------------------------------------


def test_an_overloaded_day_gives_a_visit_to_another_day() -> None:
    """Day 1: 4 visits of 90 minutes and 3 legs of 10 = 390 > 300; day 2 has room."""
    ids = [1, 2, 3, 4, 5]
    d = data(ids, minutes={1: 90, 2: 90, 3: 90, 4: 90})

    result = repair_route(
        [[1, 2, 3, 4], [5]], d, rules(load_limit=300), required=set(), candidates=[]
    )

    assert DAY_OVERLOADED not in codes(result)
    assert places(result) == ids


def test_no_visit_is_moved_to_a_day_that_has_13() -> None:
    """BR-04: day 2 is full (13 short visits), so day 1's overload is repaired on day 1."""
    full = list(range(10, 23))
    ids = [1, 2, 3, 4, *full]
    d = data(ids, minutes={1: 90, 2: 90, 3: 90, 4: 90, **dict.fromkeys(full, 5)}, leg_minutes=1)

    result = repair_route(
        [[1, 2, 3, 4], full], d, rules(load_limit=300), required=set(full), candidates=[]
    )

    assert result.visits_by_day[1] == full
    assert DAY_OVERLOADED not in codes(result)


def test_an_overloaded_day_gets_a_shorter_candidate() -> None:
    """@SC-01 "No day is planned beyond the daily load of the pace": 3 x 100 + 2 x 10 = 320 > 300;
    with the 60-minute candidate it is 280.
    """
    d = data([1, 2, 3, 4], minutes={1: 100, 2: 100, 3: 100, 4: 60})

    result = repair_route([[1, 2, 3]], d, rules(load_limit=300), required=set(), candidates=[4])

    assert DAY_OVERLOADED not in codes(result)
    assert len(places(result)) == 3
    assert 4 in places(result)


def test_a_day_past_the_day_window_gets_shorter_candidates_step_by_step() -> None:
    """09:00 + 5 visits of 140 minutes, 4 legs and 2 meals ends at 23:20, 80 minutes late. One
    100-minute candidate saves 40, so two are needed; replacing comes before removing a visit,
    which would also do it in one step.
    """
    ids = [1, 2, 3, 4, 5, 6, 7]
    d = data(ids, minutes={**dict.fromkeys([1, 2, 3, 4, 5], 140), 6: 100, 7: 100})

    result = repair_route(
        [[1, 2, 3, 4, 5]], d, rules(load_limit=2000), required=set(), candidates=[6, 7]
    )

    assert DAY_WINDOW_EXCEEDED not in codes(result)
    assert len(places(result)) == 5
    assert {6, 7} <= set(places(result))


def test_a_shorter_candidate_that_breaks_the_budget_is_not_used() -> None:
    """3 x 100 + 2 x 10 = 320 > 300; the 60-minute candidate 4 costs 500 and the budget is 2600,
    so it would trade the overload for BUDGET_EXCEEDED. Removing a visit is taken instead.
    """
    d = data([1, 2, 3, 4], minutes={1: 100, 2: 100, 3: 100, 4: 60}, fees={4: fee("500.00")})

    result = repair_route(
        [[1, 2, 3]], d, rules(budget="2600.00", load_limit=300), required=set(), candidates=[4]
    )

    assert 4 not in places(result)
    assert len(places(result)) == 2
    assert result.validation.violations == 0


def test_step_by_step_a_candidate_that_breaks_the_budget_is_not_used() -> None:
    """3 x 100 + 2 x 10 = 320 > 300. Candidate 4 (60 minutes) would end the overload at once but
    costs 500 and breaks the 2600 budget; the free 90-minute candidates 5 and 6 end it in two
    steps (310, then 300), so all three visits stay.
    """
    d = data(
        [1, 2, 3, 4, 5, 6],
        minutes={1: 100, 2: 100, 3: 100, 4: 60, 5: 90, 6: 90},
        fees={4: fee("500.00")},
    )

    result = repair_route(
        [[1, 2, 3]],
        d,
        rules(budget="2600.00", load_limit=300),
        required=set(),
        candidates=[4, 5, 6],
    )

    assert len(places(result)) == 3
    assert {5, 6} <= set(places(result))
    assert result.validation.violations == 0


def test_a_day_that_does_not_fit_becomes_a_route() -> None:
    """Day 1 of four 600-minute visits ends after 48:00; a route with warnings is better."""
    ids = [1, 2, 3, 4, 5]
    d = data(ids, minutes={1: 600, 2: 600, 3: 600, 4: 600})

    result = repair_route([[1, 2, 3, 4], [5]], d, rules(), required=set(), candidates=[])

    assert result.validation.route is not None


# --- LLM corrections (FR-39, BR-12) and FR-40's order of goals ----------------------------------

# Two full days of 13 required visits (BR-04): place 1 on Saturday opens on Sundays only, place 14
# on Sunday on Saturdays only. Neither can move to the other day, which is full, and required
# places are never replaced or removed, so the repair alone keeps two closed visits; swapping the
# two places fixes both.
SATURDAY_ONLY = PlaceHours("verified", "museum", (OpeningInterval(5, 0, 1440),))
FULL = [list(range(1, 14)), list(range(14, 27))]
ALL = set(range(1, 27))
SWAPPED = [[14, *range(2, 14)], [1, *range(15, 27)]]


def stuck() -> PlaceData:
    return data(
        sorted(ALL),
        hours={1: SUNDAY_ONLY, 14: SATURDAY_ONLY},
        minutes=dict.fromkeys(ALL, 10),
        leg_minutes=0,
    )


def test_without_the_llm_the_stuck_route_keeps_its_violations() -> None:
    result = repair_route(FULL, stuck(), rules(), required=ALL, candidates=[])

    assert result.validation.violations == 2
    assert result.llm_calls == 0


def test_a_better_llm_correction_is_kept() -> None:
    asked: list[tuple[list[list[int]], set[str]]] = []

    def correct(
        visits: list[list[int]], warnings: list[RouteWarning], seconds_left: float
    ) -> list[list[int]]:
        asked.append((visits, {w.code for w in warnings}))
        return SWAPPED

    result = repair_route(FULL, stuck(), rules(), required=ALL, candidates=[], correct=correct)

    assert result.validation.violations == 0
    assert 14 in result.visits_by_day[0]
    assert 1 in result.visits_by_day[1]
    assert result.llm_calls == 1
    assert asked[0][1] == {PLACE_CLOSED}


def test_the_llm_is_asked_at_most_twice_and_bad_answers_are_ignored() -> None:
    """BR-12: an unknown place and a repeated place are not usable; no third call."""
    answers = iter([[[99, *range(2, 14)], SWAPPED[1]], [[14, 14, *range(3, 14)], SWAPPED[1]]])

    def correct(
        visits: list[list[int]], warnings: list[RouteWarning], seconds_left: float
    ) -> list[list[int]]:
        return next(answers)

    result = repair_route(FULL, stuck(), rules(), required=ALL, candidates=[], correct=correct)

    assert result.llm_calls == 2
    assert result.validation.violations == 2
    assert places(result) == sorted(ALL)


def test_an_answer_with_another_number_of_days_is_ignored() -> None:
    """BR-04, FR-25: three days for a 2-day trip, each of 1-13 visits and with no closed visit, so
    only the number of days makes it unusable (review of #95)."""
    three_days = [[14, *range(2, 8)], [1, *range(8, 14)], list(range(15, 27))]

    def correct(
        visits: list[list[int]], warnings: list[RouteWarning], seconds_left: float
    ) -> list[list[int]]:
        return three_days

    result = repair_route(FULL, stuck(), rules(), required=ALL, candidates=[], correct=correct)

    assert result.llm_calls == 2
    assert result.validation.violations == 2
    assert len(result.visits_by_day) == 2


def test_an_answer_with_an_empty_day_or_no_answer_is_ignored() -> None:
    """BR-04: every day has at least one visit."""
    answers = iter([[SWAPPED[0], []], None])

    def correct(
        visits: list[list[int]], warnings: list[RouteWarning], seconds_left: float
    ) -> list[list[int]] | None:
        return next(answers)

    result = repair_route(FULL, stuck(), rules(), required=ALL, candidates=[], correct=correct)

    assert result.llm_calls == 2
    assert result.validation.violations == 2


def test_an_answer_that_gives_no_route_never_beats_one_that_does() -> None:
    """FR-40 (review of #95): required places count only when the route can be built. The route
    has two of the four required places, and place 3 (1,600 minutes) is closed on both days. The
    answer has all four, but 2,400 minutes of visits on day 1 end after 48:00, and no move helps:
    any of them on day 2 ends after 48:00 there (`DAY_DOES_NOT_FIT`)."""
    d = data([1, 2, 3, 4], hours={3: MONDAY_ONLY}, minutes={1: 800, 2: 800, 3: 1600, 4: 800})

    def correct(
        visits: list[list[int]], warnings: list[RouteWarning], seconds_left: float
    ) -> list[list[int]]:
        return [[1, 2, 4], [3]]

    result = repair_route(
        [[1], [3]], d, rules(), required={1, 2, 3, 4}, candidates=[2, 4], correct=correct
    )

    assert result.validation.route is not None
    assert result.visits_by_day == [[1], [3]]
    assert result.llm_calls == 2


def test_a_correction_that_comes_after_the_deadline_is_not_used() -> None:
    """BR-12 (review of #95): the answer is better, but it comes back after the deadline. The
    callback is told how many seconds are left."""
    now = [0.0]
    asked: list[float] = []

    def clock() -> float:
        return now[0]

    def correct(
        visits: list[list[int]], warnings: list[RouteWarning], seconds_left: float
    ) -> list[list[int]]:
        asked.append(seconds_left)
        now[0] = 31.0  # the LLM answers after the deadline
        return SWAPPED

    result = repair_route(
        FULL,
        stuck(),
        rules(),
        required=ALL,
        candidates=[],
        correct=correct,
        deadline=30.0,
        clock=clock,
    )

    assert asked == [30.0]
    assert result.llm_calls == 1
    assert result.validation.violations == 2
    assert result.visits_by_day == FULL


def test_a_route_with_more_required_places_beats_one_with_fewer_violations() -> None:
    """FR-40: most required places first, then fewest violations."""

    def correct(
        visits: list[list[int]], warnings: list[RouteWarning], seconds_left: float
    ) -> list[list[int]]:
        return [list(range(2, 14)), list(range(15, 27))]  # no violation, 1 and 14 gone

    result = repair_route(FULL, stuck(), rules(), required=ALL, candidates=[], correct=correct)

    assert places(result) == sorted(ALL)
    assert result.validation.violations == 2


def test_after_the_deadline_nothing_is_repaired_and_the_llm_is_not_asked() -> None:
    """BR-12: after the caller's deadline Rotala keeps its own ordering (Q-77)."""

    def correct(
        visits: list[list[int]], warnings: list[RouteWarning], seconds_left: float
    ) -> list[list[int]]:
        raise AssertionError("no LLM call after the deadline")

    d = data([1, 9, 5], hours={9: MONDAY_ONLY})

    result = repair_route(
        [[1, 9]],
        d,
        rules(),
        required=set(),
        candidates=[5],
        correct=correct,
        deadline=0.0,
        clock=lambda: 1.0,
    )

    assert places(result) == [1, 9]
    assert result.llm_calls == 0


@pytest.mark.parametrize("checks", range(1, 16))
def test_the_search_stops_whenever_the_time_runs_out_and_keeps_the_best_so_far(
    checks: int,
) -> None:
    """R-04: the clock passes the deadline after `checks` readings, at any point of the search."""
    ticks = count()

    def correct(
        visits: list[list[int]], warnings: list[RouteWarning], seconds_left: float
    ) -> list[list[int]]:
        raise AssertionError("no LLM call after the deadline")

    d = data([1, 2, 9, 5], hours={9: MONDAY_ONLY})

    result = repair_route(
        [[1, 9, 2]],
        d,
        rules(),
        required=set(),
        candidates=[5],
        correct=correct,
        deadline=float(checks),
        clock=lambda: float(next(ticks)),
    )

    assert places(result) in ([1, 2, 9], [1, 2, 5])
    assert result.llm_calls == 0


def test_the_caller_must_give_the_deadline() -> None:
    """Q-77 (a): the LLM calls and the whole repair end at the caller's deadline; there is no
    default of the repair's own."""
    d = data([1, 9, 5], hours={9: MONDAY_ONLY})

    with pytest.raises(TypeError, match="deadline"):
        repair_module.repair_route([[1, 9]], d, rules(), required=set(), candidates=[5])  # type: ignore[call-arg]


def test_the_repaired_route_uses_each_place_once_and_only_known_places() -> None:
    """BR-04: candidates replace visits; a place never appears twice."""
    ids = [1, 2, 3, 4, 5, 6]
    d = data(ids, hours={2: MONDAY_ONLY, 3: MONDAY_ONLY}, fees={4: fee("900.00")})

    result = repair_route(
        [[1, 2], [3, 4]], d, rules(budget="5300.00"), required=set(), candidates=[5, 6]
    )

    found = places(result)
    assert len(found) == len(set(found))
    assert set(found) <= set(ids)
    assert all(day for day in result.visits_by_day)


# --- the deadline at every point of the search (BR-12, R-04; second review of #95) -------------


class LateClock:
    """Reads 0 for the first `early` readings and 100 afterwards; `peek` reads without counting."""

    def __init__(self, early: int) -> None:
        self.early = early
        self.reads = 0

    def __call__(self) -> float:
        self.reads += 1
        return self.peek()

    def peek(self) -> float:
        return 0.0 if self.reads <= self.early else 100.0


@pytest.mark.parametrize("early", range(1, 60))
def test_the_llm_is_never_asked_with_no_time_left(early: int) -> None:
    """The seconds left are read once, right before the call, and a call with none is skipped."""
    clock = LateClock(early)
    asked: list[float] = []

    def correct(
        visits: list[list[int]], warnings: list[RouteWarning], seconds_left: float
    ) -> list[list[int]]:
        asked.append(seconds_left)
        return SWAPPED

    repair_route(
        FULL, stuck(), rules(), required=ALL, candidates=[], correct=correct,
        deadline=50.0, clock=clock,
    )  # fmt: skip

    assert all(seconds > 0 for seconds in asked)


@pytest.mark.parametrize("early", range(1, 120))
def test_no_route_is_checked_after_the_deadline_but_the_first(
    early: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only the given route is always checked; after the deadline no other check and no day's
    reordering starts. Each check and each day's reordering takes time (second review of #95),
    and the route has two days, so a reordering that runs out during day 1 must not start day 2."""
    clock = LateClock(early)
    started: list[float] = []
    original = repair_module.validate_route

    def counting(*args: object, **kwargs: object) -> object:
        started.append(clock.peek())
        clock.reads += 1  # a check takes time
        return original(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(repair_module, "validate_route", counting)
    reorder_one_day = reorder_module.reorder_day
    reordered: list[float] = []

    def timed_day(*args: object, **kwargs: object) -> object:
        reordered.append(clock.peek())
        clock.reads += 1  # reordering a day takes time
        return reorder_one_day(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(reorder_module, "reorder_day", timed_day)
    monkeypatch.setattr(repair_module, "reorder_day", timed_day, raising=False)
    d = data([1, 2, 3, 4, 9, 5, 6], hours={9: MONDAY_ONLY})

    repair_route(
        [[1, 9], [2, 3, 4]], d, rules(), required=set(), candidates=[5, 6], deadline=50.0,
        clock=clock,
    )  # fmt: skip

    assert all(time < 50.0 for time in started[1:])
    assert all(time < 50.0 for time in reordered)  # no day's reordering starts after it either


@pytest.mark.parametrize("early", range(1, 60))
def test_a_shorter_route_checked_before_the_deadline_is_not_lost(
    early: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """FR-40 at the cutoff (second review of #95): the budget cannot be met, and replacing the
    paid place 2 (20 minutes away) with the free place 3 (1 minute away) keeps the violations and
    cuts the travel. Once that route is checked, the result never travels longer, wherever the
    deadline falls. A route with a visit removed does not count: a visit is never removed only
    to save travel."""
    clock = LateClock(early)
    checked: list[tuple[int, int, int]] = []  # (visits, violations, travel) of each built route
    original = repair_module.validate_route

    def recording(*args: object, **kwargs: object) -> object:
        result = original(*args, **kwargs)  # type: ignore[arg-type]
        clock.reads += 1  # a check takes time
        if result.route is not None:
            visits = sum(s.kind == "visit" for day in result.route.days for s in day.stops)
            checked.append((visits, result.violations, result.route.total_travel_minutes))
        return result

    monkeypatch.setattr(repair_module, "validate_route", recording)
    at = {1: 0, 2: 20, 3: 1}
    legs = {(a, b): leg(abs(x - y)) for a, x in at.items() for b, y in at.items()}
    d = PlaceData(
        hours=dict.fromkeys(at, OPEN),
        fees={1: fee("0.00"), 2: fee("300.00"), 3: fee("0.00")},
        visit_minutes=dict.fromkeys(at, 60),
        travel=TravelTimes(walking=legs, driving=legs),
    )

    result = repair_route(
        [[1, 2]], d, rules(budget="2000.00"), required=set(), candidates=[3], deadline=50.0,
        clock=clock,
    )  # fmt: skip

    assert result.validation.route is not None
    assert len(places(result)) == 2  # never shorter because a visit was removed
    shortest = min(
        (travel for visits, violations, travel in checked
         if visits == 2 and violations == result.validation.violations),
        default=None,
    )  # fmt: skip
    if shortest is not None:
        assert result.validation.route.total_travel_minutes <= shortest


@pytest.mark.parametrize("early", range(1, 120))
def test_a_budget_repair_found_before_the_deadline_is_kept(
    early: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two paid visits must both be replaced (2,500 + 600 > 2,700). Once a checked route without
    BUDGET_EXCEEDED is found, the result has none, wherever the deadline falls."""
    clock = LateClock(early)
    found: list[bool] = []
    original = repair_module.validate_route

    def recording(*args: object, **kwargs: object) -> object:
        result = original(*args, **kwargs)  # type: ignore[arg-type]
        clock.reads += 1  # a check takes time
        found.append(
            result.route is not None and BUDGET_EXCEEDED not in {w.code for w in result.warnings}
        )
        return result

    monkeypatch.setattr(repair_module, "validate_route", recording)
    d = data([1, 2, 3, 4, 5], fees={1: fee("300.00"), 2: fee("300.00")})

    result = repair_route(
        [[1, 2, 3]], d, rules(budget="2700.00"), required=set(), candidates=[4, 5],
        deadline=50.0, clock=clock,
    )  # fmt: skip

    if any(found):
        assert BUDGET_EXCEEDED not in codes(result)


# --- the best checked route (FR-38, FR-40; last review of #95) ---------------------------------


def data_with_legs(
    legs: dict[tuple[int, int], int],
    *,
    hours: dict[int, PlaceHours] | None = None,
    fees: dict[int, PlaceFees] | None = None,
) -> PlaceData:
    """Places with the given minutes between each pair, on foot and by car; the same both ways
    unless the other way is given too."""
    ids = sorted({p for pair in legs for p in pair})
    both = {(a, a): leg(0) for a in ids}
    for (a, b), minutes in legs.items():
        both[(a, b)] = leg(minutes)
        both.setdefault((b, a), leg(minutes))
    return PlaceData(
        hours={p: (hours or {}).get(p, OPEN) for p in ids},
        fees={p: (fees or {}).get(p, fee("0.00")) for p in ids},
        visit_minutes=dict.fromkeys(ids, 60),
        travel=TravelTimes(walking=both, driving=both),
    )


def travel_minutes(result: Repair) -> int:
    assert result.validation.route is not None
    return result.validation.route.total_travel_minutes


def test_a_kept_route_whose_step_was_not_taken_is_reordered_too() -> None:
    """FR-38: replacing the paid place 3 with 5 ends no violation, so the step is not taken, but
    it is the shortest route checked (1-2-5, 20 minutes). It is reordered like every other route:
    1-5-2 takes 19 minutes, with the same violations."""
    sunday_morning = PlaceHours("osm", "park", (OpeningInterval(6, 540, 600),))
    legs = {
        (1, 2): 15, (1, 3): 16, (1, 4): 30, (1, 5): 14, (2, 3): 14,
        (2, 4): 12, (2, 5): 5, (3, 4): 30, (3, 5): 30, (4, 5): 30,
    }  # fmt: skip
    d = data_with_legs(legs, hours={2: sunday_morning, 4: sunday_morning}, fees={3: fee("300.00")})

    result = repair_route(
        [[1, 2, 3], [4]], d, rules(budget="4000.00"), required={2, 4}, candidates=[5]
    )

    assert result.visits_by_day == [[1, 5, 2], [4]]
    assert travel_minutes(result) == 19


def test_a_route_checked_while_replacing_step_by_step_counts() -> None:
    """FR-40: the budget (2,000) is below the meals and transport, so no replacement meets it, and
    one replacement alone makes the day longer. Replacing both paid places, 10 minutes apart, with
    3 and 4, one minute apart, keeps the visits and the violations and cuts the travel."""
    far = dict.fromkeys([(1, 3), (1, 4), (2, 3), (2, 4)], 60)
    d = data_with_legs({(1, 2): 10, (3, 4): 1, **far}, fees={1: fee("300.00"), 2: fee("300.00")})

    result = repair_route([[1, 2]], d, rules(budget="2000.00"), required=set(), candidates=[3, 4])

    assert places(result) == [3, 4]
    assert travel_minutes(result) == 1


def test_a_route_checked_while_removing_step_by_step_does_not_count() -> None:
    """The same budget with no candidate: removing a paid visit shortens the day, but ends no
    violation, so no visit is lost."""
    d = data([1, 2, 3], fees={1: fee("300.00"), 2: fee("300.00"), 3: fee("300.00")})

    result = repair_route([[1, 2, 3]], d, rules(budget="2000.00"), required=set(), candidates=[])

    assert places(result) == [1, 2, 3]


def one_way() -> PlaceData:
    """1-2 takes 10 minutes; 1-3 takes 15, but 3-1 only 5; 1-4 takes 20. Place 2 costs 300 TL."""
    far = dict.fromkeys([(2, 3), (2, 4), (3, 4)], 60)
    return data_with_legs(
        {(1, 2): 10, (1, 3): 15, (3, 1): 5, (1, 4): 20, **far}, fees={2: fee("300.00")}
    )


def test_the_kept_route_is_compared_after_its_reordering() -> None:
    """FR-38, FR-40: the budget cannot be met. Replacing 2 with 3 gives 1-3 (15 minutes, longer
    than 1-2), but reordered it is 3-1, which takes only 5."""
    result = repair_route(
        [[1, 2]], one_way(), rules(budget="2000.00"), required=set(), candidates=[3, 4]
    )

    assert result.visits_by_day == [[3, 1]]
    assert travel_minutes(result) == 5


def test_a_kept_route_is_not_reordered_again_after_a_correction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """BR-12: the repair of an LLM correction spends no time on the routes checked before it."""
    asked: list[bool] = []
    again: list[list[int]] = []
    original = repair_module.reorder_day

    def recording(visits: list[int], *args: object, **kwargs: object) -> list[int]:
        if asked:
            again.append(list(visits))
        return original(visits, *args, **kwargs)  # type: ignore[arg-type]

    def correct(
        visits: list[list[int]], warnings: list[RouteWarning], seconds_left: float
    ) -> list[list[int]]:
        asked.append(True)
        return [[1, 4]]

    monkeypatch.setattr(repair_module, "reorder_day", recording)

    result = repair_route(
        [[1, 2]], one_way(), rules(budget="2000.00"), required=set(), candidates=[3, 4],
        correct=correct,
    )  # fmt: skip

    assert result.llm_calls == 2
    assert again
    assert all(set(visits) == {1, 4} for visits in again)
    assert result.visits_by_day == [[3, 1]]


# --- CR-12 (#185): meal breaks outside their windows ------------------------------------------

# Sunday (day 2): place 3 is open 09:00-14:40 only and takes 180 minutes. After place 2
# (09:00-11:30) it runs 11:40-14:40, so lunch can only start at 14:40, after its window
# (12:00-14:00): lunch before place 3 would close it. Alone on its day, place 3 runs
# 09:00-12:00 and lunch is at 12:00. Place 1 is far from 2 (30 minutes), so moving 2 to day 1
# makes the travel longer.
UNTIL_1440_ON_SUNDAY = PlaceHours("verified", "museum", (OpeningInterval(6, 540, 880),))
UNTIL_1440 = PlaceHours("verified", "museum", tuple(OpeningInterval(d, 540, 880) for d in range(7)))


def late_lunch(
    *, place_2: PlaceHours = OPEN, place_3: PlaceHours = UNTIL_1440_ON_SUNDAY
) -> PlaceData:
    minutes = {(1, 2): 30, (1, 3): 30, (2, 3): 10, (1, 4): 10, (2, 4): 10, (3, 4): 10}
    legs = {
        (a, b): leg(0 if a == b else minutes[min(a, b), max(a, b)])
        for a in (1, 2, 3, 4)
        for b in (1, 2, 3, 4)
    }
    return PlaceData(
        hours={1: OPEN, 2: place_2, 3: place_3, 4: OPEN},
        fees=dict.fromkeys((1, 2, 3, 4), fee("0.00")),
        visit_minutes={1: 60, 2: 150, 3: 180, 4: 60},
        travel=TravelTimes(walking=legs, driving=legs),
    )


def meals_outside(result: Repair) -> int:
    return sum(w.code == MEAL_OUTSIDE_WINDOW for w in result.validation.warnings)


def test_the_late_lunch_example_has_no_violation_but_a_meal_outside_its_window() -> None:
    """The starting point of CR-12: without the meal step the repair would not start at all."""
    route = repair_module.validate_route([[1], [2, 3]], late_lunch(), rules())

    assert route.violations == 0
    assert [(w.code, w.day) for w in route.warnings] == [(MEAL_OUTSIDE_WINDOW, 2)]


def test_a_meal_outside_its_window_moves_a_visit_to_a_day_with_room() -> None:
    """@SC-01 "A full day gives a visit to a day with room so that lunch is in its window"
    (CR-12): FR-40 puts fewer meals outside their windows before a shorter travel."""
    result = repair_route([[1], [2, 3]], late_lunch(), rules(), required=set(), candidates=[4])

    assert meals_outside(result) == 0
    assert result.validation.violations == 0
    assert 2 in result.visits_by_day[0]
    assert result.visits_by_day[1] == [3]
    assert places(result) == [1, 2, 3]  # no visit removed or replaced
    assert result.validation.route is not None
    assert result.validation.route.total_travel_minutes == 30  # longer than the 10 before


def test_the_meal_step_never_adds_a_violation() -> None:
    """Place 2 is open on Sundays only: on day 1 it would be closed, so it stays (CR-12)."""
    d = late_lunch(place_2=SUNDAY_ONLY)

    result = repair_route([[1], [2, 3]], d, rules(), required=set(), candidates=[4])

    assert result.validation.violations == 0
    assert result.visits_by_day == [[1], [2, 3]]
    assert meals_outside(result) == 1


def test_the_meal_step_never_removes_or_replaces_a_visit() -> None:
    """One day only: no move can help, and removing or replacing place 2 would. Both stay."""
    d = late_lunch(place_3=UNTIL_1440)

    result = repair_route([[2, 3]], d, rules(), required=set(), candidates=[1, 4])

    assert places(result) == [2, 3]
    assert meals_outside(result) == 1


def test_the_meal_step_keeps_the_required_places_scheduled() -> None:
    """A move for a meal may not leave a required place out of the timeline (CR-12)."""
    result = repair_route([[1], [2, 3]], late_lunch(), rules(), required={2, 3}, candidates=[])

    assert result.validation.route is not None
    planned = {s.place_id for day in result.validation.route.days for s in day.stops}
    assert {2, 3} <= planned
    assert meals_outside(result) == 0


def test_the_meal_step_ends_by_the_deadline() -> None:
    """BR-12, Q-77: after the deadline no move for a meal is checked."""
    ticks = count()

    result = repair_route(
        [[1], [2, 3]],
        late_lunch(),
        rules(),
        required=set(),
        candidates=[],
        deadline=1,
        clock=lambda: next(ticks),
    )

    assert result.visits_by_day == [[1], [2, 3]]
    assert meals_outside(result) == 1


def test_a_meal_move_never_trades_one_violation_for_another() -> None:
    """Review of #226: day 2 is 20 minutes over its load either way. Moving place 2 to day 1
    would bring lunch into its window but close place 2 (Sundays only): the overload would only
    be traded for a closed visit, so the move is not taken (CR-12)."""
    d = late_lunch(place_2=SUNDAY_ONLY)

    result = repair_route(
        [[1], [2, 3]], d, rules(load_limit=320), required={1, 2, 3}, candidates=[]
    )

    assert PLACE_CLOSED not in codes(result)
    assert result.visits_by_day == [[1], [2, 3]]
    assert DAY_OVERLOADED in codes(result)


def test_a_late_meal_on_one_day_does_not_stop_the_reordering_of_the_others() -> None:
    """Review of #226 (FR-38, FR-40): day 1's shorter orders make lunch late, so day 1 keeps its
    order (50 minutes); day 2 is still reordered, from 60 minutes to 35."""
    pairs = {
        (2, 3): 10, (2, 6): 40, (3, 6): 5,
        (7, 8): 30, (8, 9): 30, (7, 9): 5,
    }  # fmt: skip
    ids = (2, 3, 6, 7, 8, 9)
    legs = {
        (a, b): leg(0 if a == b else pairs.get((min(a, b), max(a, b)), 60))
        for a in ids
        for b in ids
    }
    d = PlaceData(
        hours={p: UNTIL_1440 if p == 3 else OPEN for p in ids},
        fees=dict.fromkeys(ids, fee("0.00")),
        visit_minutes={2: 150, 3: 180, 6: 150, 7: 60, 8: 60, 9: 60},
        travel=TravelTimes(walking=legs, driving=legs),
    )

    result = repair_route(
        [[3, 2, 6], [7, 8, 9]], d, rules(load_limit=600), required=set(), candidates=[]
    )

    assert meals_outside(result) == 0
    assert result.visits_by_day[0] == [3, 2, 6]
    assert result.visits_by_day[1] != [7, 8, 9]
    assert travel_minutes(result) == 50 + 35  # day 2: 60 minutes before


def test_a_meal_move_whose_reordering_trades_violations_keeps_the_unreordered_move() -> None:
    """Re-review of #226 (CR-12): reordering day 2 after moving place 2 to day 1 would turn
    DAY_OVERLOADED into DAY_WINDOW_EXCEEDED (same count 1, shorter travel), so `_meals` must
    reject the reordering and keep the unreordered move instead."""
    short = {(5, 4), (4, 3), (5, 3), (1, 2), (2, 1), (4, 2)}
    ids = (1, 2, 3, 4, 5)
    legs = {(a, b): leg(0 if a == b else 10 if (a, b) in short else 50) for a in ids for b in ids}
    d = PlaceData(
        hours={
            1: OPEN,
            2: PlaceHours(
                "verified",
                "museum",
                (OpeningInterval(5, 0, 1440), OpeningInterval(6, 1080, 1225)),
            ),
            3: SUNDAY_ONLY,
            4: PlaceHours("verified", "museum", (OpeningInterval(6, 780, 1410),)),
            5: SUNDAY_ONLY,
        },
        fees=dict.fromkeys(ids, fee("0.00")),
        visit_minutes={1: 30, 2: 70, 3: 180, 4: 270, 5: 30},
        travel=TravelTimes(walking=legs, driving=legs),
    )

    result = repair_route(
        [[1], [5, 3, 4, 2]], d, rules(load_limit=520), required={1, 2, 3, 4, 5}, candidates=[]
    )

    assert DAY_WINDOW_EXCEEDED not in codes(result)
    assert DAY_OVERLOADED in codes(result)
    assert meals_outside(result) == 0
    assert result.visits_by_day == [[2, 1], [5, 3, 4]]
    assert places(result) == [1, 2, 3, 4, 5]


def test_a_joint_reorder_does_not_keep_a_day_whose_shorter_order_makes_a_meal_late() -> None:
    """Re-review of #226 (FR-38, FR-40): day 1's shorter order adds a late meal while day 2's
    shorter order removes one. Accepting both together leaves 1 late meal; trying the days one
    by one keeps day 1's order and reorders day 2, leaving 0 late meals."""
    pairs = {
        (2, 3): 10, (2, 6): 40, (3, 6): 5,
        (7, 8): 30, (8, 9): 30, (7, 9): 5,
    }  # fmt: skip
    ids = (2, 3, 6, 7, 8, 9)
    legs = {
        (a, b): leg(0 if a == b else pairs.get((min(a, b), max(a, b)), 60))
        for a in ids
        for b in ids
    }
    d = PlaceData(
        hours={
            p: UNTIL_1440
            if p == 3
            else PlaceHours(
                "verified", "museum", tuple(OpeningInterval(x, 540, 900) for x in range(7))
            )
            if p == 8
            else OPEN
            for p in ids
        },
        fees=dict.fromkeys(ids, fee("0.00")),
        visit_minutes={2: 150, 3: 180, 6: 150, 7: 150, 8: 180, 9: 60},
        travel=TravelTimes(walking=legs, driving=legs),
    )
    search = repair_module._Search(d, rules(load_limit=600), set(), [], math.inf, lambda: 0.0)
    plain = search.state([[3, 2, 6], [7, 8, 9]])
    assert plain.key[3] == 1  # day 2's lunch is late before reordering

    reordered = search._reordered(plain)

    assert reordered.key[3] == 0
    assert reordered.visits[0] == [3, 2, 6]
    assert reordered.visits[1] != [7, 8, 9]


def test_a_shorter_spare_with_a_late_meal_does_not_hide_a_valid_shorter_spare(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Re-review of #226 (FR-40): a spare candidate with shorter travel and a worse meal must not
    overwrite a slightly slower spare that keeps meals within their windows."""
    d = late_lunch()
    r = rules(load_limit=600)
    search = repair_module._Search(d, r, set(), [], math.inf, lambda: 0.0)
    base_state = search.state([[1], [2, 3]])
    start = repair_module._State([[1], [2, 3]], base_state.validation, (False, 0, 1, 0, 100))
    good_spare = repair_module._State([[1], [2, 3]], base_state.validation, (False, 0, 1, 0, 85))
    bad_meal = repair_module._State([[1], [2, 3]], base_state.validation, (False, 0, 1, 1, 80))

    kept_once = False

    def fake_step(self: Any, *args: Any, **kwargs: Any) -> None:
        nonlocal kept_once
        if not kept_once:
            kept_once = True
            self._keep([good_spare, bad_meal])
        return None

    monkeypatch.setattr(repair_module._Search, "_step", fake_step)
    monkeypatch.setattr(repair_module._Search, "_shrink", lambda *a, **kw: None)
    monkeypatch.setattr(repair_module._Search, "_reordered", lambda self, s: s)
    # Trigger the loop once (violations > 0) without running real neighbor search.
    fake_validation = repair_module.Validation(
        base_state.validation.route,
        [RouteWarning(code=DAY_OVERLOADED, day=1)],
        base_state.validation.total_try,
        True,
    )
    loop_start = repair_module._State(start.visits, fake_validation, start.key)

    result = search.repair(loop_start)

    assert result.key == (False, 0, 1, 0, 85)
