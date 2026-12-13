"""WBS-4.4 / WBS-5.3, Q-74: Rotala's own route when no usable LLM answer comes (FR-26; no
database).

`own_route` spreads the candidates over the trip's days: required places first, then the
candidates best first, each day by nearest neighbor up to the pace's daily load and at most 13
visits (BR-04). The repair (`repair_route`) then checks it like an LLM answer.
"""

from datetime import date
from decimal import Decimal

import pytest

from app.route_engine.costs import DayPlanCosts, FeeRow, PlaceFees
from app.route_engine.distance import TravelEstimate
from app.route_engine.fallback import RequiredPlacesDoNotFitError, own_route
from app.route_engine.hours import OpeningInterval, PlaceHours
from app.route_engine.timeline import TravelTimes
from app.route_engine.validate import PlaceData, TripRules, validate_route
from app.route_engine.warning_codes import DAY_OVERLOADED

SATURDAY = date(2026, 12, 26)
OPEN = PlaceHours("osm", "park", tuple(OpeningInterval(d, 0, 1440) for d in range(7)))


def leg(minutes: int) -> TravelEstimate:
    return TravelEstimate(minutes * 60, minutes * 80, "ors")


def data(
    at: dict[int, int], *, minutes: int | dict[int, int] = 60, start: int | None = None
) -> PlaceData:
    """Places on a line: a leg takes |a - b| minutes on foot and by car."""
    legs = {(a, b): leg(abs(x - y)) for a, x in at.items() for b, y in at.items()}
    from_start = {} if start is None else {p: leg(abs(x - start)) for p, x in at.items()}
    visit = minutes if isinstance(minutes, dict) else dict.fromkeys(at, minutes)
    return PlaceData(
        hours=dict.fromkeys(at, OPEN),
        fees={p: PlaceFees((FeeRow("standard", Decimal("0.00"), "TRY"),), None) for p in at},
        visit_minutes=visit,
        travel=TravelTimes(legs, legs, from_start, from_start),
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


def line(n: int, step: int = 10) -> dict[int, int]:
    return {p: p * step for p in range(1, n + 1)}


def test_every_day_has_1_to_13_visits_and_each_place_is_used_once() -> None:
    d = data(line(30))

    days = own_route(list(range(1, 31)), d, rules(), 3, required=set())

    assert len(days) == 3
    assert all(1 <= len(day) <= 13 for day in days)
    planned = [p for day in days for p in day]
    assert len(planned) == len(set(planned))
    assert set(planned) <= set(range(1, 31))


def test_a_day_is_filled_up_to_the_daily_load() -> None:
    """4 visits of 60 minutes and 3 legs of 10 = 270; a 5th makes it 340 > 300."""
    d = data(line(20))

    days = own_route(list(range(1, 21)), d, rules(load_limit=300), 2, required=set())

    assert [len(day) for day in days] == [4, 4]


def test_a_day_gets_at_most_13_visits() -> None:
    d = data(line(40, step=0), minutes=5)

    days = own_route(list(range(1, 41)), d, rules(load_limit=2000), 2, required=set())

    assert [len(day) for day in days] == [13, 13]


def test_each_day_starts_with_the_best_candidate_left_and_goes_on_to_the_nearest() -> None:
    """Candidates best first: 1 (at 0), 2 (at 100), 3 (at 5), 4 (at 101). Day 1 starts with 1 and
    goes on to 3, the nearest; day 2 starts with 2, the best left, and goes on to 4."""
    at = {1: 0, 2: 100, 3: 5, 4: 101}
    d = data(at)

    days = own_route([1, 2, 3, 4], d, rules(load_limit=150), 2, required=set())

    assert days == [[1, 3], [2, 4]]


def test_required_places_come_first_and_are_never_left_out() -> None:
    """FR-23: every required place is planned, also beyond the daily load; the checks warn."""
    d = data(line(10), minutes={**dict.fromkeys(range(1, 11), 60), 9: 400, 10: 400})

    days = own_route(list(range(1, 11)), d, rules(load_limit=300), 2, required={9, 10})

    planned = [p for day in days for p in day]
    assert {9, 10} <= set(planned)
    assert all(day for day in days)
    warnings = validate_route(days, d, rules(load_limit=300)).warnings
    assert DAY_OVERLOADED in {w.code for w in warnings}


def test_a_required_place_that_is_not_a_candidate_is_not_planned() -> None:
    """FR-23 (review of #127): an inactive required place is not a candidate; the caller reports
    it (FR-41), so the own route neither plans it nor needs its data."""
    d = data(line(5))  # no data for place 6

    days = own_route([1, 2, 3, 4, 5], d, rules(), 1, required={2, 6})

    assert 6 not in [p for day in days for p in day]
    assert days[0][0] == 2


def test_a_required_place_goes_where_it_still_fits() -> None:
    """Review of #127, limit 300: 1 (150 minutes, at 0), 2 (145, at -15), 3 (100, at 50), all
    required. After 1, the nearest required place 2 would make 310, but 3 still fits (300); so
    day 1 is 1-3 and day 2 is 2, not 1 and 2-3 (310, overloaded)."""
    d = data({1: 0, 2: -15, 3: 50}, minutes={1: 150, 2: 145, 3: 100})

    days = own_route([1, 2, 3], d, rules(load_limit=300), 2, required={1, 2, 3})

    assert days == [[1, 3], [2]]


def test_more_required_places_than_the_days_can_hold_is_a_capacity_error() -> None:
    """BR-04 (review of #127): 14 required places on a 1-day trip; distinct from too few places."""
    d = data(line(14, step=0), minutes=5)

    with pytest.raises(RequiredPlacesDoNotFitError, match="13"):
        own_route(list(range(1, 15)), d, rules(load_limit=2000), 1, required=set(range(1, 15)))


def test_every_day_keeps_a_visit_when_there_are_just_enough_candidates() -> None:
    d = data(line(3))

    days = own_route([1, 2, 3], d, rules(load_limit=2000), 3, required=set())

    assert sorted(p for day in days for p in day) == [1, 2, 3]
    assert all(len(day) == 1 for day in days)


@pytest.mark.parametrize(("candidates", "day_count"), [([1, 2], 3), ([1], 0), ([1], 8)])
def test_too_few_candidates_or_a_wrong_day_count_is_an_error(
    candidates: list[int], day_count: int
) -> None:
    """FR-22 gives no route when fewer places than days qualify; BR-04 allows 1 to 7 days."""
    with pytest.raises(ValueError, match="day"):
        own_route(candidates, data(line(3)), rules(), day_count, required=set())


def test_the_own_route_can_be_validated() -> None:
    """The result is a route the checks accept (no day past 48:00), like an LLM answer."""
    d = data(line(30), start=0)

    days = own_route(list(range(1, 31)), d, rules(), 3, required={30})

    result = validate_route(days, d, rules())
    assert result.route is not None
    assert result.violations == 0


def test_a_required_place_that_fits_no_day_goes_to_the_least_loaded_day() -> None:
    """One day, two required places of 400 minutes and a load limit of 300: the second one does
    not fit, but it is planned anyway (FR-23); the checks report the overload (FR-36)."""
    d = data(line(4), minutes={1: 60, 2: 60, 3: 400, 4: 400})

    days = own_route([1, 2, 3, 4], d, rules(load_limit=300), 1, required={3, 4})

    assert days == [[3, 4]]
    warnings = validate_route(days, d, rules(load_limit=300)).warnings
    assert DAY_OVERLOADED in {w.code for w in warnings}


def test_required_places_take_the_room_of_a_day_before_nearer_candidates() -> None:
    """Required 1 (at 0) and 3 (at 100), candidate 2 (at 5); room for two visits (load 230).
    Place 2 is nearer, but the day keeps its room for the required place 3."""
    d = data({1: 0, 2: 5, 3: 100})

    days = own_route([1, 2, 3], d, rules(load_limit=230), 1, required={1, 3})

    assert days == [[1, 3]]


def test_a_required_place_that_fits_no_day_goes_where_the_load_stays_least() -> None:
    """Limit 300: 1 (200 minutes, at 0), 2 (190, at 35), 3 (100, at 5), all required. Place 3 fits
    neither day, so it goes to day 1, which it brings to 305, not to day 2, the lighter day now,
    which it would bring to 320."""
    d = data({1: 0, 2: 35, 3: 5}, minutes={1: 200, 2: 190, 3: 100})

    days = own_route([1, 2, 3], d, rules(load_limit=300), 2, required={1, 2, 3})

    assert days == [[1, 3], [2]]


def test_a_day_goes_on_with_the_nearest_candidate_that_still_fits() -> None:
    """Limit 300: after 1 (150 minutes, at 0), the nearest candidate 2 (160, at 1) would make 311,
    but 3 (100, at 10) still fits (260), so the day is not closed after 1."""
    d = data({1: 0, 2: 1, 3: 10}, minutes={1: 150, 2: 160, 3: 100})

    days = own_route([1, 2, 3], d, rules(load_limit=300), 1, required=set())

    assert days == [[1, 3]]


def test_fourteen_required_places_fit_two_days() -> None:
    """Review of #127: the capacity is 13 a day, so 14 required places on 2 days are planned
    without an error, each day within 13."""
    d = data(line(14, step=0), minutes=5)

    days = own_route(list(range(1, 15)), d, rules(load_limit=2000), 2, required=set(range(1, 15)))

    assert len(days) == 2
    assert sorted(p for day in days for p in day) == list(range(1, 15))
    assert all(1 <= len(day) <= 13 for day in days)


def test_a_required_place_left_over_never_goes_to_a_full_day() -> None:
    """BR-04 (last review of #127), limit 300: day 1 gets the 13 required places of 5 minutes, day
    2 one of 400. The other one fits no day; day 1 would stay the lighter day with it, but it has
    13 visits already, so it goes to day 2."""
    d = data(line(15, step=0), minutes={**dict.fromkeys(range(1, 14), 5), 14: 400, 15: 400})

    days = own_route(list(range(1, 16)), d, rules(load_limit=300), 2, required=set(range(1, 16)))

    assert days == [list(range(1, 14)), [14, 15]]


def test_a_required_place_that_is_not_a_candidate_takes_no_room() -> None:
    """FR-23, BR-04 (last review of #127): 13 required candidates fit one day; the 14th required
    place is not a candidate (no longer active), so it is not counted as too many."""
    d = data(line(13, step=0), minutes=5)

    days = own_route(list(range(1, 14)), d, rules(load_limit=2000), 1, required=set(range(1, 15)))

    assert days == [list(range(1, 14))]
