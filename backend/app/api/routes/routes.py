"""A traveler's routes (WBS-3.1, issue #41; API contract in Celil's comment of 15 Nov on #41).

- POST /api/v1/routes  a trip request; 422 names each invalid field (FR-19); 401 without a
  login. A valid request gets 501 until generation is built (WBS-4.4), which then answers 201
  with the generated draft route and adds its own errors (FR-22, FR-29, UC-03 A6).

One endpoint takes the trip request and generates the route (Q-55, answered by İbrahim on
18 Nov), so a request is checked once and sent once. WBS-9.1 adds the saved-route operations
to this router.
"""

from fastapi import APIRouter, HTTPException, status

from app.api.deps import CurrentUser
from app.schemas.trip import TripRequest

router = APIRouter(prefix="/routes", tags=["routes"])

NOT_AVAILABLE = "Route planning is not available yet."


@router.post(
    "",
    status_code=status.HTTP_501_NOT_IMPLEMENTED,
    summary="Plan a route from a trip request",
    response_description=f'Until WBS-4.4: `{{"detail": "{NOT_AVAILABLE}"}}`',
    responses={
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "description": "One error per invalid field, e.g. `start_date_in_past`, "
            "`day_count_out_of_range`, `budget_not_positive`, `interests_empty`, "
            "`accommodation_outside_istanbul`; no submitted value is echoed"
        },
    },
)
def plan_route(body: TripRequest, user: CurrentUser) -> None:
    """Check a trip request. Implements FR-18 and FR-19.

    The checks run in `TripRequest` before this function is called, so only a valid request
    reaches it. Route generation (WBS-4.4) starts here; until then nothing is stored.
    """
    raise HTTPException(status_code=status.HTTP_501_NOT_IMPLEMENTED, detail=NOT_AVAILABLE)
