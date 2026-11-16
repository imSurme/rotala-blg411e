"""Request and response bodies of register, login and account deletion (WBS-2.2, contract in #22).

Unknown fields are rejected (FR-09, NFR-12). Registration checks the address rule and the
password rules (FR-10, NFR-08, NFR-09); login checks only types and lengths, so that every wrong
value gets the same 401 (FR-12).
"""

from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field
from pydantic_core import PydanticCustomError

from app.auth.emails import MAX_EMAIL_LENGTH, is_valid_email, normalize_email
from app.auth.passwords import MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH, is_common_password


def _valid_email(value: str) -> str:
    email = normalize_email(value)
    if not is_valid_email(email):
        raise PydanticCustomError("email_invalid", "Enter a valid e-mail address")
    return email


def _not_common(password: str) -> str:
    if is_common_password(password):
        raise PydanticCustomError("password_too_common", "This password is too common")
    return password


NewEmail = Annotated[
    str,
    AfterValidator(_valid_email),
    Field(
        description="Stored and compared in lower case; ASCII, at most 254 characters",
        json_schema_extra={"format": "email", "maxLength": MAX_EMAIL_LENGTH},
        examples=["elena@example.com"],
    ),
]
NewPassword = Annotated[
    str,
    Field(
        min_length=MIN_PASSWORD_LENGTH,
        max_length=MAX_PASSWORD_LENGTH,
        description="8 to 128 characters, no composition rules, not a common password",
        examples=["correct horse battery"],
    ),
    AfterValidator(_not_common),
]


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: NewEmail
    password: NewPassword


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=1, max_length=MAX_EMAIL_LENGTH, examples=["elena@example.com"])
    password: str = Field(
        min_length=1, max_length=MAX_PASSWORD_LENGTH, examples=["correct horse battery"]
    )


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105 - a token type, not a secret
    expires_in: int = Field(description="Seconds until the token expires (FR-11)", examples=[3600])


class AccountDeletionRequest(BaseModel):
    """The password that confirms the deletion of the caller's account (FR-17)."""

    model_config = ConfigDict(extra="forbid")

    password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)
