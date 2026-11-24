"""Administrator operations without admin screens (WBS-2.2, API contract in issue #23).

Every endpoint needs an administrator token: no token gets 401, a traveler 403 (FR-16).

- GET /api/v1/admin/llm-usage?from=YYYY-MM-DD&to=YYYY-MM-DD  the LLM usage of every Istanbul
  day in the range, at most 31 days (FR-66, Q-49); 422 for a missing, malformed, reversed or
  too long range. Only YYYY-MM-DD is a date: a datetime or a Unix time is malformed
  (`date_parsing`), as for the trip request's start date.

Place deactivation (FR-65, PR C of #23) is added to this router once Q-34 is answered.
"""

from typing import Annotated

from fastapi import APIRouter, Query, status

from app.admin.llm_usage import MAX_DAYS, llm_usage
from app.api.deps import AdminUser, DbSession
from app.api.errors import field_error
from app.schemas.admin import LlmUsageReport
from app.schemas.dates import IsoDate

router = APIRouter(prefix="/admin", tags=["admin"])

RANGE_REVERSED = "`to` must not be before `from`"
RANGE_TOO_LONG = f"The range can be at most {MAX_DAYS} days"


@router.get(
    "/llm-usage",
    summary="LLM requests and tokens per Istanbul day",
    responses={
        status.HTTP_403_FORBIDDEN: {"description": "The user is not an administrator"},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "description": "`from` or `to` is missing or not a date in the format YYYY-MM-DD "
            "(`missing`, `date_parsing`), `from` is after `to` "
            f"(`date_range_reversed`), or the range is longer than {MAX_DAYS} days "
            "(`date_range_too_long`)"
        },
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
