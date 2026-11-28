"""Stored routes as the API answers them, and the title change (WBS-9.1, issue #71).

A stored route is built from its rows, not checked against the trip request, because a saved
trip may start in the past. `route` is the agreed route format of app.schemas.route (WBS-4.1),
unchanged. `places` names every visited place, active or not, so the route view and the map work
on any device (UC-07 step 6). The trip's `constraints` stay internal.
"""

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StrictInt, StringConstraints
from pydantic_core import PydanticCustomError

from app.schemas.route import Money, Route
from app.schemas.trip import BudgetLevel, CategoryCode, Pace, VisitorType

MAX_TITLE_LENGTH = 200  # routes.title, BR-09

RouteStatus = Literal["draft", "saved"]


def _no_nul(title: str) -> str:
    # PostgreSQL text cannot hold U+0000; without this check it would be a 500, not a 422.
    if "\x00" in title:
        raise PydanticCustomError("string_contains_nul", "The title cannot contain a NUL character")
    return title


Title = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_TITLE_LENGTH),
    AfterValidator(_no_nul),
]


class RouteSummary(BaseModel):
    """One row of "My routes", with the version a rename or deletion from the list sends."""

    id: uuid.UUID
    title: str | None
    start_date: date
    day_count: int
    updated_at: datetime
    version: int


class MyRoutes(BaseModel):
    """The traveler's saved routes and drafts, each most recently changed first (FR-60)."""

    saved: list[RouteSummary]
    drafts: list[RouteSummary]


class StoredAccommodation(BaseModel):
    """The accommodation's point; a point picked on the map may have no name."""

    name: str | None
    lat: float
    lon: float


class StoredTrip(BaseModel):
    """The trip request the route was generated from, as stored with the route."""

    start_date: date
    day_count: int
    budget_try: Money
    budget_level: BudgetLevel
    pace: Pace
    visitor_type: VisitorType
    interests: list[CategoryCode]
    accommodation: StoredAccommodation | None


class StoredPlace(BaseModel):
    """A place visited in the route, with its current state (FR-60, FR-65)."""

    name: str
    name_en: str | None
    category_code: CategoryCode
    lat: float
    lon: float
    is_active: bool


class StoredRoute(BaseModel):
    """A route as stored, plus a warning for each visit of a place that is no longer active."""

    id: uuid.UUID
    status: RouteStatus
    title: str | None
    version: int
    created_at: datetime
    updated_at: datetime
    trip: StoredTrip
    route: Route
    places: dict[int, StoredPlace] = Field(description="The visited places by `place_id`")


class TitleChange(BaseModel):
    """Save a draft under a title, or rename a saved route. Implements FR-59, FR-61 and BR-09."""

    model_config = ConfigDict(extra="forbid")

    version: Annotated[StrictInt, Field(ge=1, description="The version the change is based on")]
    title: Title
