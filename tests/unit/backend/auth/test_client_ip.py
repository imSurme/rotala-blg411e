"""The client address used by login throttling (WBS-2.2; NFR-11, Q-50).

Behind Render's proxy the real setting is decided in WBS-10.4; until then the address is the
one the server sees.
"""

from starlette.requests import Request

from app.api.deps import client_ip


def request_from(client: tuple[str, int] | None) -> Request:
    return Request({"type": "http", "method": "POST", "path": "/", "headers": [], "client": client})


def test_client_ip_is_the_address_the_server_sees() -> None:
    assert client_ip(request_from(("203.0.113.7", 50000))) == "203.0.113.7"


def test_client_ip_without_a_client_address() -> None:
    assert client_ip(request_from(None)) == "unknown"
