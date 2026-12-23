"""WBS-4.1 (issue #10): the validated route the route engine returns to the API and the user."""

from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from app.schemas.llm_route import MAX_DAYS
from app.schemas.route import (
    MAX_EXPLANATION_LENGTH,
    MAX_LABEL_LENGTH,
    MAX_MINUTE,
    MAX_STOPS_PER_DAY,
    Route,
)


def visit(
    position: int,
    place_id: object,
    arrival: int,
    departure: int,
    **fields: Any,
) -> dict[str, Any]:
    return {
        "position": position,
        "kind": "visit",
        "place_id": place_id,
        "arrival_minute": arrival,
        "departure_minute": departure,
        "cost_try": "100.00",
        "explanation": "Worth a visit.",
        **fields,
    }


def meal(position: int, arrival: int, departure: int, **fields: Any) -> dict[str, Any]:
    return {
        "position": position,
        "kind": "meal",
        "place_id": None,
        "label": "Lunch",
        "arrival_minute": arrival,
        "departure_minute": departure,
        "cost_try": "250.00",
        **fields,
    }


def day(day_number: int, *stops: dict[str, Any]) -> dict[str, Any]:
    return {"day_number": day_number, "stops": list(stops)}


def one_visit_day(day_number: int, place_id: int) -> dict[str, Any]:
    return day(day_number, visit(1, place_id, 540, 600))


def route(*days: dict[str, Any], **fields: Any) -> dict[str, Any]:
    return {
        "days": list(days),
        "total_cost_try": "350.00",
        "total_travel_minutes": 20,
        "warnings": [],
        **fields,
    }


def one_stop_route(stop_data: dict[str, Any], **fields: Any) -> dict[str, Any]:
    return route(day(1, stop_data), **fields)


def validation_errors(data: dict[str, Any]) -> list[tuple[str, str]]:
    """(location, message) of every error, e.g. ("days.0.stops.0.place_id", "...")."""
    with pytest.raises(ValidationError) as exc_info:
        Route.model_validate(data)
    return [(".".join(map(str, e["loc"])), e["msg"]) for e in exc_info.value.errors()]


def test_valid_route_keeps_days_stops_and_totals() -> None:
    data = route(
        day(
            1,
            visit(1, 30, 540, 630),
            meal(2, 630, 690),
            visit(3, 10, 710, 800, travel_minutes_from_previous=20, travel_mode="walking"),
        ),
        one_visit_day(2, 5),
    )

    parsed = Route.model_validate(data)

    assert [d.day_number for d in parsed.days] == [1, 2]
    assert [(s.position, s.kind, s.place_id) for s in parsed.days[0].stops] == [
        (1, "visit", 30),
        (2, "meal", None),
        (3, "visit", 10),
    ]
    assert parsed.days[0].stops[2].travel_mode == "walking"
    assert parsed.days[0].stops[0].cost_try == Decimal("100.00")
    assert parsed.total_cost_try == Decimal("350.00")
    assert parsed.total_travel_minutes == 20


def test_json_round_trip_keeps_the_route() -> None:
    parsed = Route.model_validate(route(day(1, visit(1, 7, 540, 600), meal(2, 600, 660))))

    assert Route.model_validate_json(parsed.model_dump_json()) == parsed


def test_warnings_default_to_an_empty_list() -> None:
    data = route(one_visit_day(1, 1))
    del data["warnings"]

    assert Route.model_validate(data).warnings == []


def test_database_fields_of_the_api_response_are_not_part_of_the_route() -> None:
    # Celil's note on issue #10: the API response adds these around the route.
    assert {"id", "status", "title", "version"}.isdisjoint(Route.model_fields)


# Days


def test_route_needs_at_least_one_day() -> None:
    [(location, message)] = validation_errors(route())

    assert location == "days"
    assert "at least 1 item" in message


def test_route_with_max_days_is_accepted() -> None:
    days = [one_visit_day(n, n) for n in range(1, MAX_DAYS + 1)]

    assert len(Route.model_validate(route(*days)).days) == MAX_DAYS


def test_route_with_more_than_max_days_is_rejected() -> None:
    days = [one_visit_day(n, n) for n in range(1, MAX_DAYS + 2)]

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
    days = [one_visit_day(n, 100 + i) for i, n in enumerate(day_numbers)]

    [(location, message)] = validation_errors(route(*days))

    assert location == ""
    assert f"day_number must be 1, 2, 3, ... in order; got {day_numbers}" in message


