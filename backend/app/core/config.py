"""Application settings, read from environment variables or a local `.env` file.

Every setting is documented in `.env.example` at the repository root.
"""

from decimal import Decimal
from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

_POSTGRES_PREFIXES = ("postgres://", "postgresql://")


def normalize_database_url(url: str) -> str:
    """Use the psycopg 3 driver for plain Postgres URLs (as given by Neon and Render)."""
    for prefix in _POSTGRES_PREFIXES:
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url.removeprefix(prefix)
    return url


# A lira amount from the environment: exact decimal, never negative (NFR-28).
Money = Annotated[Decimal, Field(ge=0, max_digits=10, decimal_places=2)]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Rotala API"
    environment: Literal["local", "test", "staging", "production"] = "local"
    # Local default matches docker-compose.yml; deployments set DATABASE_URL.
    database_url: str = "postgresql+psycopg://rotala:rotala@localhost:5432/rotala"
    # Comma-separated in the environment, e.g. CORS_ORIGINS=http://localhost:5173,https://x.app
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:5173"]
    # LLM providers (WBS-4.3): Gemini first, Groq as fallback. SecretStr keeps them out of logs.
    gemini_api_key: SecretStr | None = None
    groq_api_key: SecretStr | None = None
    # OpenRouteService (WBS-5.1). Without a key, travel times are straight-line estimates.
    ors_api_key: SecretStr | None = None
    # api.openrouteservice.org is retired (EI-03); the paths stay /v2/matrix/<profile>.
    ors_base_url: str = "https://api.heigit.org/openrouteservice"
    # Sources x destinations per matrix request; larger requests are split (Q-26).
    ors_matrix_max_elements: int = Field(default=3500, gt=0)
    # Day plan amounts per person in lira (BR-11, decided by the PO on 6 Nov, Q-17): settings, so
    # they can change before the demo without a release.
    lunch_try_economy: Money = Decimal("350.00")
    dinner_try_economy: Money = Decimal("500.00")
    transport_try_economy: Money = Decimal("200.00")
    lunch_try_mid_range: Money = Decimal("800.00")
    dinner_try_mid_range: Money = Decimal("1200.00")
    transport_try_mid_range: Money = Decimal("500.00")
    lunch_try_high: Money = Decimal("1800.00")
    dinner_try_high: Money = Decimal("3000.00")
    transport_try_high: Money = Decimal("1000.00")

    @field_validator("database_url")
    @classmethod
    def _use_psycopg_driver(cls, value: str) -> str:
        return normalize_database_url(value)

    @field_validator("ors_api_key", mode="before")
    @classmethod
    def _empty_key_is_no_key(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
