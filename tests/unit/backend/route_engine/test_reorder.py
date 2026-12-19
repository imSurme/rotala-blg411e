"""WBS-5.3b: reordering the visits of each day (FR-38; no database).

Nearest neighbor, then 2-opt; for the same visits a day's travel time never gets longer and no
visit becomes closed. R-04: when the time is up, nearest neighbor without 2-opt.
"""

import random
from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from app.route_engine import reorder as reorder_module
from app.route_engine.costs import DayPlanCosts, FeeRow, PlaceFees
from app.route_engine.distance import TravelEstimate
from app.route_engine.hours import OpeningInterval, PlaceHours
from app.route_engine.reorder import day_travel_minutes, reorder_day, reorder_route
from app.route_engine.timeline import DayPlanTimes, TravelTimes
from app.route_engine.validate import PlaceData, TripRules, validate_route
from app.route_engine.warning_codes import PLACE_CLOSED

SATURDAY = date(2026, 12, 26)
PLAN = DayPlanCosts(Decimal("800.00"), Decimal("1200.00"), Decimal("500.00"))
OPEN = PlaceHours("osm", "park", tuple(OpeningInterval(d, 0, 1440) for d in range(7)))


def leg(minutes: int) -> TravelEstimate:
    return TravelEstimate(minutes * 60, minutes * 80, "ors")


def line(positions: dict[int, int], start: int | None = 0) -> TravelTimes:
    """Places on a line; a leg takes |a - b| minutes on foot and by car."""
    legs = {(a, b): leg(abs(x - y)) for a, x in positions.items() for b, y in positions.items()}
    from_start = {} if start is None else {p: leg(abs(x - start)) for p, x in positions.items()}
    return TravelTimes(
        walking=legs, driving=legs, walking_from_start=from_start, driving_from_start=from_start
    )


def data(travel: TravelTimes, hours: dict[int, PlaceHours] | None = None) -> PlaceData:
    ids = {a for a, _ in travel.walking}
    return PlaceData(
        hours={p: (hours or {}).get(p, OPEN) for p in ids},
        fees={p: PlaceFees((FeeRow("standard", Decimal("0.00"), "TRY"),), None) for p in ids},
        visit_minutes=dict.fromkeys(ids, 30),
        travel=travel,
    )


RULES = TripRules(
    start_date=SATURDAY,
    visitor_type="foreign",
    budget_try=Decimal("100000.00"),
    plan=PLAN,
    eur_try_rate=Decimal("40.00"),
    load_limit=1000,
)


def minutes(visits: list[int], d: PlaceData) -> int:
    return day_travel_minutes(visits, d.travel, RULES)


def closed_places(visits_by_day: list[list[int]], d: PlaceData) -> set[tuple[int, int]]:
    result = validate_route(visits_by_day, d, RULES)
    assert result.route is not None
    places = {
        (day.day_number, stop.position): stop.place_id
        for day in result.route.days
        for stop in day.stops
    }
    return {
        (w.day, places[(w.day, w.position)])  # type: ignore[index]
        for w in result.warnings
        if w.code == PLACE_CLOSED
    }


# The trap for nearest neighbor: from the accommodation at 0 it goes 1, -2, 5, -10 (26 minutes);
# 2-opt reverses (-2, 5) to 1, 5, -2, -10 (20 minutes).
TRAP = {1: 1, 2: -2, 3: 5, 4: -10}


def test_day_travel_counts_the_leg_from_the_accommodation_and_each_leg() -> None:
    d = data(line(TRAP))
    assert minutes([1, 2, 3, 4], d) == 1 + 3 + 7 + 15
    assert minutes([4, 3, 2, 1], d) == 10 + 15 + 7 + 3


def test_without_an_accommodation_the_first_visit_has_no_leg() -> None:
    d = data(line(TRAP, start=None))
    assert minutes([1, 2], d) == 3


