"""Performance measurement of NFR-01 to NFR-03 on the deployed system (WBS-10.3, #151).

Follows the measurement rules of the Requirements Specification (notes on NFR-01 to NFR-03): the
20 sample trips and 20 sample edits of `tests/performance/` are sent one after another, after one
untimed warm-up generation; the time runs from sending a request to receiving the whole answer at
this client, and a failed or timed-out request counts as slower than the target. Then the other
API requests are timed in rounds (reading a route, the route list, a place search and a place's
details), and manual edits on their own (a move down and back up, FR-51), as NFR-03 asks.

    uv run python scripts/measure_performance.py --email <test account> --output results.json

Wake the API first with `scripts/warm_up.py`: a cold start of the free tier is excluded from the
targets (EI-08). The run needs 21 generations and 20 text edits of one account, more than FR-29
allows a day, so raise `ROUTE_GENERATIONS_PER_DAY` and `TEXT_EDITS_PER_DAY` on staging to 25 for
the run and set them back afterwards; a 429 stops the run instead of counting as slow. The
password comes from `ROTALA_PERF_PASSWORD` or is asked for without showing it. The output and the
results file hold the timings and verdicts only: never the e-mail address, password, token or an
answer's body. Only the standard library is used.
"""

import argparse
import getpass
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

API_URL = "https://rotala-api.onrender.com"
SAMPLES = Path(__file__).resolve().parent.parent / "tests" / "performance"
PASSWORD_VARIABLE = "ROTALA_PERF_PASSWORD"  # noqa: S105 - a variable name, not a password
TIMEOUT = 60.0  # seconds; a slower answer counts as failed
GENERATION_SECONDS = 30.0  # NFR-01, NFR-02
OTHER_SECONDS = 2.0  # NFR-03
TARGETS = {  # group: (seconds, needed count of 20, or None for 95 % of the requests)
    "NFR-01": (GENERATION_SECONDS, 18),
    "NFR-02": (GENERATION_SECONDS, 18),
    "NFR-03": (OTHER_SECONDS, None),
    "NFR-03 manual": (OTHER_SECONDS, None),
}


@dataclass(frozen=True)
class Reply:
    status: int
    body: Any


@dataclass(frozen=True)
class Timing:
    group: str  # the requirement it measures
    label: str  # what was sent, without personal data
    seconds: float
    ok: bool  # a 2xx answer


class LimitReachedError(Exception):
    """A daily limit (FR-29) answered 429: the run measures nothing more."""


Send = Callable[[str, str, Any], Reply]


def trip_request(sample: Mapping[str, Any], *, today: date) -> dict[str, Any]:
    """The sample as a trip request, starting `start_in_days` after the day of the run."""
    request = {k: v for k, v in sample.items() if k != "start_in_days"}
    request["start_date"] = (today + timedelta(days=sample["start_in_days"])).isoformat()
    return request


def measure(
    send: Send,
    clock: Callable[[], float],
    *,
    trips: Sequence[Mapping[str, Any]],
    edits: Sequence[str],
    today: date,
    rounds: int = 5,
) -> list[Timing]:
    """Time the generations (NFR-01), the text edits (NFR-02) and the other requests (NFR-03)."""
    timings: list[Timing] = []

    def timed(group: str, label: str, method: str, path: str, body: Any = None) -> Reply:
        start = clock()
        reply = send(method, path, body)
        if reply.status == 429:
            raise LimitReachedError(label)
        timings.append(Timing(group, label, clock() - start, 200 <= reply.status < 300))
        return reply

    if trips:
        warm_up = send("POST", "/api/v1/routes", trip_request(trips[0], today=today))
        if warm_up.status == 429:
            raise LimitReachedError("warm-up")
    route: dict[str, Any] | None = None
    for number, sample in enumerate(trips, 1):
        reply = timed(
            "NFR-01",
            f"trip {number}",
            "POST",
            "/api/v1/routes",
            trip_request(sample, today=today),
        )
        if route is None and reply.status == 201:
            route = reply.body
    if route is None:
        return timings

    route_id, version = route["id"], route["version"]
    for number, text in enumerate(edits, 1):
        reply = timed(
            "NFR-02",
            f"edit {number}",
            "POST",
            f"/api/v1/routes/{route_id}/text-edits",
            {"version": version, "text": text},
        )
        if reply.status == 200 and reply.body.get("status") == "applied":
            route = reply.body["route"]
            version = route["version"]

    path = f"/api/v1/routes/{route_id}"
    for _ in range(rounds):
        current = timed("NFR-03", "read route", "GET", path).body or route
        timed("NFR-03", "list routes", "GET", "/api/v1/routes")
        query = urllib.parse.urlencode({"route_id": route_id, "category": "museum"})
        timed("NFR-03", "place search", "GET", f"/api/v1/places/search?{query}")
        visits = [
            s["place_id"]
            for s in current["route"]["days"][0]["stops"]
            if s["kind"] == "visit" and s["place_id"] is not None
        ]
        timed("NFR-03", "place details", "GET", f"{path}/places/{visits[0]}")
        version = current["version"]
        if len(visits) < 2:  # pragma: no cover - a generated day 1 has two visits or more
            continue
        for direction in ("down", "up"):
            reply = timed(
                "NFR-03 manual",
                f"move {direction}",
                "POST",
                f"{path}/visits/{visits[0]}/move",
                {"version": version, "direction": direction},
            )
            if reply.status == 200:
                version = reply.body["version"]
    return timings


