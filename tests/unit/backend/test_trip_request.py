"""The trip request and its checks (WBS-3.1, issue #41; FR-18, FR-19, NFR-12, NFR-28).

Contract: Celil's comment of 15 Nov on #41. Each FR-19 rule has its own error `type` and the
`@SC-05` message; every other error keeps Pydantic's `type`.
"""

from collections.abc import Callable
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from app.schemas.trip import CATEGORY_CODES, TripRequest

# Today is 2026-12-18 in Istanbul (the Background of trip_request.feature).
NOON_18_DEC = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)

TAKSIM = {"lat": 41.0369, "lon": 28.9850}
BUYUKADA = {"lat": 40.8580, "lon": 29.1220}
ANKARA = {"lat": 39.93, "lon": 32.86}
GEBZE = {"lat": 40.8027, "lon": 29.4307}

REQUIRED_ONLY: dict[str, Any] = {
    "start_date": "2026-12-18",
    "day_count": 3,
    "budget_try": "6000.00",
    "budget_level": "mid_range",
    "pace": "normal",
    "interests": ["museum", "palace", "historic"],
}
EVERY_FIELD: dict[str, Any] = {
    **REQUIRED_ONLY,
    "visitor_type": "citizen",
    "accommodation": {**TAKSIM, "name": "Hotel in Taksim"},
}

MESSAGES = {
    "start_date_in_past": "The start date cannot be in the past",
    "day_count_out_of_range": "Choose between 1 and 7 days",
    "budget_not_positive": "Enter a budget greater than 0 TL",
    "interests_empty": "Choose at least one interest",
    "accommodation_outside_istanbul": "The accommodation must be in Istanbul",
}


@pytest.fixture(autouse=True)
def _today_is_18_december(set_clock: Callable[[datetime], None]) -> None:
    set_clock(NOON_18_DEC)


def with_(**changes: Any) -> dict[str, Any]:
    return {**REQUIRED_ONLY, **changes}


def without(field: str) -> dict[str, Any]:
    return {key: value for key, value in REQUIRED_ONLY.items() if key != field}


def errors_of(body: Any) -> list[tuple[tuple[str | int, ...], str]]:
    """(loc, type) of every error, or [] when the body is valid."""
    try:
        TripRequest.model_validate(body)
    except ValidationError as error:
        return [(tuple(e["loc"]), e["type"]) for e in error.errors()]
    return []


def only_error(body: Any) -> dict[str, Any]:
    with pytest.raises(ValidationError) as caught:
        TripRequest.model_validate(body)
    (error,) = caught.value.errors()
    return error


# --- Valid requests (FR-18) ------------------------------------------------------------------


def test_a_request_with_every_field_is_accepted() -> None:
    trip = TripRequest.model_validate(EVERY_FIELD)

    assert trip.start_date == date(2026, 12, 18)
    assert trip.day_count == 3
    assert trip.budget_try == Decimal("6000.00")
    assert (trip.budget_level, trip.pace, trip.visitor_type) == ("mid_range", "normal", "citizen")
    assert trip.interests == ["museum", "palace", "historic"]
    assert trip.accommodation is not None
    assert (trip.accommodation.lat, trip.accommodation.lon) == (41.0369, 28.9850)
    assert trip.accommodation.name == "Hotel in Taksim"


def test_a_request_with_only_the_required_fields_is_accepted() -> None:
    trip = TripRequest.model_validate(REQUIRED_ONLY)

    assert trip.visitor_type == "foreign"  # FR-18: the default is a foreign visitor
    assert trip.accommodation is None


def test_null_is_the_same_as_leaving_an_optional_field_out() -> None:
    trip = TripRequest.model_validate(with_(visitor_type=None, accommodation=None))

    assert trip.visitor_type == "foreign"
    assert trip.accommodation is None