def test_every_day_needs_at_least_one_stop() -> None:
    [(location, message)] = validation_errors(route(one_visit_day(1, 10), day(2)))

    assert location == "days.1.stops"
    assert "at least 1 item" in message


def test_day_with_max_stops_is_accepted() -> None:
    stops = [visit(n, n, n * 60, n * 60 + 30) for n in range(1, MAX_STOPS_PER_DAY + 1)]

    assert len(Route.model_validate(route(day(1, *stops))).days[0].stops) == MAX_STOPS_PER_DAY


def test_day_with_more_than_max_stops_is_rejected() -> None:
    stops = [visit(n, n, n * 60, n * 60 + 30) for n in range(1, MAX_STOPS_PER_DAY + 2)]

    [(location, message)] = validation_errors(route(day(1, *stops)))

    assert location == "days.0.stops"
    assert f"at most {MAX_STOPS_PER_DAY} items" in message


# Positions


@pytest.mark.parametrize(
    "positions",
    [
        pytest.param([2], id="does-not-start-at-1"),
        pytest.param([1, 3], id="gap"),
        pytest.param([2, 1], id="wrong-order"),
        pytest.param([1, 1], id="repeated"),
    ],
)
def test_positions_must_start_at_1_and_be_consecutive_within_a_day(positions: list[int]) -> None:
    stops = [visit(p, 100 + i, 540 + i * 60, 570 + i * 60) for i, p in enumerate(positions)]

    [(location, message)] = validation_errors(route(day(1, *stops)))

    assert location == "days.0"
    assert f"position must be 1, 2, 3, ... in order; got {positions}" in message


def test_positions_restart_at_1_every_day() -> None:
    parsed = Route.model_validate(route(one_visit_day(1, 1), one_visit_day(2, 2)))

    assert [d.stops[0].position for d in parsed.days] == [1, 1]


# Visits, meals and places


def test_a_visit_needs_a_place() -> None:
    [(location, message)] = validation_errors(one_stop_route(visit(1, None, 540, 600)))

    assert location == "days.0.stops.0"
    assert "a visit needs a place_id" in message


def test_a_meal_has_no_place() -> None:
    [(location, message)] = validation_errors(one_stop_route(meal(1, 720, 780, place_id=12)))

    assert location == "days.0.stops.0"
    assert "a meal has no place_id" in message


def test_kind_must_be_visit_or_meal() -> None:
    [(location, _)] = validation_errors(one_stop_route(visit(1, 1, 540, 600, kind="shopping")))

    assert location == "days.0.stops.0.kind"


@pytest.mark.parametrize(
    "days",
    [
        pytest.param([day(1, visit(1, 10, 540, 600), visit(2, 10, 600, 660))], id="same-day"),
        pytest.param([one_visit_day(1, 10), one_visit_day(2, 10)], id="different-days"),
    ],
)
def test_a_place_appears_at_most_once_in_the_route(days: list[dict[str, Any]]) -> None:
    [(location, message)] = validation_errors(route(*days))

    assert location == ""
    assert "place_id 10 appears more than once" in message


def test_several_meals_are_allowed() -> None:
    data = route(day(1, meal(1, 480, 540), visit(2, 1, 540, 600), meal(3, 720, 780)))

    assert [s.kind for s in Route.model_validate(data).days[0].stops] == ["meal", "visit", "meal"]


@pytest.mark.parametrize(
    "place_id",
    [
        pytest.param("12", id="numeric-string"),
        pytest.param(12.5, id="float"),
        pytest.param(True, id="bool"),
        pytest.param(0, id="zero"),
        pytest.param(-3, id="negative"),
    ],
)
def test_place_id_must_be_a_positive_integer(place_id: object) -> None:
    [(location, _)] = validation_errors(one_stop_route(visit(1, place_id, 540, 600)))

    assert location == "days.0.stops.0.place_id"


# Times


@pytest.mark.parametrize("missing", ["arrival_minute", "departure_minute"])
def test_times_are_required(missing: str) -> None:
    data = visit(1, 1, 540, 600)
    del data[missing]

    [(location, message)] = validation_errors(one_stop_route(data))

    assert location == f"days.0.stops.0.{missing}"
    assert message == "Field required"


