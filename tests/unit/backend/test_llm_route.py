"""WBS-4.1 (issue #10): the route format the LLM returns, validated before the route engine."""

import json
from typing import Any

import pytest
from pydantic import ValidationError

from app.schemas import route as validated_route
from app.schemas.llm_route import MAX_DAYS, MAX_EXPLANATION_LENGTH, MAX_VISITS_PER_DAY, LLMRoute


def stop(place_id: object, explanation: object = "Worth a visit.") -> dict[str, Any]:
    return {"place_id": place_id, "explanation": explanation}


def day(day_number: int, *place_ids: int) -> dict[str, Any]:
    return {"day_number": day_number, "stops": [stop(place_id) for place_id in place_ids]}


def route(*days: dict[str, Any]) -> dict[str, Any]:
    return {"days": list(days)}


def one_stop_route(stop_data: dict[str, Any]) -> dict[str, Any]:
    return route({"day_number": 1, "stops": [stop_data]})


def validation_errors(data: dict[str, Any]) -> list[tuple[str, str]]:
    """(location, message) of every error, e.g. ("days.0.stops.0.place_id", "...")."""
    with pytest.raises(ValidationError) as exc_info:
        LLMRoute.model_validate(data)
    return [(".".join(map(str, e["loc"])), e["msg"]) for e in exc_info.value.errors()]


def test_valid_route_keeps_days_and_stops_in_list_order() -> None:
    parsed = LLMRoute.model_validate(route(day(1, 30, 10, 20), day(2, 5)))

    assert [d.day_number for d in parsed.days] == [1, 2]
    assert [s.place_id for s in parsed.days[0].stops] == [30, 10, 20]
    assert parsed.days[1].stops[0].explanation == "Worth a visit."


def test_parses_the_json_text_returned_by_the_llm() -> None:
    text = json.dumps(route(day(1, 7), day(2, 8)))

    parsed = LLMRoute.model_validate_json(text)

    assert [s.place_id for d in parsed.days for s in d.stops] == [7, 8]


# Days


def test_route_needs_at_least_one_day() -> None:
    [(location, message)] = validation_errors(route())

    assert location == "days"
    assert "at least 1 item" in message


def test_route_with_max_days_is_accepted() -> None:
    days = [day(n, n) for n in range(1, MAX_DAYS + 1)]

    assert len(LLMRoute.model_validate(route(*days)).days) == MAX_DAYS


def test_route_with_more_than_max_days_is_rejected() -> None:
    days = [day(n, n) for n in range(1, MAX_DAYS + 2)]

    [(location, message)] = validation_errors(route(*days))

    assert location == "days"
    assert f"at most {MAX_DAYS} items" in message


@pytest.mark.parametrize(
    "day_numbers",
    [
        pytest.param([2], id="does-not-start-at-1"),
        pytest.param([0, 1], id="starts-at-0"),
        pytest.param([1, 3], id="gap"),
        pytest.param([2, 1], id="wrong-order"),
        pytest.param([1, 1], id="repeated"),
    ],
)
def test_day_numbers_must_start_at_1_and_be_consecutive(day_numbers: list[int]) -> None:
    days = [day(n, 100 + i) for i, n in enumerate(day_numbers)]

    [(location, message)] = validation_errors(route(*days))

    assert location == ""
    assert f"day_number must be 1, 2, 3, ... in order; got {day_numbers}" in message


@pytest.mark.parametrize(
    "day_number",
    [
        pytest.param("1", id="numeric-string"),
        pytest.param(1.0, id="float"),
        pytest.param(True, id="bool"),
    ],
)
def test_day_number_must_be_an_integer(day_number: object) -> None:
    data = route({"day_number": day_number, "stops": [stop(1)]})

    [(location, _)] = validation_errors(data)

    assert location == "days.0.day_number"


def test_every_day_needs_at_least_one_stop() -> None:
    [(location, message)] = validation_errors(route(day(1, 10), day(2)))

    assert location == "days.1.stops"
    assert "at least 1 item" in message


def test_day_with_max_visits_is_accepted() -> None:
    place_ids = range(1, MAX_VISITS_PER_DAY + 1)

    parsed = LLMRoute.model_validate(route(day(1, *place_ids)))

    assert len(parsed.days[0].stops) == MAX_VISITS_PER_DAY


