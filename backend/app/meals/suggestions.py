"""Choosing a dish for each meal break (CR-06, issue #178, R18).

Computed when a route is read, never stored: after a manual or text edit every break still gets
a dish, and the dish follows the visits around it. No LLM call; the same route always gets the
same dishes.
"""

from collections.abc import Mapping, Sequence

from app.llm.areas import AreaName, area_of
from app.meals.dishes import AREA_DISHES, CITY_WIDE, Dish, Meal
from app.schemas.route import MealSuggestion, RouteDay, RouteStop
from app.schemas.trip import BudgetLevel

_MEALS: tuple[Meal, ...] = ("Lunch", "Dinner")


def _area(
    stops: Sequence[RouteStop], index: int, places: Mapping[int, tuple[float, float]]
) -> AreaName | None:
    """The area of the visit just before the break, or for a break before the first visit, the
    one after it; None without a visit of a known place."""
    before = [s for s in reversed(stops[:index]) if s.place_id is not None]
    after = [s for s in stops[index + 1 :] if s.place_id is not None]
    for stop in (*before[:1], *after[:1]):
        point = places.get(stop.place_id) if stop.place_id is not None else None
        if point is not None:
            return area_of(*point)
    return None


def _candidates(area: AreaName | None, meal: Meal, level: BudgetLevel) -> list[Dish]:
    """The area's dishes for this meal and level, then the city-wide ones."""
    fitting = [d for d in AREA_DISHES if area in d.areas] + list(CITY_WIDE)
    return [d for d in fitting if meal in d.meals and level in d.levels]


def suggest_dishes(
    days: Sequence[RouteDay],
    places: Mapping[int, tuple[float, float]],
    budget_level: BudgetLevel,
) -> list[RouteDay]:
    """The days with a dish on every lunch and dinner break. Implements FR-37 (CR-06).

    The dish fits the area of the visit just before the break (or, before the first visit, the
    one after it) and the budget level: the first of the area's dishes, then of the city-wide
    ones, that the same meal of the day before did not get. `places` gives (lat, lon) by
    `place_id`. The cost and the label of a break do not change; the given days are not changed.
    """
    previous: dict[str, str] = {}
    result: list[RouteDay] = []
    for day in days:
        today: dict[str, str] = {}
        stops: list[RouteStop] = []
        for index, stop in enumerate(day.stops):
            meal = stop.label if stop.kind == "meal" else None
            if meal not in _MEALS:
                stops.append(stop)
                continue
            options = _candidates(_area(day.stops, index, places), meal, budget_level)
            dish = next((d for d in options if d.code != previous.get(meal)), None)
            if dish is None:
                stops.append(stop)
                continue
            today[meal] = dish.code
            suggestion = MealSuggestion(code=dish.code, name=dish.name, name_en=dish.name_en)
            stops.append(stop.model_copy(update={"suggestion": suggestion}))
        previous = today
        result.append(day.model_copy(update={"stops": stops}))
    return result
