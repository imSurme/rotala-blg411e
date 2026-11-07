"""Fixtures for tests that need a real PostgreSQL/PostGIS server.

The tests never touch your development data: they create a separate database named
`<your database>_test`, migrate it, and drop it at the end of the run. They run only
against a local server (docker compose); to use another server, set TEST_DATABASE_URL
to a database whose name ends in `_test`.

Locally the tests are skipped when no server is running. In CI (CI=true) they fail instead,
so a broken database setup can never pass silently.
"""

import os
import re
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import OperationalError

from app.core.config import get_settings, normalize_database_url

ALEMBIC_INI = Path(__file__).resolve().parents[1] / "backend" / "alembic.ini"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
TEST_DATABASE_NAME = re.compile(r"^[a-z0-9_]+_test$")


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
        pytest.fail(f"refusing to use database {url.database!r}: test databases must end in _test")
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
