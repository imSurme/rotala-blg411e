"""The smoke test of the staging deployment (WBS-10.4, #47).

`smoke_test` runs against two local HTTP servers, one in place of the API and one in place of the
frontend, scripted as a healthy staging; each failure case breaks one thing in it.
"""

import getpass
import json
import socket
import threading
import warnings
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from scripts import smoke_staging
from scripts.smoke_staging import API_URL, CHECKS, OTHER_ORIGIN, WEB_URL, main, smoke_test

EMAIL = "smoke-test@example.com"
PASSWORD = "made-up smoke password"  # noqa: S105 - test credential
TOKEN = "made-up-access-token"  # noqa: S105 - test credential
BUNDLE = "/assets/index-AbC123.js"


@pytest.fixture(autouse=True)
def no_proxy_for_localhost(monkeypatch: pytest.MonkeyPatch) -> None:
    """A proxy set on the machine must not carry the requests to the local test servers."""
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")


@dataclass(frozen=True)
class Request:
    method: str
    path: str
    headers: dict[str, str]  # names in lower case
    body: bytes


@dataclass(frozen=True)
class Reply:
    status: int
    body: bytes = b""
    content_type: str = "application/json"
    headers: tuple[tuple[str, str], ...] = ()
    declared_length: int | None = None  # a Content-Length other than the body's (cut off)


Script = Reply | Callable[[Request], Reply]


class FakeSite:
    """A local server that answers each (method, path) as scripted and records every request."""

    def __init__(self) -> None:
        self.script: dict[tuple[str, str], Script] = {}
        self.requests: list[Request] = []
        site = self

        class Handler(BaseHTTPRequestHandler):
            def _answer(self) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                request = Request(
                    method=self.command,
                    path=self.path,
                    headers={name.lower(): value for name, value in self.headers.items()},
                    body=self.rfile.read(length),
                )
                site.requests.append(request)
                scripted = site.script.get((self.command, self.path), Reply(404, b"Not Found"))
                reply = scripted(request) if callable(scripted) else scripted
                self.send_response(reply.status)
                self.send_header("Content-Type", reply.content_type)
                for name, value in reply.headers:
                    self.send_header(name, value)
                declared = reply.declared_length
                length = declared if declared is not None else len(reply.body)
                self.send_header("Content-Length", str(length))
                self.end_headers()
                self.wfile.write(reply.body)

            def do_GET(self) -> None:
                self._answer()

            def do_POST(self) -> None:
                self._answer()

            def do_OPTIONS(self) -> None:
                self._answer()

            def log_message(self, format: str, *args: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True
        ).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def asked(self, method: str, path: str) -> list[Request]:
        return [r for r in self.requests if (r.method, r.path) == (method, path)]


def as_json(document: object) -> bytes:
    return json.dumps(document).encode()


def page(script_tag: str) -> Reply:
    """The built index.html, as Vite writes it."""
    html = (
        '<!doctype html><html lang="en"><head><meta charset="UTF-8" /><title>Rotala</title>'
        f"{script_tag}"
        '<link rel="stylesheet" crossorigin href="/assets/index-Css1.css"></head>'
        '<body><div id="root"></div></body></html>'
    )
    return Reply(200, html.encode(), "text/html; charset=utf-8")


MODULE_SCRIPT = f'<script type="module" crossorigin src="{BUNDLE}"></script>'


ALLOWED_HEADERS = "Accept, Accept-Language, Authorization, Content-Language, Content-Type"


def cors(request: Request, web: FakeSite) -> tuple[tuple[str, str], ...]:
    """The header Starlette adds to an answer for an allowed origin (backend/app/main.py)."""
    if request.headers.get("origin") == web.url:
        return (("Access-Control-Allow-Origin", web.url), ("Vary", "Origin"))
    return ()


