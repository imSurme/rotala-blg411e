"""Engine and request-scoped sessions.

Endpoints receive a session through FastAPI's dependency injection:

    def handler(db: Annotated[Session, Depends(get_db)]): ...
"""

from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


@lru_cache
def get_engine() -> Engine:
    return create_engine(
        get_settings().database_url,
        pool_pre_ping=True,  # Neon closes idle connections; test them before use
        connect_args={"connect_timeout": 5},  # fail fast instead of hanging a request
        # Error messages never show query values, e.g. an e-mail address or a password hash
        # in an IntegrityError that gets logged (NFR-07, NFR-15).
        hide_parameters=True,
    )


@lru_cache
def get_sessionmaker() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """One session per request, closed when the response has been sent."""
    with get_sessionmaker()() as session:
        yield session
