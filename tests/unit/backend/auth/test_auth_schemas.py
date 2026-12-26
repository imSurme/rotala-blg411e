"""Request and response bodies of register and login (WBS-2.2; FR-09, FR-10, NFR-08, NFR-12)."""

from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

from app.schemas.auth import (
    AccountDeletionRequest,
    LoginRequest,
    PasswordChangeRequest,
    RegisterRequest,
    TokenResponse,
)

EMAIL = "elena@example.com"
PASSWORD = "correct horse battery"  # noqa: S105 - test credential


def error_of(exc: pytest.ExceptionInfo[ValidationError]) -> tuple[str, tuple[str | int, ...]]:
    (error,) = exc.value.errors()
    return error["type"], error["loc"]


@pytest.mark.parametrize(("field", "value"), [("role", "admin"), ("nickname", "mal")])
def test_register_rejects_unknown_fields(field: str, value: str) -> None:
    with pytest.raises(ValidationError) as exc:
        RegisterRequest.model_validate({"email": EMAIL, "password": PASSWORD, field: value})

    assert error_of(exc) == ("extra_forbidden", (field,))


def test_email_is_stripped_and_lower_cased() -> None:
    assert RegisterRequest(email="  Elena@Example.COM ", password=PASSWORD).email == EMAIL


@pytest.mark.parametrize(
    "email",
    [
        "elena.example.com",  # no @
        "elena@home@example.com",  # two @
        "elena@example",  # no dot in the domain
        "elena @example.com",  # whitespace inside
        "@example.com",  # nothing before the @
        "elena@",  # no domain
        "",
        "élena@example.com",  # not ASCII
        "elena@exämple.com",
        "elena\x00@example.com",  # control character
        "a" * 243 + "@example.com",  # 255 characters
    ],
)
def test_invalid_emails(email: str) -> None:
    with pytest.raises(ValidationError) as exc:
        RegisterRequest(email=email, password=PASSWORD)

    assert error_of(exc) == ("email_invalid", ("email",))


@pytest.mark.parametrize("length", [253, 254])
def test_email_of_at_most_254_characters_is_accepted(length: int) -> None:
    email = "a" * (length - len("@example.com")) + "@example.com"

    assert RegisterRequest(email=email, password=PASSWORD).email == email


@pytest.mark.parametrize(
    ("password", "error_type"),
    [
        ("tqzvtqz", "string_too_short"),
        ("tqzv" * 32 + "t", "string_too_long"),
        ("password123", "password_too_common"),
        ("PASSWORD123", "password_too_common"),
    ],
)
def test_register_password_rules(password: str, error_type: str) -> None:
    with pytest.raises(ValidationError) as exc:
        RegisterRequest(email=EMAIL, password=password)

    assert error_of(exc) == (error_type, ("password",))


@pytest.mark.parametrize(
    ("password", "message"),
    [
        ("tqzvtqz", "This password is too short: use at least 8 characters"),
        ("", "This password is too short: use at least 8 characters"),
        ("tqzv" * 32 + "t", "This password is too long: use at most 128 characters"),
    ],
)
def test_register_password_length_has_a_readable_message(password: str, message: str) -> None:
    # The register page shows the API's message as it is (Q-57 b), so not Pydantic's own text.
    with pytest.raises(ValidationError) as exc:
        RegisterRequest(email=EMAIL, password=password)

    (error,) = exc.value.errors()
    assert error["msg"] == message


@pytest.mark.parametrize("password", ["ğüşıöçĞÜ", "ğ" * 128])
def test_register_password_length_counts_characters_not_bytes(password: str) -> None:
    assert RegisterRequest(email=EMAIL, password=password).password == password


def test_seven_non_ascii_characters_are_too_short_although_they_are_14_bytes() -> None:
    with pytest.raises(ValidationError) as exc:
        RegisterRequest(email=EMAIL, password="ğ" * 7)

    assert error_of(exc) == ("string_too_short", ("password",))


def test_register_password_lengths_stay_in_the_openapi_schema() -> None:
    password = RegisterRequest.model_json_schema()["properties"]["password"]

    assert (password["minLength"], password["maxLength"]) == (8, 128)


