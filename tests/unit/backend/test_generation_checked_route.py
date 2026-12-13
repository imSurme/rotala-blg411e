"""WBS-4.4 B2 (#108): the repair and FR-26 step shared by route generation and text edits
(WBS-6.2, #144 step 5, Q-82); no database.

`repair_or_own_route` takes the LLM's visits per day, or None when no usable answer came, and
returns a checked route (repaired, FR-38 to FR-40; or Rotala's own, FR-26, with the route-level
`EXPLANATIONS_UNAVAILABLE`, Q-75, also when the LLM's answer still has a day that does not fit
after the repair, Q-87), or a typed result when no route can be given: a day of Rotala's own route
that still does not fit after the repair, or more required places than the days hold (never an
exception).
"""

import math
from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from app.generation import checked_route as module
from app.generation.checked_route import (
    DayDoesNotFit,
    RepairedRoute,
    RequiredPlacesDoNotFit,
    repair_or_own_route,
)
from app.route_engine.costs import DayPlanCosts, FeeRow, PlaceFees
from app.route_engine.distance import TravelEstimate
from app.route_engine.hours import OpeningInterval, PlaceHours
from app.route_engine.repair import Repair
from app.route_engine.timeline import TravelTimes
from app.route_engine.validate import PlaceData, TripRules, Validation
from app.route_engine.warning_codes import DAY_DOES_NOT_FIT, EXPLANATIONS_UNAVAILABLE
from app.schemas.route import RouteWarning

SATURDAY = date(2026, 12, 26)
OPEN = PlaceHours("osm", "park", tuple(OpeningInterval(d, 0, 1440) for d in range(7)))


def leg(minutes: int) -> TravelEstimate:
    return TravelEstimate(minutes * 60, minutes * 80, "ors")


def data(ids: Sequence[int], *, minutes: int = 60) -> PlaceData:
    legs = {(a, b): leg(abs(a - b) * 5) for a in ids for b in ids}
    return PlaceData(
        hours=dict.fromkeys(ids, OPEN),
        fees={p: PlaceFees((FeeRow("standard", Decimal("0.00"), "TRY"),), None) for p in ids},
        visit_minutes=dict.fromkeys(ids, minutes),
        travel=TravelTimes(legs, legs),
    )


def rules(load_limit: int = 420) -> TripRules:
    return TripRules(
        start_date=SATURDAY,
        visitor_type="foreign",
        budget_try=Decimal("100000.00"),
        plan=DayPlanCosts(Decimal("800.00"), Decimal("1200.00"), Decimal("500.00")),
        eur_try_rate=Decimal("40.00"),
        load_limit=load_limit,
    )


def visits(result: RepairedRoute) -> list[list[int]]:
    return [
        [stop.place_id for stop in day.stops if stop.kind == "visit"] for day in result.route.days
    ]


CANDIDATES = list(range(1, 11))


def plan(answer: Sequence[Sequence[int]] | None, **changes: Any) -> Any:
    arguments: dict[str, Any] = {
        "day_count": 2,
        "candidates": CANDIDATES,
        "required": set(),
        "deadline": math.inf,
    }
    arguments.update(changes)
    return repair_or_own_route(answer, data(CANDIDATES), rules(), **arguments)


# --- an LLM answer is repaired ------------------------------------------------------------------


def test_an_llm_answer_is_checked_and_kept_without_the_fallback_notice() -> None:
    result = plan([[1, 2], [3, 4]])

    assert isinstance(result, RepairedRoute)
    assert result.own_ordering is False
    assert sorted(p for day in visits(result) for p in day) == [1, 2, 3, 4]
    assert EXPLANATIONS_UNAVAILABLE not in {w.code for w in result.route.warnings}
    assert result.llm_calls == 0


