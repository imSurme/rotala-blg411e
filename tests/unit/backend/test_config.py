"""AC3: settings come from the environment or .env; database URLs are normalized."""

from decimal import Decimal
from pathlib import Path

import pytest

from app.core.config import Settings, get_settings, normalize_database_url

PSYCOPG_URL = "postgresql+psycopg://user:pw@host:5432/rotala"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("postgres://user:pw@host:5432/rotala", PSYCOPG_URL),  # Render/Heroku style
        ("postgresql://user:pw@host:5432/rotala", PSYCOPG_URL),  # Neon style
        (PSYCOPG_URL, PSYCOPG_URL),  # already explicit
        (
            "postgresql://user:pw@ep-x.neon.tech/rotala?sslmode=require",
            "postgresql+psycopg://user:pw@ep-x.neon.tech/rotala?sslmode=require",
        ),
        ("sqlite:///local.db", "sqlite:///local.db"),  # other schemes are left alone
    ],
)
def test_normalize_database_url(raw: str, expected: str) -> None:
    assert normalize_database_url(raw) == expected


def test_settings_read_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgres://user:pw@host:5432/rotala")
    monkeypatch.setenv("CORS_ORIGINS", "https://rotala.onrender.com, http://localhost:5173")
    monkeypatch.setenv("ENVIRONMENT", "staging")
    monkeypatch.setenv("JWT_SECRET_KEY", "s" * 32)  # required outside local and test (WBS-2.2)

    settings = Settings(_env_file=None)

    assert settings.database_url == PSYCOPG_URL
    assert settings.cors_origins == ["https://rotala.onrender.com", "http://localhost:5173"]
    assert settings.environment == "staging"


def test_empty_cors_origins_means_no_cross_origin_access(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ORIGINS", "")

    assert Settings(_env_file=None).cors_origins == []


def test_defaults_point_to_local_docker_database(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("DATABASE_URL", "CORS_ORIGINS", "ENVIRONMENT"):
        monkeypatch.delenv(name, raising=False)

    settings = Settings(_env_file=None)

    assert settings.database_url == "postgresql+psycopg://rotala:rotala@localhost:5432/rotala"
    assert settings.cors_origins == ["http://localhost:5173"]
    assert settings.environment == "local"


def test_env_file_is_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text("DATABASE_URL=postgresql://a:b@db.example:5432/rotala\n", encoding="utf-8")

    settings = Settings(_env_file=env_file)

    assert settings.database_url == "postgresql+psycopg://a:b@db.example:5432/rotala"


def test_client_ip_header_is_empty_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    # Locally and in tests the address the server sees is the client's (NFR-11, Q-50).
    monkeypatch.delenv("CLIENT_IP_HEADER", raising=False)

    assert Settings(_env_file=None).client_ip_header == ""


def test_client_ip_header_is_read_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLIENT_IP_HEADER", " CF-Connecting-IP ")

    assert Settings(_env_file=None).client_ip_header == "CF-Connecting-IP"


@pytest.mark.parametrize(
    "name", ["X-Forwarded-For", "x-forwarded-for", " X-FORWARDED-FOR ", "\tX-Forwarded-for\n"]
)
def test_x_forwarded_for_is_refused_as_the_client_ip_header(
    monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    # Render appends to X-Forwarded-For, so its first entry is whatever the caller sent; the API
    # must never read it (NFR-11, Q-50). Header names are not case-sensitive. Found by ChatGPT in
    # the review of #48.
    monkeypatch.setenv("CLIENT_IP_HEADER", name)

    with pytest.raises(ValueError, match="CLIENT_IP_HEADER must not be X-Forwarded-For"):
        Settings(_env_file=None)


def test_a_header_that_only_contains_the_name_is_allowed(monkeypatch: pytest.MonkeyPatch) -> None:
    # Only the exact name is refused, not every name that mentions it.
    monkeypatch.setenv("CLIENT_IP_HEADER", "X-Original-Forwarded-For")

    assert Settings(_env_file=None).client_ip_header == "X-Original-Forwarded-For"


def test_invalid_environment_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "prod")

    with pytest.raises(ValueError, match="environment"):
        Settings(_env_file=None)


@pytest.mark.usefixtures("fresh_caches")
def test_get_settings_is_cached() -> None:
    assert get_settings() is get_settings()


def test_eur_try_rate_is_decimal_and_positive(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("EUR_TRY_RATE", raising=False)
    default_settings = Settings(_env_file=None)
    assert default_settings.eur_try_rate == Decimal("38.00")
    assert isinstance(default_settings.eur_try_rate, Decimal)

    monkeypatch.setenv("EUR_TRY_RATE", "42.75")
    overridden = Settings(_env_file=None)
    assert overridden.eur_try_rate == Decimal("42.75")
    assert isinstance(overridden.eur_try_rate, Decimal)

    monkeypatch.setenv("EUR_TRY_RATE", "0")
    with pytest.raises(ValueError, match="eur_try_rate"):
        Settings(_env_file=None)


@pytest.mark.parametrize("value", ["", "   "])
def test_an_empty_google_routes_key_turns_transit_off(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    # As in a copied .env.example (`GOOGLE_ROUTES_API_KEY=`): no key, no transit suggestions.
    monkeypatch.setenv("GOOGLE_ROUTES_API_KEY", value)

    assert Settings(_env_file=None).google_routes_api_key is None


def test_the_google_routes_key_stays_out_of_the_settings_repr(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GOOGLE_ROUTES_API_KEY", "not-a-real-key")

    settings = Settings(_env_file=None)

    assert settings.google_routes_api_key is not None
    assert settings.google_routes_api_key.get_secret_value() == "not-a-real-key"
    assert "not-a-real-key" not in repr(settings)