@pytest.mark.parametrize("visits", [1, 2, MAX_VISITS_PER_DAY - 1])
def test_day_with_1_to_12_visits_is_accepted(visits: int) -> None:
    # BR-04: the points next to both limits; 0, 13 and 14 visits have their own tests.
    parsed = LLMRoute.model_validate(route(day(1, *range(1, visits + 1))))

    assert len(parsed.days[0].stops) == visits


def test_day_with_more_than_max_visits_is_rejected() -> None:
    place_ids = range(1, MAX_VISITS_PER_DAY + 2)

    [(location, message)] = validation_errors(route(day(1, *place_ids)))

    assert location == "days.0.stops"
    assert f"at most {MAX_VISITS_PER_DAY} items" in message


def test_visit_limit_is_13() -> None:
    assert MAX_VISITS_PER_DAY == 13  # BR-04, Q-37


def test_visit_limit_leaves_room_for_meals_and_accommodation_stops() -> None:
    # BR-04 + CR-16: 13 visits + 2 meal breaks + up to 2 accommodation stops = 17 stops.
    assert MAX_VISITS_PER_DAY + 2 + 2 == validated_route.MAX_STOPS_PER_DAY


# Stops


@pytest.mark.parametrize(
    "days",
    [
        pytest.param([day(1, 10, 20, 10)], id="same-day"),
        pytest.param([day(1, 10, 20), day(2, 30, 10)], id="different-days"),
    ],
)
def test_a_place_appears_at_most_once_in_the_route(days: list[dict[str, Any]]) -> None:
    [(location, message)] = validation_errors(route(*days))

    assert location == ""
    assert "place_id 10 appears more than once" in message


@pytest.mark.parametrize(
    "place_id",
    [
        pytest.param("12", id="numeric-string"),
        pytest.param("abc", id="text"),
        pytest.param(12.5, id="float"),
        pytest.param(True, id="bool"),
        pytest.param(0, id="zero"),
        pytest.param(-3, id="negative"),
        pytest.param(None, id="null"),
    ],
)
def test_place_id_must_be_a_positive_integer(place_id: object) -> None:
    [(location, _)] = validation_errors(one_stop_route(stop(place_id)))

    assert location == "days.0.stops.0.place_id"


def test_explanation_at_max_length_is_accepted() -> None:
    text = "x" * MAX_EXPLANATION_LENGTH

    parsed = LLMRoute.model_validate(one_stop_route(stop(1, text)))

    assert parsed.days[0].stops[0].explanation == text


@pytest.mark.parametrize("length", [1, 2, MAX_EXPLANATION_LENGTH - 1])
def test_explanation_next_to_a_limit_is_accepted(length: int) -> None:
    # FR-24: 200 characters have their own test above; 0 and 201 are refused below.
    parsed = LLMRoute.model_validate(one_stop_route(stop(1, "x" * length)))

    assert parsed.days[0].stops[0].explanation == "x" * length


@pytest.mark.parametrize(
    ("explanation", "expected"),
    [
        pytest.param("", "at least 1 character", id="empty"),
        pytest.param("   ", "at least 1 character", id="whitespace-only"),
        pytest.param(
            "x" * (MAX_EXPLANATION_LENGTH + 1),
            f"at most {MAX_EXPLANATION_LENGTH} characters",
            id="too-long",
        ),
        # PostgreSQL text cannot hold U+0000: storing the draft would fail (Celil's note on #93)
        pytest.param("Nice\x00view.", "NUL", id="nul-character"),
    ],
)
def test_explanation_must_be_non_empty_and_short(explanation: str, expected: str) -> None:
    [(location, message)] = validation_errors(one_stop_route(stop(1, explanation)))

    assert location == "days.0.stops.0.explanation"
    assert expected in message


def test_explanation_is_trimmed() -> None:
    parsed = LLMRoute.model_validate(one_stop_route(stop(1, "  Nice view. ")))

    assert parsed.days[0].stops[0].explanation == "Nice view."


@pytest.mark.parametrize("missing", ["place_id", "explanation"])
def test_stop_fields_are_required(missing: str) -> None:
    data = stop(1)
    del data[missing]

    [(location, message)] = validation_errors(one_stop_route(data))

    assert location == f"days.0.stops.0.{missing}"
    assert message == "Field required"
