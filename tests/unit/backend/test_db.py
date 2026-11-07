"""Database plumbing that works without a running database."""

import pytest
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.session import get_db, get_engine

LOCAL_URL = "postgresql+psycopg://rotala:rotala@localhost:5432/rotala"


@pytest.mark.usefixtures("fresh_caches")
def test_engine_uses_configured_url_and_psycopg(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://rotala:rotala@localhost:5432/rotala")

    engine = get_engine()

    assert engine.url.render_as_string(hide_password=False) == LOCAL_URL
    assert engine.dialect.driver == "psycopg"
    assert engine.pool._pre_ping is True  # Neon drops idle connections


@pytest.mark.usefixtures("fresh_caches")
def test_engine_keeps_parameters_out_of_error_messages(monkeypatch: pytest.MonkeyPatch) -> None:
    # An IntegrityError on users would otherwise log the e-mail address and the hash (NFR-07).
    monkeypatch.setenv("DATABASE_URL", LOCAL_URL)

    assert get_engine().hide_parameters is True


@pytest.mark.usefixtures("fresh_caches")
def test_get_db_yields_a_session_and_closes_it(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", LOCAL_URL)

    dependency = get_db()
    session = next(dependency)

    assert isinstance(session, Session)
    dependency.close()  # FastAPI closes the dependency after the response


def test_metadata_uses_a_naming_convention() -> None:
    # Predictable constraint names keep Alembic migrations reviewable and reversible.
    convention = Base.metadata.naming_convention

    assert convention["pk"] == "pk_%(table_name)s"
    assert convention["fk"] == "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s"
