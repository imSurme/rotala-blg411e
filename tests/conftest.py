"""Fixtures shared by all tests.

Database fixtures (`database_url`, `migrated_database_url`, `alembic_cfg`, `engine`) are for
tests that need a real PostgreSQL/PostGIS server. They moved here from
`tests/integration/backend/conftest.py` unchanged, so that the acceptance tests can use them too.

The tests never touch your development data: they create a separate database named
`<your database>_test`, migrate it, and drop it at the end of the run. They run only
against a local server (docker compose); to use another server, set TEST_DATABASE_URL
to a database whose name ends in `_test`.

Locally the tests are skipped when no server is running. In CI (CI=true) they fail instead,
so a broken database setup can never pass silently.

The API fixtures (`db_session`, `api_settings`, `api_app`, `api_client`, `client_from`,
`make_user`, `make_route`, `issue_token`) build on them. `set_clock` fixes the app's clock and
needs no database. They import the app lazily, so that this file loads even when a module under
test does not exist yet.
"""

import os
import re
import secrets
import socket
import uuid
from collections.abc import Callable, Iterator
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.config import get_settings, normalize_database_url
from app.transit import client as transit_client
from app.weather import client as weather_client
from app.weather import met_norway

ALEMBIC_INI = Path(__file__).resolve().parents[1] / "backend" / "alembic.ini"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
TEST_DATABASE_NAME = re.compile(r"^[a-z0-9_]+_test$")

# A developer's LLM settings must not decide a test's result or put a real key in
# `Settings(_env_file=None)` (#27, NFR-13). This runs before any test module is imported. LiteLLM
# loads the nearest `.env` into os.environ when it is imported, unless its mode is PRODUCTION;
# variables exported in the shell are removed. A test that needs one sets it with monkeypatch.
LLM_VARIABLES = {
    "LLM_ROUTE_MODELS",
    "LLM_EDIT_MODELS",
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "PALM_API_KEY",
    "GROQ_API_KEY",
}
os.environ["LITELLM_MODE"] = "PRODUCTION"
for _name in [name for name in os.environ if name.upper() in LLM_VARIABLES]:
    del os.environ[_name]

# Tests never reach Google Routes (FR-69, #219): the key is set to empty, which beats a key in
# `.env` (the environment wins over the dotenv file, and an empty key is no key), so the app's
# effective setting is off; the client's transport is replaced with a guard, so even a client built
# with a made-up key cannot open a connection (a proxy from the environment included); and a lookup
# of a Google API host raises. A guard hit fails the test at teardown, even when it happened in a
# worker thread whose error the code only logs. Provider tests pass a fake `post` or client.
for _name in [name for name in os.environ if name.upper() == "GOOGLE_ROUTES_API_KEY"]:
    del os.environ[_name]
os.environ["GOOGLE_ROUTES_API_KEY"] = ""
for _name in [name for name in os.environ if name.upper() == "WEATHER_ENABLED"]:
    del os.environ[_name]
os.environ["WEATHER_ENABLED"] = "false"
_GOOGLE_API_LOOKUPS: list[str] = []
_WEATHER_API_LOOKUPS: list[str] = []
_getaddrinfo = socket.getaddrinfo


def _no_google_api(host: Any, *args: Any, **kwargs: Any) -> Any:
    name = host.decode() if isinstance(host, bytes) else str(host)
    normalized = name.lower().rstrip(".")
    if normalized.endswith("googleapis.com"):
        _GOOGLE_API_LOOKUPS.append(name)
        raise RuntimeError(f"tests never call {name}")
    if normalized.endswith(("open-meteo.com", "met.no")):
        _WEATHER_API_LOOKUPS.append(name)
        raise RuntimeError(f"tests never call {name}")
    return _getaddrinfo(host, *args, **kwargs)


def _no_transit_transport(url: str, *_: Any) -> bytes:
    _GOOGLE_API_LOOKUPS.append(url)
    raise RuntimeError(f"tests never call {url}; pass a fake post or client")


def _no_weather_transport(url: str, *_: Any) -> bytes:
    _WEATHER_API_LOOKUPS.append(url)
    raise RuntimeError(f"tests never call {url}; pass a fake weather client")


