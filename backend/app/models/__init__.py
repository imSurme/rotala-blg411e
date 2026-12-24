"""ORM models. Import every model module here so Alembic autogenerate can see it."""

from app.models.community import PlaceFavorite, PlaceReview
from app.models.place import Category, Place, PlaceExtraCategory, PlaceFee, PlaceOpeningHours
from app.models.route import (
    ExplanationTranslation,
    Route,
    RouteInterest,
    RouteStop,
    VisitedPlace,
)
from app.models.support import LlmCall, TravelTime
from app.models.user import User

__all__ = [
    "Category",
    "ExplanationTranslation",
    "LlmCall",
    "Place",
    "PlaceExtraCategory",
    "PlaceFavorite",
    "PlaceFee",
    "PlaceOpeningHours",
    "PlaceReview",
    "Route",
    "RouteInterest",
    "RouteStop",
    "TravelTime",
    "User",
    "VisitedPlace",
]
