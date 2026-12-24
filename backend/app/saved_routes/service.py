"""Listing, opening, saving and deleting a traveler's routes, and the draft cleanup (WBS-9.1, #71).

Also the details of one visit (FR-55, #115): the place's current data next to the stored visit.

The routes passed in were loaded by owner (`get_owned_route_or_404`, `lock_route_for_change`), so
these functions never see another traveler's route (FR-15). The draft cleanup is the one query
across all owners (FR-64).

A route is answered from its rows: stops in order with the costs, explanations and totals they
were planned with (BR-01) and the stored warnings. A visit of a place that is no longer active
adds a warning when the route is opened; it is never stored, so opening a route changes nothing.
"""

import typing
from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta
from decimal import Decimal
from itertools import groupby
from operator import attrgetter
from typing import Any

from geoalchemy2 import Geometry
from sqlalchemy import CursorResult, cast, delete, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.core.text_language import language_of
from app.meals.suggestions import suggest_dishes
from app.models import Category, Place, Route, RouteInterest, RouteStop, User, VisitedPlace
from app.route_engine.costs import load_place_fees, lookup_fee, split_total
from app.route_engine.hours import classify_visit, load_place_hours
from app.route_engine.warning_codes import PLACE_INACTIVE
from app.schemas import route as route_format
from app.schemas.candidate import RouteConstraints
from app.schemas.stored_route import (
    CurrentFee,
    DayTotal,
    HoursInterval,
    HoursOnDate,
    MyRoutes,
    RouteSummary,
    StoredAccommodation,
    StoredPlace,
    StoredPreferences,
    StoredRoute,
    StoredTrip,
    VisitDetails,
)
from app.schemas.trip import TripRequest

DRAFT_LIFETIME = timedelta(days=7)  # BR-07

# Locks each expired draft or skips it when another transaction holds it, e.g. an edit that has
# not committed yet. The DELETE checks status and age again: in READ COMMITTED, a change committed
# after this statement started is seen on the locked row, so a draft changed meanwhile stays.
_DELETE_EXPIRED_DRAFTS = text(
    """
    WITH expired AS MATERIALIZED (
        SELECT r.id FROM routes AS r
        WHERE r.status = 'draft' AND r.updated_at <= :cutoff
        FOR UPDATE OF r SKIP LOCKED
    )
    DELETE FROM routes AS r USING expired AS e
    WHERE r.id = e.id AND r.status = 'draft' AND r.updated_at <= :cutoff
    """
)


def list_routes(db: Session, user: User) -> MyRoutes:
    """The user's saved routes and drafts, each most recently changed first. Implements FR-60.

    Routes changed at the same moment are ordered by id, so the order never changes on reload.
    Each summary carries ordered visit place names (`cover_places`) so the UI can pick a matching
    verified landmark cover photo for both saved routes and drafts (#169, FR-55).
    """
    rows = db.execute(
        select(
            Route.id,
            Route.status,
            Route.title,
            Route.start_date,
            Route.day_count,
            Route.updated_at,
            Route.version,
        )
        .where(Route.user_id == user.id)
        .order_by(Route.updated_at.desc(), Route.id)
    ).all()
    cover_places: dict[Any, list[str]] = {row.id: [] for row in rows}
    if cover_places:
        stop_rows = db.execute(
            select(RouteStop.route_id, Place.name, Place.name_en)
            .join(Place, RouteStop.place_id == Place.id)
            .where(RouteStop.route_id.in_(cover_places))
            .order_by(RouteStop.day_number, RouteStop.position)
        )
        for route_id, name, name_en in stop_rows:
            names = cover_places[route_id]
            for candidate in (name, name_en):
                if candidate and candidate not in names:
                    names.append(candidate)
    lists: dict[str, list[RouteSummary]] = {"saved": [], "draft": []}
    for row in rows:
        lists[row.status].append(
            RouteSummary(
                id=row.id,
                title=row.title,
                start_date=row.start_date,
                day_count=row.day_count,
                updated_at=row.updated_at,
                version=row.version,
                cover_places=cover_places[row.id],
            )
        )
    return MyRoutes(saved=lists["saved"], drafts=lists["draft"])