def test_the_repair_gets_the_required_places_candidates_deadline_and_clock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[dict[str, Any]] = []
    real = module.repair_route

    def spy(*args: Any, **kwargs: Any) -> Repair:
        seen.append(kwargs)
        return real(*args, **kwargs)

    def clock() -> float:
        return 0.0

    monkeypatch.setattr(module, "repair_route", spy)

    plan([[1, 2], [3, 4]], required={3}, deadline=12.5, clock=clock)

    [kwargs] = seen
    assert kwargs["required"] == {3}
    assert kwargs["candidates"] == CANDIDATES
    assert kwargs["correct"] is None  # B2: no LLM corrections yet (Q-77, PR C)
    assert kwargs["deadline"] == 12.5
    assert kwargs["clock"] is clock


def test_a_closed_visit_is_repaired() -> None:
    # Place 2 is open only on Mondays: the repair replaces or moves it (FR-39).
    closed = data(CANDIDATES)
    closed = PlaceData(
        hours={**closed.hours, 2: PlaceHours("verified", "museum", (OpeningInterval(0, 0, 60),))},
        fees=closed.fees,
        visit_minutes=closed.visit_minutes,
        travel=closed.travel,
    )

    result = repair_or_own_route(
        [[1, 2], [3, 4]],
        closed,
        rules(),
        day_count=2,
        candidates=CANDIDATES,
        required=set(),
        deadline=math.inf,
    )

    assert isinstance(result, RepairedRoute)
    assert "PLACE_CLOSED" not in {w.code for w in result.route.warnings}


def test_an_answer_with_another_number_of_days_is_a_programming_error() -> None:
    with pytest.raises(ValueError, match="day"):
        plan([[1, 2]])


# --- no usable answer: Rotala's own route (FR-26, Q-74, Q-75) -----------------------------------


def test_without_an_answer_rotala_builds_its_own_route_and_says_so() -> None:
    result = plan(None)

    assert isinstance(result, RepairedRoute)
    assert result.own_ordering is True
    assert len(result.route.days) == 2
    assert all(1 <= len(day) <= 13 for day in visits(result))
    planned = [p for day in visits(result) for p in day]
    assert len(planned) == len(set(planned))
    assert set(planned) <= set(CANDIDATES)
    # A route-level warning, last, as the stored route's other route warnings (Q-75)
    assert result.route.warnings[-1] == RouteWarning(code=EXPLANATIONS_UNAVAILABLE)
    assert [w.code for w in result.route.warnings].count(EXPLANATIONS_UNAVAILABLE) == 1


def test_rotalas_own_route_passes_through_the_same_repair(monkeypatch: pytest.MonkeyPatch) -> None:
    built: list[list[list[int]]] = []
    repaired: list[list[list[int]]] = []
    real_own, real_repair = module.own_route, module.repair_route

    def own(*args: Any, **kwargs: Any) -> list[list[int]]:
        days = real_own(*args, **kwargs)
        built.append(days)
        return days

    def repair(answer: Any, *args: Any, **kwargs: Any) -> Repair:
        repaired.append([list(day) for day in answer])
        return real_repair(answer, *args, **kwargs)

    monkeypatch.setattr(module, "own_route", own)
    monkeypatch.setattr(module, "repair_route", repair)

    plan(None)

    assert len(built) == 1
    assert repaired == built


def test_rotalas_own_route_plans_the_required_places() -> None:
    result = plan(None, required={9, 10})

    assert isinstance(result, RepairedRoute)
    assert {9, 10} <= {p for day in visits(result) for p in day}


def test_too_many_required_places_are_a_typed_result_not_an_error() -> None:
    # 27 required places cannot fit 2 days of 13 visits (BR-04); only edits can ask for this.
    ids = list(range(1, 28))

    result = repair_or_own_route(
        None,
        data(ids, minutes=10),
        rules(),
        day_count=2,
        candidates=ids,
        required=set(ids),
        deadline=math.inf,
    )

    assert result == RequiredPlacesDoNotFit(required=27, day_count=2)


def test_the_own_route_is_still_checked_once_after_the_deadline() -> None:
    # The time ran out during the LLM calls (no_provider): the own route is built and checked
    # once, nothing more (Q-77 (a), R-04).
    result = plan(None, deadline=0.0, clock=lambda: 1.0)

    assert isinstance(result, RepairedRoute)
    assert result.own_ordering is True


# --- an LLM answer whose day still does not fit after the repair (Q-87) --------------------------


