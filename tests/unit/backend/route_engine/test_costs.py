"""WBS-5.2b: fee lookup, meal and transport estimates, total cost and budget warnings (no database).

Fee rules: BR-01 and DatabaseSchema.md §3.1 / §3.7 (b). Amounts: BR-11. Budget: FR-35, BR-05.
"""

from decimal import Decimal
from typing import Any

import pytest

from app.core.config import Settings
from app.route_engine.costs import (
    DayPlanCosts,
    Fee,
    FeeRow,
    PlaceFees,
    check_costs,
    day_plan_costs,
    lookup_fee,
)
from app.route_engine.warning_codes import (
    BUDGET_BELOW_ESTIMATES,
    BUDGET_EXCEEDED,
    BUDGET_INCOMPLETE,
    FEE_ASSUMED_FREE,
    FEE_SYNTHETIC,
    FEE_UNKNOWN,
)
from app.schemas.admission_pricing import FeeQuote
from app.schemas.route import Route, RouteWarning

RATE = Decimal("40.00")


def fees(*rows: FeeRow, default: str | None = None, status: str = "default") -> PlaceFees:
    return PlaceFees(
        rows=rows,
        default_fee_try=None if default is None else Decimal(default),
        fee_status=status,
    )


TOPKAPI = fees(
    FeeRow("foreign", Decimal("2750.00"), "TRY", False),
    FeeRow("standard", Decimal("600.00"), "TRY", False),
)
MUSEUM_A = fees(  # validation.feature @FR-35: 20 EUR for foreign visitors, 300 TL for citizens
    FeeRow("foreign", Decimal("20.00"), "EUR", False),
    FeeRow("citizen", Decimal("300.00"), "TRY", False),
)
SYNTHETIC_MUSEUM = fees(FeeRow("standard", Decimal("150.00"), "TRY", True))
FREE_PARK = fees(default="0.00")  # free by the category default: assumed free (Q-53)
FREE_KNOWN = fees(FeeRow("standard", Decimal("0.00"), "TRY", False), status="verified")
GATELESS_MONUMENT = fees(default=None, status="default")  # CR-14: gateless open-air monument
UNKNOWN = fees(status="unknown")


# --- BR-01 fee lookup -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("place", "visitor_type", "amount", "synthetic"),
    [
        (TOPKAPI, "foreign", "2750.00", False),  # the visitor type's own row
        (TOPKAPI, "citizen", "600.00", False),  # no citizen row: the standard row
        (MUSEUM_A, "foreign", "800.00", False),  # 20 EUR x 40.00
        (MUSEUM_A, "citizen", "300.00", False),
        (SYNTHETIC_MUSEUM, "foreign", "150.00", True),
        (FREE_PARK, "citizen", "0.00", False),  # the category default; 0 = free
        (GATELESS_MONUMENT, "foreign", "0.00", False),  # CR-14: gateless monument default; 0 = free
        (UNKNOWN, "foreign", None, False),  # unknown, never 0
        (
            fees(FeeRow("foreign", Decimal("10"), "TRY", False), default="25"),
            "citizen",
            "25.00",
            False,
        ),
    ],
)
def test_lookup_fee_follows_br_01(
    place: PlaceFees, visitor_type: str, amount: str | None, synthetic: bool
) -> None:
    fee = lookup_fee(place, visitor_type, RATE)  # type: ignore[arg-type]
    assert fee.amount_try == (None if amount is None else Decimal(amount))
    assert fee.synthetic is synthetic


EUR_ROW = FeeRow("foreign", Decimal("20.00"), "EUR", False)
TRY_ROW = FeeRow("foreign", Decimal("150.00"), "TRY", False)
STANDARD_ROW = FeeRow("standard", Decimal("90.00"), "TRY", False)
KEPT_QUOTE = FeeQuote(amount_try=Decimal("70.00"), status="synthetic")