def stored_days(db: Session, route: Route) -> list[route_format.RouteDay]:
    """The route's stops as stored, day by day in order.

    Every day from 1 to `day_count` has a visit (FR-50), so a stored route that does not is an
    error (500), never a route with a day left out.
    """
    stops = db.scalars(
        select(RouteStop)
        .where(RouteStop.route_id == route.id)
        .order_by(RouteStop.day_number, RouteStop.position)
    ).all()
    days = [
        route_format.RouteDay(day_number=day_number, stops=[_stop(stop) for stop in day_stops])
        for day_number, day_stops in groupby(stops, key=attrgetter("day_number"))
    ]
    day_numbers = [day.day_number for day in days]
    if day_numbers != list(range(1, route.day_count + 1)):
        raise ValueError(
            f"route {route.id} has stops on days {day_numbers}, not on each of 1-{route.day_count}"
        )
    return days


def stored_route(db: Session, route: Route) -> StoredRoute:
    """The route with its trip, stops, warnings and visited places. Implements FR-59 and FR-60.

    Costs are the planned ones stored with the stops, never the current fees (BR-01). Each visit
    of a place that is no longer active adds a `PLACE_INACTIVE` warning after the stored ones
    (FR-60, FR-65). A place a warning names with its `place_id` (a required place left out of
    the timeline, FR-41) is in `places` too, so the route view can name it. The route is read in
    several queries, so the caller holds a lock on its row
    (`get_owned_route_or_404(..., lock_for_reading=True)` or `lock_route_for_change`).

    A stored route without a visit on each day is an error (`stored_days`). The transport estimate
    and the day totals come from the stored stops and total (`split_total`, FR-54); a total that
    FR-35 did not build is an error too.
    """
    days = stored_days(db, route)
    warnings = [route_format.RouteWarning.model_validate(warning) for warning in route.warnings]
    places = _places(
        db,
        [stop.place_id for day in days for stop in day.stops if stop.place_id is not None]
        + [w.place_id for w in warnings if w.place_id is not None],  # FR-41: named, not visited
    )
    warnings += [
        warning for warning in inactive_place_warnings(days, places) if warning not in warnings
    ]
    # A local dish for each meal break, chosen now, never stored (FR-37, CR-06).
    days = suggest_dishes(
        days,
        {place_id: (place.lat, place.lon) for place_id, place in places.items()},
        route.budget_level,
    )
    plan = route_format.Route(
        days=days,
        total_cost_try=route.total_cost_try,
        total_travel_minutes=route.total_travel_minutes,
        warnings=warnings,
        admission_pricing=route.pricing_snapshot(),
    )
    plan.check_admission_pricing(route.visitor_type)
    totals = split_total(plan)
    parsed_constraints = RouteConstraints.model_validate(route.constraints)
    return StoredRoute(
        id=route.id,
        status=route.status,
        title=route.title,
        version=route.version,
        created_at=route.created_at,
        updated_at=route.updated_at,
        trip=StoredTrip(
            start_date=route.start_date,
            day_count=route.day_count,
            budget_try=route.budget_try,
            budget_level=route.budget_level,
            pace=route.pace,
            visitor_type=route.visitor_type,
            interests=_interests(db, route),
            accommodation=_accommodation(db, route),
            transport_mode=parsed_constraints.transport_mode,
        ),
        preferences=StoredPreferences(
            max_walking_minutes=parsed_constraints.max_walking_minutes,
            category_weights=dict(parsed_constraints.category_weights),
            transit_modes=list(parsed_constraints.transit_modes),
            day_start_minute=parsed_constraints.day_start_minute,
            day_end_minute=parsed_constraints.day_end_minute,
            day_hours_overrides=dict(parsed_constraints.day_hours_overrides),
            lunch_minute=parsed_constraints.lunch_minute,
            dinner_minute=parsed_constraints.dinner_minute,
            meal_minutes=parsed_constraints.meal_minutes,
            meal_times_overrides=dict(parsed_constraints.meal_times_overrides),
        ),
        route=plan,
        places=places,
        transport_try=totals.transport_try,
        day_totals=[
            DayTotal(
                day_number=day.day_number, transport_try=day.transport_try, cost_try=day.cost_try
            )
            for day in totals.days
        ],
        visited_place_ids=visited_place_ids(db, route),
        explanation_languages=sorted(
            {
                language
                for day in days
                for stop in day.stops
                if stop.explanation and (language := language_of(stop.explanation))
            }
        ),
    )


def visited_place_ids(db: Session, route: Route) -> list[int]:
    """The route's visits marked as visited, by place id. Implements FR-81.

    The mark of a visit that was removed is left out; it is back when the place is added again.
    """
    return list(
        db.scalars(
            select(VisitedPlace.place_id)
            .join(
                RouteStop,
                (RouteStop.route_id == VisitedPlace.route_id)
                & (RouteStop.place_id == VisitedPlace.place_id),
            )
            .where(VisitedPlace.route_id == route.id)
            .order_by(VisitedPlace.place_id)
        )
    )


