"""A text edit that regenerates the route (WBS-6.2, #144; Q-82, Q-83, Q-88 to Q-90).

A changed category weight or more days call the route LLM through the generation pipeline,
keeping places (Q-82, PO decisions of 12-14 Dec):

- **Kept places:** more days keep every place; a weight of 0 drops the places whose effective
  weight (FR-22, main or extra category) becomes 0; a weight lowered to 1 those whose effective
  weight goes down; a raised weight (to 2, 0 to 1, or a new interest) keeps only the required
  places. With several changes the most restrictive wins. Kept places go to the prompt as
  `required_ids` with the traveler's required places (Q-83), and are required for the repair and
  for Rotala's own route.
- **A left-out required place** is added like a text addition (Q-84), or the answer is not
  usable when every day has 13 visits (Q-83).
- **No usable answer:** a weight of 0 removes only that category's visits and says the gaps were
  not filled; a day left empty, and every other change, use Rotala's own route (FR-26).
- **Attempts:** the parser's and the regeneration's share three (Q-88).
- **Explanations:** a stored one stays, else the LLM's, else none; `EXPLANATIONS_UNAVAILABLE`
  only on Rotala's own route without any explanation (Q-89).
- **Unavailable required places** (inactive, closed every trip day) are not sent or planned and
  are named in a notice (Q-90).

The LLM is a script (`ScriptedLLM`); travel times are straight-line estimates (`ors=None`).
"""

import time
from collections.abc import Callable, Sequence
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session
from tests.integration.backend.generation.support import (
    ScriptedLLM,
    answer,
    prompt_data,
    rate_limited,
)
from tests.integration.backend.manual_edits.edit_data import PLACES, add_filler, add_spec
from tests.integration.backend.saved_routes.route_data import LUNCH, store_route, visit

from app.generation.checked_route import DayDoesNotFit, RequiredPlacesDoNotFit
from app.llm.client import LLMCallRecord, LLMClient
from app.llm.edit_parser import PlaceAddition, RouteEdit
from app.manual_edits.service import DayDoesNotFitError
from app.models import Route
from app.schemas import route as route_format
from app.text_edits import regenerate as regenerate_module
from app.text_edits.apply import Applied, Notice, Unchanged
from app.text_edits.regenerate import regenerate

pytestmark = pytest.mark.integration

MAIN = "gemini/gemini-3.5-flash-lite"
FALLBACK = "groq/openai/gpt-oss-120b"
DINNER: dict[str, Any] = {"kind": "meal", "label": "Dinner", "cost_try": Decimal("1200.00")}
KEYS = (
    "topkapi",
    "dolmabahce",
    "archaeology",
    "pera",
    "istanbul_modern",
    "hagia_sophia",
    "suleymaniye_mosque",
    "galata",
    "camlica",
    "spice_bazaar",
    "grand_bazaar",
    "rahmi_koc",
)


@pytest.fixture
def places(db_session: Session) -> dict[str, int]:
    return {key: add_spec(db_session, PLACES[key]) for key in KEYS}


@pytest.fixture
def caner(make_user: Callable[..., Any]) -> Any:
    return make_user("caner@example.com")


def stored(
    db: Session,
    user: Any,
    days: Sequence[Sequence[dict[str, Any]]],
    *,
    interests: Sequence[str],
    constraints: dict[str, Any] | None = None,
) -> Route:
    return store_route(
        db,
        user,
        [[*day, LUNCH, DINNER] for day in days],
        interests=interests,
        constraints=constraints,
    )


def llm(*steps: Any) -> tuple[LLMClient, ScriptedLLM]:
    script = ScriptedLLM(*steps)
    records: list[LLMCallRecord] = []
    return LLMClient((MAIN, FALLBACK), records.extend, completion=script), script


def required_ids(script: ScriptedLLM) -> set[int]:
    """The `required_ids` of the first route prompt (Q-83)."""
    return set(prompt_data(script.calls[0][1])["trip"].get("required_ids", []))


