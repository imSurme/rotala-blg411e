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
    """The area of the visit just before the break; for a break before the first visit, of the
    visit after it. None when that visit's point is unknown: the city-wide list is used then,
    never another visit's area (#220 review)."""
    before = [s.place_id for s in reversed(stops[:index]) if s.place_id is not None]
    after = [s.place_id for s in stops[index + 1 :] if s.place_id is not None]
    anchor = before[0] if before else after[0] if after else None
    point = places.get(anchor) if anchor is not None else None
    return area_of(*point) if point is not None else None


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
    one after it) and the budget level. Of the area's dishes, then the city-wide ones, it is the
    first not yet suggested in the trip; once every fitting dish was suggested, the first that
    neither the day before nor an earlier break of the same day got (R18; #220 review: a week in
    one area gets every fitting dish before a repeat). If every fitting dish was used the day
    before, the first one not used today is taken. `places` gives
    (lat, lon) by `place_id`. The cost and the label of a break do not change; the given days are
    not changed.
    """
    previous: set[str] = set()
    trip: set[str] = set()
    result: list[RouteDay] = []
    for day in days:
        today: set[str] = set()
        stops: list[RouteStop] = []
        for index, stop in enumerate(day.stops):
            meal = stop.label if stop.kind == "meal" else None
            if meal not in _MEALS:
                stops.append(stop)
                continue
            options = _candidates(_area(day.stops, index, places), meal, budget_level)
            fresh = [d for d in options if d.code not in today]
            dish = (
                next((d for d in fresh if d.code not in trip), None)
                or next((d for d in fresh if d.code not in previous), None)
                or next(iter(fresh), None)
            )
            if dish is None:
                stops.append(stop)
                continue
            today.add(dish.code)
            trip.add(dish.code)
            suggestion = MealSuggestion(code=dish.code, name=dish.name, name_en=dish.name_en)
            stops.append(stop.model_copy(update={"suggestion": suggestion}))
        previous = today
        result.append(day.model_copy(update={"stops": stops}))
    return result