def mark_visited(db: Session, route: Route, place_id: int) -> bool:
    """Mark a visit of the route as visited; False when the route has no such visit.

    Marking it again changes nothing. Implements FR-81.
    """
    in_route = select(RouteStop.id).where(
        RouteStop.route_id == route.id, RouteStop.place_id == place_id
    )
    if db.scalar(in_route) is None:
        return False
    db.execute(
        insert(VisitedPlace).values(route_id=route.id, place_id=place_id).on_conflict_do_nothing()
    )
    return True


def unmark_visited(db: Session, route: Route, place_id: int) -> None:
    """Take the mark back, if there is one. Implements FR-81."""
    db.execute(
        delete(VisitedPlace).where(
            VisitedPlace.route_id == route.id, VisitedPlace.place_id == place_id
        )
    )


def visit_details(db: Session, route: Route, place_id: int, eur_try_rate: Decimal) -> VisitDetails:
    """The visit of `place_id` in `route` with the place's current data. Implements FR-55.

    A place is visited at most once in a route (the `Route` validator), so `place_id` names the
    visit. Next to the stored visit and its planned cost (BR-01) come the place's address and
    website, its opening hours on the visit date with their status and source and the visit's
    status by FR-34, and its current fee for the route's visitor type by BR-01, with its source
    or the label synthetic. Everything comes from our database; nothing from Google (NFR-30).
    Raises LookupError when the route has no visit of the place. The caller holds a lock on the
    route's row, as for `stored_route`.
    """
    stop = db.scalar(
        select(RouteStop).where(
            RouteStop.route_id == route.id,
            RouteStop.kind == "visit",
            RouteStop.place_id == place_id,
        )
    )
    if stop is None:
        raise LookupError(f"route {route.id} has no visit of place {place_id}")
    place = db.get_one(Place, place_id)
    visit_date = route.start_date + timedelta(days=stop.day_number - 1)
    hours = load_place_hours(db, [place_id])[place_id]
    fee = lookup_fee(
        load_place_fees(db, [place_id])[place_id],
        route.visitor_type,
        eur_try_rate,
    )
    return VisitDetails(
        place_id=place_id,
        day_number=stop.day_number,
        position=stop.position,
        date=visit_date,
        arrival_minute=stop.arrival_minute,
        departure_minute=stop.departure_minute,
        planned_cost_try=stop.cost_try,
        address=place.address,
        website=place.website,
        hours=HoursOnDate(
            status=place.hours_status,
            source_url=place.hours_source_url,
            checked_at=place.hours_checked_at,
            intervals=[
                HoursInterval(
                    opens_minute=row.opens_minute,
                    closes_minute=row.closes_minute,
                    last_entry_minute=row.last_entry_minute,
                )
                for row in sorted(hours.intervals, key=lambda row: row.opens_minute)
                if place.hours_status != "unknown"  # rows left over are not trusted (FR-34)
                and row.weekday == visit_date.weekday()
                and row.valid_on(visit_date)
            ],
            visit_status=classify_visit(
                hours, visit_date, stop.arrival_minute, stop.departure_minute
            ),
        ),
        current_fee=CurrentFee(
            amount_try=fee.amount_try,
            synthetic=fee.synthetic,
            assumed_free=fee.assumed_free,
            source_url=None if fee.row is None else fee.row.source_url,
            checked_at=None if fee.row is None else fee.row.checked_at,
        ),
    )


def inactive_place_warnings(
    days: Sequence[route_format.RouteDay], places: Mapping[int, StoredPlace]
) -> list[route_format.RouteWarning]:
    """One `PLACE_INACTIVE` warning per visit of an inactive place, in route order (FR-65)."""
    return [
        route_format.RouteWarning(code=PLACE_INACTIVE, day=day.day_number, position=stop.position)
        for day in days
        for stop in day.stops
        if stop.place_id is not None and not places[stop.place_id].is_active
    ]


def set_title(db: Session, route: Route, title: str) -> None:
    """Save a draft under `title`, or rename a saved route. Implements FR-59 and FR-61.

    `route` comes from `lock_route_for_change`. The change is flushed, not committed, so the
    caller builds its response first and a failure leaves the route unchanged. A real change
    increases `version` by one (`version_id_col`) and the database sets `updated_at`; the same
    title again on a saved route changes nothing.
    """
    if route.status == "saved" and route.title == title:
        return
    route.status = "saved"
    route.title = title
    db.flush()


