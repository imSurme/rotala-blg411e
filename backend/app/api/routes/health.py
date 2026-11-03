"""Health checks for Docker, Render and the demo warm-up script.

- GET /health        liveness: the process is up (never touches the database)
- GET /health/ready  readiness: the database answers
"""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.session import get_db

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/health", tags=["health"])

DbSession = Annotated[Session, Depends(get_db)]

_UNAVAILABLE = {"status": "unavailable", "database": "unreachable"}


@router.get("", summary="Liveness check")
def liveness() -> dict[str, str]:
    return {"status": "ok"}


@router.get(
    "/ready",
    summary="Readiness check (database)",
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"description": "Database unreachable"}},
)
def readiness(db: DbSession) -> JSONResponse:
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        # Details go to the server log only; the client never sees connection errors.
        logger.warning("Readiness check failed: database unreachable", exc_info=True)
        return JSONResponse(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, content=_UNAVAILABLE)
    return JSONResponse(content={"status": "ok", "database": "ok"})