@pytest.mark.parametrize("field", ["start_date", "day_count", "budget_try", "budget_level", "pace"])
@pytest.mark.parametrize("empty", ["left out", "null"])
def test_an_empty_required_field_is_missing(field: str, empty: str) -> None:
    body = without(field) if empty == "left out" else with_(**{field: None})

    assert errors_of(body) == [((field,), "missing")]


def test_an_unknown_field_is_rejected() -> None:
    # NFR-12; a traveler never chooses a role or another user (DatabaseSchema §4.2).
    assert errors_of(with_(role="admin")) == [(("role",), "extra_forbidden")]


def test_an_unknown_field_sent_as_null_is_also_rejected() -> None:
    assert errors_of(with_(role=None)) == [(("role",), "extra_forbidden")]


def test_each_invalid_field_gets_its_own_error_in_one_answer() -> None:
    body = with_(start_date="2026-12-17", day_count=8, budget_try="0", interests=[])

    assert errors_of(body) == [
        (("start_date",), "start_date_in_past"),
        (("day_count",), "day_count_out_of_range"),
        (("budget_try",), "budget_not_positive"),
        (("interests",), "interests_empty"),
    ]


def test_a_body_that_is_not_an_object_is_rejected() -> None:
    assert errors_of(["2026-12-18", 3]) == [((), "model_type")]


@pytest.mark.parametrize(
    ("body", "error_type"),
    [
        (with_(start_date="2026-12-17"), "start_date_in_past"),
        (with_(day_count=0), "day_count_out_of_range"),
        (with_(budget_try="0"), "budget_not_positive"),
        (with_(interests=[]), "interests_empty"),
        (with_(accommodation=ANKARA), "accommodation_outside_istanbul"),
    ],
)
def test_each_fr19_rule_has_the_message_of_sc05(body: dict[str, Any], error_type: str) -> None:
    error = only_error(body)

    assert (error["type"], error["msg"]) == (error_type, MESSAGES[error_type])


# --- Start date: not before today in Istanbul time ---------------------------------------------


def test_today_is_accepted_and_yesterday_is_rejected() -> None:
    assert errors_of(with_(start_date="2026-12-18")) == []
    assert errors_of(with_(start_date="2026-12-17")) == [(("start_date",), "start_date_in_past")]


def test_after_midnight_in_istanbul_yesterday_is_rejected_although_it_is_still_today_in_utc(
    set_clock: Callable[[datetime], None],
) -> None:
    set_clock(datetime(2026, 12, 17, 21, 30, tzinfo=UTC))  # 00:30 on 18 Dec in Istanbul

    assert errors_of(with_(start_date="2026-12-17")) == [(("start_date",), "start_date_in_past")]
    assert errors_of(with_(start_date="2026-12-18")) == []


def test_just_before_midnight_in_istanbul_today_is_still_accepted(
    set_clock: Callable[[datetime], None],
) -> None:
    set_clock(datetime(2026, 12, 17, 20, 59, 59, tzinfo=UTC))  # 23:59:59 on 17 Dec in Istanbul

    assert errors_of(with_(start_date="2026-12-17")) == []


def test_a_later_start_date_is_accepted() -> None:
    assert errors_of(with_(start_date="2027-06-01")) == []


# --- Start date: the trip's last day must exist (Q-80 (a)) -------------------------------------


@pytest.mark.parametrize(
    ("start", "days"), [("9999-12-31", 1), ("9999-12-30", 2), ("9999-12-25", 7)]
)
def test_a_trip_that_ends_on_the_last_date_python_can_hold_is_accepted(
    start: str, days: int
) -> None:
    assert errors_of(with_(start_date=start, day_count=days)) == []


@pytest.mark.parametrize(
    ("start", "days"), [("9999-12-31", 2), ("9999-12-30", 3), ("9999-12-26", 7)]
)
def test_a_trip_whose_last_day_cannot_exist_is_rejected_on_the_start_date(
    start: str, days: int
) -> None:
    error = only_error(with_(start_date=start, day_count=days))

    assert (error["loc"], error["type"]) == (("start_date",), "start_date_too_late")
    assert error["msg"] == "Choose an earlier start date: the trip cannot end after 9999-12-31"