def replace_route_plan(
    db: Session,
    route: Route,
    plan: route_format.Route,
    constraints: Mapping[str, Any] | None = None,
    *,
    budget_try: Decimal | None = None,
    day_count: int | None = None,
    route_interests: Sequence[str] | None = None,
    pace: str | None = None,
    budget_level: str | None = None,
    start_date: date | None = None,
    visitor_type: str | None = None,
    undo_snapshot: Mapping[str, Any] | None = None,
    restoring: bool = False,
) -> None:
    """Store a recalculated plan of a locked route: stops, totals, warnings, constraints.

    Shared by the edits (WBS-7.1, and WBS-6.2 for text edits); generation (WBS-4.4) creates a new
    draft instead. `route` comes from `lock_route_for_change`. The stops are replaced, and the
    `routes` row is always updated, also when the totals and warnings stay the same, so `version`
    increases by exactly one and `updated_at` moves (BR-10; the draft cleanup sees the change,
    FR-64). `constraints` is stored when given; the caller validates it (`RouteConstraints`).
    Flushed, not committed: the caller builds its answer first and commits once (NFR-05).

    The plan must have the route's number of days, or `day_count`'s. A text edit (WBS-6.2) may
    also give the new `budget_try`, `day_count` and `route_interests` (Q-85; replaced like the
    stops, a code given twice is kept once). They are set here, with everything else, so
    `version` still increases by exactly one; the caller never sets them on `route` itself
    (BR-10).

    `undo_snapshot` is the plan of before an assistant edit (`app.text_edits.undo`, CR-16); every
    other change drops the kept one, so it can no longer be undone. Only the undo is `restoring`:
    a plan from before admission pricing then comes back without a snapshot.
    """
    days = route.day_count if day_count is None else day_count  # Deniz, #164
    if days != len(plan.days):
        raise ValueError(f"the plan has {len(plan.days)} days, the route {days}")
    if route_interests is not None and not route_interests:
        raise ValueError("a route needs at least one interest")
    pricing = plan.admission_pricing
    if route.admission_pricing is not None and pricing is None and not restoring:
        raise ValueError("an itinerary with admission pricing needs a recalculated snapshot")
    plan.check_admission_pricing(visitor_type or route.visitor_type)
    db.execute(delete(RouteStop).where(RouteStop.route_id == route.id))
    if route_interests is not None:
        db.execute(delete(RouteInterest).where(RouteInterest.route_id == route.id))
        db.add_all(
            RouteInterest(route_id=route.id, category_code=code)
            for code in dict.fromkeys(route_interests)
        )
    if budget_try is not None:
        route.budget_try = budget_try
    if day_count is not None:
        route.day_count = day_count
    if pace is not None:
        route.pace = pace
    if budget_level is not None:
        route.budget_level = budget_level
    if start_date is not None:
        route.start_date = start_date
    if visitor_type is not None:
        route.visitor_type = visitor_type
    db.add_all(
        RouteStop(
            route_id=route.id, day_number=day.day_number, **stop.model_dump(exclude={"suggestion"})
        )
        for day in plan.days
        for stop in day.stops
    )
    route.total_cost_try = plan.total_cost_try
    route.admission_pricing = None if pricing is None else pricing.model_dump(mode="json")
    route.total_travel_minutes = plan.total_travel_minutes
    route.warnings = [warning.model_dump(exclude_none=True) for warning in plan.warnings]
    if constraints is not None:
        route.constraints = dict(constraints)
    route.undo_snapshot = None if undo_snapshot is None else dict(undo_snapshot)
    flag_modified(route, "warnings")  # an UPDATE even if nothing on the row changed
    db.flush()


def delete_route(db: Session, route: Route) -> None:
    """Delete a route with its stops and interests (foreign keys cascade), and commit (FR-62)."""
    db.delete(route)
    db.commit()


def delete_expired_drafts(db: Session, now: datetime) -> int:
    """Delete every traveler's drafts unchanged for 7 days; the number deleted. Implements FR-64.

    Runs in the caller's transaction (route generation, WBS-4.4, Q-55) and does not commit. A
    draft whose row another transaction holds is skipped and checked again at the next run;
    saved routes are never deleted (BR-07). This holds only because every change to a route
    also updates its `routes` row, which moves `updated_at` (`lock_route_for_change`).
    """
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    result = db.execute(_DELETE_EXPIRED_DRAFTS, {"cutoff": now - DRAFT_LIFETIME})
    return typing.cast("CursorResult[Any]", result).rowcount  # a DELETE gives a CursorResult