def from_prompt(per_day: int = 2) -> Callable[[list[dict[str, str]]], str]:
    """A valid answer: the required places first, then other candidates, `per_day` a day."""

    def build(messages: list[dict[str, str]]) -> str:
        data = prompt_data(messages)
        required = list(data["trip"].get("required_ids", []))
        ids = required + [c["id"] for c in data["candidates"] if c["id"] not in required]
        count = len(data["trip"]["days"])
        size = max(per_day, -(-len(required) // count))
        return answer(*(ids[n * size : (n + 1) * size] for n in range(count)))

    return build


def run(
    db: Session,
    route: Route,
    edit: RouteEdit,
    settings: Any,
    client: LLMClient | None,
    *,
    attempts_left: int = 2,
) -> Applied | Unchanged:
    return regenerate(
        db,
        route,
        edit,
        settings=settings,
        llm=client,
        attempts_left=attempts_left,
        ors=None,
        deadline=time.monotonic() + 25,
    )


def visit_ids(plan: route_format.Route) -> list[list[int]]:
    return [[s.place_id for s in day.stops if s.place_id is not None] for day in plan.days]


def all_visits(plan: route_format.Route) -> set[int]:
    return {p for day in visit_ids(plan) for p in day}


def explanation(plan: route_format.Route, place_id: int) -> str | None:
    return next(s for d in plan.days for s in d.stops if s.place_id == place_id).explanation


def route_codes(plan: route_format.Route) -> set[str]:
    return {w.code for w in plan.warnings if w.day is None}


# --- Kept places (Q-82, Q-83) ---------------------------------------------------------------------


def test_more_days_keep_every_place_and_explanations_follow_the_stored_ones(
    db_session: Session, caner: Any, places: dict[str, int], api_settings: Any
) -> None:
    """A stored explanation stays; a place without one gets the LLM's (PO, 14 Dec)."""
    route = stored(
        db_session,
        caner,
        [
            [visit(places["topkapi"], explanation="Stored Topkapı."), visit(places["archaeology"])],
            [visit(places["galata"], explanation="Stored Galata.")],
        ],
        interests=("palace", "museum", "viewpoint"),
    )
    kept = [places["topkapi"], places["archaeology"], places["galata"]]
    client, script = llm(
        answer(
            [places["topkapi"], places["archaeology"]],
            [places["galata"]],
            [places["pera"]],
            explanation=lambda p: f"LLM {p}.",
        )
    )

    result = run(db_session, route, RouteEdit(day_count=3), api_settings, client)

    assert required_ids(script) == set(kept)
    assert isinstance(result, Applied)
    assert result.merged.day_count == 3
    assert len(result.plan.days) == 3
    assert all_visits(result.plan) == {*kept, places["pera"]}
    assert explanation(result.plan, places["topkapi"]) == "Stored Topkapı."
    assert explanation(result.plan, places["archaeology"]) == f"LLM {places['archaeology']}."
    assert explanation(result.plan, places["pera"]) == f"LLM {places['pera']}."
    assert "EXPLANATIONS_UNAVAILABLE" not in route_codes(result.plan)


@pytest.mark.parametrize(
    ("interests", "palace_kept"),
    [(("museum", "palace", "viewpoint"), True), (("museum", "viewpoint"), False)],
    ids=["palace_is_an_interest", "palace_is_not"],
)
def test_no_museums_keeps_a_palace_with_an_extra_museum_category_only_through_its_palace(
    db_session: Session,
    caner: Any,
    places: dict[str, int],
    api_settings: Any,
    interests: tuple[str, ...],
    palace_kept: bool,
) -> None:
    """Q-82 (PO, 14 Dec): the category of a place is as in candidate selection (FR-22)."""
    route = stored(
        db_session,
        caner,
        [
            [visit(places["dolmabahce"]), visit(places["archaeology"])],
            [visit(places["galata"])],
        ],
        interests=interests,
    )
    client, script = llm(from_prompt())

    run(db_session, route, RouteEdit(category_weights={"museum": 0}), api_settings, client)

    expected = {places["galata"], *([places["dolmabahce"]] if palace_kept else [])}
    assert required_ids(script) == expected


def test_no_palaces_keeps_a_palace_whose_extra_category_is_an_interest(
    db_session: Session, caner: Any, places: dict[str, int], api_settings: Any
) -> None:
    """The other direction: Dolmabahçe is a palace and a museum; museums stay an interest."""
    route = stored(
        db_session,
        caner,
        [[visit(places["dolmabahce"]), visit(places["topkapi"])], [visit(places["pera"])]],
        interests=("museum", "palace"),
    )
    client, script = llm(from_prompt())

    run(db_session, route, RouteEdit(category_weights={"palace": 0}), api_settings, client)

    assert required_ids(script) == {places["dolmabahce"], places["pera"]}


def test_fewer_of_a_preferred_category_drops_the_places_whose_weight_goes_down(
    db_session: Session, caner: Any, places: dict[str, int], api_settings: Any
) -> None:
    """2 -> 1: the museum and the palace with an extra museum category went from 2 to 1."""
    route = stored(
        db_session,
        caner,
        [
            [visit(places["archaeology"]), visit(places["topkapi"])],
            [visit(places["dolmabahce"])],
        ],
        interests=("museum", "palace"),
        constraints={"category_weights": {"museum": 2}},
    )
    client, script = llm(from_prompt())

    run(db_session, route, RouteEdit(category_weights={"museum": 1}), api_settings, client)

    assert required_ids(script) == {places["topkapi"]}


def test_a_new_preferred_category_keeps_only_the_required_places(
    db_session: Session, caner: Any, places: dict[str, int], api_settings: Any
) -> None:
    """Q-85: "more viewpoints" adds viewpoints with weight 2, so only required places stay; with
    a weight of 0 in the same sentence, the most restrictive change wins."""
    route = stored(
        db_session,
        caner,
        [[visit(places["archaeology"]), visit(places["topkapi"])], [visit(places["pera"])]],
        interests=("museum", "palace"),
        constraints={"required_place_ids": [places["pera"]]},
    )
    client, script = llm(from_prompt())
    edit = RouteEdit(category_weights={"viewpoint": 2, "palace": 0})

    result = run(db_session, route, edit, api_settings, client)

    assert required_ids(script) == {places["pera"]}
    assert isinstance(result, Applied)
    assert result.merged.interests == ["museum", "palace", "viewpoint"]


def test_a_required_place_the_llm_leaves_out_is_added_to_the_nearest_day(
    db_session: Session, caner: Any, places: dict[str, int], api_settings: Any
) -> None:
    """Q-83 (PO, 14 Dec): like a text addition (Q-84); it keeps its stored explanation."""
    route = stored(
        db_session,
        caner,
        [
            [visit(places["hagia_sophia"])],
            [visit(places["pera"], explanation="Stored Pera.")],
        ],
        interests=("place_of_worship", "museum"),
        constraints={"required_place_ids": [places["pera"]]},
    )
    client, script = llm(
        answer([places["hagia_sophia"]], [places["suleymaniye_mosque"]], [places["archaeology"]])
    )

    result = run(db_session, route, RouteEdit(day_count=3), api_settings, client)

    assert len(script.calls) == 1  # the answer was accepted (FR-25)
    assert isinstance(result, Applied)
    assert places["pera"] in all_visits(result.plan)
    assert explanation(result.plan, places["pera"]) == "Stored Pera."
    assert "EXPLANATIONS_UNAVAILABLE" not in route_codes(result.plan)


# --- No usable answer (Q-82, Q-88, Q-89) ----------------------------------------------------------


def test_no_answer_for_a_weight_of_0_only_removes_that_categorys_visits(
    db_session: Session, caner: Any, places: dict[str, int], api_settings: Any
) -> None:
    """The gaps are not filled and the reply says so; the removals are not stored (BR-06)."""
    route = stored(
        db_session,
        caner,
        [
            [visit(places["archaeology"]), visit(places["hagia_sophia"], explanation="Hagia.")],
            [visit(places["galata"], explanation="Galata.")],
        ],
        interests=("museum", "place_of_worship", "viewpoint"),
    )
    client, script = llm(rate_limited(MAIN), rate_limited(FALLBACK))

    result = run(db_session, route, RouteEdit(category_weights={"museum": 0}), api_settings, client)

    assert len(script.calls) == 2
    assert isinstance(result, Applied)
    assert visit_ids(result.plan) == [[places["hagia_sophia"]], [places["galata"]]]
    assert Notice(code="gaps_not_filled") in result.notices
    assert result.merged.constraints["removed_place_ids"] == []
    assert result.merged.constraints["category_weights"] == {"museum": 0}
    assert explanation(result.plan, places["galata"]) == "Galata."


def test_no_answer_for_a_weight_of_0_that_empties_a_day_uses_rotalas_own_route(
    db_session: Session, caner: Any, places: dict[str, int], api_settings: Any
) -> None:
    """Q-82: the remaining places are required; no museum comes back."""
    route = stored(
        db_session,
        caner,
        [
            [visit(places["hagia_sophia"], explanation="Hagia."), visit(places["galata"])],
            [visit(places["archaeology"])],
        ],
        interests=("museum", "place_of_worship", "viewpoint"),
    )
    client, _ = llm(rate_limited(MAIN), rate_limited(FALLBACK))

    result = run(db_session, route, RouteEdit(category_weights={"museum": 0}), api_settings, client)

    assert isinstance(result, Applied)
    assert len(result.plan.days) == 2
    assert all(visit_ids(result.plan))
    assert {places["hagia_sophia"], places["galata"]} <= all_visits(result.plan)
    museums = {places[k] for k in ("archaeology", "pera", "istanbul_modern")}
    assert not museums & all_visits(result.plan)
    assert Notice(code="gaps_not_filled") not in result.notices


@pytest.mark.parametrize(("stored_explanation", "unavailable"), [("Topkapı.", False), (None, True)])
def test_no_attempts_left_use_rotalas_own_route_without_calling_the_llm(
    db_session: Session,
    caner: Any,
    places: dict[str, int],
    api_settings: Any,
    stored_explanation: str | None,
    unavailable: bool,
) -> None:
    """Q-88: the parser used all three attempts. Q-89: the route warning only when no stop has
    an explanation."""
    route = stored(
        db_session,
        caner,
        [[visit(places["topkapi"], explanation=stored_explanation)], [visit(places["galata"])]],
        interests=("palace", "viewpoint", "museum"),
    )
    client, script = llm(from_prompt())

    result = run(db_session, route, RouteEdit(day_count=3), api_settings, client, attempts_left=0)

    assert script.calls == []
    assert isinstance(result, Applied)
    assert len(result.plan.days) == 3
    assert {places["topkapi"], places["galata"]} <= all_visits(result.plan)
    assert explanation(result.plan, places["topkapi"]) == stored_explanation
    assert ("EXPLANATIONS_UNAVAILABLE" in route_codes(result.plan)) is unavailable


def test_the_regeneration_gets_the_attempts_the_parser_left(
    db_session: Session, caner: Any, places: dict[str, int], api_settings: Any
) -> None:
    """Q-88: one attempt left, one invalid answer, then Rotala's own route."""
    route = stored(
        db_session,
        caner,
        [[visit(places["topkapi"])], [visit(places["galata"])]],
        interests=("palace", "viewpoint", "museum"),
    )
    client, script = llm(answer([999_999], [999_998], [999_997]))

    result = run(db_session, route, RouteEdit(day_count=3), api_settings, client, attempts_left=1)

    assert len(script.calls) == 1
    assert isinstance(result, Applied)
    assert "EXPLANATIONS_UNAVAILABLE" in route_codes(result.plan)


# --- What does not reach the LLM or the route ----------------------------------------------------


def test_an_inactive_required_place_is_not_sent_and_is_named(
    db_session: Session, caner: Any, places: dict[str, int], api_settings: Any
) -> None:
    """Q-90: it stays required (it can come back) but is not planned."""
    route = stored(
        db_session,
        caner,
        [[visit(places["topkapi"])], [visit(places["galata"])]],
        interests=("palace", "viewpoint", "museum"),
        constraints={"required_place_ids": [places["rahmi_koc"]]},
    )
    client, script = llm(from_prompt())

    result = run(db_session, route, RouteEdit(day_count=3), api_settings, client)

    assert places["rahmi_koc"] not in required_ids(script)
    assert isinstance(result, Applied)
    assert places["rahmi_koc"] not in all_visits(result.plan)
    assert Notice(code="required_place_unavailable", place_id=places["rahmi_koc"]) in (
        result.notices
    )
    assert places["rahmi_koc"] in result.merged.constraints["required_place_ids"]


def test_a_required_place_closed_on_every_trip_day_is_not_sent_and_is_named(
    db_session: Session, caner: Any, places: dict[str, int], api_settings: Any
) -> None:
    """Q-90 (Celil 3 on #159): else `required_ids` and the day's `closed_ids` contradict. The
    trip starts on Saturday 26 Dec; Pera Museum is closed on Saturday, Sunday and Monday."""
    db_session.execute(
        text("DELETE FROM place_opening_hours WHERE place_id = :id AND weekday IN (5, 6, 0)"),
        {"id": places["pera"]},
    )
    route = stored(
        db_session,
        caner,
        [[visit(places["topkapi"])], [visit(places["galata"])]],
        interests=("palace", "viewpoint", "museum"),
        constraints={"required_place_ids": [places["pera"]]},
    )
    client, script = llm(from_prompt())

    result = run(db_session, route, RouteEdit(day_count=3), api_settings, client)

    candidates = {c["id"] for c in prompt_data(script.calls[0][1])["candidates"]}
    assert places["pera"] not in required_ids(script) | candidates
    assert isinstance(result, Applied)
    assert places["pera"] not in all_visits(result.plan)
    assert Notice(code="required_place_unavailable", place_id=places["pera"]) in result.notices
    assert places["pera"] in result.merged.constraints["required_place_ids"]


def test_too_few_candidates_for_the_days_change_nothing_without_an_llm_call(
    db_session: Session, caner: Any, places: dict[str, int], api_settings: Any
) -> None:
    """FR-22 (PO, 14 Dec): two viewpoints for a 3-day trip."""
    route = stored(
        db_session,
        caner,
        [[visit(places["galata"])], [visit(places["camlica"])]],
        interests=("viewpoint",),
    )
    client, script = llm(from_prompt())

    result = run(db_session, route, RouteEdit(day_count=3), api_settings, client)

    assert result == Unchanged(notices=[Notice(code="too_few_places")])
    assert script.calls == []


@pytest.mark.parametrize(
    ("outcome", "notice"),
    [
        (DayDoesNotFit(days=[2]), Notice(code="day_does_not_fit", day=2)),
        (
            RequiredPlacesDoNotFit(required=30, day_count=2),
            Notice(code="required_places_do_not_fit"),
        ),
    ],
)
def test_no_route_after_the_repair_changes_nothing(
    db_session: Session,
    caner: Any,
    places: dict[str, int],
    api_settings: Any,
    monkeypatch: pytest.MonkeyPatch,
    outcome: Any,
    notice: Notice,
) -> None:
    """Like Q-69 (PO, 14 Dec): an unchanged route with a notice, not a 503 or a 422."""
    route = stored(
        db_session,
        caner,
        [[visit(places["topkapi"])], [visit(places["galata"])]],
        interests=("palace", "viewpoint", "museum"),
    )
    monkeypatch.setattr(regenerate_module, "repair_or_own_route", lambda *a, **k: outcome)
    client, _ = llm(from_prompt())

    result = run(db_session, route, RouteEdit(day_count=3), api_settings, client)

    assert result == Unchanged(notices=[notice])


def test_an_edit_that_needs_no_route_llm_is_refused_here(
    db_session: Session, caner: Any, places: dict[str, int], api_settings: Any
) -> None:
    route = stored(
        db_session,
        caner,
        [[visit(places["topkapi"])], [visit(places["galata"])]],
        interests=("palace", "viewpoint"),
    )

    with pytest.raises(ValueError, match="route LLM"):
        run(db_session, route, RouteEdit(day_count=1), api_settings, None)


def test_a_left_out_required_place_with_every_day_at_13_visits_makes_the_answer_unusable(
    db_session: Session, caner: Any, places: dict[str, int], api_settings: Any
) -> None:
    """Q-83: Rotala's own route plans it (FR-26), without the answer's explanations."""
    fillers = [add_filler(db_session, number) for number in range(1, 14)]
    route = stored(
        db_session,
        caner,
        [[visit(places["pera"]), visit(places["topkapi"])]],
        interests=("museum", "historic", "palace"),
        constraints={"required_place_ids": [places["pera"]]},
    )
    client, script = llm(answer(fillers))

    result = run(db_session, route, RouteEdit(category_weights={"palace": 0}), api_settings, client)

    assert len(script.calls) == 1
    assert isinstance(result, Applied)
    assert places["pera"] in all_visits(result.plan)
    assert all(explanation(result.plan, p) is None for p in all_visits(result.plan))
    assert "EXPLANATIONS_UNAVAILABLE" in route_codes(result.plan)


def test_without_an_answer_a_refusal_of_the_stored_route_is_kept(
    db_session: Session, caner: Any, places: dict[str, int], api_settings: Any
) -> None:
    """A weight of 0 and an addition to a full day: Q-84's `day_full` stands, not own route."""
    fillers = [add_filler(db_session, number) for number in range(1, 14)]
    route = stored(
        db_session,
        caner,
        [
            [visit(p, "0.00") for p in fillers],
            [visit(places["archaeology"]), visit(places["galata"])],
        ],
        interests=("historic", "museum", "viewpoint"),
    )
    client, _ = llm(rate_limited(MAIN), rate_limited(FALLBACK))
    edit = RouteEdit(
        category_weights={"museum": 0},
        add_places=[PlaceAddition(place_id=places["hagia_sophia"], day=1)],
    )

    result = run(db_session, route, edit, api_settings, client)

    assert result == Unchanged(
        notices=[Notice(code="day_full", place_id=places["hagia_sophia"], day=1)]
    )


def test_a_day_after_48_00_in_the_final_recalculation_changes_nothing(
    db_session: Session,
    caner: Any,
    places: dict[str, int],
    api_settings: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    route = stored(
        db_session,
        caner,
        [[visit(places["topkapi"])], [visit(places["galata"])]],
        interests=("palace", "viewpoint", "museum"),
    )

    def too_long(*_: Any, **__: Any) -> Any:
        raise DayDoesNotFitError([3])

    monkeypatch.setattr(regenerate_module, "recalculate", too_long)
    client, _ = llm(from_prompt())

    result = run(db_session, route, RouteEdit(day_count=3), api_settings, client)

    assert result == Unchanged(notices=[Notice(code="day_does_not_fit", day=3)])