def test_the_last_day_is_not_checked_while_the_day_count_is_invalid() -> None:
    # Only the day count is named: the start date is fine for any valid number of days.
    assert errors_of(with_(start_date="9999-12-31", day_count=8)) == [
        (("day_count",), "day_count_out_of_range")
    ]


@pytest.mark.parametrize(
    "value",
    [
        "18.12.2026",
        "",
        "tomorrow",
        "2026-02-30",
        "2026-13-01",
        "20261218",
        "2026-W51-5",
        "2026-12-18 ",
        "2026-12-18\n",
        # 2026-12-18 in Arabic-Indic digits: digits to `\d` and `int()`, not to the contract.
        "٢٠٢٦-١٢-١٨",
        # A time, even midnight, is not a date: "+14:00" is still 17 Dec in Istanbul.
        "2026-12-18T00:00:00",
        "2026-12-18T00:00:00+14:00",
        "2026-12-18T05:00:00Z",
    ],
)
def test_a_start_date_must_be_written_yyyy_mm_dd(value: str) -> None:
    assert errors_of(with_(start_date=value)) == [(("start_date",), "date_parsing")]


@pytest.mark.parametrize("value", [1797552000, 0, 20261218, 2026.12, True, ["2026-12-18"]])
def test_a_start_date_that_is_not_text_is_rejected(value: Any) -> None:
    # A number is not read as a Unix time: 1797552000 would otherwise become 18 Dec 2026.
    assert errors_of(with_(start_date=value)) == [(("start_date",), "date_type")]


def test_the_date_format_error_says_how_to_write_the_date() -> None:
    error = only_error(with_(start_date="18.12.2026"))

    assert error["msg"] == "Input should be a valid date in the format YYYY-MM-DD"


def test_code_may_pass_a_date_but_not_a_datetime() -> None:
    # WBS-4.4 may build a request in Python; a datetime would carry a time zone again.
    assert errors_of(with_(start_date=date(2026, 12, 18))) == []
    assert errors_of(with_(start_date=datetime(2026, 12, 18, tzinfo=UTC))) == [
        (("start_date",), "date_type")
    ]


# --- Number of days: 1 to 7 ---------------------------------------------------------------------


@pytest.mark.parametrize("days", [1, 7])
def test_one_and_seven_days_are_accepted(days: int) -> None:
    assert TripRequest.model_validate(with_(day_count=days)).day_count == days


@pytest.mark.parametrize(
    "change",
    [
        {"day_count": 2},
        {"day_count": 6},
        {"start_date": "2026-12-19"},
        {"start_date": "9999-12-24", "day_count": 7},
        {"budget_try": "99999999.98"},
    ],
)
def test_values_next_to_a_limit_are_accepted(change: dict[str, Any]) -> None:
    # Boundary points inside the limits: 1-7 days, tomorrow when today is 18 Dec (FR-19), a trip
    # that ends a day before the last possible date (Q-80), and the largest budget less 0.01 TL.
    assert errors_of(with_(**change)) == []


@pytest.mark.parametrize("days", [0, 8, -1])
def test_days_outside_one_to_seven_are_rejected(days: int) -> None:
    assert errors_of(with_(day_count=days)) == [(("day_count",), "day_count_out_of_range")]


@pytest.mark.parametrize("days", [3.5, "3", True])
def test_days_must_be_a_whole_number(days: Any) -> None:
    ((loc, _),) = errors_of(with_(day_count=days))

    assert loc == ("day_count",)


# --- Budget: a positive amount in lira, two decimals (NFR-28) -----------------------------------