@pytest.mark.parametrize(
    ("place", "rate", "expected"),
    [
        pytest.param(fees(EUR_ROW), 40.0, TypeError, id="path-1-float-rate"),
        pytest.param(
            PlaceFees((TRY_ROW,), None, retained_quote=KEPT_QUOTE),
            RATE,
            Fee(Decimal("70.00"), synthetic=True),
            id="path-2-kept-quote",
        ),
        pytest.param(fees(EUR_ROW), RATE, Fee(Decimal("800.00"), row=EUR_ROW), id="path-3-eur"),
        pytest.param(fees(TRY_ROW), RATE, Fee(Decimal("150.00"), row=TRY_ROW), id="path-4-try"),
        pytest.param(
            fees(STANDARD_ROW),
            RATE,
            Fee(Decimal("90.00"), row=STANDARD_ROW),
            id="path-5-standard-row",
        ),
        pytest.param(
            fees(), RATE, Fee(Decimal("0.00"), assumed_free=True), id="path-6-gateless-monument"
        ),
        pytest.param(
            fees(default="25"),
            RATE,
            Fee(Decimal("25.00"), assumed_free=True),
            id="path-7-category-default",
        ),
        pytest.param(
            fees(default="25", status="osm"),
            RATE,
            Fee(Decimal("25.00"), assumed_free=True),
            id="path-8-known-status-without-row",
        ),
        pytest.param(fees(status="osm"), RATE, Fee(None), id="path-9-no-row-no-default"),
        pytest.param(fees(default="25", status="unknown"), RATE, Fee(None), id="path-10-unknown"),
    ],
)
def test_lookup_fee_basis_paths(place: PlaceFees, rate: Any, expected: Any) -> None:
    """The ten basis paths of `lookup_fee`, the white-box example of the Test Specification
    (§2.4.2, #237); V(G) = 10."""
    if expected is TypeError:
        with pytest.raises(TypeError, match="Decimal"):
            lookup_fee(place, "foreign", rate)
    else:
        assert lookup_fee(place, "foreign", rate) == expected


def test_euro_amounts_are_rounded_half_up_to_two_decimals() -> None:
    place = fees(FeeRow("foreign", Decimal("12.35"), "EUR", False))
    assert lookup_fee(place, "foreign", Decimal("38.47")).amount_try == Decimal(
        "475.10"
    )  # 475.1045
    assert lookup_fee(place, "foreign", Decimal("38.50")).amount_try == Decimal("475.48")  # .475
    # 473.005: half up gives .01; banker's rounding would give .00 (SQL round() is half up).
    assert lookup_fee(place, "foreign", Decimal("38.30")).amount_try == Decimal("473.01")


def test_a_float_rate_is_rejected() -> None:
    with pytest.raises(TypeError, match="Decimal"):
        lookup_fee(MUSEUM_A, "foreign", 40.0)  # type: ignore[arg-type]


def test_gateless_monument_is_assumed_free_while_gated_historic_is_unknown() -> None:
    # CR-14 (#195): historic/attraction have default_fee_try=None; fee_status='default' resolves
    # to 0.00 TRY with FEE_ASSUMED_FREE, while fee_status='unknown' stays None with FEE_UNKNOWN.
    monument_fee = lookup_fee(GATELESS_MONUMENT, "foreign", RATE)
    assert monument_fee.amount_try == Decimal("0.00")
    assert monument_fee.assumed_free is True

    gated_fee = lookup_fee(UNKNOWN, "foreign", RATE)
    assert gated_fee.amount_try is None
    assert gated_fee.assumed_free is False

    places_map = {2: FREE_KNOWN, 10: GATELESS_MONUMENT, 11: UNKNOWN}
    free_trip = route(day_of(10, 2))
    free_res = check_costs(
        free_trip,
        places=places_map,
        visitor_type="foreign",
        budget_try=Decimal("3000"),
        plan=ECONOMY,
        eur_try_rate=RATE,
    )
    assert free_res.complete is True
    assert free_res.route.days[0].stops[0].cost_try == Decimal("0.00")
    assert codes(free_res.warnings) == [(FEE_ASSUMED_FREE, 1, 1)]

    unknown_trip = route(day_of(11, 2))
    unknown_res = check_costs(
        unknown_trip,
        places=places_map,
        visitor_type="foreign",
        budget_try=Decimal("3000"),
        plan=ECONOMY,
        eur_try_rate=RATE,
    )
    assert unknown_res.complete is False
    assert unknown_res.route.days[0].stops[0].cost_try is None
    assert codes(unknown_res.warnings) == [(FEE_UNKNOWN, 1, 1), (BUDGET_INCOMPLETE, None, None)]


# --- BR-11 amounts ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("level", "lunch", "dinner", "transport"),
    [
        ("economy", "350.00", "500.00", "200.00"),
        ("mid_range", "800.00", "1200.00", "500.00"),
        ("high", "1800.00", "3000.00", "1000.00"),
    ],
)
def test_day_plan_costs_have_the_br_11_defaults(
    level: str, lunch: str, dinner: str, transport: str
) -> None:
    plan = day_plan_costs(Settings(_env_file=None), level)  # type: ignore[arg-type]
    assert plan == DayPlanCosts(Decimal(lunch), Decimal(dinner), Decimal(transport))
    assert plan.per_day == Decimal(lunch) + Decimal(dinner) + Decimal(transport)


