"""Shared fixtures for backend unit tests (no database needed)."""

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.db.session import get_engine, get_sessionmaker
from app.main import create_app

FRONTEND_ORIGIN = "http://localhost:5173"


@pytest.fixture
def settings() -> Settings:
    # _env_file=None: a developer's local .env must not change test results.
    return Settings(_env_file=None, cors_origins=[FRONTEND_ORIGIN])


@pytest.fixture
def app(settings: Settings) -> FastAPI:
    return create_app(settings)


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def fresh_caches() -> Iterator[None]:
    """Clear cached settings/engine before and after a test that changes the environment."""

    def clear() -> None:
        if get_engine.cache_info().currsize:
            get_engine().dispose()
        get_sessionmaker.cache_clear()
        get_engine.cache_clear()
        get_settings.cache_clear()

    clear()
    yield
    clear()