def create_draft(
    db: Session, user: User, trip: TripRequest, plan: route_format.Route, *, now: datetime
) -> StoredRoute:
    """Store a generated route as a new draft of `user` and return it. Implements FR-27, FR-64.

    Step 2.4 of route generation (WBS-4.4, #92). Every traveler's drafts unchanged for 7 days
    are deleted first (BR-07); then the trip request, its interests and the checked route's
    stops, totals and warnings become one new draft at `version` 1. The traveler's other drafts
    stay. Flushed, not committed: the caller commits once, so a failure in any step leaves
    nothing (NFR-05). The answer is the route as `GET /api/v1/routes/{id}` returns it, for the
    201.
    """
    if len(plan.days) != trip.day_count:
        raise ValueError(f"the trip has {trip.day_count} days, the route {len(plan.days)}")
    for day in plan.days:  # BR-04: 1 to 13 visits a day; the route format allows a meal alone
        if not any(stop.kind == "visit" for stop in day.stops):
            raise ValueError(f"day {day.day_number} of the route has no visit")
    delete_expired_drafts(db, now)
    plan.check_admission_pricing(trip.visitor_type)
    pricing = plan.admission_pricing
    route = Route(
        user_id=user.id,
        status="draft",
        start_date=trip.start_date,
        day_count=trip.day_count,
        budget_try=trip.budget_try,
        budget_level=trip.budget_level,
        pace=trip.pace,
        visitor_type=trip.visitor_type,
        total_cost_try=plan.total_cost_try,
        admission_pricing=None if pricing is None else pricing.model_dump(mode="json"),
        total_travel_minutes=plan.total_travel_minutes,
        warnings=[warning.model_dump(exclude_none=True) for warning in plan.warnings],
    )
    constraints: dict[str, Any] = {}
    if trip.transport_mode is not None:
        constraints["transport_mode"] = trip.transport_mode
    if trip.required_place_ids:  # a later text edit keeps them too (BR-06, CR-19)
        constraints["required_place_ids"] = trip.required_place_ids
    if constraints:
        route.constraints = constraints
    if trip.accommodation is not None:
        route.accommodation_name = trip.accommodation.name
        route.accommodation_location = (
            f"SRID=4326;POINT({trip.accommodation.lon} {trip.accommodation.lat})"
        )
    db.add(route)
    db.flush()
    db.add_all(RouteInterest(route_id=route.id, category_code=code) for code in trip.interests)
    db.add_all(
        RouteStop(
            route_id=route.id, day_number=day.day_number, **stop.model_dump(exclude={"suggestion"})
        )
        for day in plan.days
        for stop in day.stops
    )
    db.flush()
    db.refresh(route)  # the defaults the database set: version, created_at, updated_at
    return stored_route(db, route)


def _stop(stop: RouteStop) -> route_format.RouteStop:
    return route_format.RouteStop(
        position=stop.position,
        kind=stop.kind,
        place_id=stop.place_id,
        label=stop.label,
        arrival_minute=stop.arrival_minute,
        departure_minute=stop.departure_minute,
        travel_minutes_from_previous=stop.travel_minutes_from_previous,
        travel_mode=stop.travel_mode,
        cost_try=stop.cost_try,
        explanation=stop.explanation,
    )


def _places(db: Session, place_ids: Sequence[int]) -> dict[int, StoredPlace]:
    """The visited places in visit order, active or not."""
    geometry = cast(Place.location, Geometry)
    rows = db.execute(
        select(
            Place.id,
            Place.name,
            Place.name_en,
            Place.category_code,
            func.ST_Y(geometry).label("lat"),
            func.ST_X(geometry).label("lon"),
            Place.is_active,
        ).where(Place.id.in_(place_ids))
    )
    found = {
        row.id: StoredPlace(
            name=row.name,
            name_en=row.name_en,
            category_code=row.category_code,
            lat=row.lat,
            lon=row.lon,
            is_active=row.is_active,
        )
        for row in rows
    }
    return {place_id: found[place_id] for place_id in place_ids}


def _interests(db: Session, route: Route) -> list[str]:
    """The route's interests in the order the categories are shown."""
    return list(
        db.scalars(
            select(RouteInterest.category_code)
            .join(Category, Category.code == RouteInterest.category_code)
            .where(RouteInterest.route_id == route.id)
            .order_by(Category.sort_order)
        )
    )


def _accommodation(db: Session, route: Route) -> StoredAccommodation | None:
    if route.accommodation_location is None:
        return None
    geometry = cast(Route.accommodation_location, Geometry)
    lat, lon = db.execute(
        select(func.ST_Y(geometry), func.ST_X(geometry)).where(
            Route.id == route.id, Route.user_id == route.user_id
        )
    ).one()
    return StoredAccommodation(name=route.accommodation_name, lat=lat, lon=lon)
