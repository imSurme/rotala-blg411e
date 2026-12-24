"""No request without the name of a visited place moves or drops it (CR-23 #301, FR-81).

Celil's measurement on #303: a 4-day trip with all five visits of day 1 marked as visited. Each
request plans the route again, and all five must still be on day 1 afterwards.
"""

import time
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session
from tests.integration.backend.generation.support import ScriptedLLM, answer, prompt_data
from tests.integration.backend.manual_edits.edit_data import DINNER, PLACES, PlaceSpec, add_spec
from tests.integration.backend.saved_routes.route_data import LUNCH, store_route, visit

from app.llm.client import LLMClient
from app.llm.edit_parser import RouteEdit
from app.models import VisitedPlace
from app.text_edits.apply import Applied, apply_without_llm
from app.text_edits.regenerate import regenerate

pytestmark = pytest.mark.integration

DAY_1 = ("topkapi", "archaeology", "hagia_sophia", "grand_bazaar", "spice_bazaar")
LATER = (("galata", "pera"), ("suleymaniye_mosque", "dolmabahce"), ("istanbul_modern", "camlica"))


def required_in_pairs(messages: list[dict[str, str]]) -> str:
    """The visited places alone on days 1 to 3, two a day, and one other place on day 4."""
    data = prompt_data(messages)
    required = data["trip"]["required_ids"]
    other = next(c["id"] for c in data["candidates"] if c["id"] not in required)
    return answer(required[:2], required[2:4], required[4:], [other])


NO_MUSEUMS = RouteEdit(category_weights={"museum": 0})
MORE_VIEWPOINTS = RouteEdit(category_weights={"viewpoint": 2})


@pytest.mark.parametrize(
    ("edit", "with_answer"),
    [
        pytest.param(RouteEdit(pace="relaxed"), None, id="relaxed_pace"),
        pytest.param(RouteEdit(budget_try=Decimal("9000.00")), None, id="lower_budget"),
        pytest.param(RouteEdit(transport_mode="transit"), None, id="transit"),
        pytest.param(NO_MUSEUMS, True, id="no_museums-llm_answer"),
        pytest.param(NO_MUSEUMS, False, id="no_museums-no_answer"),
        pytest.param(MORE_VIEWPOINTS, True, id="more_viewpoints-llm_answer"),
        pytest.param(MORE_VIEWPOINTS, False, id="more_viewpoints-own_route"),
    ],
)
def test_the_visited_places_of_day_1_stay_on_day_1(
    db_session: Session,
    make_user: Callable[..., Any],
    api_settings: Any,
    edit: RouteEdit,
    with_answer: bool | None,  # None: the change needs no route LLM (Q-82)
) -> None:
    places = {k: add_spec(db_session, PLACES[k]) for k in (*DAY_1, *(k for d in LATER for k in d))}
    fees = {"topkapi": "1500.00", "archaeology": "600.00", "dolmabahce": "1800.00"}
    route = store_route(
        db_session,
        make_user("caner@example.com"),
        [
            [*(visit(places[k], fees.get(k, "0.00")) for k in day), LUNCH, DINNER]
            for day in (DAY_1, *LATER)
        ],
        interests=("palace", "museum", "place_of_worship", "market", "viewpoint"),
    )
    db_session.execute(
        text("UPDATE routes SET pace = 'intensive' WHERE id = :id"), {"id": route.id}
    )
    db_session.refresh(route)
    visited = {places[k] for k in DAY_1}
    db_session.add_all(VisitedPlace(route_id=route.id, place_id=p) for p in visited)
    db_session.flush()
    deadline = time.monotonic() + 25

    if edit.category_weights:
        client = LLMClient(
            ("gemini/gemini-3.5-flash-lite",),
            lambda _: None,
            completion=ScriptedLLM(required_in_pairs),
        )
        result = regenerate(
            db_session,
            route,
            edit,
            settings=api_settings,
            llm=client if with_answer else None,
            attempts_left=1,
            ors=None,
            deadline=deadline,
        )
    else:
        result = apply_without_llm(
            db_session, route, edit, settings=api_settings, client=None, deadline=deadline
        )

    assert isinstance(result, Applied)
    days = [{s.place_id for s in day.stops if s.place_id is not None} for day in result.plan.days]
    assert visited <= days[0]
    assert all(days)
    assert result.merged.constraints["required_place_ids"] == []
    assert not [n for n in result.notices if n.place_id is not None]


ALL_DAY = (0, 1440, None)


@pytest.mark.parametrize(
    ("edit", "with_answer"),
    [
        pytest.param(RouteEdit(budget_try=Decimal("100.00")), False, id="lower_budget"),
        pytest.param(RouteEdit(category_weights={"park": 2}), True, id="more_parks-llm_answer"),
    ],
)
def test_a_late_lunch_does_not_exchange_a_visited_place(
    db_session: Session,
    make_user: Callable[..., Any],
    api_settings: Any,
    edit: RouteEdit,
    with_answer: bool,
) -> None:
    """Review of #310 (İbrahim): the repair exchanged a visited place for a late lunch on day 2
    (FR-39, CR-25). It then went back to its day, but the place that came instead stayed there
    too, and the day was overloaded."""

    def add(name: str, category: str, minutes: int, hours: Any = ALL_DAY) -> int:
        spec = PlaceSpec(name, name, category, 41.01, 28.98, visit_minutes=minutes, hours=hours)
        return add_spec(db_session, spec)

    # Day 2 has no time for lunch until the museum closes at 14:40, and day 1 is full (310 of 420
    # minutes), so only an exchange helps.
    square, forest = add("Square", "park", 60), add("Forest", "park", 250)
    garden, museum = add("Garden", "park", 150), add("Museum", "museum", 180, (540, 880, None))
    planned = ((square, forest), (garden, museum))
    route = store_route(
        db_session,
        make_user("caner@example.com"),
        [[*(visit(p, "0.00") for p in day), LUNCH, DINNER] for day in planned],
        interests=("park", "museum"),
    )
    db_session.execute(text("UPDATE routes SET pace = 'normal' WHERE id = :id"), {"id": route.id})
    db_session.refresh(route)
    db_session.add(VisitedPlace(route_id=route.id, place_id=square))
    db_session.flush()
    deadline = time.monotonic() + 25

    if with_answer:
        client = LLMClient(
            ("gemini/gemini-3.5-flash-lite",),
            lambda _: None,
            completion=ScriptedLLM(answer(*planned)),
        )
        result = regenerate(
            db_session,
            route,
            edit,
            settings=api_settings,
            llm=client,
            attempts_left=1,
            ors=None,
            deadline=deadline,
        )
    else:
        result = apply_without_llm(
            db_session, route, edit, settings=api_settings, client=None, deadline=deadline
        )

    assert isinstance(result, Applied)
    days = [{s.place_id for s in day.stops if s.place_id is not None} for day in result.plan.days]
    assert square in days[0]
    assert set().union(*days) == {square, forest, garden, museum}
    codes = {w.code for w in result.plan.warnings}
    assert "DAY_OVERLOADED" not in codes
    assert "MEAL_OUTSIDE_WINDOW" not in codes  # the forest and the museum change days instead
