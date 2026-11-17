"""The client address used by login throttling (WBS-2.2, WBS-10.4; NFR-11, Q-50, #47).

Locally the address is the one the server sees. Behind Render's proxy that address is the proxy's
for every client, so the deployment names a header the proxy sets (`CLIENT_IP_HEADER`). The header
is read only when it is configured and holds one valid IP address; `X-Forwarded-For` is never read,
because Render appends to it and its first entry is whatever the caller sent.
"""

import logging

import pytest
from starlette.requests import Request

from app.api.deps import client_ip
from app.core.config import Settings

PROXY = ("10.20.30.40", 50000)  # what the server sees behind Render's proxy
HEADER = "CF-Connecting-IP"


def request_from(client: tuple[str, int] | None, headers: dict[str, str] | None = None) -> Request:
    raw = [(name.lower().encode(), value.encode()) for name, value in (headers or {}).items()]
    return Request(
        {"type": "http", "method": "POST", "path": "/", "headers": raw, "client": client}
    )


def settings(client_ip_header: str = "") -> Settings:
    return Settings(_env_file=None, jwt_secret_key="s" * 32, client_ip_header=client_ip_header)


def test_without_the_setting_it_is_the_address_the_server_sees() -> None:
    request = request_from(
        ("203.0.113.7", 50000),
        {HEADER: "198.51.100.23", "X-Forwarded-For": "192.0.2.1"},
    )

    assert client_ip(request, settings()) == "203.0.113.7"


def test_without_a_client_address() -> None:
    assert client_ip(request_from(None), settings()) == "unknown"


def test_the_configured_header_gives_the_client_address() -> None:
    request = request_from(PROXY, {HEADER: "198.51.100.23"})

    assert client_ip(request, settings(HEADER)) == "198.51.100.23"


def test_the_header_name_is_not_case_sensitive() -> None:
    request = request_from(PROXY, {HEADER: "198.51.100.23"})

    assert client_ip(request, settings(HEADER.lower())) == "198.51.100.23"


def test_x_forwarded_for_is_never_read() -> None:
    # Render appends the proxy's address, so the first entry is whatever the caller sent.
    request = request_from(
        PROXY, {"X-Forwarded-For": "192.0.2.1, 10.20.30.40", HEADER: "198.51.100.23"}
    )

    assert client_ip(request, settings(HEADER)) == "198.51.100.23"


@pytest.mark.parametrize(
    "headers",
    [
        {},  # the proxy did not set it
        {HEADER: ""},
        {HEADER: "not-an-address"},
        {HEADER: "198.51.100.23, 192.0.2.1"},  # a list is not one client address
        {HEADER: "999.1.1.1"},
    ],
)
def test_a_missing_or_malformed_header_falls_back_to_the_address_the_server_sees(
    headers: dict[str, str],
) -> None:
    assert client_ip(request_from(PROXY, headers), settings(HEADER)) == PROXY[0]


def warnings_from_client_ip(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        record.getMessage()
        for record in caplog.records
        if record.name == "app.api.deps" and record.levelno == logging.WARNING
    ]


def test_a_missing_configured_header_is_logged_by_name(caplog: pytest.LogCaptureFixture) -> None:
    # On staging this shows at once that the chosen header is wrong or the proxy stopped sending
    # it, instead of all clients silently sharing the proxy's address again (review of #48).
    with caplog.at_level(logging.WARNING, logger="app.api.deps"):
        client_ip(request_from(PROXY), settings(HEADER))

    [message] = warnings_from_client_ip(caplog)
    assert HEADER in message
    assert "missing" in message


@pytest.mark.parametrize("value", ["", "not-an-address", "198.51.100.23, 192.0.2.1", "999.1.1.1"])
def test_a_malformed_configured_header_is_logged_without_its_value(
    caplog: pytest.LogCaptureFixture, value: str
) -> None:
    # The value may be a client's address or whatever a caller sent, so it is never logged
    # (NFR-15).
    with caplog.at_level(logging.WARNING, logger="app.api.deps"):
        client_ip(request_from(PROXY, {HEADER: value}), settings(HEADER))

    [message] = warnings_from_client_ip(caplog)
    assert HEADER in message
    assert "not one IP address" in message
    if value:
        assert value not in caplog.text
    assert PROXY[0] not in caplog.text


def test_a_valid_header_logs_nothing(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG, logger="app.api.deps"):
        client_ip(request_from(PROXY, {HEADER: "198.51.100.23"}), settings(HEADER))

    assert caplog.records == []


def test_without_the_setting_nothing_is_logged(caplog: pytest.LogCaptureFixture) -> None:
    # Locally and in tests the header is not configured, so its absence is normal.
    with caplog.at_level(logging.DEBUG, logger="app.api.deps"):
        client_ip(request_from(("203.0.113.7", 50000)), settings())

    assert caplog.records == []


def test_an_ipv6_address_has_one_spelling() -> None:
    # Otherwise one client could count its failures under several keys.
    request = request_from(PROXY, {HEADER: " 2001:DB8:0:0::0001 "})

    assert client_ip(request, settings(HEADER)) == "2001:db8::1"
