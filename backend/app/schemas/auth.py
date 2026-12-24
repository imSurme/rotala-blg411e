"""Request and response bodies of register, login and account deletion (WBS-2.2, contract in #22).

Unknown fields are rejected (FR-09, NFR-12). Registration checks the address rule and the
password rules (FR-10, NFR-08, NFR-09); login checks only types and lengths, so that every wrong
value gets the same 401 (FR-12).
"""

from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field
from pydantic_core import PydanticCustomError

from app.auth.emails import MAX_EMAIL_LENGTH, is_valid_email, normalize_email
from app.auth.passwords import MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH, password_problem

# The register page shows these messages as they are (Q-57 b). The types stay Pydantic's for the
# lengths, so clients that read the type see no change.
_PASSWORD_MESSAGES = {
    "string_too_short": (
        f"This password is too short: use at least {MIN_PASSWORD_LENGTH} characters"
    ),
    "string_too_long": f"This password is too long: use at most {MAX_PASSWORD_LENGTH} characters",
    "password_too_common": "This password is too common",
}


def _valid_email(value: str) -> str:
    email = normalize_email(value)
    if not is_valid_email(email):
        raise PydanticCustomError("email_invalid", "Enter a valid e-mail address")
    return email


def _password_rules(password: str) -> str:
    """The rules of a new password, with a readable message each. Implements NFR-08, NFR-09.

    The same rules as the setup command's (`password_problem`); the message never contains the
    password (NFR-07).
    """
    problem = password_problem(password)
    if problem is not None:
        raise PydanticCustomError(problem, _PASSWORD_MESSAGES[problem])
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
    AfterValidator(_password_rules),
    Field(
        description="8 to 128 characters, no composition rules, not a common password",
        json_schema_extra={"minLength": MIN_PASSWORD_LENGTH, "maxLength": MAX_PASSWORD_LENGTH},
        examples=["correct horse battery"],
    ),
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


class PasswordChangeRequest(BaseModel):
    """The current password and the new one, which follows the registration rules (CR-19)."""

    model_config = ConfigDict(extra="forbid")

    current_password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)
    new_password: NewPassword