def test_times_at_the_limits_are_accepted() -> None:
    parsed = Route.model_validate(one_stop_route(visit(1, 1, 0, MAX_MINUTE)))

    stop = parsed.days[0].stops[0]
    assert (stop.arrival_minute, stop.departure_minute) == (0, MAX_MINUTE)


@pytest.mark.parametrize(
    ("arrival", "departure", "field"),
    [
        pytest.param(-1, 600, "arrival_minute", id="arrival-negative"),
        pytest.param(540, MAX_MINUTE + 1, "departure_minute", id="departure-too-late"),
        pytest.param("540", 600, "arrival_minute", id="arrival-string"),
    ],
)
def test_times_must_be_minutes_between_0_and_max(
    arrival: object, departure: int, field: str
) -> None:
    [(location, _)] = validation_errors(one_stop_route(visit(1, 1, arrival, departure)))

    assert location == f"days.0.stops.0.{field}"


def test_arrival_must_not_be_after_departure() -> None:
    [(location, message)] = validation_errors(one_stop_route(visit(1, 1, 600, 599)))

    assert location == "days.0.stops.0"
    assert "arrival_minute 600 is after departure_minute 599" in message


def test_a_stop_may_last_zero_minutes() -> None:
    parsed = Route.model_validate(one_stop_route(visit(1, 1, 600, 600)))

    assert parsed.days[0].stops[0].departure_minute == 600


@pytest.mark.parametrize(
    "arrival",
    [
        pytest.param(620, id="right-after-travel"),
        pytest.param(650, id="waits-before-entry"),
    ],
)
def test_next_stop_starts_after_previous_departure_and_travel(arrival: int) -> None:
    data = route(
        day(
            1,
            visit(1, 1, 540, 600),
            visit(2, 2, arrival, 700, travel_minutes_from_previous=20, travel_mode="walking"),
        )
    )

    assert Route.model_validate(data).days[0].stops[1].arrival_minute == arrival


@pytest.mark.parametrize(
    ("travel", "arrival", "earliest"),
    [
        pytest.param(None, 590, 600, id="overlaps-previous-stop"),
        pytest.param(20, 610, 620, id="arrives-before-travel-ends"),
    ],
)
def test_time_does_not_go_backwards_within_a_day(
    travel: int | None, arrival: int, earliest: int
) -> None:
    second = visit(2, 2, arrival, 700)
    if travel is not None:
        second |= {"travel_minutes_from_previous": travel, "travel_mode": "walking"}

    [(location, message)] = validation_errors(route(day(1, visit(1, 1, 540, 600), second)))

    assert location == "days.0"
    assert f"stop 2 arrives at {arrival}, before {earliest}" in message


def test_each_day_has_its_own_clock() -> None:
    data = route(one_visit_day(1, 1), day(2, visit(1, 2, 0, 60)))

    assert Route.model_validate(data).days[1].stops[0].arrival_minute == 0


# Travel legs


def test_first_stop_may_have_no_travel_leg() -> None:
    stop = Route.model_validate(one_stop_route(visit(1, 1, 540, 600))).days[0].stops[0]

    assert (stop.travel_minutes_from_previous, stop.travel_mode) == (None, None)


@pytest.mark.parametrize(
    "fields",
    [
        pytest.param({"travel_minutes_from_previous": 15}, id="minutes-without-mode"),
        pytest.param({"travel_mode": "driving"}, id="mode-without-minutes"),
    ],
)
def test_travel_minutes_and_mode_come_together(fields: dict[str, Any]) -> None:
    [(location, message)] = validation_errors(one_stop_route(visit(1, 1, 540, 600, **fields)))

    assert location == "days.0.stops.0"
    assert "travel_minutes_from_previous and travel_mode must be set together" in message


@pytest.mark.parametrize(
    ("fields", "field"),
    [
        pytest.param(
            {"travel_minutes_from_previous": -1, "travel_mode": "walking"},
            "travel_minutes_from_previous",
            id="negative-minutes",
        ),
        pytest.param(
            {"travel_minutes_from_previous": 10, "travel_mode": "ferry"},
            "travel_mode",
            id="unknown-mode",
        ),
    ],
)
def test_travel_leg_values(fields: dict[str, Any], field: str) -> None:
    [(location, _)] = validation_errors(one_stop_route(visit(1, 1, 540, 600, **fields)))

    assert location == f"days.0.stops.0.{field}"


