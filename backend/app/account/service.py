"""The traveler's own data for the account page (UI-08, CR-19).

Every query filters by the traveler, so no other account's data is read (FR-15).
"""

from datetime import date

from geoalchemy2 import Geometry
from sqlalchemy import cast, func, select
from sqlalchemy.orm import Session

from app.candidates.selection import resolve_district
from app.models import Place, Route, RouteStop, User
from app.schemas.account import DailyAllowance, DailyUsage, MyPlace, MyPlaces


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