def test_day_plan_costs_come_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LUNCH_TRY_ECONOMY", "375.50")
    monkeypatch.setenv("TRANSPORT_TRY_ECONOMY", "220")
    plan = day_plan_costs(Settings(_env_file=None), "economy")
    assert plan == DayPlanCosts(Decimal("375.50"), Decimal("500.00"), Decimal("220"))


def test_a_negative_estimate_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DINNER_TRY_HIGH", "-1")
    with pytest.raises(ValueError, match="dinner_try_high"):
        Settings(_env_file=None)


# --- FR-35 total cost and budget --------------------------------------------------------------

ECONOMY = DayPlanCosts(Decimal("350.00"), Decimal("500.00"), Decimal("200.00"))  # 1,050 a day


def visit(position: int, place_id: int, arrive: int) -> dict[str, Any]:
    return {
        "position": position,
        "kind": "visit",
        "place_id": place_id,
        "arrival_minute": arrive,
        "departure_minute": arrive + 30,
    }


def meal(position: int, label: str, arrive: int, cost: str | None) -> dict[str, Any]:
    return {
        "position": position,
        "kind": "meal",
        "label": label,
        "arrival_minute": arrive,
        "departure_minute": arrive + 60,
        "cost_try": cost,
    }


def day_of(first_place: int, second_place: int) -> list[dict[str, Any]]:
    return [
        visit(1, first_place, 600),
        meal(2, "Lunch", 720, "350.00"),
        visit(3, second_place, 840),
        meal(4, "Dinner", 1080, "500.00"),
    ]


def route(*days: list[dict[str, Any]]) -> Route:
    return Route.model_validate(
        {
            "days": [{"day_number": n, "stops": stops} for n, stops in enumerate(days, start=1)],
            "total_cost_try": "0",
            "total_travel_minutes": 0,
        }
    )


PLACES = {1: TOPKAPI, 2: FREE_KNOWN, 3: MUSEUM_A, 4: UNKNOWN, 5: SYNTHETIC_MUSEUM, 6: FREE_KNOWN}


def codes(warnings: list[RouteWarning]) -> list[tuple[str, int | None, int | None]]:
    return [(w.code, w.day, w.position) for w in warnings]


def test_total_is_fees_plus_meals_plus_transport_per_day() -> None:
    trip = route(day_of(1, 2), day_of(3, 6))  # foreign: 2750 + 0 + 800 + 0

    result = check_costs(
        trip,
        places=PLACES,
        visitor_type="foreign",
        budget_try=Decimal("6000"),
        plan=ECONOMY,
        eur_try_rate=RATE,
    )

    assert result.total_try == Decimal("3550.00") + 2 * Decimal("1050.00")
    assert result.complete
    assert result.warnings == []
    costs = [stop.cost_try for day in result.route.days for stop in day.stops]
    assert costs == [Decimal(v) for v in ("2750", "350", "0", "500", "800", "350", "0", "500")]
    assert result.route.total_cost_try == result.total_try


def test_the_visitor_type_selects_the_fee() -> None:
    trip = route(day_of(3, 2))
    citizen = check_costs(
        trip,
        places=PLACES,
        visitor_type="citizen",
        budget_try=Decimal("5000"),
        plan=ECONOMY,
        eur_try_rate=RATE,
    )
    assert citizen.route.days[0].stops[0].cost_try == Decimal("300.00")


def test_known_costs_over_the_budget_give_budget_exceeded() -> None:
    # validation.feature @FR-39 setup: 2 economy days, a paid tower makes 3,250 over 3,000.
    trip = route(day_of(1, 2), day_of(6, 3))  # 2750 + 0 + 0 + 800 + 2100 = 5650
    result = check_costs(
        trip,
        places=PLACES,
        visitor_type="foreign",
        budget_try=Decimal("3000"),
        plan=ECONOMY,
        eur_try_rate=RATE,
    )
    assert codes(result.warnings) == [(BUDGET_EXCEEDED, None, None)]