def test_an_llm_answer_whose_day_still_does_not_fit_is_replaced_by_rotalas_own_route() -> None:
    # 13 visits of 5 hours on day 2 end after 48:00 (FR-36), and no single repair step helps, so
    # the answer is not usable (FR-26, Q-87): Rotala's own route is built and repaired instead.
    ids = list(range(1, 15))

    result = repair_or_own_route(
        [[1], ids[1:]],
        data(ids, minutes=300),
        rules(),
        day_count=2,
        candidates=ids,
        required=set(),
        deadline=math.inf,
    )

    assert isinstance(result, RepairedRoute)
    assert result.own_ordering is True
    assert DAY_DOES_NOT_FIT not in {w.code for w in result.route.warnings}
    assert result.route.warnings[-1] == RouteWarning(code=EXPLANATIONS_UNAVAILABLE)
    assert [w.code for w in result.route.warnings].count(EXPLANATIONS_UNAVAILABLE) == 1


def test_the_own_route_after_an_unusable_answer_gets_the_same_repair(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    no_route = Validation(None, [RouteWarning(code=DAY_DOES_NOT_FIT, day=2)], None, False)
    seen: list[tuple[list[list[int]], dict[str, Any]]] = []
    built: list[list[list[int]]] = []
    real_repair, real_own = module.repair_route, module.own_route

    def repair(answer: Any, *args: Any, **kwargs: Any) -> Repair:
        seen.append(([list(day) for day in answer], kwargs))
        if len(seen) == 1:  # the LLM's answer still does not fit
            return Repair([list(d) for d in answer], no_route, 1)
        return real_repair(answer, *args, **kwargs)

    def own(*args: Any, **kwargs: Any) -> list[list[int]]:
        built.append(real_own(*args, **kwargs))
        return built[-1]

    def clock() -> float:
        return 0.0

    monkeypatch.setattr(module, "repair_route", repair)
    monkeypatch.setattr(module, "own_route", own)

    result = plan([[1, 2], [3, 4]], required={3}, deadline=12.5, clock=clock)

    assert isinstance(result, RepairedRoute)
    assert result.own_ordering is True
    assert result.llm_calls == 1  # the corrections of both repairs
    [(first, _), (second, kwargs)] = seen
    assert first == [[1, 2], [3, 4]]
    assert [second] == built
    assert kwargs["required"] == {3}
    assert kwargs["candidates"] == CANDIDATES
    assert kwargs["correct"] is None
    assert kwargs["deadline"] == 12.5
    assert kwargs["clock"] is clock


def test_required_places_that_do_not_fit_the_own_route_after_an_unusable_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Only edits have required places (WBS-6.2): 27 cannot fit 2 days of 13 visits (BR-04).
    ids = list(range(1, 28))
    no_route = Validation(None, [RouteWarning(code=DAY_DOES_NOT_FIT, day=1)], None, False)
    monkeypatch.setattr(
        module,
        "repair_route",
        lambda answer, *a, **k: Repair([list(d) for d in answer], no_route, 0),
    )

    result = repair_or_own_route(
        [ids[:13], ids[13:26]],
        data(ids, minutes=10),
        rules(),
        day_count=2,
        candidates=ids,
        required=set(ids),
        deadline=math.inf,
    )

    assert result == RequiredPlacesDoNotFit(required=27, day_count=2)


def test_a_day_that_does_not_fit_even_in_rotalas_own_route_is_a_typed_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    no_route = Validation(
        None,
        [RouteWarning(code=DAY_DOES_NOT_FIT, day=2), RouteWarning(code=DAY_DOES_NOT_FIT, day=1)],
        None,
        False,
    )
    monkeypatch.setattr(
        module,
        "repair_route",
        lambda answer, *a, **k: Repair([list(d) for d in answer], no_route, 0),
    )

    # The LLM's answer does not fit, so its own route is tried, which does not fit either (Q-87).
    assert plan([[1, 2], [3, 4]]) == DayDoesNotFit(days=[1, 2])
    assert plan(None) == DayDoesNotFit(days=[1, 2])
