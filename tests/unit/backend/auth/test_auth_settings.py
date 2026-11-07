"""The token secret comes from the environment (WBS-2.2; NFR-10, NFR-13)."""

import logging

import pytest

from app.core.config import Settings

LONG_ENOUGH = "k" * 32


@pytest.fixture(autouse=True)
def no_secret_in_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    monkeypatch.delenv("ENVIRONMENT", raising=False)


@pytest.mark.parametrize("environment", ["staging", "production"])
def test_deployments_without_secret_fail(environment: str) -> None:
    with pytest.raises(ValueError, match="JWT_SECRET_KEY"):
        Settings(_env_file=None, environment=environment)


@pytest.mark.parametrize("environment", ["local", "test", "staging", "production"])
def test_secret_shorter_than_32_characters_fails(environment: str) -> None:
    with pytest.raises(ValueError, match="32"):
        Settings(_env_file=None, environment=environment, jwt_secret_key="k" * 31)


def test_secret_of_32_characters_is_accepted() -> None:
    settings = Settings(_env_file=None, environment="production", jwt_secret_key=LONG_ENOUGH)

    assert settings.jwt_secret == LONG_ENOUGH


def test_secret_read_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET_KEY", LONG_ENOUGH)

    assert Settings(_env_file=None).jwt_secret == LONG_ENOUGH


@pytest.mark.parametrize("environment", ["local", "test"])
def test_local_without_secret_uses_random_key_and_warns(
    environment: str, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING, logger="app.core.config"):
        first = Settings(_env_file=None, environment=environment)
        second = Settings(_env_file=None, environment=environment)

    assert len(first.jwt_secret) >= 32
    assert first.jwt_secret != second.jwt_secret
    assert "JWT_SECRET_KEY" in caplog.text


def test_empty_secret_counts_as_not_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET_KEY", "  ")

    assert len(Settings(_env_file=None).jwt_secret) >= 32
    with pytest.raises(ValueError, match="JWT_SECRET_KEY"):
        Settings(_env_file=None, environment="production")


def test_secret_not_in_repr() -> None:
    settings = Settings(_env_file=None, jwt_secret_key=LONG_ENOUGH)

    assert LONG_ENOUGH not in repr(settings)
    assert LONG_ENOUGH not in str(settings.model_dump())
