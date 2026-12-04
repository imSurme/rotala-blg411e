"""Wake the deployed API before the demo (NFR-06, R-01; WBS-10.4, #47).

Render's free plan stops the API after 15 minutes without requests, and Neon suspends an idle
database; the first request then takes about a minute. Run this 10 minutes before the demo
(NFR-06), from the repository root:

    uv run python scripts/warm_up.py                               # the staging API (the demo)
    uv run python scripts/warm_up.py --url http://localhost:8000   # e.g. the API in Docker Compose

It asks the liveness check (`/health`) until the API answers, which wakes it, and then the
readiness check (`/health/ready`) until the database answers too. Exit code 0: both passed
within the time limit (`--timeout`, default 180 seconds); no request starts or runs past it.
Exit code 1: one did not; the message names it and its last answer, and the demo then runs
locally (R-01's fallback). Redirects are not followed: only the named API's own answer counts.
Only the standard library is used, so the script needs nothing but Python.
"""

import argparse
import http.client
import json
import math
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass

STAGING_URL = "https://rotala-api.onrender.com"
LIVENESS = {"status": "ok"}  # what `/health` answers (backend/app/api/routes/health.py)
READINESS = {"status": "ok", "database": "ok"}  # what `/health/ready` answers
CHECKS = (("liveness", "/health", LIVENESS), ("readiness", "/health/ready", READINESS))
DEFAULT_TIMEOUT = 180.0  # seconds for the whole warm-up
REQUEST_TIMEOUT = 60.0  # Render may hold the first request while the API starts
RETRY_INTERVAL = 5.0  # seconds between two requests to a check that did not pass
MAX_BODY = 64 * 1024  # a health answer is a few bytes; anything longer is not one
FALLBACK = (
    "Run the demo locally instead (R-01): docker compose up --build for the database and the "
    "API, then npm run dev in frontend/ (http://localhost:5173)."
)