def test_two_opt_improves_on_nearest_neighbor() -> None:
    d = data(line(TRAP))

    assert reorder_day([4, 3, 2, 1], SATURDAY, d, RULES) == [1, 3, 2, 4]
    assert minutes([1, 3, 2, 4], d) == 20


def test_when_the_time_is_up_only_nearest_neighbor_is_used() -> None:
    """R-04: no 2-opt after the deadline; still never longer than the original."""
    d = data(line(TRAP))

    order = reorder_day([4, 3, 2, 1], SATURDAY, d, RULES, deadline=0.0, clock=lambda: 1.0)

    assert order == [1, 2, 3, 4]
    assert minutes(order, d) == 26


def test_at_the_deadline_no_two_opt_step_starts() -> None:
    """R-04: a clock that reads exactly the deadline is out of time."""
    d = data(line(TRAP))

    order = reorder_day([4, 3, 2, 1], SATURDAY, d, RULES, deadline=1.0, clock=lambda: 1.0)

    assert order == [1, 2, 3, 4]


def test_reorder_route_passes_the_deadline_to_each_day() -> None:
    d = data(line(TRAP))

    days = reorder_route([[4, 3, 2, 1]], d, RULES, deadline=0.0, clock=lambda: 1.0)

    assert days == [[1, 2, 3, 4]]


def test_two_opt_may_reverse_from_the_first_visit() -> None:
    """From 3-4-2-1 (18 minutes), the best order 2-4-3-1 (14) starts with a reversal at the
    first visit; without one, 2-opt stops at 3-1-2-4 (16).
    """
    d = data(line({1: 6, 2: -1, 3: 2, 4: -4}))

    order = reorder_day([3, 4, 2, 1], SATURDAY, d, RULES)

    assert order == [2, 4, 3, 1]
    assert minutes(order, d) == 14


def test_two_opt_may_reverse_up_to_the_last_visit() -> None:
    """4-1-2-3 (22 minutes) reversed as a whole is 3-2-1-4 (20); no shorter part helps."""
    d = data(line({1: -6, 2: -2, 3: 6, 4: -8}))

    order = reorder_day([4, 1, 2, 3], SATURDAY, d, RULES)

    assert order == [3, 2, 1, 4]
    assert minutes(order, d) == 20


def test_the_travelers_walking_limit_changes_the_best_order() -> None:
    """FR-33: 1 -> 3 and 3 -> 2 are 10-minute walks but 2-minute drives. With BR-11's 20-minute
    limit they are walked and 1-2-3 is best (13 minutes); with the traveler's 5-minute limit they
    are driven and 1-3-2 is best (5 minutes).
    """
    walking = {
        (1, 2): leg(10),
        (2, 1): leg(10),
        (1, 3): leg(10),
        (3, 1): leg(10),
        (2, 3): leg(2),
        (3, 2): leg(10),
    }
    driving = {**walking, (1, 3): leg(2), (3, 2): leg(2)}
    for p in (1, 2, 3):
        walking[(p, p)] = driving[(p, p)] = leg(0)
    start = {1: leg(1), 2: leg(30), 3: leg(30)}
    d = data(TravelTimes(walking, driving, start, start))
    lower = replace(RULES, max_walking_minutes=5)

    assert reorder_day([1, 2, 3], SATURDAY, d, RULES) == [1, 2, 3]
    assert reorder_day([1, 2, 3], SATURDAY, d, lower) == [1, 3, 2]
    assert day_travel_minutes([1, 3, 2], d.travel, lower) == 5


@pytest.mark.parametrize("start", [0, None])
def test_an_order_that_is_already_best_is_kept(start: int | None) -> None:
    """Without an accommodation, 3-2-1 is as short as 1-2-3: an equal order is no reason to move."""
    d = data(line({1: 1, 2: 2, 3: 3}, start=start))
    assert reorder_day([1, 2, 3], SATURDAY, d, RULES) == [1, 2, 3]


