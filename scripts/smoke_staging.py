"""Smoke test of the staging deployment (WBS-10.4, #47).

Checks the deployed frontend and API together, where unit tests cannot see the setup: the API and
its database answer, the frontend's page loads and its bundle contains the configured API base
(it calls the API directly), the frontend has no `/api` rewrite (Q-50: Render keeps routes
removed from `render.yaml`), the API's CORS allows the frontend's origin and refuses another one
(NFR-10), routes need a login, and a test traveler can log in and read their saved routes and
drafts through the API (FR-11, FR-60). Run it from the repository root after a deploy and before
a demo; wake the API first with `scripts/warm_up.py`:

    uv run python scripts/smoke_staging.py --email <test account's e-mail>

The account is a test traveler on staging with a made-up address. Its password comes from the
`ROTALA_SMOKE_PASSWORD` environment variable, or is asked for without showing it; it is never a
command-line argument. The output is one line per check (`OK` or `FAIL` with a fixed reason),
then `SMOKE OK` (exit code 0) or `SMOKE FAILED` (exit code 1). It never shows the password, the
e-mail address, the token, an answer's body or an error's text. Each run logs in once; a wrong
password counts towards the login throttle (NFR-11). It does not plan a trip, which would use one
of the account's daily generations. Redirects are not followed. Only the standard library is used.
"""

import argparse
import getpass
import html.parser
import http.client
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
import warnings
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import NoReturn

