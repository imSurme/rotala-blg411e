"""The trip request of a traveler (WBS-3.1, issue #41; contract in Celil's comment of 15 Nov).

Field names follow the `routes` table (DatabaseSchema §3.3); Istanbul is the only city, so there
is no city field. Unknown fields are rejected (NFR-12). Each FR-19 rule has its own error `type`
and the message of `@SC-05`; every other error keeps Pydantic's `type` (`missing`,
`literal_error`, `decimal_max_places`, ...). A trip whose last day would be after 9999-12-31
gets `start_date_too_late` on `start_date`, a guard against impossible dates (Q-80 (a)), not
an FR-19 rule. The API keeps the first error of each field and never echoes the submitted
values (`app/api/errors.py`), so the accommodation never comes back in an error (NFR-15).

A top-level field sent as `null` counts as left out: a required field gets `missing` and
`visitor_type` its default. `interests` left out, `null` or `[]` all get `interests_empty`.

`CategoryCode`, `Pace` and `BudgetLevel` are the one definition of these options (Q-56, answered
by İbrahim on 18 Nov); the prompt (`app/llm/prompts.py`) imports them from here (#69).

`language` is the language the traveler chose for the texts Rotala writes for them, English or
Turkish (CR-05, #202): the LLM's explanations follow it (FR-24). It is not stored with the route:
a route keeps the explanations it was planned with. Error messages stay English (the frontend
translates them, #201).
"""

from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal, Self, get_args

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StrictFloat,
    StrictInt,
    StringConstraints,
    ValidationError,
    model_validator,
)
from pydantic_core import InitErrorDetails, PydanticCustomError

from app.core import clock
from app.geo.istanbul import is_in_istanbul
from app.schemas.dates import IsoDate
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
TransportMode = Literal["driving", "transit"]
# The languages a traveler can choose (NFR-31, CR-05 #202); the text-edit request uses it too.
Language = Literal["en", "tr"]
LANGUAGES: tuple[str, ...] = get_args(Language)


def optional_in_typescript(schema: dict[str, Any]) -> None:
    """Leave the default out of the OpenAPI document. openapi-typescript makes a field with a
    default required in the generated request type, so the frontend's request bodies stay valid
    without the field until it sends one (#201); the API still applies the default."""
    schema.pop("default", None)


MIN_DAYS = 1
MAX_ACCOMMODATION_NAME_LENGTH = 200  # routes.accommodation_name
_CENT = Decimal("0.01")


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


def _no_nul(name: str) -> str:
    # PostgreSQL text cannot hold U+0000: storing the trip as a draft would fail with a 500 (#92).
    if "\x00" in name:
        raise PydanticCustomError("string_contains_nul", "The name cannot contain a NUL character")
    return name


MAX_REQUIRED_PLACES = 10  # CR-19: places the traveler puts into a new trip

StartDate = Annotated[
    IsoDate,  # only YYYY-MM-DD
    AfterValidator(_not_in_past),
    Field(
        description="Not before today in Istanbul time; the trip's last day not after 9999-12-31",
        examples=["2026-12-18"],
    ),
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
RequiredPlaces = Annotated[
    list[Annotated[StrictInt, Field(ge=1, le=2**63 - 1)]],  # places.id is a bigint
    Field(max_length=MAX_REQUIRED_PLACES),
    AfterValidator(lambda ids: list(dict.fromkeys(ids))),
]
Coordinate = Annotated[StrictFloat, Field(allow_inf_nan=False)]
AccommodationName = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=MAX_ACCOMMODATION_NAME_LENGTH
    ),
    AfterValidator(_no_nul),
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
    """A trip request. Implements FR-18, FR-19, FR-24 (the language of the explanations,
    CR-05), NFR-12 and NFR-28 (Q-80)."""

    model_config = ConfigDict(extra="forbid")

    start_date: StartDate
    day_count: DayCount
    budget_try: BudgetTry
    budget_level: BudgetLevel
    pace: Pace
    visitor_type: VisitorType = "foreign"
    interests: Interests
    accommodation: Accommodation | None = None
    transport_mode: Annotated[
        TransportMode | None,
        Field(
            description=(
                "Preferred way of getting around for longer legs: 'driving' (taxi/car, default) "
                "or 'transit' (public transport + walking, CR-16)"
            ),
            json_schema_extra=optional_in_typescript,
        ),
    ] = None
    required_place_ids: Annotated[
        RequiredPlaces,
        Field(
            description="Places the route must keep, e.g. favorites (CR-19); one that cannot be "
            "planned is named in a warning (FR-41)",
            json_schema_extra=optional_in_typescript,
        ),
    ] = []
    language: Annotated[
        Language,
        Field(
            description="The language of the route's explanations (CR-05); English if left out",
            json_schema_extra=optional_in_typescript,
        ),
    ] = "en"

    @model_validator(mode="after")
    def _last_day_exists(self) -> Self:
        """Refuse a trip whose last day is after `date.max`. Implements Q-80 (a).

        A guard against impossible dates, not an FR-19 rule: 9999-12-31 with 2 days would
        otherwise overflow in the generation. It runs only when every field is valid. The error
        names `start_date` (FR-19: each invalid field is named), so it is raised as a
        `ValidationError` with that `loc`: a `PydanticCustomError` raised here would name the
        whole body.
        """
        if (date.max - self.start_date).days < self.day_count - 1:
            raise ValidationError.from_exception_data(
                type(self).__name__,
                [
                    InitErrorDetails(
                        type=PydanticCustomError(
                            "start_date_too_late",
                            "Choose an earlier start date: the trip cannot end after "
                            f"{date.max.isoformat()}",
                        ),
                        loc=("start_date",),
                        input=self.start_date,
                    )
                ],
            )
        return self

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
