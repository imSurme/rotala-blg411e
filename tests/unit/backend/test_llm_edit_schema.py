"""WBS-6.1 (#56): the JSON an LLM returns for an edit request (`schemas/llm_edit.py`).

The schema only checks the shape. Limits that need a specific reply to the traveler (a walking
limit above 20 minutes, a number of days outside 1-7) are checked by the parser (BR-13), so they
must pass here instead of causing a retry.
"""

from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from app.schemas.llm_edit import (
    MAX_CHANGES,
    MAX_OPTION_LENGTH,
    MAX_OPTIONS,
    MAX_PLACE_TEXT_LENGTH,
    MAX_QUESTION_LENGTH,
    MAX_REPLY_LENGTH,
    MAX_SUGGESTED_PLACES,
    AddPlace,
    LLMEditAnswer,
    MovePlace,
    RemovePlace,
    ReplacePlace,
    SetAccommodationStop,
    SetBudget,
    SetBudgetLevel,
    SetCategoryWeight,
    SetDayCount,
    SetMaxWalking,
    SetPace,
    SwapDays,
)


def answer(**data: Any) -> LLMEditAnswer:
    return LLMEditAnswer.model_validate(data)


def changes(*items: dict[str, Any]) -> LLMEditAnswer:
    return answer(kind="changes", changes=list(items))


def test_every_change_type_is_parsed_into_its_model() -> None:
    first = changes(
        {"type": "set_budget", "amount_try": 2600},
        {"type": "set_category_weight", "category": "museum", "level": "none"},
        {"type": "set_max_walking", "minutes": 10},
        {"type": "set_day_count", "days": 3},
        {"type": "add_place", "place_name": "Galata Tower", "day": 1},
        {"type": "remove_place", "place_name": "Topkapı Palace", "place_id": 7},
    )
    second = changes(
        {"type": "move_place", "place_name": "Topkapı Palace", "place_id": 7, "target_day": 2},
        {"type": "swap_days", "day_a": 1, "day_b": 2},
        {
            "type": "replace_place",
            "remove_place_name": "Galata Tower",
            "remove_place_id": 8,
            "indoor": True,
        },
        {"type": "set_pace", "pace": "relaxed"},
        {"type": "set_budget_level", "budget_level": "economy"},
        {"type": "set_accommodation_stop", "enabled": True, "when": "midday", "minutes": 60},
    )

    assert [type(c) for c in first.changes] == [
        SetBudget,
        SetCategoryWeight,
        SetMaxWalking,
        SetDayCount,
        AddPlace,
        RemovePlace,
    ]
    assert [type(c) for c in second.changes] == [
        MovePlace,
        SwapDays,
        ReplacePlace,
        SetPace,
        SetBudgetLevel,
        SetAccommodationStop,
    ]
    assert first.changes[0] == SetBudget(type="set_budget", amount_try=Decimal("2600"))


def test_reply_answer_with_suggested_places_and_options() -> None:
    result = answer(
        kind="reply",
        reply="  Try an indoor museum today.  ",
        suggested_place_ids=[104, 105],
        options=["Add Archaeology Museums"],
    )

    assert result.reply == "Try an indoor museum today."
    assert result.suggested_place_ids == [104, 105]
    assert result.options == ["Add Archaeology Museums"]
    assert MAX_REPLY_LENGTH == 800
    assert MAX_SUGGESTED_PLACES == 4


def test_clarification_and_unsupported_answers() -> None:
    assert answer(kind="clarify", question=" What should the new budget be? ").question == (
        "What should the new budget be?"
    )
    assert answer(kind="unsupported").changes == []


