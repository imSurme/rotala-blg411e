"""A text edit applied to the stored route without the route LLM (WBS-6.2, #144; Q-82, Q-84, Q-86).

Removals, additions, the budget, the walking limit and fewer days change the stored route (PO
decision of 14 Dec, Q-82):

1. The change is applied; the days with an addition or a removal are reordered (FR-38), and the
   route is recalculated with the planned costs of the visits that stay (FR-43, BR-01).
2. Without a failed check of FR-34 to FR-36 that is all: the days the traveler did not touch stay
   as they are and a gap is not filled.
3. With one, the route is repaired (FR-39): never a required place, and the visits that stay keep
   their planned costs; a day that still does not fit leaves the route unchanged (like Q-69).

No LLM is called on this path. The routing service is not used either (`client=None`): every leg
is a straight-line estimate (FR-32), which is information, not a violation.
"""

import time
from collections.abc import Callable, Sequence
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session
from tests.integration.backend.manual_edits.edit_data import (
    PLACES,
    PlaceSpec,
    add_filler,
    add_spec,
)
from tests.integration.backend.saved_routes.route_data import LUNCH, store_route, visit

from app.llm.edit_parser import PlaceAddition, RouteEdit
from app.manual_edits.service import DayDoesNotFitError
from app.models import Route, VisitedPlace
from app.route_engine.repair import Repair
from app.route_engine.validate import Validation
from app.route_engine.warning_codes import MEAL_OUTSIDE_WINDOW
from app.schemas import route as route_format
from app.text_edits import apply as apply_module
from app.text_edits.apply import Applied, Notice, Unchanged, apply_without_llm, store_edit

pytestmark = pytest.mark.integration

DINNER: dict[str, Any] = {"kind": "meal", "label": "Dinner", "cost_try": Decimal("500.00")}


@pytest.fixture
def places(db_session: Session) -> dict[str, int]:
    keys = (
        "topkapi",
        "hagia_sophia",
        "galata",
        "spice_bazaar",
        "suleymaniye_mosque",
        "grand_bazaar",
        "pera",
        "archaeology",
        "belgrad_forest",
    )
    return {key: add_spec(db_session, PLACES[key]) for key in keys}


@pytest.fixture
def caner(make_user: Callable[..., Any]) -> Any:
    return make_user("caner@example.com")


def stored(
    db: Session,
    user: Any,
    days: Sequence[Sequence[dict[str, Any]]],
    *,
    interests: Sequence[str],
    budget_level: str = "mid_range",
    pace: str = "relaxed",
    constraints: dict[str, Any] | None = None,
    accommodation: tuple[str | None, float, float] | None = None,
) -> Route:
    """A route of `user` with lunch and dinner after the visits of each day."""
    route = store_route(
        db,
        user,
        [[*day, LUNCH, DINNER] for day in days],
        interests=interests,
        constraints=constraints,
        accommodation=accommodation,
    )
    db.execute(
        text("UPDATE routes SET budget_level = :level, pace = :pace WHERE id = :id"),
        {"level": budget_level, "pace": pace, "id": route.id},
    )
    db.refresh(route)
    return route


def apply(db: Session, route: Route, edit: RouteEdit, settings: Any) -> Applied | Unchanged:
    return apply_without_llm(
        db, route, edit, settings=settings, client=None, deadline=time.monotonic() + 25
    )


def visit_ids(plan: route_format.Route) -> list[list[int]]:
    return [[s.place_id for s in day.stops if s.place_id is not None] for day in plan.days]


def visit_stop(plan: route_format.Route, place_id: int) -> route_format.RouteStop:
    return next(s for day in plan.days for s in day.stops if s.place_id == place_id)


# --- SC-02 and the PO decision of 14 Dec ---------------------------------------------------------


