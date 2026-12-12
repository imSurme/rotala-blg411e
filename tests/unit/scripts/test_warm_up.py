"""The warm-up script run 10 minutes before the demo (NFR-06, R-01; WBS-10.4, #47).

`ask` is tested against a real HTTP server on localhost; the waiting logic of `warm_up` with a
made-up clock, so no test waits for the deadline in real time.
"""

import json
import socket
import threading
import time
from collections.abc import Iterator, Mapping
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from scripts.warm_up import (
    LIVENESS,
    MAX_BODY,
    READINESS,
    STAGING_URL,
    Answer,
    ask,
    main,
    warm_up,
)

LIVE = (200, "application/json", json.dumps({"status": "ok"}))
READY = (200, "application/json", json.dumps({"status": "ok", "database": "ok"}))
DB_DOWN = (
    503,
    "application/json",
    json.dumps({"status": "unavailable", "database": "unreachable"}),
)
WAKING_PAGE = (200, "text/html", "<html><body>Service waking up</body></html>")
BAD_GATEWAY = (502, "text/plain", "Bad Gateway")


@pytest.fixture(autouse=True)
def no_proxy_for_localhost(monkeypatch: pytest.MonkeyPatch) -> None:
    """A proxy set on the machine must not carry the requests to the local test server."""
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")


class FakeApi:
    """A local server that gives each path its scripted answers in turn and then the last one.

    `stall` holds an answer back until the test ends: before the headers (`"headers"`), or
    after them, sending the body one byte at a time (`"body"`).
    """

    def __init__(self) -> None:
        self.answers: dict[str, list[tuple[int, str, str]]] = {}
        self.redirects: dict[str, str] = {}
        self.asked: list[str] = []
        self.stall: str | None = None
        self.release = threading.Event()
        api = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                api.asked.append(self.path)
                if self.path in api.redirects:
                    self.send_response(302)
                    self.send_header("Location", api.redirects[self.path])
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                if api.stall == "headers":
                    api.release.wait(10)
                script = api.answers.get(self.path, [(404, "text/plain", "Not Found")])
                status, content_type, body = script.pop(0) if len(script) > 1 else script[0]
                data = body.encode()
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                if api.stall != "body":
                    self.wfile.write(data)
                    return
                for byte in data:
                    if api.release.wait(0.3):
                        return
                    self.wfile.write(bytes([byte]))
                    self.wfile.flush()

            def log_message(self, *args: object) -> None:  # keep the test output quiet
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"


@pytest.fixture
def api() -> Iterator[FakeApi]:
    fake = FakeApi()
    thread = threading.Thread(target=fake.server.serve_forever, daemon=True)
    thread.start()
    yield fake
    fake.release.set()
    fake.server.shutdown()
    fake.server.server_close()


class FakeTime:
    """A clock that moves only when the code under test sleeps or a fake request takes time."""

    def __init__(self) -> None:
        self.now = 0.0

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def scripted_ask(script: dict[str, list[Answer]], fake_time: FakeTime, cost: float = 1.0):
    """An `ask` that answers from a script per path. Every request takes `cost` seconds, or
    gives no answer when its timeout is shorter, as a real request would."""
    asked: list[tuple[str, float]] = []

    def fake_ask(url: str, timeout: float, expected: Mapping[str, str]) -> Answer:
        path = url.removeprefix("https://api.test")
        asked.append((path, timeout))
        if cost > timeout:
            fake_time.now += timeout
            return Answer(ok=False, detail="no answer (timed out)")
        fake_time.now += cost
        answers = script[path]
        return answers.pop(0) if len(answers) > 1 else answers[0]

    return fake_ask, asked


def run(script: dict[str, list[Answer]], timeout: float, fake_time: FakeTime, cost: float = 1.0):
    """Runs `warm_up` against a scripted API on the made-up clock."""
    fake_ask, asked = scripted_ask(script, fake_time, cost)
    lines: list[str] = []
    ready = warm_up(
        "https://api.test",
        timeout,
        ask=fake_ask,
        clock=fake_time.clock,
        sleep=fake_time.sleep,
        out=lines.append,
    )
    return ready, asked, lines


OK = Answer(ok=True, detail="HTTP 200")
UNAVAILABLE = Answer(ok=False, detail="HTTP 503")
NO_ANSWER = Answer(ok=False, detail="no answer (connection refused)")


# --- ask: one request to a real server --------------------------------------------------------


def test_the_liveness_answer_counts(api: FakeApi) -> None:
    api.answers["/health"] = [LIVE]

    assert ask(api.url + "/health", 5, LIVENESS) == Answer(ok=True, detail="HTTP 200")


def test_the_readiness_answer_counts(api: FakeApi) -> None:
    api.answers["/health/ready"] = [READY]

    assert ask(api.url + "/health/ready", 5, READINESS).ok


