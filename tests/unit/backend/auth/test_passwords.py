"""Password hashing and password rules (WBS-2.2; NFR-07, NFR-08, NFR-09)."""

import pytest
from argon2 import PasswordHasher

from app.auth.passwords import (
    ARGON2_MEMORY_COST_KIB,
    ARGON2_PARALLELISM,
    ARGON2_TIME_COST,
    COMMON_PASSWORDS_FILE,
    MAX_PASSWORD_LENGTH,
    MIN_PASSWORD_LENGTH,
    common_passwords,
    hash_password,
    is_common_password,
    needs_rehash,
    password_problem,
    verify_password,
)

PASSWORD = "correct horse battery"  # noqa: S105 - test credential


def password_of(length: int) -> str:
    """A password of the given length that is not in the common-password list."""
    return ("tqzv" * 40)[:length]


def test_hash_is_argon2id() -> None:
    password_hash = hash_password(PASSWORD)

    assert password_hash.startswith("$argon2id$")
    assert verify_password(password_hash, PASSWORD)


def test_hash_uses_the_owasp_minimum_parameters() -> None:
    assert (ARGON2_MEMORY_COST_KIB, ARGON2_TIME_COST, ARGON2_PARALLELISM) == (19 * 1024, 2, 1)
    assert "$m=19456,t=2,p=1$" in hash_password(PASSWORD)


def test_same_password_gives_different_hashes() -> None:
    assert hash_password(PASSWORD) != hash_password(PASSWORD)  # random salt


def test_verify_rejects_a_wrong_password() -> None:
    assert not verify_password(hash_password(PASSWORD), "wrong password 123")


def test_verify_rejects_a_value_that_is_not_a_hash() -> None:
    assert not verify_password("not an argon2 hash", PASSWORD)


def test_hash_with_other_parameters_still_verifies_and_needs_rehash() -> None:
    old_hash = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=4).hash(PASSWORD)

    assert verify_password(old_hash, PASSWORD)
    assert needs_rehash(old_hash)
    assert not needs_rehash(hash_password(PASSWORD))


@pytest.mark.parametrize(
    ("length", "problem"),
    [(7, "string_too_short"), (8, None), (128, None), (129, "string_too_long")],
)
def test_length_boundaries(length: int, problem: str | None) -> None:
    assert (MIN_PASSWORD_LENGTH, MAX_PASSWORD_LENGTH) == (8, 128)
    assert password_problem(password_of(length)) == problem


def test_length_counts_characters_not_bytes() -> None:
    assert password_problem("ğ" * 128) is None  # 256 bytes in UTF-8
    assert password_problem("ğ" * 129) == "string_too_long"


def test_no_composition_rules() -> None:
    assert password_problem("plain lower case words") is None  # no digit, capital or symbol


def test_password_is_not_stripped() -> None:
    password_hash = hash_password(f" {PASSWORD} ")

    assert not verify_password(password_hash, PASSWORD)


def test_common_password_rejected() -> None:
    assert password_problem("password123") == "password_too_common"


def test_common_password_check_ignores_case() -> None:
    assert is_common_password("PassWord123")
    assert password_problem("PASSWORD123") == "password_too_common"


def test_common_list_has_3000_distinct_lower_case_entries_of_8_to_128_characters() -> None:
    # The filter rule of common_passwords.NOTICE (ASVS 5.0 6.2.4: entries that meet the policy).
    entries = COMMON_PASSWORDS_FILE.read_text(encoding="utf-8").splitlines()

    assert len(entries) == 3000
    assert len(set(entries)) == 3000
    assert all(entry == entry.lower() for entry in entries)
    assert all(MIN_PASSWORD_LENGTH <= len(entry) <= MAX_PASSWORD_LENGTH for entry in entries)


def test_common_list_contains_password123() -> None:
    assert "password123" in common_passwords()  # the example of @SC-01