@pytest.mark.parametrize("visits", [[], [7]])
def test_no_or_one_visit_is_unchanged(visits: list[int]) -> None:
    d = data(line({7: 5}))
    assert reorder_day(visits, SATURDAY, d, RULES) == visits


def test_without_an_accommodation_any_visit_may_come_first() -> None:
    d = data(line({1: 0, 2: 10, 3: 1}, start=None))

    order = reorder_day([1, 2, 3], SATURDAY, d, RULES)

    assert minutes(order, d) == 10  # 2-3-1 or 1-3-2, not 1-2-3 (19)


def test_without_an_accommodation_nearest_neighbor_tries_every_first_visit() -> None:
    """R-04 fallback: from 1 (at 5) nearest neighbor gives 1-2-3 (15 minutes), from 2 it gives
    2-1-3 (10 minutes); with the time up there is no 2-opt to find it.
    """
    d = data(line({1: 5, 2: 0, 3: 10}, start=None))

    order = reorder_day([1, 2, 3], SATURDAY, d, RULES, deadline=0.0, clock=lambda: 1.0)

    assert order == [2, 1, 3]


def test_legs_are_directed() -> None:
    """An asymmetric matrix: 1 -> 2 is short, 2 -> 1 long (one-way streets, uphill)."""
    legs = {(1, 1): leg(0), (2, 2): leg(0), (1, 2): leg(2), (2, 1): leg(15)}
    travel = TravelTimes(walking=legs, driving=legs)
    d = data(travel)

    assert reorder_day([2, 1], SATURDAY, d, RULES) == [1, 2]


def test_reordering_never_makes_a_visit_closed() -> None:
    """Place 3 (at 9) opens only 09:00-09:45: travel says go there last, its hours say first."""
    early = PlaceHours("verified", "museum", tuple(OpeningInterval(d, 540, 585) for d in range(7)))
    d = data(line({1: 1, 2: 2, 3: 9}), hours={3: early})

    order = reorder_day([3, 1, 2], SATURDAY, d, RULES)

    assert closed_places([order], d) == set()
    assert order[0] == 3


def test_a_visit_closed_before_may_stay_closed_but_no_other_closes() -> None:
    """Place 2 is closed all Saturday whatever the order; the travel time may still improve."""
    monday = PlaceHours("verified", "museum", (OpeningInterval(0, 540, 1080),))
    d = data(line({1: 1, 2: 5, 3: 2}), hours={2: monday})
    before = closed_places([[2, 1, 3]], d)

    order = reorder_day([2, 1, 3], SATURDAY, d, RULES)

    assert closed_places([order], d) <= before
    assert minutes(order, d) < minutes([2, 1, 3], d)


def test_each_day_is_reordered_on_its_own_date() -> None:
    """Place 3 opens only on Sundays 09:00-09:45, so on day 2 it must stay first."""
    sunday = PlaceHours("verified", "museum", (OpeningInterval(6, 540, 585),))
    d = data(line({1: 1, 2: 2, 3: 9, 4: 4, 5: 5}), hours={3: sunday})

    days = reorder_route([[2, 4, 1], [3, 5]], d, RULES)

    assert days[0] == [1, 2, 4]
    assert days[1][0] == 3
    assert closed_places(days, d) == set()


def test_a_day_that_does_not_fit_gets_an_order_that_fits() -> None:
    """2-1-3 travels 3001 minutes and ends after 48:00 (DAY_DOES_NOT_FIT); 1-3-2 travels 1500."""
    d = data(line({1: 0, 2: 1500, 3: 1}))
    assert validate_route([[2, 1, 3]], d, RULES).route is None

    order = reorder_day([2, 1, 3], SATURDAY, d, RULES)

    assert order == [1, 3, 2]
    assert validate_route([order], d, RULES).route is not None


def test_the_visits_stay_the_same() -> None:
    d = data(line(TRAP))
    days = reorder_route([[4, 3], [2, 1]], d, RULES)
    assert sorted(days[0]) == [3, 4]
    assert sorted(days[1]) == [1, 2]


