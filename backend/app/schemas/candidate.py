"""Pydantic schemas for candidate place selection and route constraints.

Implements T-04 (WBS-4.2, FR-22, FR-23, BR-01, BR-06, BR-11, BR-13, NFR-28, Q-56) and
DatabaseSchema.md §3.3 (`RouteConstraints`) & §3.7(c). Kept free of runtime settings
or database logic per CONTRIBUTING.md §3.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator

from app.schemas.llm_route import PlaceId
from app.schemas.route import Label, Money
from app.schemas.trip import CategoryCode, VisitorType

DEFAULT_MAX_CANDIDATES = 60
DEFAULT_MAX_PER_DISTRICT = 20
DEFAULT_REFERENCE_RADIUS_METERS = 15000.0
MAX_WALKING_MINUTES = 20  # BR-11, BR-13: at most 20 minutes per leg

CategoryWeight = Annotated[StrictInt, Field(ge=0, le=2)]

WeekdayName = Literal[
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
]

WEEKDAY_NAMES: tuple[WeekdayName, ...] = (
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
)


class RouteConstraints(BaseModel):
    """Persistent route edits stored in `routes.constraints` (DatabaseSchema.md §3.3).

    Implements FR-22, FR-23, BR-06, BR-11, and BR-13:
    - `category_weights`: keys are the eight category codes; values are `0` (exclude),
      `1` (default), or `2` (prefer).
    - `max_walking_minutes`: `0` to `20` minutes per leg (BR-11, BR-13).
    - `required_place_ids` and `removed_place_ids` must not overlap (BR-06).
    - Unknown keys are rejected (`extra="forbid"`).
    """

    model_config = ConfigDict(extra="forbid")

    category_weights: dict[CategoryCode, CategoryWeight] = Field(default_factory=dict)
    max_walking_minutes: Annotated[StrictInt, Field(ge=0, le=MAX_WALKING_MINUTES)] | None = None
    required_place_ids: list[PlaceId] = Field(default_factory=list)
    removed_place_ids: list[PlaceId] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_disjoint_place_lists(self) -> Self:
        overlap = sorted(set(self.required_place_ids) & set(self.removed_place_ids))
        if overlap:
            raise ValueError(
                f"required_place_ids and removed_place_ids must not overlap: {overlap}"
            )
        return self


class CandidateQueryParams(BaseModel):
    """Parameters controlling candidate place selection (WBS-4.2, FR-22, FR-23, BR-01)."""

    model_config = ConfigDict(extra="forbid")

    interests: list[CategoryCode] = Field(min_length=1)
    visitor_type: VisitorType = "foreign"
    accommodation_lon: Annotated[float, Field(ge=27.9, le=30.0)] | None = None
    accommodation_lat: Annotated[float, Field(ge=40.7, le=41.7)] | None = None
    constraints: RouteConstraints = Field(default_factory=RouteConstraints)
    max_candidates: Annotated[StrictInt, Field(ge=1, le=100)] = DEFAULT_MAX_CANDIDATES
    max_per_district: Annotated[StrictInt, Field(ge=1, le=100)] = DEFAULT_MAX_PER_DISTRICT
    reference_radius_meters: Annotated[float, Field(gt=0.0)] = DEFAULT_REFERENCE_RADIUS_METERS
    exclude_islands: bool = True
    eur_try_rate: Annotated[Decimal, Field(gt=0)] | None = None

    @model_validator(mode="after")
    def _validate_params(self) -> Self:
        if (self.accommodation_lon is None) != (self.accommodation_lat is None):
            raise ValueError("accommodation_lon and accommodation_lat must be provided together")
        return self


class CandidatePlace(BaseModel):
    """A candidate place returned by WBS-4.2 (FR-22, FR-23, BR-01, NFR-28)."""

    model_config = ConfigDict(extra="forbid")

    id: PlaceId
    name: Label
    name_en: Label | None = None
    description: str | None = None
    category_code: CategoryCode
    extra_categories: list[CategoryCode] = Field(default_factory=list)
    district: Label
    closed_weekdays: list[WeekdayName] = Field(default_factory=list)
    lat: float = Field(ge=40.7, le=41.7)
    lon: float = Field(ge=27.9, le=30.0)
    visit_minutes: Annotated[StrictInt, Field(gt=0)]
    estimated_fee_try: Money | None = None  # None = unknown, 0.00 = free
    fee_status: Literal["verified", "osm", "default", "synthetic", "unknown"] = "unknown"
    hours_status: Literal["verified", "osm", "default", "unknown"] = "unknown"
    opening_hours_raw: str | None = None
    popularity_score: float = Field(ge=0.0, le=1.0)
    distance_meters: float | None = Field(default=None, ge=0.0)
    is_required: bool = False
    score: float = Field(ge=0.0)

    @property
    def place_id(self) -> int:
        """Alias matching `PromptCandidate.place_id` in WBS-4.3 (FR-24)."""
        return self.id

    @property
    def main_category(self) -> CategoryCode:
        """Alias matching `PromptCandidate.main_category` in WBS-4.3 (FR-24)."""
        return self.category_code