def test_readiness_needs_the_database_too(api: FakeApi) -> None:
    # A proxy that sends both paths to /health must not pass for a reachable database.
    api.answers["/health/ready"] = [LIVE]

    answer = ask(api.url + "/health/ready", 5, READINESS)

    assert not answer.ok
    assert answer.detail.startswith("HTTP 200")


def test_an_error_status_does_not_count(api: FakeApi) -> None:
    api.answers["/health/ready"] = [DB_DOWN]

    assert ask(api.url + "/health/ready", 5, READINESS) == Answer(ok=False, detail="HTTP 503")


def test_a_200_page_that_is_not_the_health_answer_does_not_count(api: FakeApi) -> None:
    # A proxy's "waking up" page must not pass for a running API.
    api.answers["/health"] = [WAKING_PAGE]

    answer = ask(api.url + "/health", 5, LIVENESS)

    assert not answer.ok
    assert answer.detail.startswith("HTTP 200")


@pytest.mark.parametrize("body", ["[]", "null", '"ok"'])
def test_json_that_is_not_an_object_does_not_count(api: FakeApi, body: str) -> None:
    api.answers["/health"] = [(200, "application/json", body)]

    assert not ask(api.url + "/health", 5, LIVENESS).ok


def test_an_answer_longer_than_a_health_answer_does_not_count(api: FakeApi) -> None:
    # Valid JSON padded past MAX_BODY: whatever sends it is not the health check.
    api.answers["/health"] = [(200, "application/json", '{"status": "ok"}' + " " * MAX_BODY)]

    answer = ask(api.url + "/health", 5, LIVENESS)

    assert not answer.ok
    assert answer.detail.startswith("HTTP 200")


def test_a_redirect_is_not_followed(api: FakeApi) -> None:
    # Another address, even one that would answer, must not answer for the API that was named.
    api.answers["/elsewhere"] = [LIVE]
    api.redirects["/health"] = api.url + "/elsewhere"

    answer = ask(api.url + "/health", 5, LIVENESS)

    assert answer == Answer(ok=False, detail="HTTP 302")
    assert api.asked == ["/health"]


def test_only_http_and_https_are_asked(tmp_path) -> None:
    health = tmp_path / "health"
    health.write_text('{"status": "ok"}', encoding="utf-8")

    assert ask(health.as_uri(), 5, LIVENESS) == Answer(
        ok=False, detail="not an http or https address"
    )


def test_no_server_gives_no_answer() -> None:
    with socket.socket() as probe:  # bound but not listening: refused, and no one else gets it
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]

        answer = ask(f"http://127.0.0.1:{port}/health", 5, LIVENESS)

    assert not answer.ok
    assert answer.detail.startswith("no answer (")
    assert answer.detail != "no answer ()"


def test_an_answer_held_back_is_given_up_after_the_timeout(api: FakeApi) -> None:
    api.answers["/health"] = [LIVE]
    api.stall = "headers"

    started = time.monotonic()
    answer = ask(api.url + "/health", 0.5, LIVENESS)

    assert not answer.ok
    assert answer.detail.startswith("no answer")
    assert time.monotonic() - started < 1.5


def test_a_body_sent_slowly_is_given_up_after_the_timeout(api: FakeApi) -> None:
    # Each byte comes within the socket timeout, so only a limit on the whole request stops it.
    api.answers["/health"] = [LIVE]
    api.stall = "body"

    started = time.monotonic()
    answer = ask(api.url + "/health", 0.5, LIVENESS)

    assert not answer.ok
    assert answer.detail.startswith("no answer")
    assert time.monotonic() - started < 1.5


# --- warm_up: the waiting logic, with a made-up clock -----------------------------------------


def test_a_sleeping_api_is_asked_until_it_wakes_then_the_database_is_checked() -> None:
    ready, asked, lines = run(
        {"/health": [NO_ANSWER, UNAVAILABLE, OK], "/health/ready": [OK]}, 180, FakeTime()
    )

    assert ready
    assert [path for path, _ in asked] == ["/health", "/health", "/health", "/health/ready"]
    assert lines[-1].startswith("READY")


def test_each_check_is_reported_as_it_passes() -> None:
    _, _, lines = run({"/health": [OK], "/health/ready": [OK]}, 180, FakeTime())

    assert lines[0].startswith("liveness OK")
    assert lines[1].startswith("readiness OK")


def test_a_database_that_stays_down_fails_at_the_deadline_with_the_fallback() -> None:
    fake_time = FakeTime()

    ready, _, lines = run({"/health": [OK], "/health/ready": [UNAVAILABLE]}, 60, fake_time)

    assert not ready
    assert fake_time.now == 60
    failure = "\n".join(lines[-2:])
    assert "readiness" in failure
    assert "/health/ready" in failure
    assert "HTTP 503" in failure
    # The fallback is the release build in Docker Compose (#121), set up as the README says.
    assert "docker compose up --build" in failure
    assert "http://localhost:8080" in failure
    assert '"Demo fallback"' in failure
    assert "npm run dev" not in failure


