"""The account service on a real database (WBS-2.2; FR-10, FR-12)."""

from collections.abc import Callable
from typing import Any

import pytest
from argon2 import PasswordHasher
from sqlalchemy.orm import Session

from app.auth.service import authenticate, email_exists

pytestmark = pytest.mark.integration

EMAIL = "elena@example.com"
PASSWORD = "correct horse battery"  # noqa: S105 - test credential


@pytest.fixture
def count_verifications(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Count the Argon2 verifications; the list holds one number, read after the call."""
    calls = [0]
    verify = PasswordHasher.verify

    def counting_verify(self: PasswordHasher, password_hash: str, password: str) -> bool:
        calls[0] += 1
        return verify(self, password_hash, password)

    monkeypatch.setattr(PasswordHasher, "verify", counting_verify)
    return calls


@pytest.mark.parametrize(
    ("email", "password", "is_active", "logged_in"),
    [
        ("nobody@example.com", PASSWORD, True, False),  # no account
        ("no-at-sign", PASSWORD, True, False),  # cannot be an account
        (EMAIL, "wrong password 123", True, False),  # wrong password
        (EMAIL, PASSWORD, False, False),  # inactive account
        (EMAIL, PASSWORD, True, True),  # correct login, for comparison
    ],
    ids=["unknown-email", "invalid-email", "wrong-password", "inactive", "success"],
)
def test_every_login_costs_exactly_one_password_verification(
    db_session: Session,
    make_user: Callable[..., Any],
    count_verifications: list[int],
    email: str,
    password: str,
    is_active: bool,
    logged_in: bool,
) -> None:
    """FR-12: the answer time does not reveal whether the address has an account."""
    make_user(EMAIL, PASSWORD, is_active=is_active)

    user = authenticate(db_session, email, password)

    assert (user is not None) == logged_in
    assert count_verifications[0] == 1


def test_email_exists_ignores_case_and_surrounding_whitespace(
    db_session: Session, make_user: Callable[..., Any]
) -> None:
    """FR-10: a caller does not have to normalize the address first."""
    make_user(EMAIL)

    assert email_exists(db_session, "  Elena@Example.COM ")
    assert not email_exists(db_session, "nobody@example.com")
