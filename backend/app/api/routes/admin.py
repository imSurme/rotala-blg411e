"""Administrator operations without admin screens (WBS-2.2, API contract in issue #23).

Every endpoint needs an administrator token: no token gets 401, a traveler 403 (FR-16).

- GET /api/v1/admin/llm-usage?from=YYYY-MM-DD&to=YYYY-MM-DD  the LLM usage of every Istanbul
  day in the range, at most 31 days (FR-66, Q-49); 422 for a missing, malformed, reversed or
  too long range. Only YYYY-MM-DD is a date: a datetime or a Unix time is malformed
  (`date_parsing`), as for the trip request's start date.
- PATCH /api/v1/admin/places/{place_id}  deactivate or reactivate a place, body
  `{"is_active": false}` (FR-65, Q-34); 404 for an unknown place, 409 when a reactivation would
  give two active places the same Wikidata ID, 422 for an invalid body or ID.
- GET /api/v1/admin/places?deactivated=true  the places an administrator deactivated, most
  recent first (FR-65, Q-48).
"""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Query, status

from app.admin.llm_usage import MAX_DAYS, llm_usage
from app.admin.places import (
    PlaceNotFoundError,
    WikidataConflictError,
    admin_deactivated_places,
    set_place_active,
)
from app.api.deps import AdminUser, DbSession
from app.api.errors import field_error, field_error_response
from app.schemas.admin import AdminPlace, DeactivatedPlace, LlmUsageReport, PlaceActiveChange
from app.schemas.dates import IsoDate

router = APIRouter(prefix="/admin", tags=["admin"])

RANGE_REVERSED = "`to` must not be before `from`"
RANGE_TOO_LONG = f"The range can be at most {MAX_DAYS} days"
PLACE_NOT_FOUND = "Place not found"
WIKIDATA_CONFLICT = "Another active place has the same Wikidata ID; deactivate it first."
ONLY_DEACTIVATED = "Only deactivated=true is supported"
BIGINT_MAX = 2**63 - 1  # places.id is a bigint

PlaceId = Annotated[int, Path(ge=1, le=BIGINT_MAX, description="The place's ID")]


@router.get(
    "/llm-usage",
    summary="LLM requests and tokens per Istanbul day",
    responses={
        status.HTTP_403_FORBIDDEN: {"description": "The user is not an administrator"},
        status.HTTP_422_UNPROCESSABLE_CONTENT: field_error_response(
            "`from` or `to` is missing or not a date in the format YYYY-MM-DD "
            "(`missing`, `date_parsing`), `from` is after `to` "
            f"(`date_range_reversed`), or the range is longer than {MAX_DAYS} days "
            "(`date_range_too_long`)"
        ),
    },
)
def get_llm_usage(
    start: Annotated[IsoDate, Query(alias="from", description="First Istanbul day, YYYY-MM-DD")],
    end: Annotated[IsoDate, Query(alias="to", description="Last Istanbul day, YYYY-MM-DD")],
    user: AdminUser,
    db: DbSession,
) -> LlmUsageReport:
    """The number of LLM requests by provider and outcome and their token totals, for every
    Istanbul day from `from` to `to`, with zeros for days without calls. Implements FR-66 and
    FR-16 (Q-49).
    """
    if end < start:
        raise field_error("to", "date_range_reversed", RANGE_REVERSED, location="query")
    if (end - start).days + 1 > MAX_DAYS:
        raise field_error("to", "date_range_too_long", RANGE_TOO_LONG, location="query")
    return llm_usage(db, start, end)


@router.patch(
    "/places/{place_id}",
    summary="Deactivate or reactivate a place",
    responses={
        status.HTTP_403_FORBIDDEN: {"description": "The user is not an administrator"},
        status.HTTP_404_NOT_FOUND: {"description": "No place has this ID"},
        status.HTTP_409_CONFLICT: {
            "description": "The reactivation would give two active places the same Wikidata ID"
        },
        status.HTTP_422_UNPROCESSABLE_CONTENT: field_error_response(
            "The place ID or request body is invalid"
        ),
    },
)
def update_place(
    place_id: PlaceId, change: PlaceActiveChange, user: AdminUser, db: DbSession
) -> AdminPlace:
    """Deactivate a place (`{"is_active": false}`), so it is no longer planned, or reactivate it.

    A deactivated place gets the moment of its deactivation as a mark, and a data load keeps it
    inactive until an administrator reactivates it. Repeating a request changes nothing.
    Implements FR-65 and FR-16 (Q-34).
    """
    try:
        place = set_place_active(db, place_id, change.is_active)
    except PlaceNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, PLACE_NOT_FOUND) from None
    except WikidataConflictError:
        raise HTTPException(status.HTTP_409_CONFLICT, WIKIDATA_CONFLICT) from None
    return AdminPlace.model_validate(place)


@router.get(
    "/places",
    summary="Places an administrator deactivated",
    responses={
        status.HTTP_403_FORBIDDEN: {"description": "The user is not an administrator"},
        status.HTTP_422_UNPROCESSABLE_CONTENT: field_error_response(
            "`deactivated` is missing (`missing`) or not true (`value_not_supported`)"
        ),
    },
)
def list_deactivated_places(
    deactivated: Annotated[
        bool, Query(description="Must be true: only deactivated places are listed")
    ],
    user: AdminUser,
    db: DbSession,
) -> list[DeactivatedPlace]:
    """The places an administrator deactivated, most recent first, so they can be found and
    reactivated; places a data load deactivated are not listed. Implements FR-65 and FR-16
    (Q-48).
    """
    if not deactivated:
        raise field_error("deactivated", "value_not_supported", ONLY_DEACTIVATED, location="query")
    return [DeactivatedPlace.model_validate(row) for row in admin_deactivated_places(db)]