@pytest.mark.parametrize(
    ("budget", "expected"),
    [("1049.99", [BUDGET_EXCEEDED]), ("1050.00", []), ("1050.01", [])],
    ids=["below", "equal", "above"],
)
def test_a_total_of_1050_against_a_budget_below_equal_and_above(
    budget: str, expected: list[str]
) -> None:
    """Three points of FR-35's limit; below it the estimates are not covered either (BR-05)."""
    result = check_costs(
        route(day_of(2, 6)),  # 0 + 0 + 1050
        places=PLACES,
        visitor_type="foreign",
        budget_try=Decimal(budget),
        plan=ECONOMY,
        eur_try_rate=RATE,
    )
    assert [w.code for w in result.warnings if w.code != BUDGET_BELOW_ESTIMATES] == expected


def test_a_total_equal_to_the_budget_is_within_budget() -> None:
    trip = route(day_of(2, 6))  # 0 + 0 + 1050
    result = check_costs(
        trip,
        places=PLACES,
        visitor_type="foreign",
        budget_try=Decimal("1050.00"),
        plan=ECONOMY,
        eur_try_rate=RATE,
    )
    assert result.warnings == []


@pytest.mark.parametrize(
    ("paid_place", "known", "expected_route_codes"),
    [
        # validation.feature @FR-35 @FR-42 outline: known costs below / above the 3,000 budget.
        (2, "1050.00", [BUDGET_INCOMPLETE]),  # a free place + estimates
        # Known costs over the budget: only "budget exceeded" (FR-35 v0.8, PO on #18, 8 Nov).
        (1, "3800.00", [BUDGET_EXCEEDED]),  # Topkapı 2,750 + estimates
    ],
)
def test_an_unknown_fee_makes_the_total_a_lower_bound(
    paid_place: int, known: str, expected_route_codes: list[str]
) -> None:
    trip = route(day_of(paid_place, 4))  # place 4 has no fee
    result = check_costs(
        trip,
        places=PLACES,
        visitor_type="foreign",
        budget_try=Decimal("3000"),
        plan=ECONOMY,
        eur_try_rate=RATE,
    )
    assert result.total_try == Decimal(known)
    assert not result.complete
    assert result.route.days[0].stops[2].cost_try is None  # unknown, never 0
    assert codes(result.warnings) == [
        (FEE_UNKNOWN, 1, 3),
        *((code, None, None) for code in expected_route_codes),
    ]


def test_a_synthetic_fee_gets_a_warning_and_counts() -> None:
    trip = route(day_of(5, 2))
    result = check_costs(
        trip,
        places=PLACES,
        visitor_type="foreign",
        budget_try=Decimal("5000"),
        plan=ECONOMY,
        eur_try_rate=RATE,
    )
    assert result.total_try == Decimal("150.00") + Decimal("1050.00")
    assert codes(result.warnings) == [(FEE_SYNTHETIC, 1, 1)]


def test_a_budget_below_the_meal_and_transport_estimates_gets_its_own_warning() -> None:
    # validation.feature @FR-40: 2 economy days at 1,050 a day, budget 1,500.
    trip = route(day_of(2, 6), day_of(7, 8))
    free = {place: FREE_KNOWN for place in (2, 6, 7, 8)}
    result = check_costs(
        trip,
        places=free,
        visitor_type="foreign",
        budget_try=Decimal("1500"),
        plan=ECONOMY,
        eur_try_rate=RATE,
    )
    assert codes(result.warnings) == [
        (BUDGET_BELOW_ESTIMATES, None, None),
        (BUDGET_EXCEEDED, None, None),
    ]


def test_a_meal_without_a_cost_is_an_error() -> None:
    trip = route([visit(1, 2, 600), meal(2, "Lunch", 720, None)])
    with pytest.raises(ValueError, match="meal"):
        check_costs(
            trip,
            places=PLACES,
            visitor_type="foreign",
            budget_try=Decimal("5000"),
            plan=ECONOMY,
            eur_try_rate=RATE,
        )


def test_a_visit_to_a_place_without_loaded_fees_is_an_error() -> None:
    trip = route([visit(1, 99, 600)])
    with pytest.raises(KeyError, match="99"):
        check_costs(
            trip,
            places=PLACES,
            visitor_type="foreign",
            budget_try=Decimal("5000"),
            plan=ECONOMY,
            eur_try_rate=RATE,
        )


def test_the_priced_route_with_its_warnings_is_a_valid_route() -> None:
    trip = route(day_of(1, 4), day_of(5, 3))
    result = check_costs(
        trip,
        places=PLACES,
        visitor_type="foreign",
        budget_try=Decimal("100"),
        plan=ECONOMY,
        eur_try_rate=RATE,
    )
    Route.model_validate(
        result.route.model_dump() | {"warnings": [w.model_dump() for w in result.warnings]}
    )


