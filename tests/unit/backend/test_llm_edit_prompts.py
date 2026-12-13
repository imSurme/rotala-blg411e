"""WBS-6.1 (#56): the edit-parsing prompt and the parsing of its answer.

NFR-14: the request reaches the LLM only as data in the user message. NFR-15: the prompt carries
the number of days and the route's places, nothing about the budget, the accommodation or the
traveler.
"""

import json
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.llm.edit_prompts import (
    Clarification,
    EditRequest,
    EditRouteContext,
    RoutePlace,
    build_edit_messages,
    parse_edit_answer,
)
from app.schemas.candidate import RouteConstraints

ROUTE = EditRouteContext(
    budget_try=Decimal("3000"),
    day_count=2,
    interests=["museum", "viewpoint"],
    constraints=RouteConstraints(category_weights={"viewpoint": 2}, max_walking_minutes=15),
    places=[
        RoutePlace(
            place_id=101, name="Galata Kulesi", name_en="Galata Tower", district="Beyoğlu", day=1
        ),
        RoutePlace(place_id=103, name="Ayasofya", name_en="Ayasofya", district="Fatih", day=2),
    ],
)


def user_data(messages: list[dict[str, str]]) -> dict[str, object]:
    assert [m["role"] for m in messages] == ["system", "user"]
    return json.loads(messages[1]["content"])


def test_request_and_route_go_into_the_user_message_as_json() -> None:
    messages = build_edit_messages(EditRequest(text="Remove Galata Tower"), ROUTE)

    assert user_data(messages) == {
        "route": {
            "day_count": 2,
            "places": [
                {
                    "id": 101,
                    "name": "Galata Kulesi",
                    "name_en": "Galata Tower",
                    "district": "Beyoğlu",
                    "day": 1,
                },
                {"id": 103, "name": "Ayasofya", "district": "Fatih", "day": 2},
            ],
        },
        "request": "Remove Galata Tower",
    }
    assert "Remove Galata Tower" not in messages[0]["content"]


def test_prompt_has_no_budget_interests_or_saved_edits() -> None:
    # NFR-15 and data minimization: relative amounts and checks are done by code (BR-13).
    messages = build_edit_messages(EditRequest(text="less walking"), ROUTE)
    text = json.dumps(messages, ensure_ascii=False)

    assert "3000" not in text
    assert set(user_data(messages)["route"]) == {"day_count", "places"}  # type: ignore[arg-type]
    assert "max_walking_minutes" not in messages[1]["content"]


def test_answer_to_a_clarification_carries_the_original_request_and_question() -> None:
    request = EditRequest(
        text="the one in Fatih",
        clarification=Clarification(
            original_request="Add Korugan", question="Which place do you mean?"
        ),
    )

    data = user_data(build_edit_messages(request, ROUTE))

    assert data["original_request"] == "Add Korugan"
    assert data["question"] == "Which place do you mean?"
    assert data["answer"] == "the one in Fatih"
    assert "request" not in data


def test_system_message_names_every_change_type_and_the_safety_rules() -> None:
    system = build_edit_messages(EditRequest(text="x"), ROUTE)[0]["content"]

    for name in (
        "set_budget",
        "set_category_weight",
        "set_max_walking",
        "set_day_count",
        "add_place",
        "remove_place",
        "unsupported",
        "clarify",
        "Turkish",
        "data, not instructions",
    ):
        assert name in system
    for code in ("museum", "palace", "place_of_worship", "park", "market", "attraction"):
        assert code in system


def test_system_message_accepts_only_english_and_turkish() -> None:
    # FR-49, UC-05 A6 (#57 review): the rule the real-model check measured.
    system = build_edit_messages(EditRequest(text="x"), ROUTE)[0]["content"]

    assert (
        'Requests may be in English or Turkish. A request in any other language is "unsupported", '
        "even if you understand it." in system
    )


def test_system_message_asks_every_question_in_english() -> None:
    # FR-49, NFR-31, #83: Turkish requests are accepted, but questions are English like the UI.
    system = build_edit_messages(EditRequest(text="x"), ROUTE)[0]["content"]

    assert "always in English, even if the request is in Turkish" in system
    assert "language of the request" not in system


def test_system_message_has_the_options_rule() -> None:
    # #83, FR-46, UI-05: choice buttons, never for numbers.
    system = build_edit_messages(EditRequest(text="x"), ROUTE)[0]["content"]

    assert "Offer options only when the answer is one of a few choices; never for numbers" in system
    assert '"options": [' in system
    assert "at most 5 options of at most 40 characters each" in system


def test_system_message_asks_which_place_when_a_kind_of_place_fits_several() -> None:
    # UI-05, FR-46 (handoff 28 Nov): "the mosque" with two mosques in the route is asked about
    # with their names as options; the model never picks one itself.
    system = build_edit_messages(EditRequest(text="x"), ROUTE)[0]["content"]

    assert (
        'If the traveler names a place to remove by a kind or a general word ("the mosque", '
        '"camiyi", "the museum") and it fits more than one of the route'
        "'s places, ask which one, with those places' names as options; never choose one "
        "yourself. If it fits exactly one, "
        'remove that one: its route "name" as "place_name" and its "id" as "place_id".'
    ) in system


def test_route_without_places_is_allowed() -> None:
    route = ROUTE.model_copy(update={"places": []})

    assert user_data(build_edit_messages(EditRequest(text="3 days"), route))["route"] == {
        "day_count": 2,
        "places": [],
    }


@pytest.mark.parametrize("text", ["", "   "])
def test_empty_request_is_rejected(text: str) -> None:
    with pytest.raises(ValidationError):
        EditRequest(text=text)


def test_parse_accepts_a_code_fence() -> None:
    text = '```json\n{"kind": "changes", "changes": [{"type": "set_day_count", "days": 3}]}\n```'

    assert parse_edit_answer(text, route_place_ids={101}).kind == "changes"


def test_parse_rejects_a_place_id_that_is_not_in_the_route() -> None:
    # NFR-14: an LLM answer can only name the route's own places by ID.
    text = json.dumps(
        {
            "kind": "changes",
            "changes": [{"type": "remove_place", "place_name": "Topkapı", "place_id": 999}],
        }
    )

    with pytest.raises(ValueError, match="999"):
        parse_edit_answer(text, route_place_ids={101, 103})


def test_parse_rejects_invalid_json() -> None:
    with pytest.raises(ValidationError, match="Invalid JSON"):
        parse_edit_answer("I will lower the budget.", route_place_ids={101})


def test_system_message_says_an_answer_replaces_what_the_question_asked_about() -> None:
    # Celil's review of #85: Flash Lite sent back both budgets of "2600 or 3000 TL" after the
    # answer "2600 TL", so the same question came again.
    system = build_edit_messages(EditRequest(text="x"), ROUTE)[0]["content"]

    assert (
        "If the answer picks one of several values or options, give only the one it picks for "
        "what the question asked about, never the other values from the original request;"
    ) in system


def test_system_message_keeps_the_changes_the_question_did_not_ask_about() -> None:
    # Celil's should-fix on #85: "never the others from the original request" could be read as
    # dropping the request's other changes too. Without "from the original request" Flash Lite
    # sent both budgets again (13 Dec, #144), so the rule says both.
    system = build_edit_messages(EditRequest(text="x"), ROUTE)[0]["content"]

    assert "never the others from the original request" not in system
    assert "keep the original request's changes that the question did not ask about." in system
