"""Password hashing and the password rules.

Implements NFR-07 (Argon2id hashes only), NFR-08 (8 to 128 characters, no composition rules) and
NFR-09 (not one of the 3,000 most common passwords of 8 to 128 characters, compared without
case, Q-44; ASVS 5.0 6.2.4).
Passwords are hashed as typed: not stripped and not Unicode-normalized (Q-45).
"""

import secrets
from functools import cache
from pathlib import Path

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError

MIN_PASSWORD_LENGTH = 8  # NFR-08, OWASP ASVS 5.0 6.2.1
MAX_PASSWORD_LENGTH = 128  # NFR-08; ASVS 6.2.9 asks for at least 64

# OWASP Password Storage Cheat Sheet minimum for Argon2id. Small enough for Render's free tier;
# a stored hash with other parameters is replaced at the next login (needs_rehash).
ARGON2_TIME_COST = 2
ARGON2_MEMORY_COST_KIB = 19 * 1024
ARGON2_PARALLELISM = 1

# 3,000 distinct lower-case entries of 8 to 128 characters from SecLists
# xato-net-10-million-passwords-100000.txt (source, filter rule and licence in
# common_passwords.NOTICE).
COMMON_PASSWORDS_FILE = Path(__file__).with_name("common_passwords.txt")

_hasher = PasswordHasher(
    time_cost=ARGON2_TIME_COST,
    memory_cost=ARGON2_MEMORY_COST_KIB,
    parallelism=ARGON2_PARALLELISM,
    type=Type.ID,
)


def hash_password(password: str) -> str:
    """Return an Argon2id hash with a random salt. Implements NFR-07."""
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    """True if the password matches the hash; False for a wrong password or a broken hash."""
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    """True if the hash was made with other parameters than the current ones."""
    return _hasher.check_needs_rehash(password_hash)


@cache
def _dummy_hash() -> str:
    return _hasher.hash(secrets.token_urlsafe(16))


def verify_dummy(password: str) -> None:
    """Spend the time of one verification, for a login without an account (FR-12)."""
    verify_password(_dummy_hash(), password)


@cache
def common_passwords() -> frozenset[str]:
    """The common-password list in lower case, read once."""
    lines = COMMON_PASSWORDS_FILE.read_text(encoding="utf-8").splitlines()
    return frozenset(line.lower() for line in lines if line)


def is_common_password(password: str) -> bool:
    """True if the password is in the list, in any letter case. Implements NFR-09."""
    return password.lower() in common_passwords()


def password_problem(password: str) -> str | None:
    """The rule a new password breaks, as an error type, or None. Implements NFR-08, NFR-09.

    Lengths are counted in characters (code points), not bytes.
    """
    if len(password) < MIN_PASSWORD_LENGTH:
        return "string_too_short"
    if len(password) > MAX_PASSWORD_LENGTH:
        return "string_too_long"
    if is_common_password(password):
        return "password_too_common"
    return None
