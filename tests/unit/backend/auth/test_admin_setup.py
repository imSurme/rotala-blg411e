"""The administrator setup command without a database: input checks (WBS-2.2; BR-08, NFR-07)."""

import pytest

from app.auth.admin_setup import main
from app.core.config import AdminSetupSettings

GOOD_PASSWORD = "plain lower case words"  # noqa: S105 - test credential


def no_database() -> None:
    raise AssertionError("the command must stop before it opens a database session")


def run(
    capsys: pytest.CaptureFixture[str],
    command: str,
    email: str | None = None,
    password: str | None = None,
) -> tuple[int, str]:
    settings = AdminSetupSettings(_env_file=None, admin_email=email, admin_password=password)
    code = main([command], settings=settings, session_factory=no_database)
    captured = capsys.readouterr()
    return code, captured.out + captured.err


@pytest.fixture(autouse=True)
def no_admin_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ADMIN_EMAIL", raising=False)
    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)


@pytest.mark.parametrize(
    ("command", "email", "password", "missing"),
    [
        ("create-admin", None, None, "ADMIN_EMAIL"),
        ("create-admin", "zeynep@example.com", None, "ADMIN_PASSWORD"),
        ("create-admin", None, GOOD_PASSWORD, "ADMIN_EMAIL"),
        ("remove-admin", None, None, "ADMIN_EMAIL"),
    ],
)
def test_missing_variables_stop_with_an_error(
    capsys: pytest.CaptureFixture[str],
    command: str,
    email: str | None,
    password: str | None,
    missing: str,
) -> None:
    code, output = run(capsys, command, email, password)

    assert code == 1
    assert missing in output


@pytest.mark.parametrize(
    ("password", "rule"),
    [("tqzvtqz", "at least 8"), ("tqzv" * 32 + "t", "at most 128"), ("Password123", "too common")],
)
def test_the_admin_password_follows_the_password_rules(
    capsys: pytest.CaptureFixture[str], password: str, rule: str
) -> None:
    code, output = run(capsys, "create-admin", "zeynep@example.com", password)

    assert code == 1
    assert rule in output
    assert password not in output  # NFR-07: never printed


def test_an_invalid_admin_email_is_rejected(capsys: pytest.CaptureFixture[str]) -> None:
    code, output = run(capsys, "create-admin", "zeynep.example.com", GOOD_PASSWORD)

    assert code == 1
    assert "ADMIN_EMAIL" in output


def test_the_variables_are_read_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ADMIN_EMAIL", "zeynep@example.com")
    monkeypatch.setenv("ADMIN_PASSWORD", GOOD_PASSWORD)

    settings = AdminSetupSettings(_env_file=None)

    assert settings.admin_email == "zeynep@example.com"
    assert settings.admin_password is not None
    assert settings.admin_password.get_secret_value() == GOOD_PASSWORD
    assert GOOD_PASSWORD not in repr(settings)


def test_an_unknown_command_is_rejected(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["make-admin"], settings=AdminSetupSettings(_env_file=None))

    assert exit_info.value.code == 2  # argparse usage error
