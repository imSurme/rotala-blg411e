"""WBS-10.3 (#151): the performance measurement of NFR-01 to NFR-03, with a fake API and clock."""

import json
from collections.abc import Mapping
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from scripts import measure_performance as perf

SAMPLES = Path(__file__).resolve().parents[2] / "performance"


class FakeApi:
    """Answers like the API; each request advances the clock by the seconds given for its kind."""

    def __init__(self, seconds: Mapping[str, float] | None = None) -> None:
        self.now = 0.0
        self.seconds = {"generate": 10.0, "edit": 5.0, "other": 0.5, **(seconds or {})}
        self.calls: list[tuple[str, str, Any]] = []
        self.version = 1
        self.generations = 0
        self.statuses: dict[str, int] = {}

    def clock(self) -> float:
        return self.now

    def route(self) -> dict[str, Any]:
        stops = [
            {"kind": "visit", "place_id": 11},
            {"kind": "meal", "place_id": None},
            {"kind": "visit", "place_id": 12},
        ]
        return {"id": "r-1", "version": self.version, "route": {"days": [{"stops": stops}]}}

    def send(self, method: str, path: str, body: Any = None) -> perf.Reply:
        self.calls.append((method, path, body))
        if method == "POST" and path == "/api/v1/routes":
            kind = "generate"
            self.generations += 1
            reply = perf.Reply(self.statuses.get(kind, 201), self.route())
        elif path.endswith("/text-edits"):
            kind = "edit"
            self.version += 1
            answer = {"status": "applied", "route": self.route()}
            reply = perf.Reply(self.statuses.get(kind, 200), answer)
        elif path.endswith("/move"):
            kind = "other"
            assert body["version"] == self.version
            self.version += 1
            reply = perf.Reply(self.statuses.get("move", 200), self.route())
        elif method == "GET" and path == "/api/v1/routes/r-1":
            kind = "other"
            reply = perf.Reply(200, self.route())
        else:
            kind = "other"
            reply = perf.Reply(200, {"routes": []})
        self.now += self.seconds[kind]
        return reply


def trips(n: int = 20) -> list[dict[str, Any]]:
    return [{"day_count": 3, "pace": "normal", "start_in_days": 14} for _ in range(n)]


def edits(n: int = 20) -> list[str]:
    return [f"edit {i}" for i in range(n)]


def run(api: FakeApi, **kwargs: Any) -> list[perf.Timing]:
    return perf.measure(
        api.send,
        api.clock,
        trips=kwargs.get("trips", trips()),
        edits=kwargs.get("edits", edits()),
        today=date(2026, 12, 23),
        rounds=kwargs.get("rounds", 5),
    )


def test_twenty_generations_are_timed_after_one_untimed_warm_up() -> None:
    api = FakeApi()

    timings = run(api)

    assert api.generations == 21
    generation = [t for t in timings if t.group == "NFR-01"]
    assert len(generation) == 20
    assert all(t.seconds == 10.0 and t.ok for t in generation)


def test_the_start_date_is_set_from_the_day_of_the_run() -> None:
    api = FakeApi()

    run(api)

    body = api.calls[0][2]
    assert body["start_date"] == "2027-01-06"  # 14 days after 23 Dec
    assert "start_in_days" not in body


def test_the_edits_follow_the_route_version() -> None:
    api = FakeApi()

    timings = run(api)

    sent = [body["version"] for method, path, body in api.calls if path.endswith("/text-edits")]
    assert sent == list(range(1, 21))
    assert sum(t.group == "NFR-02" for t in timings) == 20


def test_other_requests_and_manual_edits_are_timed_separately() -> None:
    api = FakeApi()

    timings = run(api, rounds=2)

    assert sum(t.group == "NFR-03" for t in timings) == 2 * 4
    assert sum(t.group == "NFR-03 manual" for t in timings) == 2 * 2
    moves = [body["direction"] for method, path, body in api.calls if path.endswith("/move")]
    assert moves == ["down", "up", "down", "up"]


def test_a_failed_request_counts_as_slower_than_the_target() -> None:
    api = FakeApi()
    api.statuses["generate"] = 503

    timings = run(api, edits=[])

    assert not any(t.ok for t in timings if t.group == "NFR-01")
    lines = perf.verdicts(timings)
    assert "NFR-01: 0 of 20 within 30 s (target 18): FAIL" in lines


def test_the_verdicts_use_the_targets_of_the_requirements() -> None:
    fast = run(FakeApi())
    slow = run(FakeApi({"generate": 31.0, "other": 2.5}))

    assert perf.verdicts(fast) == [
        "NFR-01: 20 of 20 within 30 s (target 18): PASS",
        "NFR-02: 20 of 20 within 30 s (target 18): PASS",
        "NFR-03: 20 of 20 within 2 s (target 95%): PASS",
        "NFR-03 manual: 10 of 10 within 2 s (target 95%): PASS",
    ]
    assert "NFR-01: 0 of 20 within 30 s (target 18): FAIL" in perf.verdicts(slow)
    assert "NFR-03: 0 of 20 within 2 s (target 95%): FAIL" in perf.verdicts(slow)


def test_a_daily_limit_stops_the_run_instead_of_counting_as_slow() -> None:
    api = FakeApi()
    api.statuses["generate"] = 429

    with pytest.raises(perf.LimitReachedError):
        run(api)


def test_the_results_name_no_personal_data(tmp_path: Path) -> None:
    timings = run(FakeApi())
    out = tmp_path / "results.json"

    perf.write_results(out, timings, api_url="https://rotala-api.onrender.com")

    saved = json.loads(out.read_text(encoding="utf-8"))
    assert saved["verdicts"] == perf.verdicts(timings)
    assert {"group", "label", "seconds", "ok"} == set(saved["timings"][0])
    assert "token" not in out.read_text(encoding="utf-8").lower()


def test_the_samples_cover_the_trip_values() -> None:
    """NFR-01's measurement rules: 20 requests covering all paces, budget levels and visitor
    types, with and without accommodation; and 20 edits for NFR-02."""
    sample_trips = json.loads((SAMPLES / "sample_trips.json").read_text(encoding="utf-8"))
    sample_edits = json.loads((SAMPLES / "sample_edits.json").read_text(encoding="utf-8"))

    assert len(sample_trips) == 20
    assert len(sample_edits) == 20
    assert {t["pace"] for t in sample_trips} == {"relaxed", "normal", "intensive"}
    assert {t["budget_level"] for t in sample_trips} == {"economy", "mid_range", "high"}
    assert {t["visitor_type"] for t in sample_trips} == {"foreign", "citizen"}
    assert {"accommodation" in t for t in sample_trips} == {True, False}
    assert all(t["day_count"] == 3 for t in sample_trips)
    assert all(isinstance(e, str) and e.strip() for e in sample_edits)


def test_every_sample_trip_is_a_valid_trip_request() -> None:
    from app.schemas.trip import TripRequest

    sample_trips = json.loads((SAMPLES / "sample_trips.json").read_text(encoding="utf-8"))
    for sample in sample_trips:
        TripRequest.model_validate(perf.trip_request(sample, today=date(2026, 12, 23)))
