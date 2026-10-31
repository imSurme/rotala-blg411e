"""AC5 (static part): the migration history is linear and renders without a database."""

import io
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

ALEMBIC_INI = Path(__file__).resolve().parents[3] / "backend" / "alembic.ini"


def test_migration_history_has_a_single_head() -> None:
    # Two heads mean two branches added migrations in parallel: rebase and re-chain before merging.
    heads = ScriptDirectory.from_config(Config(str(ALEMBIC_INI))).get_heads()

    assert len(heads) == 1, f"multiple Alembic heads: {heads}"


def test_offline_upgrade_enables_postgis() -> None:
    output = io.StringIO()
    config = Config(str(ALEMBIC_INI), output_buffer=output)
    config.set_main_option("sqlalchemy.url", "postgresql+psycopg://offline@localhost/offline")

    command.upgrade(config, "head", sql=True)

    assert "CREATE EXTENSION IF NOT EXISTS postgis" in output.getvalue()