@pytest.mark.parametrize("seed", range(40))
def test_never_longer_and_never_more_closed_on_random_days(seed: int) -> None:
    """FR-38 on random asymmetric days with some short opening hours."""
    rng = random.Random(seed)  # noqa: S311 - seeded test data, not security
    ids = list(range(1, rng.randint(2, 8) + 1))
    legs = {(a, b): leg(0 if a == b else rng.randint(1, 40)) for a in ids for b in ids}
    start = {p: leg(rng.randint(1, 40)) for p in ids}
    travel = TravelTimes(legs, legs, start, start)
    hours = {
        p: PlaceHours("verified", "museum", tuple(OpeningInterval(w, o, o + 90) for w in range(7)))
        for p in ids
        if rng.random() < 0.3
        for o in [rng.choice([540, 600, 720, 900])]
    }
    d = data(travel, hours)
    original = ids[:]
    rng.shuffle(original)

    order = reorder_day(original, SATURDAY, d, RULES)

    assert sorted(order) == sorted(original)
    assert minutes(order, d) <= minutes(original, d)
    assert closed_places([order], d) <= closed_places([original], d)


def test_day_travel_follows_the_walking_limit() -> None:
    """FR-33: a 25-minute walk is a 6-minute drive."""
    walking = {(1, 2): leg(25), (2, 1): leg(25), (1, 1): leg(0), (2, 2): leg(0)}
    driving = {(1, 2): leg(6), (2, 1): leg(6), (1, 1): leg(0), (2, 2): leg(0)}
    d = data(TravelTimes(walking, driving))

    assert minutes([1, 2], d) == 6


def test_once_an_order_fits_no_later_order_closes_a_visit() -> None:
    """FR-38 (review of #125): 4-5-3-1-2 ends after 48:00, so it has no closed visits to compare
    with. Once a shorter order fits (nearest neighbor finds one; its closed visits are the
    baseline), a later move must not close place 4, open on Saturdays from 14:00 to 15:30 only:
    both 735-minute orders exist, and only the one that keeps 4 open may be taken."""
    at = {1: 220, 2: 855, 3: 515, 4: 500, 5: 955}
    museum = PlaceHours("verified", "museum", (OpeningInterval(5, 840, 930),))
    d = data(line(at, start=None), hours={4: museum})
    assert validate_route([[4, 5, 3, 1, 2]], d, RULES).route is None

    order = reorder_day([4, 5, 3, 1, 2], SATURDAY, d, RULES)

    assert closed_places([order], d) == set()
    assert minutes(order, d) == 735


@pytest.mark.parametrize("early_readings", [1, 2])
def test_an_order_whose_check_ends_after_the_deadline_is_not_taken(early_readings: int) -> None:
    """R-04 (review of #125): the clock reads 0 for the first readings and 10 afterwards, past the
    deadline of 5: with 1, time is up before the shorter 1-3-2-4 is checked; with 2, it runs out
    while that order is checked. Either way the nearest-neighbor order is kept."""
    readings = iter([0.0] * early_readings)
    d = data(line(TRAP))

    order = reorder_day(
        [4, 3, 2, 1], SATURDAY, d, RULES, deadline=5.0, clock=lambda: next(readings, 10.0)
    )

    assert order == [1, 2, 3, 4]


def test_a_baseline_set_by_a_2_opt_step_is_kept() -> None:
    """Review of #125: with an accommodation (at 0) nearest neighbor runs once, and neither its
    order (2,240 minutes) nor the original (2,790) fits 48:00, so 2-opt finds the first order that
    fits; its closed visits become the baseline. Later moves must not add to them: without that,
    places 1 and 5 were closed too. Place 3 opens on Saturdays from 12:00 to 14:00; visits after
    midnight are closed. Found by comparing the code with and without the baseline on random days.
    """
    at = {1: -90, 2: -350, 3: 430, 4: -905, 5: -60}
    lunch_only = PlaceHours("verified", "museum", (OpeningInterval(5, 720, 840),))
    d = data(line(at, start=0), hours={3: lunch_only})
    original = [4, 2, 3, 1, 5]
    assert validate_route([original], d, RULES).route is None
    first_nearest = reorder_module._nearest_neighbor(original, None, d.travel, RULES)
    assert validate_route([first_nearest], d, RULES).route is None

    order = reorder_day(original, SATURDAY, d, RULES)

    assert closed_places([order], d) == {(1, 2), (1, 3), (1, 4)}
    assert minutes(order, d) <= minutes(original, d)