# Money


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        pytest.param("0", Decimal(0), id="free"),
        pytest.param("12.5", Decimal("12.5"), id="one-decimal"),
        pytest.param("99999999.99", Decimal("99999999.99"), id="max-numeric-10-2"),
        pytest.param(None, None, id="unknown"),
    ],
)
def test_cost_try_accepts_lira_amounts(value: str | None, expected: Decimal | None) -> None:
    parsed = Route.model_validate(one_stop_route(visit(1, 1, 540, 600, cost_try=value)))

    assert parsed.days[0].stops[0].cost_try == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        pytest.param("-0.01", "greater than or equal to 0", id="negative"),
        pytest.param("1.234", "no more than 2 decimal places", id="three-decimals"),
        pytest.param("123456789.12", "no more than 10 digits", id="too-large"),
        pytest.param("abc", "valid decimal", id="text"),
    ],
)
def test_cost_try_matches_numeric_10_2(value: str, expected: str) -> None:
    [(location, message)] = validation_errors(one_stop_route(visit(1, 1, 540, 600, cost_try=value)))

    assert location == "days.0.stops.0.cost_try"
    assert expected in message


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        pytest.param("-1", "greater than or equal to 0", id="negative"),
        pytest.param("10.001", "no more than 2 decimal places", id="three-decimals"),
        pytest.param(None, "should be an integer, float, string or Decimal", id="null"),
    ],
)
def test_total_cost_try_matches_numeric_10_2(value: str | None, expected: str) -> None:
    [(location, message)] = validation_errors(route(one_visit_day(1, 1), total_cost_try=value))

    assert location == "total_cost_try"
    assert expected in message


@pytest.mark.parametrize("value", [-1, None, "20"])
def test_total_travel_minutes_is_a_non_negative_integer(value: object) -> None:
    [(location, _)] = validation_errors(route(one_visit_day(1, 1), total_travel_minutes=value))

    assert location == "total_travel_minutes"


# Label and explanation


@pytest.mark.parametrize(
    ("field", "max_length"),
    [("label", MAX_LABEL_LENGTH), ("explanation", MAX_EXPLANATION_LENGTH)],
)
def test_text_at_max_length_is_accepted(field: str, max_length: int) -> None:
    text = "x" * max_length

    parsed = Route.model_validate(one_stop_route(visit(1, 1, 540, 600, **{field: text})))

    assert getattr(parsed.days[0].stops[0], field) == text


@pytest.mark.parametrize(
    ("field", "value", "expected"),
    [
        pytest.param("label", "", "at least 1 character", id="label-empty"),
        pytest.param("label", "   ", "at least 1 character", id="label-whitespace-only"),
        pytest.param(
            "label",
            "x" * (MAX_LABEL_LENGTH + 1),
            f"at most {MAX_LABEL_LENGTH} characters",
            id="label-too-long",
        ),
        pytest.param("explanation", "", "at least 1 character", id="explanation-empty"),
        pytest.param(
            "explanation",
            "x" * (MAX_EXPLANATION_LENGTH + 1),
            f"at most {MAX_EXPLANATION_LENGTH} characters",
            id="explanation-too-long",
        ),
    ],
)
def test_text_must_be_non_empty_and_bounded(field: str, value: str, expected: str) -> None:
    [(location, message)] = validation_errors(one_stop_route(meal(1, 720, 780, **{field: value})))

    assert location == f"days.0.stops.0.{field}"
    assert expected in message


def test_text_is_trimmed() -> None:
    parsed = Route.model_validate(one_stop_route(meal(1, 720, 780, label="  Lunch ")))

    assert parsed.days[0].stops[0].label == "Lunch"


@pytest.mark.parametrize("field", ["label", "explanation"])
def test_text_is_optional(field: str) -> None:
    parsed = Route.model_validate(one_stop_route(visit(1, 1, 540, 600, **{field: None})))

    assert getattr(parsed.days[0].stops[0], field) is None


# Warnings


def test_warnings_are_codes_with_where_they_apply() -> None:
    warnings = [
        {"code": "HOURS_UNKNOWN", "day": 1, "position": 2},
        {"code": "FEE_SYNTHETIC", "day": 1},
        {"code": "BUDGET_EXCEEDED"},
    ]
    data = route(day(1, visit(1, 1, 540, 600), visit(2, 2, 600, 660)), warnings=warnings)

    parsed = Route.model_validate(data)

    assert [(w.code, w.day, w.position) for w in parsed.warnings] == [
        ("HOURS_UNKNOWN", 1, 2),
        ("FEE_SYNTHETIC", 1, None),
        ("BUDGET_EXCEEDED", None, None),
    ]