socket.getaddrinfo = _no_google_api
transit_client.TRANSPORT = _no_transit_transport
weather_client.TRANSPORT = _no_weather_transport


@pytest.fixture(autouse=True)
def google_api_lookups() -> Iterator[list[str]]:
    _GOOGLE_API_LOOKUPS.clear()
    yield _GOOGLE_API_LOOKUPS
    assert not _GOOGLE_API_LOOKUPS, f"a test tried to reach Google: {_GOOGLE_API_LOOKUPS}"


@pytest.fixture(autouse=True)
def weather_api_lookups() -> Iterator[list[str]]:
    _WEATHER_API_LOOKUPS.clear()
    met_norway.forget_answer()
    yield _WEATHER_API_LOOKUPS
    assert not _WEATHER_API_LOOKUPS, (
        f"a test tried to reach a weather service: {_WEATHER_API_LOOKUPS}"
    )


# Generated for each run, never written in the code (no secrets in the repository, NFR-13).
TEST_JWT_SECRET = secrets.token_urlsafe(48)


def _test_database_url() -> URL:
    explicit = os.environ.get("TEST_DATABASE_URL")
    if explicit:
        url = make_url(normalize_database_url(explicit))
    else:
        base = make_url(get_settings().database_url)
        if base.host not in LOCAL_HOSTS:
            pytest.skip("DATABASE_URL is not a local server; set TEST_DATABASE_URL to run these")
        url = base.set(database=f"{base.database}_test")
    if not TEST_DATABASE_NAME.match(url.database or ""):
        pytest.fail(
            f"refusing to use database {url.database!r}: a test database name has only"
            " lower-case letters, digits and _, and ends in _test"
        )
    return url


def _unavailable(reason: str) -> None:
    if os.environ.get("CI"):
        pytest.fail(f"integration database unavailable in CI: {reason}")
    pytest.skip(f"PostGIS not reachable ({reason}); start it with: docker compose up -d db")


def alembic_config(url: URL) -> Config:
    config = Config(str(ALEMBIC_INI))
    # ConfigParser treats % as interpolation, so escape it (URL-encoded passwords contain %).
    config.set_main_option(
        "sqlalchemy.url", url.render_as_string(hide_password=False).replace("%", "%%")
    )
    return config


@pytest.fixture(scope="session")
def database_url() -> Iterator[URL]:
    """Create an empty test database for this run and drop it afterwards."""
    url = _test_database_url()
    name = url.database
    admin = create_engine(
        url.set(database="postgres"),
        isolation_level="AUTOCOMMIT",
        connect_args={"connect_timeout": 5},
    )
    try:
        with admin.connect() as connection:
            # The name is validated by TEST_DATABASE_NAME above, so it is safe to inline.
            connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
            connection.execute(text(f'CREATE DATABASE "{name}"'))
    except OperationalError as error:
        admin.dispose()
        _unavailable(str(error.orig).strip().splitlines()[0])
    yield url
    with admin.connect() as connection:
        connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    admin.dispose()


@pytest.fixture(scope="session")
def migrated_database_url(database_url: URL) -> URL:
    """The test database upgraded to the latest migration."""
    command.upgrade(alembic_config(database_url), "head")
    return database_url


@pytest.fixture
def alembic_cfg(migrated_database_url: URL) -> Config:
    """Alembic configuration bound to the migrated test database."""
    return alembic_config(migrated_database_url)


@pytest.fixture(scope="session")
def engine(migrated_database_url: URL) -> Iterator[Engine]:
    engine = create_engine(migrated_database_url)
    yield engine
    engine.dispose()


# --- API fixtures (WBS-2.2) ------------------------------------------------------------------


@pytest.fixture
def db_session(engine: Engine) -> Iterator[Session]:
    """A session like the app's whose changes, commits included, are undone after the test.

    `commit()` only releases a savepoint inside one outer transaction, which is rolled back.
    """
    with engine.connect() as connection:
        transaction = connection.begin()
        session = Session(
            bind=connection,
            autoflush=False,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        )
        try:
            yield session
        finally:
            session.close()
            transaction.rollback()


@pytest.fixture
def api_settings() -> Any:
    """Settings with a known token secret; a developer's `.env` is ignored.

    The extra minutes of a car ride (CR-08) are fixed at 0, so neither a value in the shell nor
    another default changes the travel times the tests expect; a test that needs them sets them.
    """
    from app.core.config import Settings

    return Settings(_env_file=None, jwt_secret_key=TEST_JWT_SECRET, car_ride_extra_minutes=0)