def make_healthy(api: FakeSite, web: FakeSite) -> None:
    """Scripts both servers as a working staging, as staging answers: the frontend calls the API
    directly and the API's CORS allows only the frontend's origin, Authorization and Content-Type.
    """

    def preflight(request: Request) -> Reply:
        asked = {h.strip() for h in request.headers["access-control-request-headers"].split(",")}
        allowed = {h.strip().lower() for h in ALLOWED_HEADERS.split(",")}
        if request.headers.get("origin") != web.url:
            return Reply(400, b"Disallowed CORS origin", "text/plain")
        if not asked <= allowed:
            return Reply(400, b"Disallowed CORS headers", "text/plain")
        headers = (
            ("Access-Control-Allow-Headers", ALLOWED_HEADERS),
            ("Access-Control-Allow-Methods", "GET, POST, PUT, PATCH, DELETE"),
            ("Access-Control-Allow-Origin", web.url),
        )
        return Reply(200, b"OK", "text/plain", headers)

    def login(request: Request) -> Reply:
        if json.loads(request.body or b"null") == {"email": EMAIL, "password": PASSWORD}:
            answer = {"access_token": TOKEN, "token_type": "bearer", "expires_in": 3600}
            return Reply(200, as_json(answer), headers=cors(request, web))
        detail = {"detail": "E-mail address or password is incorrect"}
        return Reply(401, as_json(detail), headers=cors(request, web))

    def my_routes(request: Request) -> Reply:
        if request.headers.get("authorization") == f"Bearer {TOKEN}":
            return Reply(200, as_json({"saved": [], "drafts": []}), headers=cors(request, web))
        return Reply(401, as_json({"detail": "Not authenticated"}), headers=cors(request, web))

    api.script = {
        ("GET", "/health/ready"): Reply(200, as_json({"status": "ok", "database": "ok"})),
        ("OPTIONS", "/api/v1/auth/login"): preflight,
        ("OPTIONS", "/api/v1/routes"): preflight,
        ("POST", "/api/v1/auth/login"): login,
        ("GET", "/api/v1/routes"): my_routes,
    }
    web.script = {
        ("GET", "/"): page(MODULE_SCRIPT),
        ("GET", BUNDLE): Reply(
            200,
            f'const e="{api.url}";fetch(`${{e}}/api/v1/auth/login`);'.encode(),
            "application/javascript",
        ),
        ("GET", "/api/v1/routes"): page(MODULE_SCRIPT),
    }


@pytest.fixture
def staging() -> Iterator[tuple[FakeSite, FakeSite]]:
    api, web = FakeSite(), FakeSite()
    make_healthy(api, web)
    yield api, web
    api.close()
    web.close()


def run(api: FakeSite, web: FakeSite, password: str = PASSWORD) -> tuple[bool, list[str]]:
    lines: list[str] = []
    passed = smoke_test(api.url, web.url, EMAIL, password, out=lines.append)
    return passed, lines


def failed_checks(lines: list[str]) -> set[str]:
    return {name for name in CHECKS if any(line.startswith(f"FAIL  {name}") for line in lines)}


def test_a_healthy_staging_passes_every_check(staging: tuple[FakeSite, FakeSite]) -> None:
    api, web = staging
    passed, lines = run(api, web)
    assert passed
    assert [line.split(":")[0] for line in lines[:-1]] == [f"OK    {name}" for name in CHECKS]
    assert lines[-1] == f"SMOKE OK: all {len(CHECKS)} checks passed."


def test_the_checks_cover_the_staging_setup() -> None:
    assert CHECKS == (
        "API ready",
        "frontend page",
        "frontend calls the API directly",
        "no /api rewrite on the frontend",
        "CORS allows the frontend",
        "CORS refuses another origin",
        "routes need a login",
        "login",
        "my routes",
    )
    assert API_URL == "https://rotala-api.onrender.com"
    assert WEB_URL == "https://rotala-web.onrender.com"


