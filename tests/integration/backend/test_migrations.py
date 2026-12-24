"""AC5: migrations build an empty database and can be rolled back."""

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import URL
from sqlalchemy.exc import DBAPIError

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
        connection.execute(text(PLACES_WITHIN_ONE_KM))


def test_0005_keeps_existing_users_valid(
    migrated_database_url: URL, alembic_cfg: Config, engine: Engine
) -> None:
    """FR-29 (#92): users that exist before 0005 get no usage day and zero counts.

    The migration only adds columns, so the previous release keeps working while the new one
    starts (CONTRIBUTING §6).
    """
    email = "before-0005@example.com"
    try:
        command.downgrade(alembic_cfg, "0004")
        with engine.begin() as connection:
            connection.execute(
                text("INSERT INTO users (email, password_hash) VALUES (:e, 'h')"), {"e": email}
            )
        command.upgrade(alembic_cfg, "head")

        with engine.connect() as connection:
            usage = connection.execute(
                text("SELECT usage_day, generations, text_edits FROM users WHERE email = :e"),
                {"e": email},
            ).one()
        assert tuple(usage) == (None, 0, 0)
    finally:
        command.upgrade(alembic_cfg, "head")
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM users WHERE email = :e"), {"e": email})


def test_0006_preserves_legacy_routes_and_refuses_to_drop_snapshots(
    alembic_cfg: Config, engine: Engine
) -> None:
    email = "before-0006@example.test"
    try:
        command.downgrade(alembic_cfg, "0005")
        with engine.begin() as connection:
            user_id = connection.scalar(
                text("INSERT INTO users (email, password_hash) VALUES (:email, 'h') RETURNING id"),
                {"email": email},
            )
            route_id = connection.scalar(
                text(
                    "INSERT INTO routes (user_id, day_count, start_date, budget_try,"
                    " budget_level, pace)"
                    " VALUES (:user_id, 1, '2026-12-20', 3000, 'economy', 'relaxed') RETURNING id"
                ),
                {"user_id": user_id},
            )
        command.upgrade(alembic_cfg, "head")
        with engine.begin() as connection:
            assert connection.scalar(
                text("SELECT admission_pricing IS NULL FROM routes WHERE id = :id"),
                {"id": route_id},
            )
            connection.execute(
                text("UPDATE routes SET admission_pricing = '{\"version\": 1}' WHERE id = :id"),
                {"id": route_id},
            )
        with pytest.raises(DBAPIError, match="populated admission pricing snapshots"):
            command.downgrade(alembic_cfg, "0005")
        with engine.connect() as connection:
            assert connection.scalar(
                text("SELECT admission_pricing FROM routes WHERE id = :id"), {"id": route_id}
            ) == {"version": 1}
    finally:
        command.upgrade(alembic_cfg, "head")
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM users WHERE email = :e"), {"e": email})


@pytest.mark.parametrize("value", ["null", "42", "[]", '"snapshot"'])
def test_0006_admission_pricing_requires_a_json_object(db_session, make_user, make_route, value):
    route = make_route(make_user("admission-object@example.test"))
    with pytest.raises(DBAPIError, match="admission_pricing_object"), db_session.begin_nested():
        db_session.execute(
            text("UPDATE routes SET admission_pricing = CAST(:value AS jsonb) WHERE id = :id"),
            {"value": value, "id": route.id},
        )


def test_there_is_one_migration_head(alembic_cfg: Config) -> None:
    assert len(ScriptDirectory.from_config(alembic_cfg).get_heads()) == 1


def test_0008_keeps_routes_and_can_be_rolled_back(alembic_cfg: Config, engine: Engine) -> None:
    """CR-16 (#229): the kept plan of the last assistant edit is only an extra, so a rollback drops
    it and keeps the route (CONTRIBUTING §6)."""
    email = "before-0008@example.test"
    column = text(
        "SELECT count(*) FROM information_schema.columns"
        " WHERE table_name = 'routes' AND column_name = 'undo_snapshot'"
    )
    try:
        command.downgrade(alembic_cfg, "0007")
        with engine.begin() as connection:
            assert connection.scalar(column) == 0
            user_id = connection.scalar(
                text("INSERT INTO users (email, password_hash) VALUES (:email, 'h') RETURNING id"),
                {"email": email},
            )
            route_id = connection.scalar(
                text(
                    "INSERT INTO routes (user_id, day_count, start_date, budget_try,"
                    " budget_level, pace)"
                    " VALUES (:user_id, 1, '2026-12-20', 3000, 'economy', 'relaxed') RETURNING id"
                ),
                {"user_id": user_id},
            )
        command.upgrade(alembic_cfg, "head")
        with engine.begin() as connection:
            assert connection.scalar(
                text("SELECT undo_snapshot IS NULL FROM routes WHERE id = :id"), {"id": route_id}
            )
            connection.execute(
                text("UPDATE routes SET undo_snapshot = '{\"version\": 2}' WHERE id = :id"),
                {"id": route_id},
            )
        command.downgrade(alembic_cfg, "0007")
        with engine.connect() as connection:
            assert connection.scalar(column) == 0
            assert (
                connection.scalar(
                    text("SELECT budget_try FROM routes WHERE id = :id"), {"id": route_id}
                )
                == 3000
            )
    finally:
        command.upgrade(alembic_cfg, "head")
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM users WHERE email = :e"), {"e": email})


@pytest.mark.parametrize("value", ["null", "42", "[]", '"snapshot"'])
def test_0008_undo_snapshot_requires_a_json_object(db_session, make_user, make_route, value):
    route = make_route(make_user("undo-object@example.test"))
    with pytest.raises(DBAPIError, match="undo_snapshot_object"), db_session.begin_nested():
        db_session.execute(
            text("UPDATE routes SET undo_snapshot = CAST(:value AS jsonb) WHERE id = :id"),
            {"value": value, "id": route.id},
        )


def test_0014_can_be_taken_back_after_a_translation_was_logged(
    migrated_database_url: URL, alembic_cfg: Config, engine: Engine
) -> None:
    """CR-26: the older rule of `llm_calls.purpose` does not know `translate`, so the downgrade
    deletes those rows; the other calls stay."""
    model = "before-0014"
    insert = "INSERT INTO llm_calls (purpose, provider, model, outcome) VALUES (:p, 'x', :m, 'ok')"
    try:
        with engine.begin() as connection:
            for purpose in ("translate", "generate"):
                connection.execute(text(insert), {"p": purpose, "m": model})

        command.downgrade(alembic_cfg, "0013")

        kept = f"SELECT string_agg(purpose, ',') FROM llm_calls WHERE model = '{model}'"  # noqa: S608
        assert _query(migrated_database_url, kept) == "generate"
    finally:
        command.upgrade(alembic_cfg, "head")
        engine.dispose()
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM llm_calls WHERE model = :m"), {"m": model})
