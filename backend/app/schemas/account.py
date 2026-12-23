"""Responses of the account page's endpoints (UI-08, CR-19)."""

from datetime import datetime

from pydantic import BaseModel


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
