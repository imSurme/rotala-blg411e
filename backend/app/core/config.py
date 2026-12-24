"""Application settings, read from environment variables or a local `.env` file.

Every setting is documented in `.env.example` at the repository root.
"""

import logging
import secrets
from datetime import time
from decimal import Decimal
from functools import lru_cache
from typing import Annotated, Any, Literal, Self

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

logger = logging.getLogger(__name__)

_POSTGRES_PREFIXES = ("postgres://", "postgresql://")
_DEPLOYED = ("staging", "production")
MIN_JWT_SECRET_LENGTH = 32  # HS256 needs a key of at least 256 bits (RFC 7518 §3.2)
# Providers with an API key setting below; a model of any other provider would get no key.
_LLM_PROVIDERS = ("gemini", "groq")
# BR-12: the main model, one fallback and one last-resort model.
_MAX_ROUTE_MODELS = 3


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
    # Access-token signing key (WBS-2.2, NFR-10). Required in staging and production; locally a
    # random key is used when it is not set. Read it through `jwt_secret`.
    jwt_secret_key: SecretStr | None = None
    # Request header that holds the client address behind a proxy, for login throttling (NFR-11,
    # Q-50). Empty: the address the server sees, as locally. X-Forwarded-For is refused at startup.
    client_ip_header: str = ""
    # LLM providers (WBS-4.3): Gemini first, Groq as fallback. SecretStr keeps them out of logs.
    gemini_api_key: SecretStr | None = None
    groq_api_key: SecretStr | None = None
    # Route generation and repair chain (WBS-4.3, #27, BR-12): LiteLLM model names in fallback
    # order, comma-separated, each starting with "gemini/" or "groq/". Empty or not set: the
    # measured chain `ROUTE_MODELS` in app/llm/client.py. Commas without names, another
    # provider, a malformed name, a repeated model or more than three models stop the app at
    # startup.
    llm_route_models: Annotated[tuple[str, ...] | None, NoDecode] = None
    # Edit/assistant chain (CR-16, BR-12): LiteLLM model names in fallback order, same format
    # as `LLM_ROUTE_MODELS`. Empty or not set: `EDIT_MODELS` in app/llm/client.py.
    llm_edit_models: Annotated[tuple[str, ...] | None, NoDecode] = None
    # Live Istanbul daily weather forecasts for the route assistant, from Open-Meteo or, if it does
    # not answer, MET Norway (CR-16, CR-22; no key).
    weather_enabled: bool = True
    # OpenRouteService (WBS-5.1). Without a key, travel times are straight-line estimates.
    ors_api_key: SecretStr | None = None
    # api.openrouteservice.org is retired (EI-03); the paths stay /v2/matrix/<profile>.
    ors_base_url: str = "https://api.heigit.org/openrouteservice"
    # Sources x destinations per matrix request; larger requests are split (Q-26).
    ors_matrix_max_elements: int = Field(default=3500, gt=0)
    # Seconds ORS may stay silent (connect or each read) before we give up (NFR-01, #25).
    ors_timeout_seconds: float = Field(default=5.0, gt=0)
    # Google Routes (FR-69, R17 #177): information-only transit suggestions per leg.
    # Without a key the feature is off and the page says transit information is not available.
    google_routes_api_key: SecretStr | None = None
    # EUR/TRY exchange rate for converting EUR entry fees into TRY (BR-01, NFR-28,
    # DatabaseSchema.md §3.1).
    eur_try_rate: Decimal = Field(default=Decimal("38.00"), gt=0)
    # Museum card prices (FR-70, #176). Off by default; on for staging and the demo.
    admission_pricing_enabled: bool = False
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
    # Daily load limit per pace in minutes of visits and travel (BR-11, Q-18; FR-36).
    daily_load_minutes_relaxed: int = Field(default=300, gt=0)
    daily_load_minutes_normal: int = Field(default=420, gt=0)
    daily_load_minutes_intensive: int = Field(default=480, gt=0)
    # Day plan times (BR-11, Q-18 to Q-21; review of #51): HH:MM, Istanbul time. A meal starts
    # between its earliest and latest start; a lunch at its latest start ends by dinner's earliest
    # start, and a dinner at its latest start ends inside the day window.
    day_window_start: time = time(9, 0)
    day_window_end: time = time(22, 0)
    lunch_earliest_start: time = time(12, 0)
    lunch_latest_start: time = time(14, 0)
    dinner_earliest_start: time = time(18, 0)
    dinner_latest_start: time = time(20, 0)
    meal_minutes: int = Field(default=60, gt=0)
    # Longest walk of a leg in minutes; a traveler can only lower it (FR-33, BR-13).
    walking_limit_minutes: int = Field(default=20, gt=0, le=20)
    # Extra minutes counted for every car ride, for getting in and out (BR-11, CR-08, #166).
    # 0 by default; 10 on staging and for the demo.
    car_ride_extra_minutes: int = Field(default=0, ge=0)
    # Straight-line fallback (BR-11, Q-22; FR-32): the straight-line distance times the detour
    # factor, at these speeds in km/h. Infinite values are refused: they overflow or give legs of
    # 0 minutes (review of #94).
    straight_line_detour: float = Field(default=1.3, ge=1, allow_inf_nan=False)
    straight_line_walking_kmh: float = Field(default=5.0, gt=0, allow_inf_nan=False)
    straight_line_driving_kmh: float = Field(default=25.0, gt=0, allow_inf_nan=False)
    # Route generations per traveler and Istanbul calendar day (FR-29, Q-30; WBS-4.4).
    route_generations_per_day: int = Field(default=5, gt=0)
    # Text edits and assistant messages per traveler and Istanbul calendar day (FR-29, CR-16).
    text_edits_per_day: int = Field(default=50, gt=0)
    # Translations of a route's explanations per traveler and Istanbul calendar day (FR-29, CR-26).
    translations_per_day: int = Field(default=30, gt=0)

    @field_validator("database_url")
    @classmethod
    def _use_psycopg_driver(cls, value: str) -> str:
        return normalize_database_url(value)

    @field_validator("ors_api_key", "google_routes_api_key", mode="before")
    @classmethod
    def _empty_key_is_no_key(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @field_validator("jwt_secret_key", mode="before")
    @classmethod
    def _empty_jwt_secret_is_unset(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("llm_route_models", "llm_edit_models", mode="before")
    @classmethod
    def _split_route_models(cls, value: object) -> object:
        if not isinstance(value, str):
            return value
        if not value.strip():
            return None  # as in a copied .env.example: the default chain
        return tuple(name.strip() for name in value.split(",") if name.strip())

    @field_validator("llm_route_models", "llm_edit_models")
    @classmethod
    def _check_route_models(
        cls, value: tuple[str, ...] | None, info: Any
    ) -> tuple[str, ...] | None:
        """Implements FR-26 (#27), CR-16 and BR-12: one to three different models, each with an API
        key setting and a well-formed name (nested names such as `groq/openai/gpt-oss-120b`).
        """
        env_name = (info.field_name or "llm_route_models").upper()
        if value is None:
            return None
        if not value:
            raise ValueError(f"{env_name} has commas but no model names")
        for name in value:
            provider, _, model = name.partition("/")
            if provider not in _LLM_PROVIDERS or not model:
                raise ValueError(f"{env_name}: {name!r} must start with 'gemini/' or 'groq/'")
            if "" in model.split("/") or any(c.isspace() or not c.isprintable() for c in name):
                raise ValueError(
                    f"{env_name}: {name!r} has a space, a control character or an empty part"
                )
        if len(set(value)) < len(value):
            raise ValueError(f"{env_name} names a model more than once")
        if len(value) > _MAX_ROUTE_MODELS:
            raise ValueError(
                f"{env_name} has more than {_MAX_ROUTE_MODELS} models "
                "(BR-12: main, fallback and last resort)"
            )
        return value

    @field_validator("client_ip_header")
    @classmethod
    def _check_header_name(cls, value: str) -> str:
        """Implements NFR-11 (Q-50): the client address never comes from `X-Forwarded-For`.

        Render appends to that header, so its first entry is whatever the caller sent. Header
        names are not case-sensitive, so every spelling is refused when the app starts.
        """
        name = value.strip()
        if name.lower() == "x-forwarded-for":
            raise ValueError(
                "CLIENT_IP_HEADER must not be X-Forwarded-For: its first entry is set by the caller"
            )
        return name

    @field_validator(
        "day_window_start",
        "day_window_end",
        "lunch_earliest_start",
        "lunch_latest_start",
        "dinner_earliest_start",
        "dinner_latest_start",
    )
    @classmethod
    def _whole_minute(cls, value: time) -> time:
        if value.second or value.microsecond or value.tzinfo is not None:
            raise ValueError("a day plan time is a whole minute, HH:MM, without a time zone")
        return value

    @model_validator(mode="after")
    def _check_day_plan_times(self) -> Self:
        """The day plan times of BR-11 fit together, so a timeline can be built from them.

        Checked in minutes after midnight, so any meal length gives a validation error, never an
        overflow (review of #51).
        """

        def minute(value: time) -> int:
            return value.hour * 60 + value.minute

        start, end = minute(self.day_window_start), minute(self.day_window_end)
        lunch = minute(self.lunch_earliest_start), minute(self.lunch_latest_start)
        dinner = minute(self.dinner_earliest_start), minute(self.dinner_latest_start)
        if start >= end:
            raise ValueError("the day window must end after it starts")
        if not (start <= lunch[0] <= lunch[1]):
            raise ValueError("lunch must start in the day window, earliest before latest")
        if not (
            lunch[1] + self.meal_minutes <= dinner[0] <= dinner[1]
            and dinner[1] + self.meal_minutes <= end
        ):
            raise ValueError(
                "dinner must start after a lunch at its latest start has ended, earliest before "
                "latest, and end in the day window"
            )
        return self

    @model_validator(mode="after")
    def _check_jwt_secret(self) -> Self:
        """Implements NFR-10: the token secret comes only from the environment."""
        if self.jwt_secret_key is None:
            if self.environment in _DEPLOYED:
                raise ValueError(f"JWT_SECRET_KEY must be set when ENVIRONMENT={self.environment}")
            logger.warning(
                "JWT_SECRET_KEY is not set; using a random key, "
                "so tokens end when the process stops"
            )
            self.jwt_secret_key = SecretStr(secrets.token_urlsafe(48))
        elif len(self.jwt_secret_key.get_secret_value()) < MIN_JWT_SECRET_LENGTH:
            raise ValueError(
                f"JWT_SECRET_KEY must have at least {MIN_JWT_SECRET_LENGTH} characters"
            )
        return self

    @property
    def jwt_secret(self) -> str:
        """The token secret (always set once the settings are validated)."""
        if self.jwt_secret_key is None:  # pragma: no cover - the validator above always sets it
            raise RuntimeError("settings were not validated")
        return self.jwt_secret_key.get_secret_value()


class AdminSetupSettings(BaseSettings):
    """Read only by the administrator setup command (BR-08, `backend/manage.py`), never by the
    API, so the API process never holds an administrator password.
    """

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    admin_email: str | None = None
    admin_password: SecretStr | None = None

    @field_validator("admin_email", "admin_password", mode="before")
    @classmethod
    def _empty_is_unset(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value


@lru_cache
def get_settings() -> Settings:
    return Settings()
