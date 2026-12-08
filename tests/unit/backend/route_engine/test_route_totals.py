"""The transport estimate and the day totals of a stored route (WBS-8.1, #115; no database).

FR-35 builds the total as the visits' fees + the meals + the daily transport estimate * days, so
the transport and each day's cost follow from the stored stops and total, in Decimal (NFR-28).
They do not change when the settings change after the route was planned.
"""

from decimal import Decimal

import pytest
from tests.unit.backend.route_engine.test_costs import (
    ECONOMY,
    PLACES,
    RATE,
    day_of,
    fees,
    meal,
    route,
    visit,
)

from app.route_engine.costs import DayPlanCosts, FeeRow, check_costs, split_total
from app.schemas.route import Route


def priced(trip: Route, plan: DayPlanCosts = ECONOMY, places: dict | None = None) -> Route:
    return check_costs(
        trip,
        places=PLACES if places is None else places,
        visitor_type="foreign",
        budget_try=Decimal("100000"),
        plan=plan,
        eur_try_rate=RATE,
    ).route


def test_the_transport_is_the_daily_estimate_times_the_days_and_each_day_gets_one() -> None:
    trip = priced(route(day_of(1, 2), day_of(3, 6)))  # foreign: 2750 + 0 | 800 + 0; meals 850 a day

    totals = split_total(trip)

    assert totals.transport_try == 2 * ECONOMY.transport_try
    assert [(day.day_number, day.transport_try) for day in totals.days] == [
        (1, Decimal("200.00")),
        (2, Decimal("200.00")),
    ]
    assert [day.cost_try for day in totals.days] == [
        Decimal("2750.00") + Decimal("850.00") + Decimal("200.00"),
        Decimal("800.00") + Decimal("850.00") + Decimal("200.00"),
    ]
    assert sum(day.cost_try for day in totals.days) == trip.total_cost_try


def test_with_an_unknown_fee_the_days_are_lower_bounds_that_add_up_to_the_total() -> None:
    trip = priced(route(day_of(1, 4), day_of(5, 2), day_of(6, 3)))  # place 4: unknown fee

    totals = split_total(trip)

    assert trip.days[0].stops[2].cost_try is None
    assert totals.transport_try == 3 * ECONOMY.transport_try
    assert totals.days[0].cost_try == Decimal("2750.00") + Decimal("850.00") + Decimal("200.00")
    assert sum(day.cost_try for day in totals.days) == trip.total_cost_try
    assert sum(day.transport_try for day in totals.days) == totals.transport_try


def test_amounts_that_floats_round_wrongly_still_add_up_exactly() -> None:
    cents = {
        place_id: fees(FeeRow("standard", Decimal("0.10" if place_id % 2 else "0.20"), "TRY"))
        for place_id in range(1, 7)
    }
    plan = DayPlanCosts(Decimal("0.10"), Decimal("0.20"), Decimal("0.10"))

    def day(first: int) -> list[dict]:
        lunch, dinner = meal(2, "Lunch", 720, "0.10"), meal(4, "Dinner", 1080, "0.20")
        return [visit(1, first, 600), lunch, visit(3, first + 1, 840), dinner]

    trip = priced(route(day(1), day(3), day(5)), plan, cents)

    totals = split_total(trip)

    assert 0.1 + 0.2 + 0.1 + 0.2 + 0.1 != 0.7  # what the page would get with floats
    assert [day.cost_try for day in totals.days] == [Decimal("0.70")] * 3
    assert totals.transport_try == Decimal("0.30")
    assert sum(day.cost_try for day in totals.days) == trip.total_cost_try == Decimal("2.10")


def test_a_free_transport_estimate_gives_zero_per_day() -> None:
    plan = DayPlanCosts(Decimal("350.00"), Decimal("500.00"), Decimal("0.00"))
    trip = priced(route(day_of(1, 2)), plan)

    totals = split_total(trip)

    assert totals.transport_try == Decimal("0.00")
    assert totals.days[0].transport_try == Decimal("0.00")
    assert totals.days[0].cost_try == trip.total_cost_try


@pytest.mark.parametrize(
    ("total", "problem"),
    [
        ("100.00", "below the known costs"),
        ("5250.01", "does not split equally"),  # 0.01 lira of transport over two days
    ],
)
def test_a_total_that_is_not_built_by_fr_35_is_an_error(total: str, problem: str) -> None:
    no_estimates = DayPlanCosts(Decimal("0.00"), Decimal("0.00"), Decimal("0.00"))
    trip = priced(route(day_of(1, 2), day_of(3, 6)), no_estimates)
    assert trip.total_cost_try == Decimal("5250.00")  # 2750 + 850 | 800 + 850, the meals as set
    broken = trip.model_copy(update={"total_cost_try": Decimal(total)})

    with pytest.raises(ValueError, match=problem):
        split_total(broken)