@pytest.mark.parametrize(
    ("budget", "stored"),
    [
        ("0.01", Decimal("0.01")),
        ("99999999.99", Decimal("99999999.99")),  # routes.budget_try is numeric(10,2)
        ("6000", Decimal("6000.00")),
        (6000, Decimal("6000.00")),
        (2500.5, Decimal("2500.50")),
        ("0.10", Decimal("0.10")),
    ],
)
def test_a_positive_budget_is_accepted_as_an_exact_amount(budget: Any, stored: Decimal) -> None:
    amount = TripRequest.model_validate(with_(budget_try=budget)).budget_try

    assert isinstance(amount, Decimal)
    assert (amount, amount.as_tuple().exponent) == (stored, -2)


@pytest.mark.parametrize("budget", ["0", 0, "0.00", "-0", "-0.01", "-1500", -1500])
def test_a_budget_that_is_not_positive_is_rejected(budget: Any) -> None:
    assert errors_of(with_(budget_try=budget)) == [(("budget_try",), "budget_not_positive")]


@pytest.mark.parametrize(
    ("budget", "error_type"),
    [
        ("10.555", "decimal_max_places"),
        ("100000000", "decimal_whole_digits"),
        ("NaN", "finite_number"),
        ("Infinity", "finite_number"),
        ("", "decimal_parsing"),
        ("1,000", "decimal_parsing"),
        (True, "decimal_type"),
    ],
)
def test_a_budget_that_is_not_an_amount_in_lira_is_rejected(budget: Any, error_type: str) -> None:
    assert errors_of(with_(budget_try=budget)) == [(("budget_try",), error_type)]


# --- Options -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("budget_level", "luxury"),
        ("budget_level", "mid-range"),
        ("pace", "fast"),
        ("visitor_type", "standard"),  # a fee row, not a visitor type of a route
        ("budget_level", ""),
    ],
)
def test_a_value_that_is_not_one_of_the_options_is_rejected(field: str, value: str) -> None:
    assert errors_of(with_(**{field: value})) == [((field,), "literal_error")]


@pytest.mark.parametrize("field", ["budget_level", "pace", "visitor_type"])
def test_every_option_is_accepted(field: str) -> None:
    options = {
        "budget_level": ["economy", "mid_range", "high"],
        "pace": ["relaxed", "normal", "intensive"],
        "visitor_type": ["foreign", "citizen"],
    }[field]

    for option in options:
        assert errors_of(with_(**{field: option})) == [], option


# --- Interests: at least one of the eight categories -------------------------------------------


def test_the_transport_mode_is_driving_public_transport_or_left_out() -> None:
    # FR-69 (CR-16): without a value the trip is planned with driving.
    for mode in ("driving", "transit", None):
        assert TripRequest.model_validate(with_(transport_mode=mode)).transport_mode == mode
    assert TripRequest.model_validate(REQUIRED_ONLY).transport_mode is None

    for value in ("bicycle", "", 1):
        assert errors_of(with_(transport_mode=value)) == [(("transport_mode",), "literal_error")]


def test_the_eight_categories_are_the_seeded_ones() -> None:
    # migrations/versions/20261102_0003_seed_categories.py
    assert CATEGORY_CODES == (
        "museum",
        "palace",
        "historic",
        "place_of_worship",
        "viewpoint",
        "park",
        "market",
        "attraction",
    )


def test_all_eight_interests_are_accepted() -> None:
    trip = TripRequest.model_validate(with_(interests=list(CATEGORY_CODES)))

    assert trip.interests == list(CATEGORY_CODES)


@pytest.mark.parametrize("count", [1, 2, 7])
def test_1_to_7_interests_are_accepted(count: int) -> None:
    # FR-19: the points next to both limits; none and all eight have their own tests.
    chosen = list(CATEGORY_CODES[:count])

    assert TripRequest.model_validate(with_(interests=chosen)).interests == chosen


@pytest.mark.parametrize("empty", ["left out", "null", "[]"])
def test_no_interest_is_rejected_however_it_is_sent(empty: str) -> None:
    body = {
        "left out": without("interests"),
        "null": with_(interests=None),
        "[]": with_(interests=[]),
    }

    assert errors_of(body[empty]) == [(("interests",), "interests_empty")]


