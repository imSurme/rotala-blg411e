"""WBS-2.1 (#7): the database built by the migrations matches the ORM models.

Migration 0002 holds frozen SQL, so a model changed without a new migration (or the other way
round) would go unnoticed. Alembic compares the migrated database with app.models; any difference
fails this test.
"""

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import Engine

import app.models  # noqa: F401  (registers every model)
from app.db.base import Base

pytestmark = pytest.mark.integration


def _include(
    obj: object, name: str | None, type_: str, reflected: bool, compare_to: object
) -> bool:
    # PostGIS's own table is not part of our schema.
    return not (type_ == "table" and name == "spatial_ref_sys")


def test_migrated_database_matches_the_models(engine: Engine) -> None:
    with engine.connect() as connection:
        context = MigrationContext.configure(
            connection,
            opts={"compare_type": True, "compare_server_default": True, "include_object": _include},
        )
        differences = compare_metadata(context, Base.metadata)
    assert differences == []


def test_alembic_check_finds_nothing_to_migrate(alembic_cfg: Config) -> None:
    """The same comparison through backend/migrations/env.py, as `alembic check` runs it."""
    command.check(alembic_cfg)
