"""AC2 against a real database: readiness and the request-scoped session."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.engine import URL
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.db.session import get_db, get_engine, get_sessionmaker
from app.main import create_app

pytestmark = pytest.mark.integration


@pytest.fixture
def settings_for(migrated_database_url: URL, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Point the app's own settings (and cached engine) at the test database."""
    monkeypatch.setenv("DATABASE_URL", migrated_database_url.render_as_string(hide_password=False))
    for cache in (get_sessionmaker, get_engine, get_settings):
        cache.cache_clear()
    yield
    get_engine().dispose()
    for cache in (get_sessionmaker, get_engine, get_settings):
        cache.cache_clear()


def test_readiness_ok_with_real_database(engine: Engine) -> None:
    app = create_app(Settings(_env_file=None))
    factory = sessionmaker(bind=engine)

    def test_session() -> Iterator[Session]:
        with factory() as session:
            yield session

    app.dependency_overrides[get_db] = test_session
    with TestClient(app) as client:
        response = client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


@pytest.mark.usefixtures("settings_for")
def test_get_db_session_talks_to_the_configured_database() -> None:
    dependency = get_db()
    session = next(dependency)
    try:
        assert session.execute(text("SELECT current_database()")).scalar_one().endswith("_test")
    finally:
        dependency.close()


@pytest.mark.usefixtures("settings_for")
def test_readiness_through_the_real_dependency() -> None:
    with TestClient(create_app(get_settings())) as client:
        response = client.get("/health/ready")

    assert response.status_code == 200
