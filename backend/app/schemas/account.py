"""Responses of the account page's endpoints (UI-08, CR-19)."""

from datetime import date, datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from app.schemas.stored_route import StoredRoute
from app.schemas.trip import BudgetLevel, CategoryCode, Pace, TransportMode


def _each_once(interests: list[CategoryCode]) -> list[CategoryCode]:
    return list(dict.fromkeys(interests))


class MyPlace(BaseModel):
    """A place of the traveler's saved routes, for the map of the account page."""

    place_id: int
    name: str
    name_en: str | None
    district: str
    lat: float
    lon: float


class MyPlaces(BaseModel):
    """The places of the traveler's saved routes, each once, and in how many districts they are."""

    places: list[MyPlace]
    district_count: int


class DailyAllowance(BaseModel):
    """What is left of one daily limit (FR-29)."""

    left: int
    limit: int


class DailyUsage(BaseModel):
    """What the traveler can still do today, Istanbul time (FR-29)."""

    routes: DailyAllowance
    messages: DailyAllowance


class MyReview(BaseModel):
    """One review of the traveler with the place it is about (FR-67)."""

    place_id: int
    name: str
    name_en: str | None
    is_active: bool
    rating: int
    comment: str | None
    updated_at: datetime


class MyReviews(BaseModel):
    """The traveler's reviews, last changed first."""

    reviews: list[MyReview]


class Favorite(BaseModel):
    """A favorite place; one that is no longer active cannot be put into a new trip."""

    place_id: int
    name: str
    name_en: str | None
    category_code: CategoryCode
    is_active: bool


class Favorites(BaseModel):
    """The traveler's favorite places, last added first."""

    favorites: list[Favorite]


class Preferences(BaseModel):
    """The traveler's usual choices; a new trip form starts with them (CR-19). None or an empty
    list is no preference."""

    model_config = ConfigDict(extra="forbid")

    pace: Pace | None = None
    budget_level: BudgetLevel | None = None
    transport_mode: TransportMode | None = None
    interests: Annotated[list[CategoryCode], AfterValidator(_each_once)] = Field(
        default_factory=list
    )


class AccountRecord(BaseModel):
    """The account itself, without the password hash (NFR-07)."""

    email: str
    role: str
    created_at: datetime
    last_login_at: datetime | None
    usage_day: date | None
    generations: int
    text_edits: int


class AccountExport(BaseModel):
    """One traveler's data, for the download (KVKK Art. 11). A route is as its page shows it, so its
    internal edit settings (`routes.constraints`) are not part of it."""

    account: AccountRecord
    preferences: Preferences
    favorites: list[Favorite]
    routes: list[StoredRoute]
    reviews: list[MyReview]