@dataclass(frozen=True)
class Answer:
    """One request to a health check: whether it passed, and what came back."""

    ok: bool
    detail: str  # "HTTP 503", "no answer (timed out)", ...


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """Refuses every redirect, so the 3xx answer itself is what the check gets."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(_NoRedirects)


def ask(url: str, timeout: float, expected: Mapping[str, str]) -> Answer:
    """Asks one health check once, for at most `timeout` seconds in all. It passes only with
    HTTP 200 and a JSON object holding the `expected` fields, so neither a proxy's page shown
    while the API starts nor the liveness answer in place of the readiness one passes.
    Implements the warm-up check of NFR-06.
    """
    try:
        scheme = urllib.parse.urlsplit(url).scheme
    except ValueError:
        scheme = ""
    if scheme not in ("http", "https"):
        return Answer(ok=False, detail="not an http or https address")
    # The socket timeout limits each wait, not the whole request (a body can arrive byte by
    # byte), so the request runs in a thread that is given up after `timeout`.
    outcome: list[Answer | BaseException] = []

    def request() -> None:
        try:
            outcome.append(_ask_once(url, timeout, expected))
        except BaseException as error:  # handed to the caller below
            outcome.append(error)

    worker = threading.Thread(target=request, daemon=True)
    worker.start()
    worker.join(timeout)
    if not outcome:
        return Answer(ok=False, detail=f"no answer (nothing complete within {timeout:.1f} s)")
    if isinstance(outcome[0], BaseException):
        raise outcome[0]
    return outcome[0]


def _ask_once(url: str, timeout: float, expected: Mapping[str, str]) -> Answer:
    try:
        # http or https only: `ask` checked the scheme, and redirects are refused.
        with _OPENER.open(url, timeout=timeout) as response:
            status = response.status
            body = response.read(MAX_BODY + 1)
    except urllib.error.HTTPError as error:  # 3xx, 4xx and 5xx answers
        error.close()
        return Answer(ok=False, detail=f"HTTP {error.code}")
    except (urllib.error.URLError, OSError, http.client.HTTPException, ValueError) as error:
        # refused, timed out, DNS, TLS, an answer broken off or malformed
        reason = error.reason if isinstance(error, urllib.error.URLError) else error
        return Answer(ok=False, detail=f"no answer ({str(reason) or type(reason).__name__})")
    if status == 200 and len(body) <= MAX_BODY and _has_fields(body, expected):
        return Answer(ok=True, detail="HTTP 200")
    return Answer(ok=False, detail=f"HTTP {status}, but not the health check's answer")


def _has_fields(body: bytes, expected: Mapping[str, str]) -> bool:
    try:
        document = json.loads(body)
    except (ValueError, RecursionError):  # not JSON (or not UTF-8), or nested too deeply
        return False
    return isinstance(document, dict) and all(
        document.get(key) == value for key, value in expected.items()
    )


def wait_for(
    name: str,
    url: str,
    expected: Mapping[str, str],
    deadline: float,
    *,
    ask: Callable[[str, float, Mapping[str, str]], Answer],
    clock: Callable[[], float],
    sleep: Callable[[float], None],
    out: Callable[[str], None],
) -> Answer:
    """Asks `url` until it passes or `deadline` (on `clock`) is reached; returns the last
    answer. No request starts at or after the deadline, and each one gets only the time left.
    """
    answer = Answer(ok=False, detail="no time left")
    while (remaining := deadline - clock()) > 0:
        answer = ask(url, min(REQUEST_TIMEOUT, remaining), expected)
        if answer.ok:
            return answer
        remaining = deadline - clock()
        if remaining <= 0:
            break
        out(f"{name}: {answer.detail}, asking again")
        sleep(min(RETRY_INTERVAL, remaining))
    return answer


def warm_up(
    base_url: str,
    timeout: float,
    *,
    ask: Callable[[str, float, Mapping[str, str]], Answer] = ask,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    out: Callable[[str], None] = print,
) -> bool:
    """Wakes the API at `base_url`: liveness first, then readiness, both within `timeout`
    seconds. Returns whether both passed; `out` gets one line per step. Implements NFR-06
    (warm-up through the liveness and readiness checks) for R-01.
    """
    start = clock()
    deadline = start + timeout
    for name, path, expected in CHECKS:
        answer = wait_for(
            name, base_url + path, expected, deadline, ask=ask, clock=clock, sleep=sleep, out=out
        )
        if not answer.ok:
            out(
                f"NOT READY: the {name} check ({path}) did not pass within {timeout:g} s; "
                f"last answer: {answer.detail}."
            )
            out(FALLBACK)
            return False
        out(f"{name} OK after {clock() - start:.0f} s")
    out(f"READY: {base_url} answers. On Render it sleeps again after 15 minutes without requests.")
    return True


def base_url(value: str) -> str:
    """The address of an API: http or https, a host and an optional port, nothing after it
    (argparse type). Errors never repeat the value, in case it holds a password.
    """
    try:
        parts = urllib.parse.urlsplit(value)
        _ = parts.port  # raises ValueError for a port that is not a number from 0 to 65535
    except ValueError:
        raise argparse.ArgumentTypeError("is not a valid address") from None
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise argparse.ArgumentTypeError("must be an http:// or https:// address with a host")
    if parts.username is not None or parts.password is not None:
        raise argparse.ArgumentTypeError("must not contain a user name or password")
    if parts.path not in ("", "/") or parts.query or parts.fragment:
        raise argparse.ArgumentTypeError(
            f"must be only the API's address, without a path, e.g. {STAGING_URL}"
        )
    return f"{parts.scheme}://{parts.netloc}"


def positive_seconds(value: str) -> float:
    """A positive, finite number of seconds (argparse type)."""
    try:
        seconds = float(value)
    except ValueError:
        raise argparse.ArgumentTypeError("must be a number of seconds") from None
    if not (math.isfinite(seconds) and seconds > 0):
        raise argparse.ArgumentTypeError("must be a number of seconds above 0")
    return seconds


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Wake the deployed API before the demo (NFR-06, R-01)."
    )
    parser.add_argument(
        "--url",
        type=base_url,
        default=STAGING_URL,
        help=f"the API's address (default: {STAGING_URL})",
    )
    parser.add_argument(
        "--timeout",
        type=positive_seconds,
        default=DEFAULT_TIMEOUT,
        help=f"seconds for the whole warm-up (default: {DEFAULT_TIMEOUT:g})",
    )
    args = parser.parse_args(argv)
    return 0 if warm_up(args.url, args.timeout) else 1


if __name__ == "__main__":
    raise SystemExit(main())