@pytest.fixture
def api_app(db_session: Session, api_settings: Any) -> Any:
    """The real app on the test database, plus three test-only endpoints.

    `GET /api/v1/_test/me` needs a valid token (FR-14); `GET /api/v1/_test/routes/{id}` uses the
    ownership lookup (FR-15); `GET /api/v1/_test/admin` needs the role `admin` (FR-16). They
    exist only here, never in the app.
    """
    from fastapi import APIRouter

    from app.api.deps import AdminUser, CurrentUser, DbSession, get_owned_route_or_404
    from app.db.session import get_db
    from app.main import API_V1_PREFIX, create_app

    router = APIRouter(prefix="/_test", tags=["test only"])

    @router.get("/me")
    def me(user: CurrentUser) -> dict[str, str]:
        return {"id": str(user.id), "role": user.role}

    @router.get("/routes/{route_id}")
    def owned_route(route_id: uuid.UUID, user: CurrentUser, db: DbSession) -> dict[str, str]:
        return {"id": str(get_owned_route_or_404(db, route_id, user).id)}

    @router.get("/admin")
    def admin_only(user: AdminUser) -> dict[str, str]:
        return {"id": str(user.id)}

    app = create_app(api_settings)
    app.include_router(router, prefix=API_V1_PREFIX)
    app.dependency_overrides[get_db] = lambda: db_session
    return app


@pytest.fixture
def api_client(api_app: Any) -> Iterator[Any]:
    """A test client of `api_app`; requests come from the address "testclient"."""
    from fastapi.testclient import TestClient

    with TestClient(api_app) as client:
        yield client


@pytest.fixture
def client_from(api_app: Any) -> Iterator[Callable[[str], Any]]:
    """Test clients of the same app (and the same login throttle) from other IP addresses."""
    from fastapi.testclient import TestClient

    clients: list[Any] = []

    def make(ip: str) -> Any:
        client = TestClient(api_app, client=(ip, 50000))
        clients.append(client)
        return client

    yield make
    for client in clients:
        client.close()


@pytest.fixture
def make_user(db_session: Session) -> Callable[..., Any]:
    """Insert a user directly, as the database sees it (not through the API)."""
    from app.auth.passwords import hash_password
    from app.models import User

    def make(
        email: str,
        password: str = "correct horse battery",  # noqa: S107 - test credential
        *,
        role: str = "traveler",
        is_active: bool = True,
        password_hash: str | None = None,
    ) -> Any:
        user = User(
            email=email,
            password_hash=password_hash or hash_password(password),
            role=role,
            is_active=is_active,
        )
        db_session.add(user)
        db_session.flush()
        return user

    return make


@pytest.fixture
def make_route(db_session: Session) -> Callable[..., Any]:
    """Insert a minimal route of a user (draft unless a title is given)."""
    from app.models import Route

    def make(user: Any, title: str | None = None) -> Any:
        route = Route(
            user_id=user.id,
            status="saved" if title else "draft",
            title=title,
            start_date=date(2026, 12, 26),
            day_count=3,
            budget_try=Decimal("15000.00"),
            budget_level="mid_range",
            pace="relaxed",
        )
        db_session.add(route)
        db_session.flush()
        return route

    return make


@pytest.fixture
def issue_token(api_settings: Any) -> Callable[..., str]:
    """An access token as the app issues it, optionally issued at another time."""
    from app.auth.tokens import create_access_token

    def issue(user_id: uuid.UUID, now: datetime | None = None) -> str:
        return create_access_token(user_id, api_settings.jwt_secret, now=now)

    return issue


@pytest.fixture
def set_clock(monkeypatch: pytest.MonkeyPatch) -> Callable[[datetime], None]:
    """Fix the app's clock (`app.core.clock.utcnow`) at a UTC moment for this test (WBS-3.1).

    "Today in Istanbul" (FR-19) is read from it, so a test never depends on the real date.
    """
    from app.core import clock

    def set_now(moment: datetime) -> None:
        monkeypatch.setattr(clock, "utcnow", lambda: moment)

    return set_now