def test_the_requests_are_the_ones_the_frontend_makes(staging: tuple[FakeSite, FakeSite]) -> None:
    api, web = staging
    run(api, web)

    [login] = api.asked("POST", "/api/v1/auth/login")
    assert json.loads(login.body) == {"email": EMAIL, "password": PASSWORD}
    assert login.headers["content-type"] == "application/json"
    assert login.headers["origin"] == web.url

    login_preflights = api.asked("OPTIONS", "/api/v1/auth/login")
    assert [p.headers["origin"] for p in login_preflights] == [web.url, OTHER_ORIGIN]
    for preflight in login_preflights:
        assert preflight.headers["access-control-request-method"] == "POST"
        assert preflight.headers["access-control-request-headers"] == "content-type"
    [trip_preflight] = api.asked("OPTIONS", "/api/v1/routes")
    assert trip_preflight.headers["origin"] == web.url
    assert trip_preflight.headers["access-control-request-method"] == "POST"
    assert trip_preflight.headers["access-control-request-headers"] == "authorization,content-type"

    without, with_token = api.asked("GET", "/api/v1/routes")
    assert "authorization" not in without.headers
    assert with_token.headers["authorization"] == f"Bearer {TOKEN}"
    assert with_token.headers["origin"] == web.url
    assert web.asked("GET", BUNDLE)
    # Nothing but the fixed API routes gets the token or the password.
    for request in api.requests + web.requests:
        if (request.method, request.path) not in (
            ("POST", "/api/v1/auth/login"),
            ("GET", "/api/v1/routes"),
        ):
            assert "authorization" not in request.headers
            assert PASSWORD.encode() not in request.body


def set_reply(
    site: str, method: str, path: str, reply: Reply
) -> Callable[[FakeSite, FakeSite], None]:
    def change(api: FakeSite, web: FakeSite) -> None:
        (api if site == "api" else web).script[(method, path)] = reply

    return change


def preflight_answering(allowed: Callable[[FakeSite, str], str | None]):
    """Preflight answers that allow the origin `allowed(web, origin)` returns; None: refused."""

    def change(api: FakeSite, web: FakeSite) -> None:
        def preflight(request: Request) -> Reply:
            value = allowed(web, request.headers.get("origin", ""))
            if value is None:
                return Reply(400, b"Disallowed CORS origin", "text/plain")
            headers = (
                ("Access-Control-Allow-Headers", ALLOWED_HEADERS),
                ("Access-Control-Allow-Origin", value),
            )
            return Reply(200, b"OK", "text/plain", headers)

        for path, _ in smoke_staging.PREFLIGHTS:
            api.script[("OPTIONS", path)] = preflight

    return change


def preflight_with_headers(path: str, allowed_headers: str):
    """The frontend's preflight to `path` is answered with only `allowed_headers` allowed."""

    def change(api: FakeSite, web: FakeSite) -> None:
        healthy = api.script[("OPTIONS", path)]
        headers = (
            ("Access-Control-Allow-Headers", allowed_headers),
            ("Access-Control-Allow-Origin", web.url),
        )

        def preflight(request: Request) -> Reply:
            if request.headers.get("origin") == web.url:
                return Reply(200, b"OK", "text/plain", headers)
            return healthy(request)

        api.script[("OPTIONS", path)] = preflight

    return change


def answer_without_cors(method: str, path: str):
    """The real answer (not the preflight) to `method path` loses its allowed origin."""

    def change(api: FakeSite, web: FakeSite) -> None:
        healthy = api.script[(method, path)]

        def without(request: Request) -> Reply:
            reply = healthy(request) if callable(healthy) else healthy
            kept = tuple(h for h in reply.headers if h[0] != "Access-Control-Allow-Origin")
            return Reply(reply.status, reply.body, reply.content_type, kept)

        api.script[(method, path)] = without

    return change


def routes_without_login(api: FakeSite, web: FakeSite) -> None:
    def everyone(request: Request) -> Reply:
        return Reply(200, as_json({"saved": [], "drafts": []}), headers=cors(request, web))

    api.script[("GET", "/api/v1/routes")] = everyone


def maintenance_page(api: FakeSite, web: FakeSite) -> None:
    html = b"<!doctype html><html><body><h1>Down for maintenance</h1></body></html>"
    web.script[("GET", "/api/v1/routes")] = Reply(200, html, "text/html")