# --- Q-53 and Q-59: a fee from the category default --------------------------------------------


def test_a_fee_from_the_category_default_is_assumed_free() -> None:
    fee = lookup_fee(FREE_PARK, "foreign", RATE)
    assert fee.amount_try == Decimal("0.00")
    assert fee.assumed_free
    assert not lookup_fee(FREE_KNOWN, "foreign", RATE).assumed_free  # its own 0 TL fee


def test_a_place_whose_fee_status_is_unknown_has_an_unknown_fee_not_the_default() -> None:
    """Q-59 (PO, 18 Nov): fee_status 'unknown' means unknown, even if the category default is 0."""
    paid_viewpoint = fees(default="0.00", status="unknown")
    fee = lookup_fee(paid_viewpoint, "foreign", RATE)
    assert fee.amount_try is None
    assert not fee.assumed_free


def test_own_fee_rows_win_over_the_fee_status() -> None:
    # A row for the visitor type or a standard row is used whatever the place's fee_status.
    place = fees(
        FeeRow("standard", Decimal("120.00"), "TRY", False), default="0.00", status="unknown"
    )
    assert lookup_fee(place, "citizen", RATE).amount_try == Decimal("120.00")


def test_a_visit_with_an_assumed_free_fee_gets_fee_assumed_free() -> None:
    """Q-53 (PO on #36, 18 Nov): like HOURS_UNVERIFIED for default hours (BR-03)."""
    trip = route(day_of(1, 9))
    result = check_costs(
        trip,
        places={1: TOPKAPI, 9: FREE_PARK},
        visitor_type="foreign",
        budget_try=Decimal("6000"),
        plan=ECONOMY,
        eur_try_rate=RATE,
    )
    assert result.complete  # an assumed-free fee is a known amount, 0 TL
    assert codes(result.warnings) == [(FEE_ASSUMED_FREE, 1, 3)]


def test_fee_assumed_free_names_the_day_and_position_of_the_visit() -> None:
    """Review of #79: an assumed-free visit on day 2 is warned on day 2, not day 1."""
    trip = route(day_of(1, 2), day_of(9, 3))
    result = check_costs(
        trip,
        places={1: TOPKAPI, 2: TOPKAPI, 3: TOPKAPI, 9: FREE_PARK},
        visitor_type="foreign",
        budget_try=Decimal("20000"),
        plan=ECONOMY,
        eur_try_rate=RATE,
    )
    assert codes(result.warnings) == [(FEE_ASSUMED_FREE, 2, 1)]


def test_a_place_with_unknown_fee_status_gets_fee_unknown() -> None:
    trip = route(day_of(1, 9))
    result = check_costs(
        trip,
        places={1: TOPKAPI, 9: fees(default="0.00", status="unknown")},
        visitor_type="foreign",
        budget_try=Decimal("6000"),
        plan=ECONOMY,
        eur_try_rate=RATE,
    )
    assert not result.complete
    assert codes(result.warnings) == [(FEE_UNKNOWN, 1, 3), (BUDGET_INCOMPLETE, None, None)]


# --- Q-54 (#167): visits already paid by a palace ticket ---------------------------------------
# Hagia Irene costs 0 TL when Topkapı Palace is visited on the same day; the Painting Museum costs
# 0 TL when Dolmabahçe Palace is in the same route; both visitor types (PO, 15 Dec, #167).


def placed(identity: tuple[str, int], *rows: FeeRow, status: str = "verified") -> PlaceFees:
    return PlaceFees(rows=rows, default_fee_try=None, fee_status=status, identity=identity)


TOPKAPI_PALACE = placed(
    ("way", 335415778),
    FeeRow("foreign", Decimal("2750.00"), "TRY"),
    FeeRow("citizen", Decimal("500.00"), "TRY"),
)
HAGIA_IRENE = placed(
    ("relation", 4742554),
    FeeRow("foreign", Decimal("1050.00"), "TRY"),
    FeeRow("citizen", Decimal("350.00"), "TRY"),
)
DOLMABAHCE = placed(
    ("way", 24826707),
    FeeRow("foreign", Decimal("2000.00"), "TRY"),
    FeeRow("citizen", Decimal("250.00"), "TRY"),
)
PAINTING_MUSEUM = placed(
    ("way", 175523076),
    FeeRow("foreign", Decimal("600.00"), "TRY"),
    FeeRow("citizen", Decimal("200.00"), "TRY"),
)
PALACES = {
    1: TOPKAPI_PALACE,
    2: FREE_KNOWN,
    11: HAGIA_IRENE,
    12: DOLMABAHCE,
    13: PAINTING_MUSEUM,
    14: FREE_KNOWN,
}


