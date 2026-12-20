"""A local dish for each meal break (CR-06, issue #178, R18). Tests FR-37 as changed by CR-06.

The dishes come from a fixed list written by the team (`app.meals.dishes`), chosen by the area of
the visit just before the break and the budget level, without the LLM; no restaurant, no price.
"""

from decimal import Decimal
from itertools import pairwise

import pytest

from app.llm.areas import AREA_NAMES, area_of
from app.meals import suggestions as suggestions_module
from app.meals.dishes import CITY_WIDE, DISHES, Dish
from app.meals.suggestions import suggest_dishes
from app.schemas.route import RouteDay, RouteStop
from app.schemas.trip import BudgetLevel

LEVELS: tuple[BudgetLevel, ...] = ("economy", "mid_range", "high")
MEALS = ("Lunch", "Dinner")

# (lat, lon) of places in four areas.
SULTANAHMET = (41.0086, 28.9802)  # Historic Peninsula
GALATA = (41.0256, 28.9741)  # Beyoğlu-Galata
ORTAKOY = (41.0473, 29.0270)  # Beşiktaş-Ortaköy
FAR_EUROPE = (41.1000, 28.8000)  # outer districts: no dish of its own


def visit(position: int, place_id: int) -> RouteStop:
    start = 540 + 70 * (position - 1)
    return RouteStop(
        position=position,
        kind="visit",
        place_id=place_id,
        arrival_minute=start,
        departure_minute=start + 60,
        cost_try=Decimal("0.00"),
    )


def meal(position: int, label: str) -> RouteStop:
    start = 540 + 70 * (position - 1)
    return RouteStop(
        position=position,
        kind="meal",
        label=label,
        arrival_minute=start,
        departure_minute=start + 60,
        cost_try=Decimal("800.00"),
    )


def day(number: int, *stops: RouteStop) -> RouteDay:
    return RouteDay(day_number=number, stops=list(stops))


def suggestions(days: list[RouteDay]) -> list[list[str | None]]:
    """The code of each meal's suggestion, per day."""
    return [
        [
            stop.suggestion.code if stop.suggestion else None
            for stop in d.stops
            if stop.kind == "meal"
        ]
        for d in days
    ]


def fits(dish: Dish, area: str | None, label: str, level: BudgetLevel) -> bool:
    return label in dish.meals and level in dish.levels and (not dish.areas or area in dish.areas)


class TestTheList:
    def test_every_dish_has_a_turkish_and_an_english_name_and_a_unique_code(self) -> None:
        codes = [dish.code for dish in DISHES]
        assert len(codes) == len(set(codes))
        for dish in DISHES:
            assert dish.name.strip(), dish.code
            assert dish.name_en.strip(), dish.code
            assert dish.meals, dish.code
            assert dish.levels, dish.code
            assert set(dish.meals) <= set(MEALS)
            assert set(dish.levels) <= set(LEVELS)
            assert set(dish.areas) <= set(AREA_NAMES), dish.code

    def test_no_name_has_a_price_or_a_digit(self) -> None:
        # Rotala never invents prices (charter): the cost stays the meal estimate (BR-11).
        for dish in DISHES:
            for text in (dish.name, dish.name_en):
                assert not any(c.isdigit() for c in text), text
                assert "₺" not in text, text
                assert "TL" not in text, text

    def test_a_dish_is_for_lunch_or_for_dinner(self) -> None:
        assert all(len(dish.meals) == 1 for dish in DISHES)

    def test_every_entry_is_a_dish_to_order_as_the_po_listed(self) -> None:
        # #220 review: a plate of meze and a soup alone are not a dish to try.
        by_code = {d.code: d for d in DISHES}
        assert "meze" not in by_code
        assert "mercimek_corbasi" not in by_code
        expected = {
            "hamsi_tava": (("Dinner",), ("mid_range", "high"), ("Beyoğlu-Galata", "Kadıköy")),
            "etli_nohut": (("Lunch",), ("economy",), ()),
            "tantuni": (("Dinner",), ("economy", "mid_range"), ()),
            "midye_dolma": (("Dinner",), ("economy",), ("Kadıköy",)),
        }
        for code, (meals, levels, areas) in expected.items():
            dish = by_code[code]
            assert (dish.meals, dish.levels, dish.areas) == (meals, levels, areas), code
        assert "Beyoğlu-Galata" in by_code["balik_ekmek"].areas

    @pytest.mark.parametrize("label", MEALS)
    @pytest.mark.parametrize("level", LEVELS)
    def test_the_city_wide_list_has_two_dishes_for_each_meal_and_level(
        self, label: str, level: BudgetLevel
    ) -> None:
        # Two, so that the same meal of two days in a row can always differ.
        assert len([d for d in CITY_WIDE if label in d.meals and level in d.levels]) >= 2