@pytest.mark.parametrize("early", range(1, 150))
def test_no_check_starts_after_the_deadline_in_the_2_opt_sweep(
    early: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-04 (review of #125): time passes while orders are priced and sorted, not only when the
    clock is read. Every timeline check of the 2-opt sweep must start before the deadline; the
    checks of the original order and of nearest neighbor run in any case (R-04's fallback)."""
    ticks = [0]

    def clock() -> float:
        ticks[0] += 1
        return 0.0 if ticks[0] <= early else 100.0

    started: list[tuple[bool, float]] = []
    sweeping = [False]
    original_cost = reorder_module.day_travel_minutes
    original_closed = reorder_module._closed

    def priced(*args: object, **kwargs: object) -> int:
        ticks[0] += 1  # pricing takes time too
        return original_cost(*args, **kwargs)  # type: ignore[arg-type]

    def checked(*args: object, **kwargs: object) -> object:
        started.append((sweeping[0], 0.0 if ticks[0] <= early else 100.0))
        return original_closed(*args, **kwargs)  # type: ignore[arg-type]

    def first_clock_read() -> float:
        sweeping[0] = True  # the sweep starts at the first clock reading
        return clock()

    monkeypatch.setattr(reorder_module, "day_travel_minutes", priced)
    monkeypatch.setattr(reorder_module, "_closed", checked)
    d = data(line(TRAP))

    reorder_day([4, 3, 2, 1], SATURDAY, d, RULES, deadline=50.0, clock=first_clock_read)

    assert all(time < 50.0 for in_sweep, time in started if in_sweep)


def test_two_opt_runs_while_the_deadline_is_not_reached() -> None:
    """R-04 (last review of #125): a deadline that is not reached does not stop 2-opt (FR-38)."""
    d = data(line(TRAP))

    order = reorder_day([4, 3, 2, 1], SATURDAY, d, RULES, deadline=50.0, clock=lambda: 0.0)

    assert order == [1, 3, 2, 4]


def test_a_shorter_order_that_does_not_fit_the_day_is_refused() -> None:
    """FR-38 (last review of #125): 2-1 fits the day with place 1 closed (reached after midnight).
    1-2 travels less, but waits for place 1 to open at 20:00, so the 2,000-minute visit 2 ends
    after 48:00. The day that fits stays."""
    evening = PlaceHours("verified", "museum", (OpeningInterval(5, 1200, 1320),))
    d = replace(data(line({1: 1, 2: 20}), hours={1: evening}), visit_minutes={1: 30, 2: 2000})
    assert validate_route([[2, 1]], d, RULES).route is not None
    assert validate_route([[1, 2]], d, RULES).route is None
    assert minutes([1, 2], d) < minutes([2, 1], d)

    assert reorder_day([2, 1], SATURDAY, d, RULES) == [2, 1]


def test_day_travel_counts_the_extra_minutes_of_a_car_ride() -> None:
    """CR-08: ordering compares the same times the timeline uses."""
    walking = {(1, 2): leg(25), (2, 1): leg(25), (1, 1): leg(0), (2, 2): leg(0)}
    driving = {(1, 2): leg(6), (2, 1): leg(6), (1, 1): leg(0), (2, 2): leg(0)}
    d = data(TravelTimes(walking, driving))
    rules = replace(RULES, times=DayPlanTimes(car_ride_minutes=10))

    assert day_travel_minutes([1, 2], d.travel, rules) == 16