def test_an_api_that_never_wakes_fails_at_the_deadline() -> None:
    fake_time = FakeTime()

    ready, asked, lines = run({"/health": [NO_ANSWER]}, 30, fake_time)

    assert not ready
    assert {path for path, _ in asked} == {"/health"}  # readiness is never asked
    assert fake_time.now == 30
    assert "liveness" in lines[-2]
    assert "no answer" in lines[-2]


def test_no_request_starts_or_runs_past_the_deadline() -> None:
    # A hanging API: each request waits at most for the time that is left.
    fake_time = FakeTime()

    ready, asked, _ = run({"/health": [NO_ANSWER]}, 100, fake_time, cost=1000.0)

    assert not ready
    assert [seconds for _, seconds in asked] == [60, 35]
    assert fake_time.now == 100


def test_a_short_time_limit_is_kept() -> None:
    fake_time = FakeTime()

    ready, asked, _ = run({"/health": [OK], "/health/ready": [OK]}, 0.5, fake_time)

    assert not ready  # each fake request takes a second
    assert asked == [("/health", 0.5)]
    assert fake_time.now == 0.5


def test_a_late_liveness_answer_leaves_readiness_the_rest_of_the_time() -> None:
    fake_time = FakeTime()

    ready, asked, _ = run({"/health": [OK], "/health/ready": [OK]}, 1.5, fake_time)

    assert not ready  # readiness has half a second left and its request takes one
    assert asked == [("/health", 1.5), ("/health/ready", 0.5)]
    assert fake_time.now == 1.5


def test_a_check_left_without_time_is_named() -> None:
    ready, asked, lines = run({"/health": [OK], "/health/ready": [OK]}, 1.0, FakeTime())

    assert not ready
    assert [path for path, _ in asked] == ["/health"]
    assert "readiness" in lines[-2]
    assert "no time left" in lines[-2]


# --- main: the command line ---------------------------------------------------------------------


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, float]]:
    """The warm-ups `main` starts, recorded instead of run."""
    calls: list[tuple[str, float]] = []
    monkeypatch.setattr(
        "scripts.warm_up.warm_up", lambda url, timeout: calls.append((url, timeout)) or True
    )
    return calls


def test_the_default_target_is_the_staging_api_for_three_minutes(
    started: list[tuple[str, float]],
) -> None:
    assert main([]) == 0
    assert started == [(STAGING_URL, 180.0)]
    assert STAGING_URL == "https://rotala-api.onrender.com"


def test_a_trailing_slash_is_dropped(started: list[tuple[str, float]]) -> None:
    main(["--url", "http://localhost:8000/"])

    assert started == [("http://localhost:8000", 180.0)]


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "ftp://example.org",
        "localhost:8000",
        "http://",
        "https://[",
        "http://localhost:99999",
        "https://rotala-api.onrender.com/docs",
        "https://rotala-api.onrender.com?token=x",
        "https://rotala-api.onrender.com#top",
    ],
)
def test_only_the_address_of_an_api_is_accepted(url: str, started: list[tuple[str, float]]) -> None:
    with pytest.raises(SystemExit) as stopped:
        main(["--url", url])

    assert stopped.value.code == 2
    assert started == []


def test_a_password_in_the_address_is_refused_without_repeating_it(
    started: list[tuple[str, float]], capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit):
        main(["--url", "https://user:s3cret@rotala-api.onrender.com"])

    assert started == []
    assert "s3cret" not in capsys.readouterr().err


@pytest.mark.parametrize("timeout", ["0", "-5", "soon", "nan", "inf"])
def test_the_time_limit_must_be_a_positive_number(
    timeout: str, started: list[tuple[str, float]]
) -> None:
    with pytest.raises(SystemExit) as stopped:
        main(["--timeout", timeout])

    assert stopped.value.code == 2
    assert started == []


def test_a_waking_api_gives_exit_code_0(
    api: FakeApi, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    api.answers["/health"] = [BAD_GATEWAY, WAKING_PAGE, LIVE]
    api.answers["/health/ready"] = [READY]
    monkeypatch.setattr("scripts.warm_up.RETRY_INTERVAL", 0.01)

    assert main(["--url", api.url, "--timeout", "5"]) == 0
    assert api.asked == ["/health", "/health", "/health", "/health/ready"]
    assert "READY" in capsys.readouterr().out


def test_a_database_that_stays_down_gives_exit_code_1(
    api: FakeApi, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    api.answers["/health"] = [LIVE]
    api.answers["/health/ready"] = [DB_DOWN]
    monkeypatch.setattr("scripts.warm_up.RETRY_INTERVAL", 0.05)

    assert main(["--url", api.url, "--timeout", "1"]) == 1
    assert api.asked[0] == "/health"
    assert "/health/ready" in api.asked
    out = capsys.readouterr().out
    assert "NOT READY" in out
    assert "readiness" in out
    assert "HTTP 503" in out
    assert "docker compose up" in out