class TestTheChoice:
    @pytest.fixture
    def places(self) -> dict[int, tuple[float, float]]:
        return {1: SULTANAHMET, 2: GALATA, 3: ORTAKOY, 4: FAR_EUROPE, 5: SULTANAHMET, 6: GALATA}

    @pytest.mark.parametrize("level", LEVELS)
    def test_every_lunch_and_dinner_gets_a_dish_of_its_meal_and_budget_level(
        self, places: dict[int, tuple[float, float]], level: BudgetLevel
    ) -> None:
        days = [day(1, visit(1, 1), meal(2, "Lunch"), visit(3, 2), meal(4, "Dinner"))]

        (planned,) = suggest_dishes(days, places, level)

        lunch, dinner = planned.stops[1].suggestion, planned.stops[3].suggestion
        assert lunch is not None
        assert dinner is not None
        by_code = {d.code: d for d in DISHES}
        assert fits(by_code[lunch.code], area_of(*SULTANAHMET), "Lunch", level) or fits(
            by_code[lunch.code], None, "Lunch", level
        )
        assert fits(by_code[dinner.code], area_of(*GALATA), "Dinner", level) or fits(
            by_code[dinner.code], None, "Dinner", level
        )

    def test_the_dish_comes_from_the_area_of_the_visit_just_before_the_break(
        self, places: dict[int, tuple[float, float]]
    ) -> None:
        days = [day(1, visit(1, 1), visit(2, 3), meal(3, "Lunch"), visit(4, 2))]

        (planned,) = suggest_dishes(days, places, "economy")

        chosen = planned.stops[2].suggestion
        assert chosen is not None
        assert "Beşiktaş-Ortaköy" in next(d for d in DISHES if d.code == chosen.code).areas

    def test_a_visit_before_the_break_without_a_point_gives_a_city_wide_dish(
        self, places: dict[int, tuple[float, float]]
    ) -> None:
        # Place 99 has no point; the visit after the break (Ortaköy) is not used (#220 review).
        days = [day(1, visit(1, 99), meal(2, "Lunch"), visit(3, 3))]

        (planned,) = suggest_dishes(days, places, "economy")

        chosen = planned.stops[1].suggestion
        assert chosen is not None
        assert chosen.code in {d.code for d in CITY_WIDE}

    def test_a_break_before_the_first_visit_takes_the_area_of_the_visit_after_it(
        self, places: dict[int, tuple[float, float]]
    ) -> None:
        days = [day(1, meal(1, "Lunch"), visit(2, 3))]

        (planned,) = suggest_dishes(days, places, "economy")

        chosen = planned.stops[0].suggestion
        assert chosen is not None
        assert "Beşiktaş-Ortaköy" in next(d for d in DISHES if d.code == chosen.code).areas

    def test_an_area_without_its_own_dish_gets_a_city_wide_one(
        self, places: dict[int, tuple[float, float]]
    ) -> None:
        days = [day(1, visit(1, 4), meal(2, "Lunch"), visit(3, 4), meal(4, "Dinner"))]

        (planned,) = suggest_dishes(days, places, "high")

        city = {d.code for d in CITY_WIDE}
        assert {s.suggestion.code for s in planned.stops if s.suggestion} <= city

    @pytest.mark.parametrize("level", LEVELS)
    def test_no_dish_of_a_day_is_suggested_again_the_next_day(
        self, places: dict[int, tuple[float, float]], level: BudgetLevel
    ) -> None:
        # Seven days in the same area: the area's first dish would win every day.
        days = [
            day(n, visit(1, 1), meal(2, "Lunch"), visit(3, 5), meal(4, "Dinner"))
            for n in range(1, 8)
        ]
        planned = suggestions(suggest_dishes(days, places, level))

        for before, after in pairwise(planned):
            # R18: not the same suggestion on two days in a row, whatever the meal (#220 review).
            assert not set(before) & set(after)
        assert all(code is not None for codes in planned for code in codes)

    @pytest.mark.parametrize("level", LEVELS)
    @pytest.mark.parametrize("label", MEALS)
    def test_a_week_in_one_area_gets_every_fitting_dish_before_a_repeat(
        self, places: dict[int, tuple[float, float]], level: BudgetLevel, label: str
    ) -> None:
        # #220 review: the old rule took the first two fitting dishes in turn, A/B/A/B.
        days = [
            day(n, visit(1, 1), meal(2, "Lunch"), visit(3, 5), meal(4, "Dinner"))
            for n in range(1, 8)
        ]
        index = MEALS.index(label)

        chosen = [codes[index] for codes in suggestions(suggest_dishes(days, places, level))]

        fitting = {d.code for d in DISHES if fits(d, area_of(*SULTANAHMET), label, level)}
        first = chosen[: len(fitting)]
        assert len(set(first)) == len(first)
        if len(fitting) <= len(chosen):
            assert set(first) == fitting

    def test_the_rule_holds_even_if_a_dish_were_for_lunch_and_dinner(
        self, places: dict[int, tuple[float, float]], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # The list keeps lunch and dinner apart today; the choice must not rely on that.
        both = Dish("both", "her öğün", "any meal", ("Lunch", "Dinner"), ("economy",))
        lunch_only = Dish("lunch", "öğle", "lunch", ("Lunch",), ("economy",))
        dinner_only = Dish("dinner", "akşam", "dinner", ("Dinner",), ("economy",))
        dinner_two = Dish("dinner2", "akşam 2", "dinner 2", ("Dinner",), ("economy",))
        listed = (both, lunch_only, dinner_only, dinner_two)
        monkeypatch.setattr(suggestions_module, "AREA_DISHES", ())
        monkeypatch.setattr(suggestions_module, "CITY_WIDE", listed)
        days = [
            day(n, visit(1, 1), meal(2, "Lunch"), visit(3, 5), meal(4, "Dinner"))
            for n in range(1, 4)
        ]

        planned = suggestions(suggest_dishes(days, places, "economy"))

        assert planned == [["both", "dinner"], ["lunch", "dinner2"], ["both", "dinner"]]
        for before, after in pairwise(planned):
            assert not set(before) & set(after)

    def test_the_names_are_turkish_and_english_and_the_cost_stays(
        self, places: dict[int, tuple[float, float]]
    ) -> None:
        days = [day(1, visit(1, 2), meal(2, "Dinner"))]

        (planned,) = suggest_dishes(days, places, "economy")

        stop = planned.stops[1]
        assert stop.suggestion is not None
        dish = next(d for d in DISHES if d.code == stop.suggestion.code)
        assert (stop.suggestion.name, stop.suggestion.name_en) == (dish.name, dish.name_en)
        assert stop.cost_try == Decimal("800.00")
        assert stop.label == "Dinner"

    def test_the_choice_is_the_same_every_time_and_visits_get_none(
        self, places: dict[int, tuple[float, float]]
    ) -> None:
        days = [
            day(1, visit(1, 1), meal(2, "Lunch"), visit(3, 2), meal(4, "Dinner")),
            day(2, visit(1, 3), meal(2, "Lunch"), visit(3, 6), meal(4, "Dinner")),
        ]

        first, second = (
            suggest_dishes(days, places, "mid_range"),
            suggest_dishes(days, places, "mid_range"),
        )

        assert suggestions(first) == suggestions(second)
        assert all(s.suggestion is None for d in first for s in d.stops if s.kind == "visit")
        assert days[0].stops[1].suggestion is None  # the given days are not changed

    def test_a_day_without_visits_or_a_break_with_another_label_gets_no_dish(self) -> None:
        odd = meal(2, "Lunch").model_copy(update={"label": "Coffee"})
        days = [day(1, visit(1, 1), odd)]

        (planned,) = suggest_dishes(days, {1: SULTANAHMET}, "economy")

        assert planned.stops[1].suggestion is None
