"""E-mail addresses as login names.

Implements the address rule of FR-10 and BR-09 (Q-46): ASCII only, no whitespace or control
characters, exactly one `@` with something before it, a dot in the domain, at most 254
characters. Addresses are compared and stored in lower case (FR-10; `ck_users_email_lower`).
ASCII only, because Python's and PostgreSQL's `lower()` can differ for other letters.
"""

MAX_EMAIL_LENGTH = 254


def normalize_email(value: str) -> str:
    """Remove surrounding whitespace and lower-case the address."""
    return value.strip().lower()


def is_valid_email(email: str) -> bool:
    """True if a normalized address follows the rule above."""
    if not email or len(email) > MAX_EMAIL_LENGTH:
        return False
    if not (email.isascii() and email.isprintable()) or any(char.isspace() for char in email):
        return False
    local_part, at_sign, domain = email.partition("@")
    return bool(at_sign and local_part) and "@" not in domain and "." in domain
