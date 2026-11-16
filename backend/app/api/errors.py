"""Error bodies shared by all endpoints (WBS-2.2; format decided in Q-47).

A field to correct is always 422, also for an address that already has an account; 409 is kept
for the version conflict of a route (FR-63), on which the frontend reloads.

Field errors keep FastAPI's shape, `{"detail": [{"type", "loc", "msg"}]}`, but never include the
submitted value (`input`) or its context (`ctx`): a too-short password would otherwise come back
in the response (NFR-07), and an accommodation in a trip request (NFR-15).
"""

import math

from fastapi import HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


async def validation_error_handler(request: Request, exc: Exception) -> JSONResponse:
    """422 for invalid requests, without the submitted values. Implements NFR-07."""
    errors = exc.errors() if isinstance(exc, RequestValidationError) else []
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        content={
            "detail": [
                {"type": error["type"], "loc": list(error["loc"]), "msg": error["msg"]}
                for error in errors
            ]
        },
    )


def field_error(field: str, error_type: str, message: str) -> HTTPException:
    """A 422 for one body field, in the same shape as the validation errors (FR-10)."""
    return HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        detail=[{"type": error_type, "loc": ["body", field], "msg": message}],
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