@pytest.mark.parametrize(
    "code",
    [
        pytest.param("hours_unknown", id="lower-case"),
        pytest.param("HOURS-UNKNOWN", id="dash"),
        pytest.param("_HOURS", id="leading-underscore"),
        pytest.param("HOURS__UNKNOWN", id="double-underscore"),
        pytest.param("The museum may be closed.", id="sentence"),
        pytest.param("", id="empty"),
    ],
)
def test_warning_code_is_upper_snake_case(code: str) -> None:
    data = route(one_visit_day(1, 1), warnings=[{"code": code}])

    [(location, _)] = validation_errors(data)

    assert location == "warnings.0.code"


def test_warning_rejects_unknown_keys() -> None:
    data = route(one_visit_day(1, 1), warnings=[{"code": "HOURS_UNKNOWN", "message": "Closed?"}])

    [(location, message)] = validation_errors(data)

    assert location == "warnings.0.message"
    assert message == "Extra inputs are not permitted"


def test_warning_position_needs_a_day() -> None:
    data = route(one_visit_day(1, 1), warnings=[{"code": "HOURS_UNKNOWN", "position": 1}])

    [(location, message)] = validation_errors(data)

    assert location == "warnings.0"
    assert "a warning with a position also needs a day" in message


@pytest.mark.parametrize(
    ("warning", "expected"),
    [
        pytest.param({"code": "X", "day": 3}, "warning 0 points to day 3", id="missing-day"),
        pytest.param(
            {"code": "X", "day": 1, "position": 2},
            "warning 0 points to day 1, position 2",
            id="missing-position",
        ),
    ],
)
def test_warning_must_point_to_an_existing_stop(warning: dict[str, Any], expected: str) -> None:
    data = route(one_visit_day(1, 1), one_visit_day(2, 2), warnings=[warning])

    [(location, message)] = validation_errors(data)

    assert location == ""
    assert f"{expected}, which is not in the route" in message


# FR-41, Q-37 (PO, 5 Dec, #108): a warning may name a place that is not a stop.


def test_a_warning_without_a_stop_may_name_a_place() -> None:
    warnings = [
        {"code": "REQUIRED_PLACE_CLOSED", "place_id": 7},
        {"code": "REQUIRED_PLACE_INACTIVE", "day": 1, "place_id": 8},
    ]
    parsed = Route.model_validate(route(one_visit_day(1, 1), warnings=warnings))

    assert [(w.code, w.day, w.position, w.place_id) for w in parsed.warnings] == [
        ("REQUIRED_PLACE_CLOSED", None, None, 7),
        ("REQUIRED_PLACE_INACTIVE", 1, None, 8),
    ]
    assert parsed.model_dump()["warnings"] == [
        {"code": "REQUIRED_PLACE_CLOSED", "day": None, "position": None, "place_id": 7},
        {"code": "REQUIRED_PLACE_INACTIVE", "day": 1, "position": None, "place_id": 8},
    ]


def test_a_warning_without_a_place_keeps_its_shape() -> None:
    parsed = Route.model_validate(route(one_visit_day(1, 1), warnings=[{"code": "X"}]))

    assert parsed.model_dump()["warnings"] == [{"code": "X", "day": None, "position": None}]
    assert '"warnings":[{"code":"X","day":null,"position":null}]' in parsed.model_dump_json()


def test_a_warning_on_a_stop_names_no_place() -> None:
    warning = {"code": "HOURS_UNKNOWN", "day": 1, "position": 1, "place_id": 1}
    data = route(one_visit_day(1, 1), warnings=[warning])

    [(location, message)] = validation_errors(data)

    assert location == "warnings.0"
    assert "a warning on a stop names no place_id" in message


@pytest.mark.parametrize("place_id", [0, "7", 1.0])
def test_a_warnings_place_id_is_a_positive_integer(place_id: object) -> None:
    data = route(one_visit_day(1, 1), warnings=[{"code": "X", "place_id": place_id}])

    [(location, _)] = validation_errors(data)

    assert location == "warnings.0.place_id"