def test_an_interest_sent_twice_is_kept_once_in_order() -> None:
    trip = TripRequest.model_validate(with_(interests=["park", "museum", "park"]))

    assert trip.interests == ["park", "museum"]


@pytest.mark.parametrize("value", ["beach", "Museum", "", None])
def test_an_interest_that_is_not_a_category_is_rejected(value: Any) -> None:
    errors = errors_of(with_(interests=["museum", value]))

    assert errors == [(("interests", 1), "literal_error")]


def test_interests_must_be_a_list() -> None:
    assert errors_of(with_(interests="museum")) == [(("interests",), "list_type")]


# --- Accommodation: optional point in Istanbul, optional name -----------------------------------


@pytest.mark.parametrize("point", [TAKSIM, BUYUKADA])
def test_an_accommodation_in_istanbul_is_accepted(point: dict[str, float]) -> None:
    trip = TripRequest.model_validate(with_(accommodation=point))

    assert trip.accommodation is not None
    assert trip.accommodation.name is None


@pytest.mark.parametrize("point", [ANKARA, GEBZE])
def test_an_accommodation_outside_istanbul_is_rejected(point: dict[str, float]) -> None:
    assert errors_of(with_(accommodation={**point, "name": "Hotel"})) == [
        (("accommodation",), "accommodation_outside_istanbul")
    ]


def test_the_name_is_trimmed_and_may_have_200_characters() -> None:
    name = "  " + "x" * 200 + "  "

    trip = TripRequest.model_validate(with_(accommodation={**TAKSIM, "name": name}))

    assert trip.accommodation is not None
    assert trip.accommodation.name == "x" * 200


@pytest.mark.parametrize("length", [1, 2, 199])
def test_an_accommodation_name_next_to_a_limit_is_accepted(length: int) -> None:
    # BR-09: 200 characters have their own test above; 0 and 201 are refused below.
    trip = TripRequest.model_validate(with_(accommodation={**TAKSIM, "name": "x" * length}))

    assert trip.accommodation is not None
    assert trip.accommodation.name == "x" * length


@pytest.mark.parametrize(
    ("name", "error_type"),
    [
        ("x" * 201, "string_too_long"),
        ("   ", "string_too_short"),
        # PostgreSQL text cannot hold U+0000: storing the trip as a draft would fail (#92).
        ("Hotel\x00Taksim", "string_contains_nul"),
    ],
)
def test_a_name_must_have_1_to_200_characters(name: str, error_type: str) -> None:
    errors = errors_of(with_(accommodation={**TAKSIM, "name": name}))

    assert errors == [(("accommodation", "name"), error_type)]


def test_an_accommodation_name_must_be_text() -> None:
    errors = errors_of(with_(accommodation={**TAKSIM, "name": 5}))

    assert errors == [(("accommodation", "name"), "string_type")]


def test_a_name_without_a_point_is_rejected() -> None:
    errors = errors_of(with_(accommodation={"name": "Hotel in Taksim"}))

    assert errors == [(("accommodation", "lat"), "missing"), (("accommodation", "lon"), "missing")]


@pytest.mark.parametrize(
    ("lat", "error_type"),
    [("41.0369", "float_type"), (True, "float_type"), (float("nan"), "finite_number")],
)
def test_a_coordinate_must_be_a_finite_number(lat: Any, error_type: str) -> None:
    errors = errors_of(with_(accommodation={**TAKSIM, "lat": lat}))

    assert errors == [(("accommodation", "lat"), error_type)]


def test_a_whole_number_coordinate_is_a_number() -> None:
    # 41 N, 29 E is on the Asian shore of Istanbul; JSON has one number type, so 41 may arrive
    # as an integer.
    assert errors_of(with_(accommodation={"lat": 41, "lon": 29})) == []


def test_an_unknown_field_in_the_accommodation_is_rejected() -> None:
    errors = errors_of(with_(accommodation={**TAKSIM, "city": "Istanbul"}))

    assert errors == [(("accommodation", "city"), "extra_forbidden")]
