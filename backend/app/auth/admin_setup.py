"""The administrator setup command (BR-08).

Administrators are created and removed only here, never through the app: registration always
creates a traveler (FR-09), and an administrator cannot delete their account in the app.

From the repository root (the variables are read from the environment or `.env`):

    uv run python backend/manage.py create-admin   # ADMIN_EMAIL and ADMIN_PASSWORD
    uv run python backend/manage.py remove-admin   # ADMIN_EMAIL

On Render's free tier there is no shell, so the command runs on a team member's machine with
DATABASE_URL set to the Neon database. Set the variables only for that run, not in `.env`.

The output names neither the e-mail address nor the password (NFR-07, NFR-15).
"""

import argparse
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.emails import is_valid_email, normalize_email
from app.auth.passwords import (
    MAX_PASSWORD_LENGTH,
    MIN_PASSWORD_LENGTH,
    hash_password,
    password_problem,
)
from app.auth.service import ROLE_ADMIN, delete_account
from app.core.config import AdminSetupSettings
from app.db.session import get_sessionmaker
from app.models import User

SessionFactory = Callable[[], AbstractContextManager[Session]]

_PASSWORD_RULES = {
    "string_too_short": f"ADMIN_PASSWORD must have at least {MIN_PASSWORD_LENGTH} characters",
    "string_too_long": f"ADMIN_PASSWORD must have at most {MAX_PASSWORD_LENGTH} characters",
    "password_too_common": "ADMIN_PASSWORD is too common; choose another password",
}


class AdminSetupError(Exception):
    """A reason to stop without changing anything; the message is shown to the operator."""


def checked_email(email: str) -> str:
    """The normalized address, or AdminSetupError if it breaks the rule of FR-10."""
    email = normalize_email(email)
    if not is_valid_email(email):
        raise AdminSetupError("ADMIN_EMAIL is not a valid e-mail address")
    return email


def check_password(password: str) -> None:
    """AdminSetupError if the password breaks NFR-08 or NFR-09, like a traveler's."""
    problem = password_problem(password)
    if problem is not None:
        raise AdminSetupError(_PASSWORD_RULES[problem])


def create_admin(db: Session, email: str, password: str) -> str:
    """Create an administrator account. Implements BR-08.

    Returns "created", or "exists" when the address already has an administrator account (then
    nothing changes, not even the password). The address of a traveler is refused: no account
    becomes an administrator by promotion (Q-41).
    """
    email = checked_email(email)
    check_password(password)
    existing = db.scalar(select(User).where(User.email == email))
    if existing is not None:
        if existing.role == ROLE_ADMIN:
            return "exists"
        raise AdminSetupError("ADMIN_EMAIL belongs to a traveler account; it is not promoted")
    db.add(User(email=email, password_hash=hash_password(password), role=ROLE_ADMIN))
    db.commit()
    return "created"


def remove_admin(db: Session, email: str) -> None:
    """Delete an administrator account and its routes. Implements BR-08; travelers are refused."""
    email = checked_email(email)
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        raise AdminSetupError("No account has the address in ADMIN_EMAIL")
    if user.role != ROLE_ADMIN:
        raise AdminSetupError("ADMIN_EMAIL belongs to a traveler account; it is not removed here")
    delete_account(db, user)


def main(
    argv: Sequence[str] | None = None,
    *,
    settings: AdminSetupSettings | None = None,
    session_factory: SessionFactory | None = None,
) -> int:
    """Run `create-admin` or `remove-admin`; returns the exit code (0 done, 1 refused).

    Implements BR-08. The input is checked before a database session is opened, and the
    messages never contain the address or the password (NFR-07).
    """
    parser = argparse.ArgumentParser(prog="manage.py", description="Rotala administrator setup")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser(
        "create-admin", help="create an administrator (ADMIN_EMAIL, ADMIN_PASSWORD)"
    )
    commands.add_parser("remove-admin", help="delete an administrator account (ADMIN_EMAIL)")
    command = parser.parse_args(argv).command

    settings = settings or AdminSetupSettings()
    open_session = session_factory or _default_session
    try:
        email = checked_email(_required(settings.admin_email, "ADMIN_EMAIL"))
        if command == "create-admin":
            secret = settings.admin_password
            password = _required(secret.get_secret_value() if secret else None, "ADMIN_PASSWORD")
            check_password(password)
            with open_session() as db:
                outcome = create_admin(db, email, password)
            message = (
                "Created the administrator account for ADMIN_EMAIL."
                if outcome == "created"
                else "ADMIN_EMAIL already has an administrator account; nothing changed."
            )
        else:
            with open_session() as db:
                remove_admin(db, email)
            message = "Removed the administrator account of ADMIN_EMAIL and its routes."
    except AdminSetupError as error:
        print(f"Error: {error}")
        return 1
    print(message)
    return 0


def _required(value: str | None, name: str) -> str:
    if not value:
        raise AdminSetupError(f"{name} is not set")
    return value


def _default_session() -> AbstractContextManager[Session]:
    return get_sessionmaker()()
