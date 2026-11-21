"""The administrator setup command on a real database (WBS-2.2; BR-08)."""

from contextlib import nullcontext
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.auth.admin_setup import main
from app.core.config import AdminSetupSettings

pytestmark = pytest.mark.integration

EMAIL = "zeynep@example.com"
PASSWORD = "plain lower case words"  # noqa: S105 - test credential


def run(
    db: Session,
    capsys: pytest.CaptureFixture[str],
    command: str,
    email: str = EMAIL,
    password: str | None = PASSWORD,
) -> tuple[int, str]:
    settings = AdminSetupSettings(_env_file=None, admin_email=email, admin_password=password)
    code = main([command], settings=settings, session_factory=lambda: nullcontext(db))
    captured = capsys.readouterr()
    return code, captured.out + captured.err


def account(db: Session, email: str = EMAIL) -> Any:
    return db.execute(
        text("SELECT email, role, password_hash FROM users WHERE email = :email"), {"email": email}
    ).one_or_none()


def test_create_admin_creates_an_administrator(
    db_session: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    code, output = run(db_session, capsys, "create-admin")

    assert code == 0
    stored = account(db_session)
    assert stored.role == "admin"
    assert stored.password_hash.startswith("$argon2id$")
    assert PASSWORD not in output
    assert EMAIL not in output  # no e-mail addresses in output that may end up in a log


def test_the_email_is_stored_in_lower_case(
    db_session: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    run(db_session, capsys, "create-admin", email=" Zeynep@Example.COM ")

    assert account(db_session).email == EMAIL


def test_a_second_run_changes_nothing(
    db_session: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    run(db_session, capsys, "create-admin")
    first_hash = account(db_session).password_hash

    code, output = run(db_session, capsys, "create-admin", password="another long passphrase")  # noqa: S106

    assert code == 0
    assert "already" in output
    assert account(db_session).password_hash == first_hash  # the password is not changed


def test_the_email_of_a_traveler_is_refused(
    db_session: Session, capsys: pytest.CaptureFixture[str], make_user: Any
) -> None:
    make_user(EMAIL)

    code, output = run(db_session, capsys, "create-admin")

    assert code == 1
    assert "traveler" in output
    assert account(db_session).role == "traveler"  # never promoted


def test_an_administrator_logs_in_like_everyone_else(
    db_session: Session, capsys: pytest.CaptureFixture[str], api_client: TestClient
) -> None:
    run(db_session, capsys, "create-admin")

    login = api_client.post("/api/v1/auth/login", json={"email": EMAIL, "password": PASSWORD})
    token = login.json()["access_token"]
    admin_only = api_client.get("/api/v1/_test/admin", headers={"Authorization": f"Bearer {token}"})

    assert (login.status_code, admin_only.status_code) == (200, 200)


def test_remove_admin_deletes_the_account_and_its_routes(
    db_session: Session, capsys: pytest.CaptureFixture[str], make_user: Any, make_route: Any
) -> None:
    zeynep = make_user(EMAIL, role="admin")
    make_route(zeynep)

    code, _ = run(db_session, capsys, "remove-admin", password=None)

    assert code == 0
    assert account(db_session) is None
    routes = db_session.execute(
        text("SELECT count(*) FROM routes WHERE user_id = :id"), {"id": zeynep.id}
    ).scalar_one()
    assert routes == 0


def test_remove_admin_refuses_a_traveler(
    db_session: Session, capsys: pytest.CaptureFixture[str], make_user: Any
) -> None:
    make_user(EMAIL)

    code, output = run(db_session, capsys, "remove-admin", password=None)

    assert code == 1
    assert "traveler" in output
    assert account(db_session) is not None


def test_remove_admin_of_an_unknown_address_fails(
    db_session: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    code, _ = run(db_session, capsys, "remove-admin", password=None)

    assert code == 1
