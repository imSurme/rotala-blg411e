"""Logging of the API process: the request log and startup warnings (NFR-32, #152).

Uvicorn configures only its own loggers, so without a handler the app's INFO lines would be
lost and its warnings would reach the console only through Python's last-resort handler.
"""

import logging
import sys
import time
from collections.abc import Collection, Iterable

from pydantic import SecretStr
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import Settings
from app.llm.client import EDIT_MODELS, ROUTE_MODELS

APP_LOGGER = "app"
REQUEST_LOGGER = "app.requests"
NO_ROUTE = "(no route)"  # 404s, redirects and CORS preflights: their raw path may hold an ID

_HANDLER_NAME = "rotala-console"
_FORMAT = "%(levelname)s:     %(name)s: %(message)s"  # lines up with Uvicorn's own


def configure_logging() -> None:
    """Send the app's loggers from INFO up to stderr once per process (NFR-32)."""
    logger = logging.getLogger(APP_LOGGER)
    if logger.level == logging.NOTSET:  # a level set on purpose stays
        logger.setLevel(logging.INFO)
    if any(handler.get_name() == _HANDLER_NAME for handler in logger.handlers):
        return
    handler = logging.StreamHandler(sys.stderr)
    handler.set_name(_HANDLER_NAME)
    handler.setFormatter(logging.Formatter(_FORMAT))
    logger.addHandler(handler)


def _missing(key: SecretStr | None) -> bool:
    """Not set, or set to blank as in a `.env` copied from `.env.example`."""
    return key is None or not key.get_secret_value().strip()


def _all_missing(chain: Iterable[str], missing: Collection[str]) -> bool:
    """Every model of the chain belongs to a provider without a key."""
    return all(model.split("/", 1)[0] in missing for model in chain)


def missing_key_warnings(settings: Settings) -> list[str]:
    """One message per provider key that is not set; never a key's value.

    Implements NFR-32: a missing key and its effect are visible at startup.
    The LLM chains use Gemini and Groq (WBS-4.3, EI-01, EI-02); travel times use ORS (EI-03).
    When no model of a chain can be called, route generation still plans Rotala's own route
    (FR-26), but a text edit answers 503 (UC-05 E2).
    """
    warnings = []
    missing = {
        provider
        for provider, key in (("gemini", settings.gemini_api_key), ("groq", settings.groq_api_key))
        if _missing(key)
    }
    if "gemini" in missing:
        warnings.append("GEMINI_API_KEY is not set: every LLM call to Gemini fails")
    if "groq" in missing:
        warnings.append("GROQ_API_KEY is not set: every LLM call to Groq fails")
    if _all_missing(settings.llm_route_models or ROUTE_MODELS, missing):
        warnings[-1] += "; every new route is Rotala's own, without explanations"
    if _all_missing(EDIT_MODELS, missing):
        warnings[-1] += "; every text edit answers 503"
    if _missing(settings.ors_api_key):
        warnings.append("ORS_API_KEY is not set: travel times are straight-line estimates")
    return warnings


def log_missing_keys(settings: Settings) -> None:
    """Implements NFR-32: log `missing_key_warnings` once when the app is created."""
    logger = logging.getLogger(APP_LOGGER)
    for message in missing_key_warnings(settings):
        logger.warning(message)


def route_template(scope: Scope, prefixes: Collection[str]) -> str:
    """The matched route's template with the prefix it was included under (NFR-32).

    FastAPI keeps `include_router`'s prefix out of the matched route's `path`, so the prefix
    is the part of the requested path before the template's segments (Rotala's routes have
    one segment per path parameter, no `{name:path}`). Only a known, fixed prefix is copied
    from the request; anything else gives the template alone, so no value from the path is
    logged. A request that matched no route gives `NO_ROUTE`.
    """
    template = getattr(scope.get("route"), "path", None)
    if template is None:
        return NO_ROUTE
    requested_parts = scope["path"].rstrip("/").split("/")
    template_parts = template.rstrip("/").split("/")
    if len(template_parts) > len(requested_parts):
        return template or "/"
    prefix = "/".join(requested_parts[: len(requested_parts) - len(template_parts) + 1])
    return (prefix + template if prefix in prefixes else template) or "/"


class RequestLogMiddleware:
    """Log every HTTP request once: method, path, status and duration (NFR-32).

    The path is the route template (`/api/v1/routes/{route_id}`), so IDs never reach the log;
    a request that matches no route is logged as `(no route)`. Query strings, headers, bodies and
    client addresses are never logged (CONTRIBUTING §9). A request whose handler raises is
    logged with status 500.
    """

    def __init__(self, app: ASGIApp, prefixes: Collection[str] = ("",)) -> None:
        self.app = app
        self.prefixes = frozenset(prefixes)
        self.logger = logging.getLogger(REQUEST_LOGGER)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = time.perf_counter()
        status = 500

        async def send_and_note_status(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, send_and_note_status)
        finally:
            path = route_template(scope, self.prefixes)
            ms = round((time.perf_counter() - started) * 1000)
            self.logger.info("%s %s %d %d ms", scope["method"], path, status, ms)
