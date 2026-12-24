"""Accounts: register, authenticate and delete travelers.

Implements FR-08 to FR-12 and FR-17. The functions take plain values, so the API and the
administrator setup command (BR-08, `app.auth.admin_setup`) use the same rules.
"""

from sqlalchemy import exists, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.emails import is_valid_email, normalize_email
from app.auth.passwords import hash_password, needs_rehash, verify_dummy, verify_password
from app.models import User

ROLE_TRAVELER = "traveler"
ROLE_ADMIN = "admin"
_UNIQUE_EMAIL = "uq_users_email"


class EmailTakenError(Exception):
    """An account with this e-mail address already exists (FR-10)."""


def email_exists(db: Session, email: str) -> bool:
    """True if an account has this address, in any letter case. Implements FR-10.

    The address is normalized here, so a caller such as the setup command (BR-08) need not.
    """
    email = normalize_email(email)
    return bool(db.scalar(select(exists().where(User.email == email))))


def register_user(db: Session, email: str, password: str) -> User:
    """Create a traveler account and record the login. Implements FR-08, FR-09, FR-10, NFR-07.

    The caller has checked the address rule and the password rules (the request schema does).
    The role is always `traveler`: it is never taken from the request (FR-09).
    """
    email = normalize_email(email)
    if email_exists(db, email):
        raise EmailTakenError
    user = User(
        email=email,
        password_hash=hash_password(password),
        role=ROLE_TRAVELER,
        last_login_at=func.now(),  # registration logs the user in (FR-08)
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as error:
        # Another request registered the address between the check and the INSERT.
        db.rollback()
        if getattr(getattr(error.orig, "diag", None), "constraint_name", None) == _UNIQUE_EMAIL:
            raise EmailTakenError from None
        raise
    return user


def authenticate(db: Session, email: str, password: str) -> User | None:
    """The user for these credentials, or None. Implements FR-11 and FR-12.

    An unknown address, a wrong password and an inactive account give the same None, and each
    costs one password verification, so the answer does not reveal which addresses have
    accounts. A successful login records its time and upgrades an old hash.
    """
    email = normalize_email(email)
    user = db.scalar(select(User).where(User.email == email)) if is_valid_email(email) else None
    if user is None:
        verify_dummy(password)
        return None
    if not verify_password(user.password_hash, password) or not user.is_active:
        return None
    user.last_login_at = func.now()
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    db.commit()
    return user


def change_password(db: Session, user: User, current: str, new: str) -> bool:
    """Set a new password if `current` is right; False, and no change, if not. Implements FR-76.

    The caller has checked the rules of the new password (the request schema does). Raising
    `token_version` ends every token issued before (`get_current_user`). The row is locked while
    the password is checked, so of two changes at once the second sees the first one's password.
    """
    locked = db.scalar(
        select(User)
        .where(User.id == user.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if locked is None or not verify_password(locked.password_hash, current):
        db.rollback()
        return False
    locked.password_hash = hash_password(new)
    locked.token_version += 1
    db.commit()
    return True


def delete_account(db: Session, user: User) -> None:
    """Delete an account and, through the foreign keys, all its routes. Implements FR-17.

    The row is gone afterwards, so every token of the account gets 401 (`get_current_user`
    finds no user). LLM call records keep their numbers without the route (DatabaseSchema §3.4).
    """
    db.delete(user)
    db.commit()
