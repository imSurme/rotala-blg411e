"""FastAPI application factory.

Run locally from the repository root:
    uv run uvicorn app.main:app --reload --app-dir backend
"""

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api.errors import validation_error_handler
from app.api.routes import (
    account,
    admin,
    auth,
    favorites,
    health,
    places,
    reviews,
    routes,
    visits,
)
from app.auth.throttle import LoginThrottle
from app.core.config import Settings, get_settings
from app.core.log_setup import RequestLogMiddleware, configure_logging, log_missing_keys

# Feature routers (auth, trips, routes, ...) are mounted under this prefix.
API_V1_PREFIX = "/api/v1"


def create_app(settings: Settings | None = None) -> FastAPI:
    configure_logging()
    settings = settings or get_settings()
    log_missing_keys(settings)
    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        description="Backend of Rotala, an LLM-powered travel route planner for Istanbul.",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,  # tokens travel in the Authorization header, not cookies
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
        # Cross-origin, the page sees only safelisted headers; a 429 tells the wait (NFR-11).
        expose_headers=["Retry-After"],
    )
    # Added last, so it is outermost: CORS preflights and every response are logged (NFR-32).
    app.add_middleware(RequestLogMiddleware, prefixes=("", API_V1_PREFIX))
    app.state.settings = settings  # read by app.api.deps.get_app_settings
    app.state.login_throttle = LoginThrottle()  # one per process (NFR-11)
    # 422 bodies never echo submitted values, e.g. a password (NFR-07).
    app.add_exception_handler(RequestValidationError, validation_error_handler)
    app.include_router(health.router)
    app.include_router(auth.router, prefix=API_V1_PREFIX)
    app.include_router(account.router, prefix=API_V1_PREFIX)
    app.include_router(routes.router, prefix=API_V1_PREFIX)
    app.include_router(visits.router, prefix=API_V1_PREFIX)
    app.include_router(places.router, prefix=API_V1_PREFIX)
    app.include_router(reviews.router, prefix=API_V1_PREFIX)
    app.include_router(favorites.router, prefix=API_V1_PREFIX)
    app.include_router(admin.router, prefix=API_V1_PREFIX)
    return app


app = create_app()