def verdicts(timings: Sequence[Timing]) -> list[str]:
    """One line per requirement: how many requests met the target, and PASS or FAIL."""
    lines = []
    for group, (seconds, needed) in TARGETS.items():
        measured = [t for t in timings if t.group == group]
        if not measured:
            continue
        within = sum(t.ok and t.seconds <= seconds for t in measured)
        if needed is None:
            passed = within >= 0.95 * len(measured)
            target = "95%"
        else:
            passed = within >= needed
            target = str(needed)
        lines.append(
            f"{group}: {within} of {len(measured)} within {seconds:g} s (target {target}): "
            + ("PASS" if passed else "FAIL")
        )
    return lines


def write_results(path: Path, timings: Sequence[Timing], *, api_url: str) -> None:
    """The timings and verdicts as JSON, for the Test Specification."""
    document = {
        "api": api_url,
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "verdicts": verdicts(timings),
        "timings": [asdict(t) for t in timings],
    }
    path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")


def http_send(api_url: str, token: str | None) -> Send:  # pragma: no cover - network
    def send(method: str, path: str, body: Any = None) -> Reply:
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(api_url + path, data=data, method=method)  # noqa: S310
        request.add_header("Accept", "application/json")
        if data is not None:
            request.add_header("Content-Type", "application/json")
        if token:
            request.add_header("Authorization", f"Bearer {token}")
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT) as answer:  # noqa: S310
                raw = answer.read()
                return Reply(answer.status, json.loads(raw) if raw else None)
        except urllib.error.HTTPError as error:
            return Reply(error.code, None)
        except (urllib.error.URLError, TimeoutError, OSError):
            return Reply(0, None)

    return send


def main(argv: Sequence[str] | None = None) -> int:  # pragma: no cover - network
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--api", default=API_URL)
    parser.add_argument("--email", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--rounds", type=int, default=5)
    args = parser.parse_args(argv)
    password = os.environ.get(PASSWORD_VARIABLE) or getpass.getpass("Password: ")
    login = http_send(args.api, None)(
        "POST", "/api/v1/auth/login", {"email": args.email, "password": password}
    )
    if login.status != 200:
        print("LOGIN FAILED")
        return 1
    send = http_send(args.api, login.body["access_token"])
    trips = json.loads((SAMPLES / "sample_trips.json").read_text(encoding="utf-8"))
    edits = json.loads((SAMPLES / "sample_edits.json").read_text(encoding="utf-8"))
    try:
        timings = measure(
            send, time.monotonic, trips=trips, edits=edits, today=date.today(), rounds=args.rounds
        )
    except LimitReachedError as stopped:
        print(f"STOPPED: a daily limit answered 429 at {stopped}; raise the limits on staging")
        return 1
    write_results(args.output, timings, api_url=args.api)
    for line in verdicts(timings):
        print(line)
    return 0 if all(line.endswith("PASS") for line in verdicts(timings)) else 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