def test_register_password_is_kept_as_typed() -> None:
    assert RegisterRequest(email=EMAIL, password=f" {PASSWORD} ").password == f" {PASSWORD} "


def test_login_rejects_unknown_fields() -> None:
    with pytest.raises(ValidationError) as exc:
        LoginRequest.model_validate({"email": EMAIL, "password": PASSWORD, "role": "admin"})

    assert error_of(exc) == ("extra_forbidden", ("role",))


def test_login_does_not_check_the_password_rules() -> None:
    # A wrong value gets the same 401 as a wrong password, not a 422 (FR-12).
    request = LoginRequest(email="no-at-sign", password="short")  # noqa: S106 - test value
    assert len(request.password) == 5


@pytest.mark.parametrize(
    ("body", "error"),
    [
        ({"email": "", "password": PASSWORD}, ("string_too_short", ("email",))),
        ({"email": EMAIL, "password": ""}, ("string_too_short", ("password",))),
        ({"email": "a" * 255, "password": PASSWORD}, ("string_too_long", ("email",))),
        ({"email": EMAIL, "password": "p" * 129}, ("string_too_long", ("password",))),
    ],
)
def test_login_limits(body: dict[str, str], error: tuple[str, tuple[str]]) -> None:
    with pytest.raises(ValidationError) as exc:
        LoginRequest.model_validate(body)

    assert error_of(exc) == error


@pytest.mark.parametrize(
    ("email", "password"),
    [(1, 8), (2, 8), (253, 8), (254, 8), (17, 1), (17, 2), (17, 127), (17, 128)],
)
def test_login_accepts_lengths_next_to_its_limits(email: int, password: int) -> None:
    # The limits themselves are in the test above: 0 and 255 or 129 characters are refused.
    request = LoginRequest(email="a" * email, password="p" * password)

    assert (len(request.email), len(request.password)) == (email, password)


@pytest.mark.parametrize(
    ("body", "error"),
    [
        ({"password": PASSWORD}, ("missing", ("email",))),
        ({"email": EMAIL}, ("missing", ("password",))),
        ({"email": 1, "password": PASSWORD}, ("string_type", ("email",))),
        ({"email": EMAIL, "password": None}, ("string_type", ("password",))),
    ],
)
def test_login_needs_both_values_as_text(body: dict[str, Any], error: tuple[str, Any]) -> None:
    with pytest.raises(ValidationError) as exc:
        LoginRequest.model_validate(body)

    assert error_of(exc) == error


@pytest.mark.parametrize(
    ("schema", "field", "others"),
    [
        (AccountDeletionRequest, "password", {}),
        (PasswordChangeRequest, "current_password", {"new_password": PASSWORD}),
    ],
)
def test_a_deletion_and_a_password_change_need_the_current_password(
    schema: type[BaseModel], field: str, others: dict[str, str]
) -> None:
    """FR-17, FR-76: a missing password is refused, and so is one that no account can have."""
    for body, problem in (
        (others, "missing"),
        ({**others, field: ""}, "string_too_short"),
        ({**others, field: "x" * 129}, "string_too_long"),
        ({**others, field: None}, "string_type"),
    ):
        with pytest.raises(ValidationError) as exc:
            schema.model_validate(body)

        assert error_of(exc) == (problem, (field,))


@pytest.mark.parametrize("length", [1, 2, 127, 128])
def test_a_current_password_of_1_to_128_characters_is_accepted(length: int) -> None:
    # FR-17, FR-76. The test above refuses 0 and 129 characters.
    password = "p" * length

    deletion = AccountDeletionRequest(password=password)
    change = PasswordChangeRequest(current_password=password, new_password=PASSWORD)

    assert deletion.password == change.current_password == password


def test_token_response_shape() -> None:
    response = TokenResponse(access_token="x.y.z", expires_in=3600)  # noqa: S106 - test value

    assert response.model_dump() == {
        "access_token": "x.y.z",
        "token_type": "bearer",
        "expires_in": 3600,
    }