def bundle_with(body: bytes, content_type: str = "application/javascript", **reply: object):
    def change(api: FakeSite, web: FakeSite) -> None:
        text = body.replace(b"{api}", api.url.encode())
        web.script[("GET", BUNDLE)] = Reply(200, text, content_type, **reply)

    return change


def set_both_pages(script_tag: str):
    """The page at `/` and at `/api/v1/routes` (the app's fallback) with `script_tag`."""

    def change(api: FakeSite, web: FakeSite) -> None:
        web.script[("GET", "/")] = page(script_tag)
        web.script[("GET", "/api/v1/routes")] = page(script_tag)

    return change


def login_answer(answer: dict[str, object]):
    def change(api: FakeSite, web: FakeSite) -> None:
        def login(request: Request) -> Reply:
            return Reply(200, as_json(answer), headers=cors(request, web))

        api.script[("POST", "/api/v1/auth/login")] = login

    return change


def redirect_readiness(api: FakeSite, web: FakeSite) -> None:
    api.script[("GET", "/health/ready")] = Reply(302, headers=(("Location", "/health"),))
    api.script[("GET", "/health")] = Reply(200, as_json({"status": "ok", "database": "ok"}))


def bundle_on_another_host(api: FakeSite, web: FakeSite) -> None:
    set_both_pages(f'<script type="module" src="{api.url}{BUNDLE}"></script>')(api, web)
    api.script[("GET", BUNDLE)] = Reply(200, f'"{api.url}"'.encode(), "application/javascript")


def _other_origin_gateway_error(api: FakeSite, web: FakeSite) -> None:
    healthy = api.script[("OPTIONS", "/api/v1/auth/login")]

    def preflight(request: Request) -> Reply:
        if request.headers.get("origin") == OTHER_ORIGIN:
            return Reply(502, b"Bad Gateway", "text/plain")
        return healthy(request)

    api.script[("OPTIONS", "/api/v1/auth/login")] = preflight