def priced(trip: Route, visitor_type: str = "foreign", places: dict[int, PlaceFees] = PALACES):
    return check_costs(
        trip,
        places=places,
        visitor_type=visitor_type,  # type: ignore[arg-type]
        budget_try=Decimal("100000"),
        plan=ECONOMY,
        eur_try_rate=RATE,
    )


def cost_of(result: Any, place_id: int) -> Decimal | None:
    (cost,) = (s.cost_try for d in result.route.days for s in d.stops if s.place_id == place_id)
    return cost


@pytest.mark.parametrize("visitor_type", ["foreign", "citizen"])
def test_hagia_irene_is_free_on_the_day_of_topkapi_palace(visitor_type: str) -> None:
    result = priced(route(day_of(1, 11)), visitor_type)
    topkapi = {"foreign": Decimal("2750.00"), "citizen": Decimal("500.00")}[visitor_type]

    assert cost_of(result, 11) == Decimal("0.00")
    assert cost_of(result, 1) == topkapi
    assert result.total_try == topkapi + Decimal("1050.00")  # the palace and one day's estimates
    assert result.complete
    assert result.warnings == []


def test_hagia_irene_on_another_day_than_topkapi_palace_costs_its_own_ticket() -> None:
    result = priced(route(day_of(1, 2), day_of(11, 14)))
    assert cost_of(result, 11) == Decimal("1050.00")
    assert cost_of(result, 1) == Decimal("2750.00")


@pytest.mark.parametrize("visitor_type", ["foreign", "citizen"])
def test_the_painting_museum_is_free_with_dolmabahce_palace_on_any_day(visitor_type: str) -> None:
    result = priced(route(day_of(13, 2), day_of(12, 14)), visitor_type)
    assert cost_of(result, 13) == Decimal("0.00")
    assert (
        cost_of(result, 12)
        == {"foreign": Decimal("2000.00"), "citizen": Decimal("250.00")}[visitor_type]
    )


def test_without_their_palace_both_museums_cost_their_own_ticket() -> None:
    result = priced(route(day_of(11, 13)))
    assert cost_of(result, 11) == Decimal("1050.00")
    assert cost_of(result, 13) == Decimal("600.00")


def test_the_palace_ticket_does_not_cover_the_other_palaces_museum() -> None:
    result = priced(route(day_of(1, 13), day_of(12, 11)))  # Topkapı with the Painting Museum
    assert cost_of(result, 13) == Decimal("0.00")  # Dolmabahçe is in the route (day 2)
    assert cost_of(result, 11) == Decimal("1050.00")  # Topkapı is on day 1, Hagia Irene on day 2


def test_a_covered_visit_with_an_unknown_or_synthetic_fee_gets_no_fee_warning() -> None:
    unknown_irene = placed(("relation", 4742554), status="unknown")
    synthetic_museum = placed(("way", 175523076), FeeRow("standard", Decimal("100"), "TRY", True))
    result = priced(
        route(day_of(1, 11), day_of(12, 13)),
        places={**PALACES, 11: unknown_irene, 13: synthetic_museum},
    )
    assert cost_of(result, 11) == Decimal("0.00")
    assert cost_of(result, 13) == Decimal("0.00")
    assert result.complete
    assert result.warnings == []


def test_a_place_without_its_identity_is_priced_as_before() -> None:
    no_identity = {**PALACES, 1: TOPKAPI, 11: fees(FeeRow("foreign", Decimal("1050"), "TRY"))}
    result = priced(route(day_of(1, 11)), places=no_identity)
    assert cost_of(result, 11) == Decimal("1050.00")


@pytest.mark.parametrize("fee", [None, "0.00"], ids=["unknown", "free"])
def test_a_palace_without_a_paid_ticket_covers_nothing(fee: str | None) -> None:
    """Review of #235: as `price_admissions` does, only a ticket that is paid covers the museum."""
    rows = () if fee is None else (FeeRow("foreign", Decimal(fee), "TRY"),)
    status = "unknown" if fee is None else "verified"
    palace = placed(("way", 335415778), *rows, status=status)

    result = priced(route(day_of(1, 11)), places={**PALACES, 1: palace})

    assert cost_of(result, 11) == Decimal("1050.00")
    assert result.total_try == Decimal("1050.00") + Decimal("1050.00")
    assert result.complete is (fee is not None)