def test_a_lower_budget_and_a_removal_give_a_route_within_the_budget(
    db_session: Session, caner: Any, places: dict[str, int], api_settings: Any
) -> None:
    """@SC-02 "Caner lowers the budget and removes a place in one sentence".

    A 2-day economy draft with Galata Tower; free candidates that pass all checks are available
    (the Süleymaniye Mosque, the Grand Bazaar). Without Galata Tower, Topkapı alone still takes
    the route past 2,600 TL (1,500 + 2 x 1,050 of meals and transport), so the repair replaces or
    removes it (FR-39).
    """
    route = stored(
        db_session,
        caner,
        [
            [visit(places["topkapi"], "1500.00"), visit(places["hagia_sophia"], "0.00")],
            [visit(places["galata"], "950.00"), visit(places["spice_bazaar"], "0.00")],
        ],
        interests=("palace", "place_of_worship", "viewpoint", "market"),
        budget_level="economy",
    )
    edit = RouteEdit(budget_try=Decimal("2600.00"), remove_place_ids=[places["galata"]])

    result = apply(db_session, route, edit, api_settings)

    assert isinstance(result, Applied)
    assert result.plan.total_cost_try is not None
    assert result.plan.total_cost_try <= Decimal("2600.00")
    assert places["galata"] not in {p for day in visit_ids(result.plan) for p in day}
    assert "BUDGET_EXCEEDED" not in {w.code for w in result.plan.warnings}

    store_edit(db_session, route, result)
    row = db_session.execute(
        text("SELECT budget_try, version, constraints FROM routes WHERE id = :id"),
        {"id": route.id},
    ).one()
    assert (row.budget_try, row.version) == (Decimal("2600.00"), 2)
    assert row.constraints["removed_place_ids"] == [places["galata"]]


def test_without_a_violation_the_untouched_day_stays_and_the_gap_is_not_filled(
    db_session: Session, caner: Any, places: dict[str, int], api_settings: Any
) -> None:
    """Q-82: only the removal's day changes. Day 2 keeps its visits in their stored order, which
    is not the shortest one, with their planned costs and explanations."""
    route = stored(
        db_session,
        caner,
        [
            [
                visit(places["hagia_sophia"], "0.00", "Hagia Sophia."),
                visit(places["suleymaniye_mosque"], "0.00", "Süleymaniye."),
            ],
            [
                visit(places["grand_bazaar"], "0.00", "Grand Bazaar."),
                visit(places["galata"], "950.00", "Galata Tower."),
                visit(places["spice_bazaar"], "0.00", "Spice Bazaar."),
            ],
        ],
        interests=("place_of_worship", "viewpoint", "market"),
        pace="normal",
    )

    result = apply(
        db_session, route, RouteEdit(remove_place_ids=[places["suleymaniye_mosque"]]), api_settings
    )

    assert isinstance(result, Applied)
    assert visit_ids(result.plan) == [
        [places["hagia_sophia"]],
        [places["grand_bazaar"], places["galata"], places["spice_bazaar"]],
    ]
    galata = visit_stop(result.plan, places["galata"])
    assert (galata.cost_try, galata.explanation) == (Decimal("950.00"), "Galata Tower.")
    assert not {"BUDGET_EXCEEDED", "PLACE_CLOSED", "DAY_OVERLOADED"} & {
        w.code for w in result.plan.warnings
    }