FAILURES = {
    "readiness answers 503": (
        set_reply(
            "api",
            "GET",
            "/health/ready",
            Reply(503, as_json({"status": "unavailable", "database": "unreachable"})),
        ),
        {"API ready"},
    ),
    "readiness answers 200 without the database": (
        set_reply("api", "GET", "/health/ready", Reply(200, as_json({"status": "ok"}))),
        {"API ready"},
    ),
    "readiness redirects": (redirect_readiness, {"API ready"}),
    # Without the page's bundle, check 4 cannot compare the /api path with the app either.
    "the page is not HTML": (
        set_reply("web", "GET", "/", Reply(200, b"{}", "application/json")),
        {"frontend page", "frontend calls the API directly", "no /api rewrite on the frontend"},
    ),
    "the page has no module script": (
        set_both_pages(""),
        {"frontend page", "frontend calls the API directly", "no /api rewrite on the frontend"},
    ),
    "the module script is only in a comment": (
        set_both_pages(f"<!-- {MODULE_SCRIPT} -->"),
        {"frontend page", "frontend calls the API directly", "no /api rewrite on the frontend"},
    ),
    "the module script's address is not valid": (
        set_both_pages('<script type="module" src="http://[::1/x.js"></script>'),
        {"frontend calls the API directly"},
    ),
    "the bundle is on another host": (bundle_on_another_host, {"frontend calls the API directly"}),
    "the bundle is missing": (
        set_reply("web", "GET", BUNDLE, Reply(404, b"Not Found", "text/plain")),
        {"frontend calls the API directly"},
    ),
    "the bundle does not contain the API's address": (
        bundle_with(b'fetch("/api/v1/auth/login")'),
        {"frontend calls the API directly"},
    ),
    "the bundle names another API that starts the same": (
        bundle_with(b'const e="{api}.invalid";'),
        {"frontend calls the API directly"},
    ),
    "the bundle is not JavaScript": (
        bundle_with(b'<p>"{api}"</p>', "text/html"),
        {"frontend calls the API directly"},
    ),
    "the bundle is cut off": (
        bundle_with(b'const e="{api}";', declared_length=100_000),
        {"frontend calls the API directly"},
    ),
    "the frontend still rewrites /api to the API": (
        set_reply(
            "web",
            "GET",
            "/api/v1/routes",
            Reply(401, as_json({"detail": "Not authenticated"})),
        ),
        {"no /api rewrite on the frontend"},
    ),
    "the /api path is another HTML page": (maintenance_page, {"no /api rewrite on the frontend"}),
    "the frontend's origin is not allowed": (
        preflight_answering(lambda web, origin: web.url if origin != web.url else None),
        {"CORS allows the frontend", "CORS refuses another origin"},
    ),
    "only the frontend's origin is refused": (
        preflight_answering(lambda web, origin: None),
        {"CORS allows the frontend"},
    ),
    "every origin is allowed": (
        preflight_answering(lambda web, origin: "*"),
        {"CORS allows the frontend", "CORS refuses another origin"},
    ),
    "another origin is allowed": (
        preflight_answering(lambda web, origin: origin),
        {"CORS refuses another origin"},
    ),
    "the login preflight does not allow Content-Type": (
        preflight_with_headers("/api/v1/auth/login", "Accept, Authorization"),
        {"CORS allows the frontend"},
    ),
    "the trip preflight does not allow Authorization": (
        preflight_with_headers("/api/v1/routes", "Accept, Content-Type"),
        {"CORS allows the frontend"},
    ),
    "another origin's preflight gets a gateway error": (
        _other_origin_gateway_error,
        {"CORS refuses another origin"},
    ),
    "routes answer without a login": (routes_without_login, {"routes need a login"}),
    "login is refused": (
        set_reply("api", "POST", "/api/v1/auth/login", Reply(401, as_json({"detail": "no"}))),
        {"login", "my routes"},
    ),
    "login is throttled": (
        set_reply(
            "api",
            "POST",
            "/api/v1/auth/login",
            Reply(429, as_json({"detail": "Too many"}), headers=(("Retry-After", "900"),)),
        ),
        {"login", "my routes"},
    ),
    "login answers without a token": (
        login_answer({"token_type": "bearer", "expires_in": 3600}),
        {"login", "my routes"},
    ),
    "login answers without the expiry": (
        login_answer({"access_token": TOKEN, "token_type": "bearer"}),
        {"login", "my routes"},
    ),
    "login answers another token type": (
        login_answer({"access_token": TOKEN, "token_type": "mac", "expires_in": 3600}),
        {"login", "my routes"},
    ),
    "the login answer does not allow the frontend's origin": (
        answer_without_cors("POST", "/api/v1/auth/login"),
        {"login", "my routes"},
    ),
    "the routes answer does not allow the frontend's origin": (
        answer_without_cors("GET", "/api/v1/routes"),
        {"my routes"},
    ),
}


@pytest.mark.parametrize(("break_it", "expected"), FAILURES.values(), ids=FAILURES.keys())
def test_each_broken_part_fails_its_check_and_only_that(
    staging: tuple[FakeSite, FakeSite],
    break_it: Callable[[FakeSite, FakeSite], None],
    expected: set[str],
) -> None:
    api, web = staging
    break_it(api, web)
    passed, lines = run(api, web)
    assert not passed
    assert failed_checks(lines) == expected
    passing = [name for name in CHECKS if name not in expected]
    assert all(any(line.startswith(f"OK    {name}") for line in lines) for name in passing)
    assert lines[-1] == f"SMOKE FAILED: {len(expected)} of {len(CHECKS)} checks failed."


def test_my_routes_fails_when_the_answer_is_not_the_traveler_s_routes(
    staging: tuple[FakeSite, FakeSite],
) -> None:
    api, web = staging

    def not_routes(request: Request) -> Reply:
        if request.headers.get("authorization"):
            return Reply(200, as_json({"saved": []}), headers=cors(request, web))
        return Reply(401, as_json({"detail": "Not authenticated"}))

    api.script[("GET", "/api/v1/routes")] = not_routes
    passed, lines = run(api, web)
    assert not passed
    assert failed_checks(lines) == {"my routes"}