@pytest.mark.parametrize(
    "data",
    [
        {"kind": "changes"},
        {"kind": "changes", "changes": []},
        {"kind": "changes", "changes": [{"type": "set_day_count", "days": 2}], "question": "?"},
        {"kind": "clarify"},
        {"kind": "clarify", "question": ""},
        {
            "kind": "clarify",
            "question": "Which?",
            "changes": [{"type": "set_day_count", "days": 2}],
        },
        {"kind": "unsupported", "question": "Which?"},
        {"kind": "unsupported", "changes": [{"type": "set_day_count", "days": 2}]},
        {"kind": "book_hotel"},
        {"kind": "unsupported", "price": 0},
    ],
)
def test_kind_and_its_fields_must_agree(data: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        answer(**data)


def test_a_clarification_may_offer_options() -> None:
    # #83, FR-46, UI-05: choice buttons; a question without options is still valid.
    result = answer(kind="clarify", question="Which one?", options=[" Galata Tower ", "Ayasofya"])

    assert result.options == ["Galata Tower", "Ayasofya"]
    assert answer(kind="clarify", question="How much?").options == []


@pytest.mark.parametrize(
    "data",
    [
        {"kind": "unsupported", "options": ["Yes"]},
        {"kind": "changes", "changes": [{"type": "set_day_count", "days": 2}], "options": ["Yes"]},
        {"kind": "clarify", "question": "Which?", "options": [f"Day {n}" for n in range(6)]},
        {"kind": "clarify", "question": "Which?", "options": ["x" * (MAX_OPTION_LENGTH + 1)]},
        {"kind": "clarify", "question": "Which?", "options": [""]},
        {"kind": "clarify", "question": "Which?", "options": "Yes"},
    ],
)
def test_options_only_with_a_clarification_and_within_the_limits(data: dict[str, Any]) -> None:
    assert MAX_OPTIONS == 5
    assert MAX_OPTION_LENGTH == 40
    with pytest.raises(ValidationError):
        answer(**data)


def test_question_length_is_limited() -> None:
    with pytest.raises(ValidationError):
        answer(kind="clarify", question="x" * (MAX_QUESTION_LENGTH + 1))


def test_number_of_changes_is_limited() -> None:
    many = [{"type": "set_day_count", "days": 2}] * (MAX_CHANGES + 1)
    with pytest.raises(ValidationError):
        changes(*many)


@pytest.mark.parametrize(
    "change",
    [
        {"type": "set_budget"},
        {"type": "set_budget", "amount_try": 2600, "change_try": -200},
        {"type": "set_budget", "amount_try": 0},
        {"type": "set_budget", "amount_try": -5},
        {"type": "set_budget", "change_try": 0},
        {"type": "set_budget", "amount_try": 2600.555},
        {"type": "set_day_count"},
        {"type": "set_day_count", "days": 3, "change": 1},
        {"type": "set_day_count", "change": 0},
        {"type": "set_day_count", "days": "3"},
        {"type": "set_day_count", "days": 2.5},
        {"type": "set_max_walking", "minutes": -1},
        {"type": "set_max_walking", "minutes": "10"},
        {"type": "set_category_weight", "category": "hotel", "level": "more"},
        {"type": "set_category_weight", "category": "museum", "level": 2},
        {"type": "add_place", "place_name": ""},
        {"type": "add_place", "place_name": "x" * (MAX_PLACE_TEXT_LENGTH + 1)},
        {"type": "add_place", "place_name": "Galata Tower", "place_id": 0},
        {"type": "add_place", "place_name": "Galata Tower", "place_id": "7"},
        {"type": "remove_place", "place_name": "Galata Tower", "day": 1},
        {"type": "book_hotel", "stars": 5},
        {"type": "set_pace", "pace": "turbo"},
        {"type": "set_budget_level", "budget_level": "luxury"},
        {"type": "set_accommodation_stop", "enabled": True, "when": "morning"},
        {"type": "set_day_hours"},
        {"type": "set_day_hours", "start_time": "25:00"},
        {"type": "set_day_hours", "start_time": "10:60"},
        {"type": "set_day_hours", "end_time": "evening"},
        {"type": "set_visit_duration", "place_name": "", "minutes": 60},
        {"type": "set_visit_duration", "place_name": "Topkapı Palace", "minutes": 0},
        {"type": "set_visit_duration", "place_name": "Topkapı Palace", "minutes": -30},
        {"type": "set_visitor_type", "visitor_type": "student"},
        {"type": "set_start_date"},
        {"type": "set_start_date", "start_date": "2099-05-10", "shift_days": 7},
        {"type": "set_start_date", "shift_days": 0},
        {"type": "set_start_date", "start_date": "next-week"},
        {"type": "set_transit_modes", "modes": ["HELICOPTER"]},
        {"type": "set_meal_times"},
        {"type": "set_meal_times", "lunch_time": "noon"},
        {"type": "set_meal_times", "meal_minutes": 0},
        {"type": "set_budget", "amount_try": 2600, "fee_of_galata": 0},
    ],
)
def test_invalid_changes_are_rejected(change: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        changes(change)


def test_values_the_parser_must_answer_are_not_rejected_by_the_schema() -> None:
    # BR-13 and UC-05 A4 need a reply to the traveler, not a retry.
    result = changes(
        {"type": "set_max_walking", "minutes": 45},
        {"type": "set_day_count", "days": 10},
        {"type": "set_day_count", "change": -5},
        {"type": "add_place", "place_name": "Galata Tower", "day": 9},
        {"type": "add_place", "place_name": "Galata Tower", "day": 0},  # Q-61, #57 review
        {"type": "set_day_hours", "start_time": "03:00"},
        {"type": "set_visit_duration", "place_name": "Topkapı Palace", "minutes": 600},
    )

    assert len(result.changes) == 7


def test_relative_budget_may_be_negative() -> None:
    result = changes({"type": "set_budget", "change_try": -200})

    assert result.changes[0] == SetBudget(type="set_budget", change_try=Decimal("-200"))


def test_place_text_is_stripped_and_district_is_optional() -> None:
    result = changes({"type": "add_place", "place_name": " Korugan ", "district": " Fatih "})

    assert result.changes[0] == AddPlace(type="add_place", place_name="Korugan", district="Fatih")
