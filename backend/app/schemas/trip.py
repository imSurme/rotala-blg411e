"""The trip request of a traveler (WBS-3.1, issue #41; contract in Celil's comment of 15 Nov).

Field names follow the `routes` table (DatabaseSchema §3.3); Istanbul is the only city, so there
is no city field. Unknown fields are rejected (NFR-12). Each FR-19 rule has its own error `type`
and the message of `@SC-05`; every other error keeps Pydantic's `type` (`missing`,
`literal_error`, `decimal_max_places`, ...). The API keeps the first error of each field and
never echoes the submitted values (`app/api/errors.py`), so the accommodation never comes back
in an error (NFR-15).

A top-level field sent as `null` counts as left out: a required field gets `missing` and
`visitor_type` its default. `interests` left out, `null` or `[]` all get `interests_empty`.

`CategoryCode`, `Pace` and `BudgetLevel` are the one definition of these options (Q-56, answered
by İbrahim on 18 Nov). The prompt (`app/llm/prompts.py`) switches to them in İbrahim's PR after
this one; until then it keeps its own `Pace` and `BudgetLevel`, with the same values.
"""

import re
from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal, Self, get_args

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StrictFloat,
    StrictInt,
    StringConstraints,
    model_validator,
)
from pydantic_core import PydanticCustomError

from app.core import clock
from app.geo.istanbul import is_in_istanbul
from app.schemas.llm_route import MAX_DAYS

# The eight categories of migrations/versions/20261102_0003_seed_categories.py, in their order.
CategoryCode = Literal[
    "museum",
    "palace",
    "historic",
    "place_of_worship",
    "viewpoint",
    "park",
    "market",
    "attraction",
]
CATEGORY_CODES: tuple[str, ...] = get_args(CategoryCode)
Pace = Literal["relaxed", "normal", "intensive"]
BudgetLevel = Literal["economy", "mid_range", "high"]
VisitorType = Literal["foreign", "citizen"]

MIN_DAYS = 1
MAX_ACCOMMODATION_NAME_LENGTH = 200  # routes.accommodation_name
_CENT = Decimal("0.01")
_ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")  # not \d, which matches any digit


def _iso_date(value: Any) -> Any:
    """Only `YYYY-MM-DD` (or a `date` from Python code) is a start date.

    Pydantic alone would also read a number as a Unix time and a midnight datetime as its date,
    ignoring its time zone: "2026-12-18T00:00:00+14:00" is still 17 Dec in Istanbul.
    """
    if type(value) is date:
        return value
    if not isinstance(value, str):
        raise PydanticCustomError("date_type", "Input should be a valid date")
    if _ISO_DATE.fullmatch(value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass  # e.g. 2026-02-30
    raise PydanticCustomError(
        "date_parsing", "Input should be a valid date in the format YYYY-MM-DD"
    )


def _not_in_past(start: date) -> date:
    if start < clock.today_in_istanbul():
        raise PydanticCustomError("start_date_in_past", "The start date cannot be in the past")
    return start


def _one_to_seven(days: int) -> int:
    if not MIN_DAYS <= days <= MAX_DAYS:
        raise PydanticCustomError("day_count_out_of_range", "Choose between 1 and 7 days")
    return days


def _positive(amount: Decimal) -> Decimal:
    if amount <= 0:
        raise PydanticCustomError("budget_not_positive", "Enter a budget greater than 0 TL")
    return amount.quantize(_CENT)  # always two decimals, as stored (NFR-28)


def _at_least_one(interests: list[str]) -> list[str]:
    if not interests:
        raise PydanticCustomError("interests_empty", "Choose at least one interest")
    return list(dict.fromkeys(interests))  # a code sent twice is kept once, in order


StartDate = Annotated[
    date,
    BeforeValidator(_iso_date),
    AfterValidator(_not_in_past),
    Field(description="Not before today in Istanbul time", examples=["2026-12-18"]),
]
DayCount = Annotated[
    StrictInt,
    AfterValidator(_one_to_seven),
    Field(
        description="Number of days", json_schema_extra={"minimum": MIN_DAYS, "maximum": MAX_DAYS}
    ),
]
BudgetTry = Annotated[
    Decimal,
    Field(max_digits=10, decimal_places=2, allow_inf_nan=False),  # routes.budget_try
    AfterValidator(_positive),
    Field(
        description="Total budget in Turkish lira for one traveler, greater than 0",
        examples=["6000.00"],
        json_schema_extra={"exclusiveMinimum": 0},
    ),
]
Interests = Annotated[
    list[CategoryCode],
    AfterValidator(_at_least_one),
    Field(description="At least one category", json_schema_extra={"minItems": 1}),
]
Coordinate = Annotated[StrictFloat, Field(allow_inf_nan=False)]
AccommodationName = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=MAX_ACCOMMODATION_NAME_LENGTH
    ),
]


class Accommodation(BaseModel):
    """Where the traveler stays: a point in Istanbul and an optional name (FR-18, FR-19)."""

    model_config = ConfigDict(extra="forbid")

    lat: Coordinate
    lon: Coordinate
    name: AccommodationName | None = None

    @model_validator(mode="after")
    def _in_istanbul(self) -> Self:
        if not is_in_istanbul(self.lat, self.lon):
            raise PydanticCustomError(
                "accommodation_outside_istanbul", "The accommodation must be in Istanbul"
            )
        return self


class TripRequest(BaseModel):
    """A trip request. Implements FR-18, FR-19, NFR-12 and NFR-28."""

    model_config = ConfigDict(extra="forbid")

    start_date: StartDate
    day_count: DayCount
    budget_try: BudgetTry
    budget_level: BudgetLevel
    pace: Pace
    visitor_type: VisitorType = "foreign"
    interests: Interests
    accommodation: Accommodation | None = None

    @model_validator(mode="before")
    @classmethod
    def _null_is_left_out(cls, data: Any) -> Any:
        """Drop known fields sent as `null`; an empty `interests` is checked like `[]`."""
        if not isinstance(data, dict):
            return data  # Pydantic reports it as `model_type`
        given = {
            key: value
            for key, value in data.items()
            if value is not None or key not in cls.model_fields
        }
        given.setdefault("interests", [])
        return given