def test_a_redirect_is_not_followed(staging: tuple[FakeSite, FakeSite]) -> None:
    api, web = staging
    redirect_readiness(api, web)
    _, lines = run(api, web)
    assert not api.asked("GET", "/health")
    assert any(line.startswith("FAIL  API ready: HTTP 302") for line in lines)


def test_a_wrong_password_fails_the_login_with_its_status(
    staging: tuple[FakeSite, FakeSite],
) -> None:
    api, web = staging
    passed, lines = run(api, web, password="not the password")  # noqa: S106 - test credential
    assert not passed
    assert "FAIL  login: HTTP 401" in lines
    assert "FAIL  my routes: not run, the login failed" in lines


def test_the_output_never_shows_the_password_e_mail_or_token(
    staging: tuple[FakeSite, FakeSite],
) -> None:
    api, web = staging
    outputs = [run(api, web)[1]]
    api.script[("GET", "/api/v1/routes")] = Reply(500, f"{TOKEN} {EMAIL}".encode(), "text/plain")
    outputs.append(run(api, web)[1])
    outputs.append(run(api, web, password="wrong " + PASSWORD)[1])
    # A server that sends a credential back in a header the checks read.
    for path, _ in smoke_staging.PREFLIGHTS:
        api.script[("OPTIONS", path)] = Reply(
            200, b"", "text/plain", (("Access-Control-Allow-Origin", f"{TOKEN} {EMAIL}"),)
        )
    outputs.append(run(api, web)[1])
    text = "\n".join(line for lines in outputs for line in lines)
    assert PASSWORD not in text
    assert EMAIL not in text
    assert TOKEN not in text


def test_an_unreachable_api_fails_its_checks(staging: tuple[FakeSite, FakeSite]) -> None:
    _, web = staging
    unreachable = "http://unreachable.invalid"

    def no_api(method: str, url: str, **kwargs: object) -> smoke_staging.Answer:
        if url.startswith(unreachable):
            return smoke_staging.Answer(None, {}, b"", "no answer (refused)")
        return smoke_staging.fetch(method, url, **kwargs)

    lines: list[str] = []
    passed = smoke_test(unreachable, web.url, EMAIL, PASSWORD, fetch=no_api, out=lines.append)
    assert not passed
    assert failed_checks(lines) == {
        "API ready",
        "frontend calls the API directly",  # the bundle names the fake API, not this address
        "CORS allows the frontend",
        "CORS refuses another origin",
        "routes need a login",
        "login",
        "my routes",
    }
    assert "FAIL  API ready: no answer (refused)" in lines


def test_fetch_reports_a_refused_connection_as_no_answer() -> None:
    with socket.socket() as closed:
        closed.bind(("127.0.0.1", 0))
        port = closed.getsockname()[1]
    answer = smoke_staging.fetch("GET", f"http://127.0.0.1:{port}/health/ready")
    assert answer.status is None
    assert answer.detail.startswith("no answer (")


def test_fetch_never_puts_an_error_s_text_in_its_detail(
    staging: tuple[FakeSite, FakeSite],
) -> None:
    api, _ = staging
    # http.client refuses a header value with a line break, and its error text names the value.
    bad_header = {"Authorization": f"Bearer {TOKEN}\nX: y"}
    answer = smoke_staging.fetch("GET", f"{api.url}/api/v1/routes", headers=bad_header)
    assert answer.status is None
    assert answer.detail == "no answer (ValueError)"
    assert TOKEN not in answer.detail


def test_fetch_refuses_other_schemes() -> None:
    answer = smoke_staging.fetch("GET", "file:///etc/passwd")
    assert answer.status is None
    assert answer.detail == "not an http or https address"


