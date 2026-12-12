"""Error bodies shared by all endpoints (WBS-2.2; format decided in Q-47).

A field to correct is always 422, also for an address that already has an account; 409 is kept
for the version conflict of a route (FR-63), on which the frontend reloads.

Field errors keep FastAPI's shape, `{"detail": [{"type", "loc", "msg"}]}`, but never include the
submitted value (`input`) or its context (`ctx`): a too-short password would otherwise come back
in the response (NFR-07), and an accommodation in a trip request (NFR-15).

Each field gets at most one error, the first, with its full `loc` (WBS-3.1, #41): a form shows
one message per field, and the field is `loc[1]`. Two wrong interests or an accommodation
without a point would otherwise get two errors for one field.
"""

import math
from typing import Any

from fastapi import HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.schemas.errors import FieldErrorResponse


def field_error_response(description: str) -> dict[str, str | type[FieldErrorResponse]]:
    """Document a route's 422 body with its endpoint-specific description. Implements NFR-23."""
    return {"description": description, "model": FieldErrorResponse}


async def validation_error_handler(request: Request, exc: Exception) -> JSONResponse:
    """422 for invalid requests: one error per field, without the submitted values.

    Implements NFR-07 and FR-19 (each invalid field named once).
    """
    errors = exc.errors() if isinstance(exc, RequestValidationError) else []
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        content={
            "detail": [
                {"type": error["type"], "loc": list(error["loc"]), "msg": error["msg"]}
                for error in _first_per_field(errors)
            ]
        },
    )


def _first_per_field(errors: Any) -> list[dict[str, Any]]:
    """The first error of each field, where a field is `loc[:2]`, e.g. ("body", "interests")."""
    first: dict[tuple[Any, ...], dict[str, Any]] = {}
    for error in errors:
        first.setdefault(tuple(error["loc"][:2]), error)
    return list(first.values())


def field_error(
    field: str, error_type: str, message: str, *, location: str = "body"
) -> HTTPException:
    """A 422 for one field, in the same shape as the validation errors (FR-10).

    `location` is where the field is sent, as in FastAPI's `loc`: "body" or "query".
    """
    return HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        detail=[{"type": error_type, "loc": [location, field], "msg": message}],
    )


def too_many_attempts(message: str, seconds: int) -> HTTPException:
    """A 429 while the attempt limit blocks a password check. Implements NFR-11.

    `message` contains `{wait}`, which becomes the wait in whole minutes, rounded up;
    `Retry-After` gives the exact seconds.
    """
    minutes = math.ceil(seconds / 60)
    wait = "1 minute" if minutes == 1 else f"{minutes} minutes"
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail=message.format(wait=wait),
        headers={"Retry-After": str(seconds)},
    )
