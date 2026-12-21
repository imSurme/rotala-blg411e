"""Undo of the last assistant edit (CR-16, #229).

One step, without the LLM. When a text edit is stored, the plan of before it is kept on the route
row (`routes.undo_snapshot`) with the version the edit made. The undo brings that plan back as it
was planned: stops, costs (BR-01, never today's fees), explanations, totals, warnings and the trip
settings an edit can change. The accommodation, title and status are not kept, because a text edit
never changes them (NFR-15).

`replace_route_plan` drops the kept plan at every other plan change, and the version tells a
renamed or saved route apart, so an undo never overwrites a later change (FR-63).
"""

import uuid
from datetime import date
from typing import Any

from fastapi import HTTPException, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.api.deps import lock_route_for_change
from app.models import Route, User
from app.saved_routes.service import replace_route_plan, stored_days, stored_route
from app.schemas import route as route_format
from app.schemas.stored_route import StoredRoute
from app.text_edits.apply import interests_of

NOTHING_TO_UNDO = "There is no assistant edit to undo"


class UndoSnapshot(BaseModel):
    """The JSON shape of `routes.undo_snapshot`."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    version: int  # the version the edit made; the undo needs the route to be still at it
    start_date: date
    day_count: int
    budget_try: route_format.Money
    budget_level: str
    pace: str
    visitor_type: str
    interests: list[str]
    constraints: dict[str, Any]
    plan: route_format.Route


def snapshot_before_edit(db: Session, route: Route) -> dict[str, Any]:
    """The plan of the locked `route`, to keep with the edit that is about to replace it."""
    return UndoSnapshot(
        version=route.version + 1,
        start_date=route.start_date,
        day_count=route.day_count,
        budget_try=route.budget_try,
        budget_level=route.budget_level,
        pace=route.pace,
        visitor_type=route.visitor_type,
        interests=interests_of(db, route),
        constraints=route.constraints,
        plan=route_format.Route(
            days=stored_days(db, route),
            total_cost_try=route.total_cost_try,
            total_travel_minutes=route.total_travel_minutes,
            warnings=route.warnings,
            admission_pricing=route.pricing_snapshot(),
        ),
    ).model_dump(mode="json")


def undo_last_edit(db: Session, user: User, route_id: uuid.UUID, version: int) -> StoredRoute:
    """Bring back the plan of before the last assistant edit as the next version.

    Implements CR-16 with BR-01, BR-10, FR-15, FR-63 and NFR-05: 404 for a route that is not the
    user's, 409 for another version or when nothing can be undone. The answer is built while the
    row is locked, then everything is committed once.
    """
    route = lock_route_for_change(db, route_id, user, version)
    kept = None if route.undo_snapshot is None else UndoSnapshot.model_validate(route.undo_snapshot)
    if kept is None or kept.version != route.version:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=NOTHING_TO_UNDO)
    replace_route_plan(
        db,
        route,
        kept.plan,
        kept.constraints,
        budget_try=kept.budget_try,
        day_count=kept.day_count,
        route_interests=kept.interests,
        pace=kept.pace,
        budget_level=kept.budget_level,
        start_date=kept.start_date,
        visitor_type=kept.visitor_type,
        restoring=True,
    )
    answer = stored_route(db, route)
    db.commit()
    return answer