def test_an_answer_over_the_size_limit_fails(
    staging: tuple[FakeSite, FakeSite], monkeypatch: pytest.MonkeyPatch
) -> None:
    api, web = staging
    monkeypatch.setattr(smoke_staging, "MAX_BODY", 2_000)  # the page fits, the bundle does not
    literal = f'"{api.url}";'.encode()
    web.script[("GET", BUNDLE)] = Reply(200, literal + b"x" * 2_000, "application/javascript")
    passed, lines = run(api, web)
    assert not passed
    assert failed_checks(lines) == {"frontend calls the API directly"}
    assert (
        "FAIL  frontend calls the API directly: HTTP 200, but the answer is over 2000 bytes"
        in lines
    )


class Calls:
    def __init__(self, result: bool = True) -> None:
        self.result = result
        self.args: list[tuple[str, str, str, str]] = []
        self.prompts: list[str] = []

    def smoke(self, api: str, web: str, email: str, password: str) -> bool:
        self.args.append((api, web, email, password))
        return self.result

    def ask_password(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return "typed password"


def test_main_takes_the_password_from_the_environment() -> None:
    calls = Calls()
    code = main(
        ["--email", EMAIL],
        environ={"ROTALA_SMOKE_PASSWORD": PASSWORD},
        ask_password=calls.ask_password,
        smoke=calls.smoke,
    )
    assert code == 0
    assert calls.args == [(API_URL, WEB_URL, EMAIL, PASSWORD)]
    assert calls.prompts == []


def test_main_asks_for_the_password_without_showing_it_when_it_is_not_set() -> None:
    calls = Calls(result=False)
    code = main(["--email", EMAIL], environ={}, ask_password=calls.ask_password, smoke=calls.smoke)
    assert code == 1
    assert calls.prompts == ["Password of the test account: "]
    assert calls.args == [(API_URL, WEB_URL, EMAIL, "typed password")]


@pytest.mark.parametrize(
    ("argv", "environ"),
    [
        ([], {"ROTALA_SMOKE_PASSWORD": PASSWORD}),
        (["--email", "  "], {"ROTALA_SMOKE_PASSWORD": PASSWORD}),
        (["--email", EMAIL], {"ROTALA_SMOKE_PASSWORD": ""}),
    ],
    ids=["no e-mail", "blank e-mail", "empty password"],
)
def test_main_refuses_a_missing_e_mail_or_password(
    argv: list[str], environ: dict[str, str], capsys: pytest.CaptureFixture[str]
) -> None:
    calls = Calls()
    with pytest.raises(SystemExit) as stop:
        main(argv, environ=environ, ask_password=lambda prompt: "", smoke=calls.smoke)
    assert stop.value.code == 2
    assert calls.args == []
    assert PASSWORD not in capsys.readouterr().err


@pytest.mark.parametrize(
    "argv",
    [
        ["--email", EMAIL, "--password", PASSWORD],
        ["--email", EMAIL, PASSWORD],
        [f"--password={PASSWORD}", "--email", EMAIL],
    ],
    ids=["--password value", "a stray argument", "--password=value"],
)
def test_main_never_prints_an_argument_it_refuses(
    argv: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    calls = Calls()
    with pytest.raises(SystemExit) as stop:
        main(argv, environ={}, ask_password=calls.ask_password, smoke=calls.smoke)
    assert stop.value.code == 2
    assert calls.args == []
    assert calls.prompts == []
    captured = capsys.readouterr()
    assert PASSWORD not in captured.err + captured.out
    assert "ROTALA_SMOKE_PASSWORD" in captured.err


def test_main_stops_when_the_terminal_cannot_hide_the_password(
    capsys: pytest.CaptureFixture[str],
) -> None:
    calls = Calls()

    def echoing_prompt(prompt: str) -> str:
        warnings.warn("Can not control echo on the terminal.", getpass.GetPassWarning, stacklevel=1)
        return PASSWORD  # reached only if the warning does not stop it

    with pytest.raises(SystemExit) as stop:
        main(["--email", EMAIL], environ={}, ask_password=echoing_prompt, smoke=calls.smoke)
    assert stop.value.code == 2
    assert calls.args == []
    assert "cannot hide the password" in capsys.readouterr().err
