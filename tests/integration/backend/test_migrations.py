"""AC5: migrations build an empty database and can be rolled back."""

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import URL

pytestmark = pytest.mark.integration

PLACES_WITHIN_ONE_KM = (
    "SELECT count(*) FROM places WHERE ST_DWithin(location,"
    " 'SRID=4326;POINT(28.9768 41.0055)'::geography, 1000)"
)


def _query(url: URL, sql: str) -> object:
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            return connection.execute(text(sql)).scalar()
    finally:
        engine.dispose()


def _postgis_installed(url: URL) -> bool:
    return _query(url, "SELECT count(*) FROM pg_extension WHERE extname = 'postgis'") == 1


def test_upgrade_head_enables_postgis(migrated_database_url: URL) -> None:
    assert _postgis_installed(migrated_database_url)
    assert str(_query(migrated_database_url, "SELECT postgis_lib_version()")).startswith("3.")


def test_migrations_are_reversible(
    migrated_database_url: URL, alembic_cfg: Config, engine: Engine
) -> None:
    head = ScriptDirectory.from_config(alembic_cfg).get_current_head()

    # An earlier test may have run a spatial query on a pooled connection of the shared engine.
    with engine.connect() as connection:
        connection.execute(text(PLACES_WITHIN_ONE_KM))

    try:
        command.downgrade(alembic_cfg, "base")
        assert not _postgis_installed(migrated_database_url)
        assert _query(migrated_database_url, "SELECT count(*) FROM alembic_version") == 0

        command.upgrade(alembic_cfg, "head")
        assert _postgis_installed(migrated_database_url)
        assert _query(migrated_database_url, "SELECT version_num FROM alembic_version") == head
    finally:
        # Recreating PostGIS gives it new internal IDs, and open connections cache the old ones.
        engine.dispose()

    # The tests that run after this one share the engine, and spatial queries must still work.
    with engine.connect() as connection:
        assert connection.execute(text(PLACES_WITHIN_ONE_KM)).scalar() == 0