def test_the_repair_keeps_the_planned_cost_of_a_visit_that_stays(
    db_session: Session,
    caner: Any,
    places: dict[str, int],
    api_settings: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """FR-43, BR-01: the Spice Bazaar was planned free; its fee is 400 TL now. The lower budget
    makes the repair run; the bazaar is required, so it stays, at its planned 0.00."""
    route = stored(
        db_session,
        caner,
        [
            [visit(places["topkapi"], "1500.00"), visit(places["hagia_sophia"], "0.00")],
            [visit(places["galata"], "950.00"), visit(places["spice_bazaar"], "0.00")],
        ],
        interests=("palace", "place_of_worship", "viewpoint", "market"),
        budget_level="economy",
        constraints={"required_place_ids": [places["spice_bazaar"]]},
    )
    db_session.execute(
        text("UPDATE place_fees SET amount = 400 WHERE place_id = :id"),
        {"id": places["spice_bazaar"]},
    )

    repairs: list[set[int]] = []
    real_repair = apply_module.repair_route

    def spy(*args: Any, required: set[int], **kwargs: Any) -> Any:
        repairs.append(set(required))
        return real_repair(*args, required=required, **kwargs)

    monkeypatch.setattr(apply_module, "repair_route", spy)

    result = apply(db_session, route, RouteEdit(budget_try=Decimal("2600.00")), api_settings)

    assert repairs == [{places["spice_bazaar"]}]  # the required place is never replaced
    assert isinstance(result, Applied)
    kept = visit_ids(result.plan)
    assert places["spice_bazaar"] in {p for day in kept for p in day}
    assert visit_stop(result.plan, places["spice_bazaar"]).cost_try == Decimal("0.00")
    assert places["topkapi"] not in {p for day in kept for p in day}  # the repair ran


def test_the_check_uses_the_planned_costs_so_a_fee_raised_since_needs_no_repair(
    db_session: Session,
    caner: Any,
    places: dict[str, int],
    api_settings: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """FR-43: planned free, the Spice Bazaar costs 3,000 TL now. With its planned cost the route
    keeps a budget of 3,700 TL, so nothing is repaired: Topkapı stays and the bazaar costs 0.00."""
    route = stored(
        db_session,
        caner,
        [
            [visit(places["topkapi"], "1500.00"), visit(places["hagia_sophia"], "0.00")],
            [visit(places["spice_bazaar"], "0.00")],
        ],
        interests=("palace", "place_of_worship", "market"),
        budget_level="economy",
    )
    db_session.execute(
        text("UPDATE place_fees SET amount = 3000 WHERE place_id = :id"),
        {"id": places["spice_bazaar"]},
    )

    def no_repair(*_: Any, **__: Any) -> Any:
        raise AssertionError("the route needs no repair")

    monkeypatch.setattr(apply_module, "repair_route", no_repair)

    result = apply(db_session, route, RouteEdit(budget_try=Decimal("3700.00")), api_settings)

    assert isinstance(result, Applied)
    assert visit_ids(result.plan) == [
        [places["topkapi"], places["hagia_sophia"]],
        [places["spice_bazaar"]],
    ]
    assert visit_stop(result.plan, places["spice_bazaar"]).cost_try == Decimal("0.00")
    assert "BUDGET_EXCEEDED" not in {w.code for w in result.plan.warnings}


# --- Q-86: the only visit of a day ----------------------------------------------------------------


def test_removing_the_only_visit_of_a_day_changes_nothing(
    db_session: Session, caner: Any, places: dict[str, int], api_settings: Any
) -> None:
    route = stored(
        db_session,
        caner,
        [[visit(places["hagia_sophia"])], [visit(places["galata"])]],
        interests=("place_of_worship", "viewpoint"),
    )

    result = apply(db_session, route, RouteEdit(remove_place_ids=[places["galata"]]), api_settings)

    assert result == Unchanged(
        notices=[Notice(code="last_visit_of_day", place_id=places["galata"], day=2)]
    )


def test_the_only_visit_can_go_when_the_same_sentence_adds_one_to_its_day(
    db_session: Session, caner: Any, places: dict[str, int], api_settings: Any
) -> None:
    """Q-86: checked after all changes of the sentence (NFR-05)."""
    route = stored(
        db_session,
        caner,
        [[visit(places["hagia_sophia"])], [visit(places["galata"])]],
        interests=("place_of_worship", "viewpoint"),
    )
    edit = RouteEdit(
        remove_place_ids=[places["galata"]],
        add_places=[PlaceAddition(place_id=places["pera"], day=2)],
    )

    result = apply(db_session, route, edit, api_settings)

    assert isinstance(result, Applied)
    assert visit_ids(result.plan) == [[places["hagia_sophia"]], [places["pera"]]]
    assert visit_stop(result.plan, places["pera"]).explanation is None  # Q-68
    assert result.merged.constraints["required_place_ids"] == [places["pera"]]


# --- Q-84: the day of an added place --------------------------------------------------------------


def test_an_added_place_without_a_day_goes_to_the_day_with_the_nearest_visit(
    db_session: Session, caner: Any, places: dict[str, int], api_settings: Any
) -> None:
    """Pera Museum is next to Galata Tower (day 2), not to Hagia Sophia (day 1)."""
    route = stored(
        db_session,
        caner,
        [[visit(places["hagia_sophia"])], [visit(places["galata"])]],
        interests=("place_of_worship", "viewpoint"),
    )

    result = apply(
        db_session,
        route,
        RouteEdit(add_places=[PlaceAddition(place_id=places["pera"])]),
        api_settings,
    )

    assert isinstance(result, Applied)
    assert sorted(visit_ids(result.plan)[1]) == sorted([places["galata"], places["pera"]])


def test_a_named_day_with_13_visits_changes_nothing(
    db_session: Session, caner: Any, places: dict[str, int], api_settings: Any
) -> None:
    fillers = [add_filler(db_session, number) for number in range(1, 14)]
    route = stored(
        db_session,
        caner,
        [[visit(place_id, "0.00") for place_id in fillers], [visit(places["galata"])]],
        interests=("historic", "viewpoint"),
        pace="intensive",
    )
    edit = RouteEdit(add_places=[PlaceAddition(place_id=places["pera"], day=1)])

    result = apply(db_session, route, edit, api_settings)

    assert result == Unchanged(notices=[Notice(code="day_full", place_id=places["pera"], day=1)])


# --- Fewer days (Q-82, BR-13) ---------------------------------------------------------------------


def test_fewer_days_drop_the_last_days_and_move_their_required_places(
    db_session: Session, caner: Any, places: dict[str, int], api_settings: Any
) -> None:
    """The Archaeology Museums are required and move to a day where they fit; Galata Tower is
    not, so it goes with its day."""
    route = stored(
        db_session,
        caner,
        [
            [visit(places["hagia_sophia"])],
            [visit(places["spice_bazaar"])],
            [visit(places["archaeology"]), visit(places["galata"])],
        ],
        interests=("place_of_worship", "market", "museum", "viewpoint"),
        pace="normal",
        constraints={"required_place_ids": [places["archaeology"]]},
    )

    result = apply(db_session, route, RouteEdit(day_count=2), api_settings)

    assert isinstance(result, Applied)
    assert len(result.plan.days) == 2
    kept = {p for day in visit_ids(result.plan) for p in day}
    assert places["archaeology"] in kept
    assert places["galata"] not in kept
    assert result.merged.day_count == 2


def test_a_required_place_of_a_dropped_day_goes_to_the_nearest_day_even_above_the_load(
    db_session: Session, caner: Any, places: dict[str, int], api_settings: Any
) -> None:
    """As Q-84 and Q-83 (PO, 14 Dec): a required place is never dropped for the daily load. Day 1
    is the five-hour forest walk, required too, so the museums go there with `DAY_OVERLOADED`;
    the repair cannot remove either, so the warning stays (FR-40, FR-42)."""
    route = stored(
        db_session,
        caner,
        [[visit(places["belgrad_forest"], "0.00")], [visit(places["archaeology"])]],
        interests=("park", "museum"),
        constraints={"required_place_ids": [places["belgrad_forest"], places["archaeology"]]},
    )

    result = apply(db_session, route, RouteEdit(day_count=1), api_settings)

    assert isinstance(result, Applied)
    assert sorted(visit_ids(result.plan)[0]) == sorted(
        [places["belgrad_forest"], places["archaeology"]]
    )
    assert ("DAY_OVERLOADED", 1) in {(w.code, w.day) for w in result.plan.warnings}
    assert result.notices == []


def test_a_required_place_that_finds_no_day_with_room_is_named_and_stays_required(
    db_session: Session, caner: Any, places: dict[str, int], api_settings: Any
) -> None:
    """Only when every remaining day has 13 visits (BR-04): the place is left out of the route,
    stays required and the reply names it (FR-41)."""
    fillers = [add_filler(db_session, number) for number in range(1, 14)]
    route = stored(
        db_session,
        caner,
        [[visit(place_id, "0.00") for place_id in fillers], [visit(places["archaeology"])]],
        interests=("historic", "museum"),
        pace="intensive",
        constraints={"required_place_ids": [places["archaeology"]]},
    )

    result = apply(db_session, route, RouteEdit(day_count=1), api_settings)

    assert isinstance(result, Applied)
    assert visit_ids(result.plan) == [fillers]
    assert result.notices == [
        Notice(code="required_place_unavailable", place_id=places["archaeology"])
    ]
    assert result.merged.constraints["required_place_ids"] == [places["archaeology"]]
    assert ("REQUIRED_PLACE_NOT_SCHEDULED", None, None, places["archaeology"]) in {
        (w.code, w.day, w.position, w.place_id) for w in result.plan.warnings
    }


def test_a_day_that_still_does_not_fit_after_the_repair_changes_nothing(
    db_session: Session,
    caner: Any,
    places: dict[str, int],
    api_settings: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Like Q-69 (PO, 14 Dec): not a 503 but an unchanged route with `day_does_not_fit`. The
    repair is replaced by one whose day 2 still ends after 48:00, which real data rarely gives."""
    route = stored(
        db_session,
        caner,
        [
            [visit(places["topkapi"], "1500.00"), visit(places["hagia_sophia"], "0.00")],
            [visit(places["galata"], "950.00"), visit(places["spice_bazaar"], "0.00")],
        ],
        interests=("palace", "place_of_worship", "viewpoint", "market"),
        budget_level="economy",
    )
    before = db_session.execute(
        text(
            "SELECT budget_try, version, day_number, position, place_id FROM routes"
            " JOIN route_stops ON route_stops.route_id = routes.id WHERE routes.id = :id"
            " ORDER BY day_number, position"
        ),
        {"id": route.id},
    ).all()

    def does_not_fit(visits_by_day: Any, *_: Any, **__: Any) -> Repair:
        warning = route_format.RouteWarning(code="DAY_DOES_NOT_FIT", day=2)
        return Repair(
            visits_by_day=[list(day) for day in visits_by_day],
            validation=Validation(route=None, warnings=[warning], total_try=None, complete=False),
            llm_calls=0,
        )

    monkeypatch.setattr(apply_module, "repair_route", does_not_fit)

    result = apply(db_session, route, RouteEdit(budget_try=Decimal("2600.00")), api_settings)

    assert result == Unchanged(notices=[Notice(code="day_does_not_fit", day=2)])
    after = db_session.execute(
        text(
            "SELECT budget_try, version, day_number, position, place_id FROM routes"
            " JOIN route_stops ON route_stops.route_id = routes.id WHERE routes.id = :id"
            " ORDER BY day_number, position"
        ),
        {"id": route.id},
    ).all()
    assert after == before
    assert after[0].version == 1


# --- What never reaches the route -----------------------------------------------------------------


def two_days(db: Session, user: Any, places: dict[str, int], **options: Any) -> Route:
    return stored(
        db,
        user,
        [[visit(places["hagia_sophia"])], [visit(places["galata"])]],
        interests=("place_of_worship", "viewpoint"),
        **options,
    )


def test_an_edit_that_needs_the_route_llm_is_refused_here(
    db_session: Session, caner: Any, places: dict[str, int], api_settings: Any
) -> None:
    """Q-82: more days and a weight go to the regeneration (step 4), never through this path."""
    route = two_days(db_session, caner, places)

    for edit in (RouteEdit(day_count=3), RouteEdit(category_weights={"viewpoint": 0})):
        with pytest.raises(ValueError, match="route LLM"):
            apply(db_session, route, edit, api_settings)


def test_an_edit_that_changes_nothing_returns_its_notices(
    db_session: Session, caner: Any, places: dict[str, int], api_settings: Any
) -> None:
    """Q-85: "No museums" when museums are not an interest; nothing is recalculated."""
    route = two_days(db_session, caner, places)

    result = apply(db_session, route, RouteEdit(category_weights={"museum": 0}), api_settings)

    assert result == Unchanged(notices=[Notice(code="category_not_an_interest", category="museum")])


def test_an_added_place_without_a_day_when_every_day_has_13_visits_changes_nothing(
    db_session: Session, caner: Any, places: dict[str, int], api_settings: Any
) -> None:
    """Q-84: nothing changes, and the reply says why."""
    fillers = [add_filler(db_session, number) for number in range(1, 14)]
    route = stored(
        db_session,
        caner,
        [[visit(place_id, "0.00") for place_id in fillers]],
        interests=("historic",),
        pace="intensive",
    )
    edit = RouteEdit(
        budget_try=Decimal("9000.00"), add_places=[PlaceAddition(place_id=places["pera"])]
    )

    result = apply(db_session, route, edit, api_settings)

    assert result == Unchanged(notices=[Notice(code="route_full", place_id=places["pera"])])


def test_a_day_after_48_00_in_the_final_recalculation_changes_nothing(
    db_session: Session,
    caner: Any,
    places: dict[str, int],
    api_settings: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    route = two_days(db_session, caner, places)

    def too_long(*_: Any, **__: Any) -> Any:
        raise DayDoesNotFitError([2])

    monkeypatch.setattr(apply_module, "recalculate", too_long)

    result = apply(db_session, route, RouteEdit(budget_try=Decimal("9000.00")), api_settings)

    assert result == Unchanged(notices=[Notice(code="day_does_not_fit", day=2)])


def test_a_route_with_an_accommodation_is_edited_from_it(
    db_session: Session, caner: Any, places: dict[str, int], api_settings: Any
) -> None:
    """FR-30: each day starts at the accommodation, also after a text edit."""
    route = two_days(db_session, caner, places, accommodation=("Hotel", 41.0319, 28.9747))

    result = apply(db_session, route, RouteEdit(budget_try=Decimal("9000.00")), api_settings)

    assert isinstance(result, Applied)
    first = result.plan.days[0].stops[0]
    assert first.travel_minutes_from_previous is not None  # the leg from the accommodation


# --- Reviews of #164 (Deniz, Celil; PO decisions of 15 Dec) ---------------------------------------


def test_an_addition_after_the_only_visit_of_a_day_is_removed_does_not_fail(
    db_session: Session, caner: Any, places: dict[str, int], api_settings: Any
) -> None:
    """Deniz on #164: Q-84's check of a day must not validate the emptied day (a 500 before).
    The Süleymaniye Mosque goes to day 2, so day 1 would be empty (Q-86)."""
    route = two_days(db_session, caner, places)
    edit = RouteEdit(
        remove_place_ids=[places["hagia_sophia"]],
        add_places=[PlaceAddition(place_id=places["suleymaniye_mosque"])],
    )

    result = apply(db_session, route, edit, api_settings)

    assert result == Unchanged(
        notices=[Notice(code="last_visit_of_day", place_id=places["hagia_sophia"], day=1)]
    )


def test_the_nearest_day_check_validates_only_the_day_it_tries(
    db_session: Session,
    caner: Any,
    places: dict[str, int],
    api_settings: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Deniz on #164: one day at a time, from that day's date, so another day's state never
    hides or adds a problem."""
    route = two_days(db_session, caner, places)
    checked: list[tuple[list[list[int]], Any]] = []
    real_validate = apply_module.validate_route

    def spy(visits: Any, data: Any, rules: Any) -> Any:
        checked.append(([list(day) for day in visits], rules.start_date))
        return real_validate(visits, data, rules)

    monkeypatch.setattr(apply_module, "validate_route", spy)

    apply(
        db_session,
        route,
        RouteEdit(add_places=[PlaceAddition(place_id=places["pera"])]),
        api_settings,
    )

    first = checked[0]
    assert first[0] == [[places["galata"], places["pera"]]]
    assert first[1] == route.start_date + timedelta(days=1)


def test_adding_a_required_place_that_is_not_planned_plans_it(
    db_session: Session, caner: Any, places: dict[str, int], api_settings: Any
) -> None:
    """Deniz on #164: the place is already the last required one, so the constraints do not
    change; the addition still changes the route."""
    route = two_days(
        db_session, caner, places, constraints={"required_place_ids": [places["pera"]]}
    )
    edit = RouteEdit(add_places=[PlaceAddition(place_id=places["pera"])])

    result = apply(db_session, route, edit, api_settings)

    assert isinstance(result, Applied)
    assert places["pera"] in {p for day in visit_ids(result.plan) for p in day}


def test_a_place_of_a_dropped_day_is_added_like_a_new_place_with_its_planned_fee(
    db_session: Session, caner: Any, places: dict[str, int], api_settings: Any
) -> None:
    """Q-92 (PO, 15 Dec; Celil 5 on #164): "Make it 1 day and add Galata Tower" with Galata Tower
    on day 2. It goes to the remaining day at its planned 950 TL, although it costs more now."""
    route = stored(
        db_session,
        caner,
        [[visit(places["hagia_sophia"], "0.00")], [visit(places["galata"], "950.00")]],
        interests=("place_of_worship", "viewpoint"),
    )
    db_session.execute(
        text("UPDATE place_fees SET amount = 1200 WHERE place_id = :id"), {"id": places["galata"]}
    )
    edit = RouteEdit(day_count=1, add_places=[PlaceAddition(place_id=places["galata"])])

    result = apply(db_session, route, edit, api_settings)

    assert isinstance(result, Applied)
    assert sorted(visit_ids(result.plan)[0]) == sorted([places["hagia_sophia"], places["galata"]])
    assert visit_stop(result.plan, places["galata"]).cost_try == Decimal("950.00")
    assert result.merged.constraints["required_place_ids"] == [places["galata"]]


def test_additions_with_a_named_day_are_placed_first(
    db_session: Session, caner: Any, places: dict[str, int], api_settings: Any
) -> None:
    """Celil on #164: day 1 has 12 visits. The Süleymaniye Mosque (no day) is nearest to day 1;
    placed first, it would fill the day and Hagia Sophia (day 1) would get `day_full`."""
    fillers = [add_filler(db_session, number) for number in range(1, 13)]
    route = stored(
        db_session,
        caner,
        [[visit(place_id, "0.00") for place_id in fillers], [visit(places["belgrad_forest"])]],
        interests=("historic", "park"),
        pace="intensive",
    )
    edit = RouteEdit(
        add_places=[
            PlaceAddition(place_id=places["suleymaniye_mosque"]),
            PlaceAddition(place_id=places["hagia_sophia"], day=1),
        ]
    )

    result = apply(db_session, route, edit, api_settings)

    assert isinstance(result, Applied)
    days = visit_ids(result.plan)
    assert places["hagia_sophia"] in days[0]
    assert places["suleymaniye_mosque"] in days[1]


def test_a_refusal_keeps_the_notices_gathered_before_it(
    db_session: Session, caner: Any, places: dict[str, int], api_settings: Any
) -> None:
    """Deniz on #164: "No museums" (not an interest) and an addition to a full day."""
    fillers = [add_filler(db_session, number) for number in range(1, 14)]
    route = stored(
        db_session,
        caner,
        [[visit(place_id, "0.00") for place_id in fillers], [visit(places["galata"])]],
        interests=("historic", "viewpoint"),
        pace="intensive",
    )
    edit = RouteEdit(
        category_weights={"museum": 0},
        add_places=[PlaceAddition(place_id=places["pera"], day=1)],
    )

    result = apply(db_session, route, edit, api_settings)

    assert result == Unchanged(
        notices=[
            Notice(code="category_not_an_interest", category="museum"),
            Notice(code="day_full", place_id=places["pera"], day=1),
        ]
    )


@pytest.mark.parametrize("why", ["inactive", "closed"])
def test_a_required_visit_that_is_no_longer_available_stays_and_is_named(
    db_session: Session, caner: Any, places: dict[str, int], api_settings: Any, why: str
) -> None:
    """Q-90 note (PO, 15 Dec): without the route LLM the traveler did not ask to change it, so
    the visit stays (FR-41 warns on the route view) and the reply names it. The trip starts on
    Saturday 26 Dec (two days: Saturday, Sunday)."""
    if why == "inactive":
        db_session.execute(
            text("UPDATE places SET is_active = false WHERE id = :id"), {"id": places["galata"]}
        )
    else:
        db_session.execute(
            text("DELETE FROM place_opening_hours WHERE place_id = :id AND weekday IN (5, 6)"),
            {"id": places["galata"]},
        )
    route = two_days(
        db_session, caner, places, constraints={"required_place_ids": [places["galata"]]}
    )

    result = apply(db_session, route, RouteEdit(budget_try=Decimal("9000.00")), api_settings)

    assert isinstance(result, Applied)
    assert places["galata"] in visit_ids(result.plan)[1]
    assert result.notices == [Notice(code="required_place_unavailable", place_id=places["galata"])]
    assert not [w for w in result.plan.warnings if w.place_id is not None]  # it is a stop


def test_a_direct_edit_without_a_violation_keeps_a_meal_outside_its_window(
    db_session: Session, caner: Any, api_settings: Any
) -> None:
    """Q-82 (PO, 20 Dec; CR-12, #185): a direct text edit without a violation does not run the
    repair, so the traveler's order and visits stay untouched even with a late lunch."""
    park = add_spec(
        db_session,
        PlaceSpec(
            "Late Lunch Park",
            "Late Lunch Park",
            "park",
            41.0082,
            28.9784,
            visit_minutes=60,
            hours=(0, 1440, None),
            fees=(("standard", "0.00", "TRY", False),),
        ),
    )
    garden = add_spec(
        db_session,
        PlaceSpec(
            "Late Lunch Garden",
            "Late Lunch Garden",
            "park",
            41.0083,
            28.9785,
            visit_minutes=150,
            hours=(0, 1440, None),
            fees=(("standard", "0.00", "TRY", False),),
        ),
    )
    museum = add_spec(
        db_session,
        PlaceSpec(
            "Short Window Museum",
            "Short Window Museum",
            "museum",
            41.0084,
            28.9786,
            visit_minutes=180,
            hours=(540, 880, None),  # 09:00-14:40 on every day, forcing lunch past 14:00 after walk
            fees=(("standard", "0.00", "TRY", False),),
        ),
    )
    route = stored(
        db_session,
        caner,
        [[visit(park, "0.00")], [visit(garden, "0.00"), visit(museum, "0.00")]],
        interests=("park", "museum"),
        pace="normal",
    )

    result = apply(db_session, route, RouteEdit(budget_try=Decimal("9000.00")), api_settings)

    assert isinstance(result, Applied)
    assert visit_ids(result.plan) == [[park], [garden, museum]]
    assert (MEAL_OUTSIDE_WINDOW, 2) in {(w.code, w.day) for w in result.plan.warnings}


def test_a_moved_trip_gives_the_reason_of_a_left_out_required_place_for_its_new_days(
    db_session: Session, caner: Any, places: dict[str, int], api_settings: Any
) -> None:
    """FR-41 with CR-16's start date: Pera Museum is open on the old days (Saturday, Sunday) and
    closed on the new ones (Tuesday, Wednesday)."""
    db_session.execute(
        text("DELETE FROM place_opening_hours WHERE place_id = :id AND weekday IN (1, 2)"),
        {"id": places["pera"]},
    )
    route = stored(
        db_session,
        caner,
        [[visit(places["hagia_sophia"], "0.00")], [visit(places["galata"], "0.00")]],
        interests=("place_of_worship", "viewpoint", "museum"),
        constraints={"required_place_ids": [places["pera"]]},
    )

    result = apply(db_session, route, RouteEdit(start_date=date(2026, 12, 29)), api_settings)

    assert isinstance(result, Applied)
    assert [(w.code, w.place_id) for w in result.plan.warnings if w.place_id] == [
        ("REQUIRED_PLACE_CLOSED", places["pera"])
    ]


# --- Visits marked as visited (FR-81, CR-23) ------------------------------------------------------


def mark(db: Session, route: Route, *place_ids: int) -> None:
    db.add_all(VisitedPlace(route_id=route.id, place_id=place_id) for place_id in place_ids)
    db.flush()


def test_a_lower_budget_does_not_replace_a_visited_place(
    db_session: Session, caner: Any, places: dict[str, int], api_settings: Any
) -> None:
    """Only without Topkapı Palace (1,500 TL) does the route keep 3,100 TL, but the traveler has
    been there: it stays, and the route says that it is over the budget (FR-42). It does not
    become a required place (BR-06), and no notice names it."""
    route = stored(
        db_session,
        caner,
        [
            [visit(places["topkapi"], "1500.00"), visit(places["hagia_sophia"], "0.00")],
            [visit(places["galata"], "950.00"), visit(places["spice_bazaar"], "0.00")],
        ],
        interests=("palace", "place_of_worship", "viewpoint", "market"),
        budget_level="economy",
    )
    edit = RouteEdit(budget_try=Decimal("3100.00"))
    without_marks = apply(db_session, route, edit, api_settings)
    assert isinstance(without_marks, Applied)
    assert places["topkapi"] not in visit_ids(without_marks.plan)[0]  # else it shows nothing
    mark(db_session, route, places["topkapi"])

    result = apply(db_session, route, edit, api_settings)

    assert isinstance(result, Applied)
    assert places["topkapi"] in visit_ids(result.plan)[0]
    assert "BUDGET_EXCEEDED" in {w.code for w in result.plan.warnings}
    assert result.merged.constraints["required_place_ids"] == []
    assert result.notices == []
    assert not [w for w in result.plan.warnings if w.place_id is not None]


def test_a_visited_place_the_traveler_removes_goes(
    db_session: Session, caner: Any, places: dict[str, int], api_settings: Any
) -> None:
    route = stored(
        db_session,
        caner,
        [
            [visit(places["topkapi"], "1500.00"), visit(places["hagia_sophia"], "0.00")],
            [visit(places["galata"], "950.00")],
        ],
        interests=("palace", "place_of_worship", "viewpoint", "market"),
        budget_level="economy",
    )
    mark(db_session, route, places["topkapi"])
    edit = RouteEdit(budget_try=Decimal("2600.00"), remove_place_ids=[places["topkapi"]])

    result = apply(db_session, route, edit, api_settings)

    assert isinstance(result, Applied)
    assert places["topkapi"] not in {p for day in visit_ids(result.plan) for p in day}


def test_a_slower_pace_moves_no_visited_place_to_another_day(
    db_session: Session, caner: Any, places: dict[str, int], api_settings: Any
) -> None:
    """Day 1 is too long for the relaxed pace, so the repair moves one of its visits to day 2
    (FR-39). When that one is marked as visited, it stays on day 1."""
    route = stored(
        db_session,
        caner,
        [
            [
                visit(places["topkapi"], "1500.00"),
                visit(places["grand_bazaar"], "0.00"),
                visit(places["spice_bazaar"], "0.00"),
            ],
            [visit(places["galata"], "950.00")],
        ],
        interests=("palace", "viewpoint", "market"),
        pace="intensive",
    )
    edit = RouteEdit(pace="relaxed")
    without_marks = apply(db_session, route, edit, api_settings)
    assert isinstance(without_marks, Applied)
    first_day = {places["topkapi"], places["grand_bazaar"], places["spice_bazaar"]}
    moved = first_day & set(visit_ids(without_marks.plan)[1])
    assert moved  # else this test shows nothing
    mark(db_session, route, *moved)

    result = apply(db_session, route, edit, api_settings)

    assert isinstance(result, Applied)
    assert moved <= set(visit_ids(result.plan)[0])


def test_a_visited_place_of_a_dropped_day_is_not_planned_again(
    db_session: Session, caner: Any, places: dict[str, int], api_settings: Any
) -> None:
    """BR-13: the last days go with their visits; only required places move to another day."""
    route = stored(
        db_session,
        caner,
        [
            [visit(places["topkapi"], "1500.00"), visit(places["hagia_sophia"], "0.00")],
            [visit(places["galata"], "950.00")],
        ],
        interests=("palace", "place_of_worship", "viewpoint", "market"),
        budget_level="economy",
    )
    mark(db_session, route, places["galata"])
    edit = RouteEdit(day_count=1, budget_try=Decimal("1300.00"))

    result = apply(db_session, route, edit, api_settings)

    assert isinstance(result, Applied)
    assert places["galata"] not in visit_ids(result.plan)[0]
    assert result.notices == []
