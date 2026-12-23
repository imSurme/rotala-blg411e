"""The traveler's own data for the account page (UI-08, CR-19).

Every query filters by the traveler, so no other account's data is read (FR-15).
"""

from datetime import date

from geoalchemy2 import Geometry
from sqlalchemy import cast, func, select
from sqlalchemy.orm import Session

from app.candidates.selection import resolve_district
from app.models import Place, PlaceReview, Route, RouteStop, User
from app.saved_routes.service import stored_route
from app.schemas.account import (
    AccountExport,
    AccountRecord,
    DailyAllowance,
    DailyUsage,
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


def preferences_of(user: User) -> Preferences:
    """The user's saved preferences, or empty ones. Implements CR-19."""
    return Preferences.model_validate(user.preferences or {})


def save_preferences(db: Session, user: User, preferences: Preferences) -> Preferences:
    """Replace the user's preferences. Implements CR-19."""
    user.preferences = preferences.model_dump(mode="json")
    db.commit()
    return preferences


def export_account(db: Session, user: User) -> AccountExport:
    """The user's account, preferences, routes, drafts and reviews. Implements CR-19 (KVKK 11).

    A new table or column with data about a traveler belongs here too, and in the privacy notice
    (NFR-16).
    """
    routes = db.scalars(
        select(Route).where(Route.user_id == user.id).order_by(Route.updated_at.desc(), Route.id)
    )
    return AccountExport(
        account=AccountRecord.model_validate(user, from_attributes=True),
        preferences=preferences_of(user),
        routes=[stored_route(db, route) for route in routes.all()],
        reviews=my_reviews(db, user).reviews,
    )