API_URL = "https://rotala-api.onrender.com"
WEB_URL = "https://rotala-web.onrender.com"
OTHER_ORIGIN = "https://example.com"  # an origin the API must not allow (NFR-10)
PASSWORD_VARIABLE = "ROTALA_SMOKE_PASSWORD"  # noqa: S105 - a variable name, not a password
REQUEST_TIMEOUT = 60.0  # seconds without data; Render may hold a request while the API starts
MAX_BODY = 10 * 1024 * 1024  # the frontend's bundle is the largest answer, well below this
JAVASCRIPT = ("application/javascript", "text/javascript")
CHECKS = (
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
# The browser requests the frontend makes with extra headers, so each gets a preflight first:
# login (JSON) and planning a trip (JSON with the token).
PREFLIGHTS = (
    ("/api/v1/auth/login", "content-type"),
    ("/api/v1/routes", "authorization,content-type"),
)


@dataclass(frozen=True)
class Answer:
    """One HTTP request's outcome. `status` is None when no complete answer came back."""

    status: int | None
    headers: Mapping[str, str]  # names in lower case
    body: bytes
    detail: str  # "HTTP 401", "no answer (TimeoutError)", ...

    def media_type(self) -> str:
        return self.headers.get("content-type", "").split(";")[0].strip().lower()

    def json(self) -> object:
        try:
            return json.loads(self.body)
        except (ValueError, RecursionError):
            return None

    def allows(self, origin: str) -> bool:
        return self.headers.get("access-control-allow-origin") == origin


Fetch = Callable[..., Answer]


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """Refuses every redirect, so the 3xx answer itself is what a check gets."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(_NoRedirects)


def fetch(
    method: str, url: str, *, headers: Mapping[str, str] | None = None, data: bytes | None = None
) -> Answer:
    """Sends one request to an http or https address and reads at most MAX_BODY bytes of the
    answer. A failure is described by its type only: an error's text can hold a header value
    such as the token, or text the server sent.
    """
    limit = MAX_BODY
    try:
        if urllib.parse.urlsplit(url).scheme not in ("http", "https"):
            return Answer(None, {}, b"", "not an http or https address")
        # http or https only (checked above), and redirects are refused.
        request = urllib.request.Request(  # noqa: S310
            url, data=data, headers=dict(headers or {}), method=method
        )
        try:
            response = _OPENER.open(request, timeout=REQUEST_TIMEOUT)
        except urllib.error.HTTPError as error:  # 3xx (refused redirects), 4xx and 5xx
            response = error
        with response:
            status = response.status
            # A repeated header keeps all its values, so a second allowed origin is seen.
            names = {
                name.lower(): ", ".join(response.headers.get_all(name, ()))
                for name in dict.fromkeys(response.headers.keys())
            }
            body = response.read(limit + 1)
    except (urllib.error.URLError, OSError, http.client.HTTPException, ValueError) as error:
        # refused, timed out, DNS, TLS, an answer broken off or malformed, a bad header value
        reason = error.reason if isinstance(error, urllib.error.URLError) else error
        return Answer(None, {}, b"", f"no answer ({type(reason).__name__})")
    if len(body) > limit:
        return Answer(None, names, b"", f"HTTP {status}, but the answer is over {limit} bytes")
    declared = names.get("content-length", "")
    if declared.isascii() and declared.isdigit() and int(declared) != len(body):
        return Answer(None, names, b"", f"HTTP {status}, but the answer was cut off")
    return Answer(status, names, body, f"HTTP {status}")


class _Scripts(html.parser.HTMLParser):
    """Collects the attributes of the page's `<script>` tags (not those in comments)."""

    def __init__(self) -> None:
        super().__init__()
        self.found: list[dict[str, str | None]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "script":
            self.found.append(dict(attrs))


def module_script(page: bytes) -> str | None:
    """The `src` of the page's first module script: the app's bundle in Vite's build."""
    parser = _Scripts()
    parser.feed(page.decode("utf-8", errors="replace"))
    parser.close()
    for attrs in parser.found:
        source = attrs.get("src")
        if (attrs.get("type") or "").strip().lower() == "module" and source:
            return source
    return None


def _same_origin(url: str, base: str) -> bool:
    first, second = urllib.parse.urlsplit(url), urllib.parse.urlsplit(base)
    return (first.scheme.lower(), first.netloc.lower()) == (
        second.scheme.lower(),
        second.netloc.lower(),
    )


def smoke_test(
    api: str,
    web: str,
    email: str,
    password: str,
    *,
    fetch: Fetch = fetch,
    out: Callable[[str], None] = print,
) -> bool:
    """Runs CHECKS in order against the API at `api` and the frontend at `web`; `out` gets one
    line per check and a summary. Returns whether all passed. Checks NFR-10's CORS allowlist,
    Q-50's direct API calls without an `/api` rewrite, and login (FR-11) and the traveler's
    routes (FR-60) on a deployment (WBS-10.4).
    """
    failed: list[str] = []

    def record(name: str, ok: bool, detail: str) -> None:
        if not ok:
            failed.append(name)
        out(f"{'OK  ' if ok else 'FAIL'}  {name}: {detail}")

    # 1. The API and its database (the readiness check queries the database).
    ready = fetch("GET", f"{api}/health/ready")
    health = _dict(ready.json())
    ok = ready.status == 200 and health.get("status") == "ok" and health.get("database") == "ok"
    record("API ready", ok, ready.detail if ok or ready.status != 200 else "HTTP 200, not ready")

    # 2. The frontend's page, and the bundle it loads.
    home = fetch("GET", f"{web}/")
    is_page = home.status == 200 and home.media_type() == "text/html"
    source = module_script(home.body) if is_page else None
    if home.status != 200:
        record("frontend page", False, home.detail)
    elif not is_page:
        record("frontend page", False, "HTTP 200, but not an HTML page")
    else:
        record("frontend page", source is not None, "HTTP 200" if source else "no module script")

    # 3. The bundle contains the configured API base (VITE_API_BASE_URL) as a string, so browsers
    #    call the API directly and the API sees each user's own address (Q-50, NFR-11).
    record("frontend calls the API directly", *_check_bundle(fetch, api, web, source))

    # 4. No `/api` rewrite: an API path on the frontend is the same single-page app as `/`.
    rewrite = fetch("GET", f"{web}/api/v1/routes")
    same_app = rewrite.status == 200 and rewrite.media_type() == "text/html"
    same_app = same_app and source is not None and module_script(rewrite.body) == source
    detail = rewrite.detail if same_app else f"{rewrite.detail}, not the frontend's app"
    record("no /api rewrite on the frontend", same_app, detail)

    # 5-6. CORS: the preflights a browser sends from the frontend, and one from another origin.
    def preflight(path: str, origin: str, request_headers: str) -> Answer:
        return fetch(
            "OPTIONS",
            f"{api}{path}",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": request_headers,
            },
        )

    problems = []
    for path, request_headers in PREFLIGHTS:
        answer = preflight(path, web, request_headers)
        allowed = {
            h.strip().lower()
            for h in answer.headers.get("access-control-allow-headers", "").split(",")
        }
        if answer.status != 200:
            problems.append(f"{path}: {answer.detail}")
        elif not answer.allows(web) or not set(request_headers.split(",")) <= allowed:
            problems.append(f"{path}: the frontend's origin or headers are not allowed")
    record("CORS allows the frontend", not problems, "; ".join(problems) or "HTTP 200")

    other = preflight(PREFLIGHTS[0][0], OTHER_ORIGIN, PREFLIGHTS[0][1])
    allowed_other = other.headers.get("access-control-allow-origin") in (OTHER_ORIGIN, "*")
    ok = other.status == 400 and not allowed_other
    if allowed_other:
        detail = f"{other.detail}, the other origin is allowed"
    elif other.status != 400:
        detail = f"{other.detail}, not the API's refusal (400)"
    else:
        detail = other.detail
    record("CORS refuses another origin", ok, detail)

    # 7. Without a token the traveler's routes are refused.
    anonymous = fetch("GET", f"{api}/api/v1/routes")
    record("routes need a login", anonymous.status == 401, anonymous.detail)

    # 8. Login, as the frontend sends it and checks the answer (FR-11).
    login = fetch(
        "POST",
        f"{api}/api/v1/auth/login",
        headers={"Content-Type": "application/json", "Origin": web},
        data=json.dumps({"email": email, "password": password}).encode(),
    )
    token = _token(login) if login.status == 200 else None
    if login.status != 200:
        record("login", False, login.detail)
    elif token is None:
        record("login", False, "HTTP 200, but not a bearer token with its expiry")
    elif not login.allows(web):
        token = None
        record("login", False, "HTTP 200, but the answer does not allow the frontend's origin")
    else:
        record("login", True, login.detail)

    # 9. The traveler's routes with the token: the saved routes and the drafts (FR-60).
    if token is None:
        record("my routes", False, "not run, the login failed")
    else:
        mine = fetch(
            "GET",
            f"{api}/api/v1/routes",
            headers={"Authorization": f"Bearer {token}", "Origin": web},
        )
        routes = _dict(mine.json())
        lists = all(isinstance(routes.get(key), list) for key in ("saved", "drafts"))
        if mine.status != 200:
            record("my routes", False, mine.detail)
        elif not lists:
            record("my routes", False, "HTTP 200, but not the routes")
        elif not mine.allows(web):
            record(
                "my routes", False, "HTTP 200, but the answer does not allow the frontend's origin"
            )
        else:
            record("my routes", True, mine.detail)

    if failed:
        out(f"SMOKE FAILED: {len(failed)} of {len(CHECKS)} checks failed.")
        return False
    out(f"SMOKE OK: all {len(CHECKS)} checks passed.")
    return True


def _check_bundle(fetch: Fetch, api: str, web: str, source: str | None) -> tuple[bool, str]:
    if source is None:
        return False, "not run, no page script"
    try:
        bundle_url = urllib.parse.urljoin(f"{web}/", source)
        same_host = _same_origin(bundle_url, web)
    except ValueError:
        return False, "the page's script address is not valid"
    if not same_host:
        return False, "the page's script is on another host"
    bundle = fetch("GET", bundle_url)
    if bundle.status != 200:
        return False, bundle.detail
    if bundle.media_type() not in JAVASCRIPT:
        return False, "HTTP 200, but not JavaScript"
    literal = re.compile(rb"""(["'`])""" + re.escape(api.encode()) + rb"""/*\1""")
    if not literal.search(bundle.body):
        return False, f"HTTP 200, but the bundle does not contain {api}"
    return True, "HTTP 200"


def _token(login: Answer) -> str | None:
    """The access token, if the answer is one the frontend accepts: a bearer token with its
    expiry in seconds (FR-11)."""
    answer = _dict(login.json())
    token, expires_in = answer.get("access_token"), answer.get("expires_in")
    if not (isinstance(token, str) and token and answer.get("token_type") == "bearer"):
        return None
    if isinstance(expires_in, bool) or not isinstance(expires_in, int) or expires_in <= 0:
        return None
    return token


def _dict(document: object) -> dict:
    return document if isinstance(document, dict) else {}


USAGE = (
    "usage: smoke_staging.py --email <test account's e-mail>\n"
    f"The password comes from {PASSWORD_VARIABLE} or is asked for; never pass it as an argument.\n"
)


class _Parser(argparse.ArgumentParser):
    """Its errors print a fixed text, never the arguments: one of them could be a password."""

    def error(self, message: str) -> NoReturn:
        self.exit(2, USAGE)


def main(
    argv: list[str] | None = None,
    *,
    environ: Mapping[str, str] = os.environ,
    ask_password: Callable[[str], str] = getpass.getpass,
    smoke: Callable[[str, str, str, str], bool] = smoke_test,
) -> int:
    parser = _Parser(
        description="Smoke test of the staging deployment (WBS-10.4): frontend, API, CORS, login."
    )
    parser.add_argument(
        "--email",
        required=True,
        help="e-mail address of a test traveler account on staging (made up, never a real one); "
        f"its password comes from {PASSWORD_VARIABLE} or is asked for",
    )
    args = parser.parse_args(argv)
    email = args.email.strip()
    if not email:
        parser.exit(2, "--email must not be blank.\n" + USAGE)
    password = environ.get(PASSWORD_VARIABLE)
    if password is None:
        # getpass shows what is typed when it cannot hide it (with a warning): stop instead.
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            try:
                password = ask_password("Password of the test account: ")
            except getpass.GetPassWarning:
                parser.exit(
                    2, f"This terminal cannot hide the password: set {PASSWORD_VARIABLE}.\n"
                )
    if not password:
        parser.exit(2, f"The password is empty: set {PASSWORD_VARIABLE} or type it when asked.\n")
    return 0 if smoke(API_URL, WEB_URL, email, password) else 1


if __name__ == "__main__":
    raise SystemExit(main())
