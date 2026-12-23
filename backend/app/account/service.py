"""The traveler's own data for the account page (UI-08, CR-19).

Every query filters by the traveler, so no other account's data is read (FR-15).
"""

from datetime import date

from geoalchemy2 import Geometry
from sqlalchemy import cast, delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.candidates.selection import resolve_district
from app.models import Place, PlaceFavorite, PlaceReview, Route, RouteStop, User
from app.saved_routes.service import stored_route
from app.schemas.account import (
    AccountExport,
    AccountRecord,
    DailyAllowance,
    DailyUsage,
    Favorite,
    Favorites,
    MyPlace,
    MyPlaces,
    MyReview,
    MyReviews,
    Preferences,
)


def saved_places(db: Session, user: User) -> MyPlaces:
    """Each place of the user's saved routes once, with its district. Implements CR-19.

    A place that is no longer active stays, as it does in the route itself (FR-60). Drafts are
    left out: they are deleted after 7 days (BR-07).
    """
    geom = cast(Place.location, Geometry)
    visited = (
        select(RouteStop.place_id)
        .join(Route, Route.id == RouteStop.route_id)
        .where(Route.user_id == user.id, Route.status == "saved")
    )
    rows = db.execute(
        select(
            Place.id,
            Place.name,
            Place.name_en,
            Place.address,
            func.ST_Y(geom).label("lat"),
            func.ST_X(geom).label("lon"),
        )
        .where(Place.id.in_(visited))
        .order_by(Place.id)
    ).all()
    places = [
        MyPlace(
            place_id=row.id,
            name=row.name,
            name_en=row.name_en,
            district=resolve_district(row.address, row.lat, row.lon),
            lat=row.lat,
            lon=row.lon,
        )
        for row in rows
    ]
    return MyPlaces(places=places, district_count=len({place.district for place in places}))


def usage_today(user: User, today: date, *, routes: int, messages: int) -> DailyUsage:
    """What is left of the user's daily limits `routes` and `messages`. Implements CR-19, FR-29.

    The counts of an earlier day no longer count, and a limit lowered during the day leaves 0.
    """
    counted = user.usage_day == today
    return DailyUsage(
        routes=DailyAllowance(
            left=max(0, routes - (user.generations if counted else 0)), limit=routes
        ),
        messages=DailyAllowance(
            left=max(0, messages - (user.text_edits if counted else 0)), limit=messages
        ),
    )


def my_reviews(db: Session, user: User) -> MyReviews:
    """The user's reviews, last changed first. Implements CR-19 and FR-67.

    A review of a place that is no longer active is listed too: it can still be deleted (Q-98 f).
    """
    rows = db.execute(
        select(
            PlaceReview.place_id,
            Place.name,
            Place.name_en,
            Place.is_active,
            PlaceReview.rating,
            PlaceReview.comment,
            PlaceReview.updated_at,
        )
        .join(Place, Place.id == PlaceReview.place_id)
        .where(PlaceReview.user_id == user.id)
        .order_by(PlaceReview.updated_at.desc(), PlaceReview.id.desc())
    )
    return MyReviews(reviews=[MyReview.model_validate(row, from_attributes=True) for row in rows])


def favorites_of(db: Session, user: User) -> Favorites:
    """The user's favorite places, last added first. Implements CR-19."""
    rows = db.execute(
        select(
            PlaceFavorite.place_id, Place.name, Place.name_en, Place.category_code, Place.is_active
        )
        .join(Place, Place.id == PlaceFavorite.place_id)
        .where(PlaceFavorite.user_id == user.id)
        .order_by(PlaceFavorite.created_at.desc(), PlaceFavorite.place_id)
    )
    return Favorites(favorites=[Favorite.model_validate(row, from_attributes=True) for row in rows])


def add_favorite(db: Session, user: User, place_id: int) -> bool:
    """Mark an active place; False when there is none. Adding it again changes nothing.
    Implements CR-19."""
    if db.scalar(select(Place.id).where(Place.id == place_id, Place.is_active)) is None:
        return False
    db.execute(
        insert(PlaceFavorite).values(user_id=user.id, place_id=place_id).on_conflict_do_nothing()
    )
    db.commit()
    return True


def remove_favorite(db: Session, user: User, place_id: int) -> None:
    """Take a place out of the user's favorites, if it is there. Implements CR-19."""
    db.execute(
        delete(PlaceFavorite).where(
            PlaceFavorite.user_id == user.id, PlaceFavorite.place_id == place_id
        )
    )
    db.commit()


def preferences_of(user: User) -> Preferences:
    """The user's saved preferences, or empty ones. Implements CR-19."""
    return Preferences.model_validate(user.preferences or {})


def save_preferences(db: Session, user: User, preferences: Preferences) -> Preferences:
    """Replace the user's preferences. Implements CR-19."""
    user.preferences = preferences.model_dump(mode="json")
    db.commit()
    return preferences


def export_account(db: Session, user: User) -> AccountExport:
    """All the user's data that the page describes. Implements CR-19 (KVKK Art. 11).

    A new table or column with data about a traveler belongs here too, and in the privacy notice
    (NFR-16).
    """
    routes = db.scalars(
        select(Route).where(Route.user_id == user.id).order_by(Route.updated_at.desc(), Route.id)
    )
    return AccountExport(
        account=AccountRecord.model_validate(user, from_attributes=True),
        preferences=preferences_of(user),
        favorites=favorites_of(db, user).favorites,
        routes=[stored_route(db, route) for route in routes.all()],
        reviews=my_reviews(db, user).reviews,
    )
