"""WBS-10.3 (#151): the performance measurement of NFR-01 to NFR-03, with a fake API and clock."""

import json
import urllib.request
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
        self.edit_statuses: list[str] = []
        self.fallback_on_generations: set[int] = set()
        self.fallback_on_edits: set[int] = set()
        self.days_template: list[dict[str, Any]] | None = None
        self.search_places: list[dict[str, Any]] = [{"id": 99, "name": "Candidate Museum"}]
        self.fail_get_after_edits: int | None = None
        self.edit_calls = 0
        self.warm_up_status: int | None = None
        self.override_bodies: dict[str, Any] = {}
        self.override_errors: dict[str, str] = {}
        self.stop_429_at_call: int | None = None

    def clock(self) -> float:
        return self.now

    def route(self, *, warnings: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        days = self.days_template
        if days is None:
            days = [
                {
                    "day_number": 1,
                    "stops": [
                        {"kind": "visit", "place_id": 11},
                        {"kind": "meal", "place_id": None},
                        {"kind": "visit", "place_id": 12},
                    ],
                }
            ]
        return {
            "id": "r-1",
            "version": self.version,
            "route": {"days": days, "warnings": warnings or []},
        }

    def send(self, method: str, path: str, body: Any = None) -> perf.Reply:
        self.calls.append((method, path, body))
        if self.stop_429_at_call is not None and len(self.calls) == self.stop_429_at_call:
            return perf.Reply(429, {"detail": "limit"})
        if method == "POST" and path == "/api/v1/routes":
            kind = "generate"
            self.generations += 1
            if self.generations == 1 and self.warm_up_status is not None:
                status = self.warm_up_status
            else:
                status = self.statuses.get(kind, 201)
            warnings = (
                [{"code": "EXPLANATIONS_UNAVAILABLE"}]
                if self.generations in self.fallback_on_generations
                else []
            )
            payload = self.override_bodies.get(kind, self.route(warnings=warnings))
            reply = perf.Reply(status, payload, error=self.override_errors.get(kind))
        elif path.endswith("/text-edits"):
            kind = "edit"
            self.edit_calls += 1
            edit_status = (
                self.edit_statuses[self.edit_calls - 1]
                if self.edit_calls <= len(self.edit_statuses)
                else "applied"
            )
            status = self.statuses.get(kind, 200)
            warnings = (
                [{"code": "EXPLANATIONS_UNAVAILABLE"}]
                if self.edit_calls in self.fallback_on_edits
                else []
            )
            if edit_status == "applied" and status == 200:
                self.version += 1
                answer: Any = {"status": "applied", "route": self.route(warnings=warnings)}
            else:
                answer = {"status": edit_status, "notices": []}
            payload = self.override_bodies.get(kind, answer)
            reply = perf.Reply(status, payload, error=self.override_errors.get(kind))
        elif path.endswith("/move"):
            kind = "other"
            status = self.statuses.get("move", 200)
            if status == 200:
                assert body["version"] == self.version
                self.version += 1
            reply = perf.Reply(status, self.route() if status == 200 else {"detail": "err"})
        elif method == "POST" and path == "/api/v1/routes/r-1/visits":
            kind = "other"
            status = self.statuses.get("add_visit", 200)
            if status == 200:
                assert body["version"] == self.version
                self.version += 1
            reply = perf.Reply(status, self.route() if status == 200 else {"detail": "err"})
        elif method == "DELETE" and "/visits/" in path:
            kind = "other"
            status = self.statuses.get("remove_visit", 200)
            if status == 200:
                assert f"version={self.version}" in path
                self.version += 1
            reply = perf.Reply(status, self.route() if status == 200 else {"detail": "err"})
        elif method == "GET" and path == "/api/v1/routes/r-1":
            kind = "other"
            if (
                self.fail_get_after_edits is not None
                and self.edit_calls >= self.fail_get_after_edits
            ):
                reply = perf.Reply(self.statuses.get("get_route", 500), {"detail": "boom"})
            else:
                reply = perf.Reply(
                    self.statuses.get("get_route", 200),
                    self.override_bodies.get("get_route", self.route()),
                    error=self.override_errors.get("get_route"),
                )
        elif path.startswith("/api/v1/places/search"):
            kind = "other"
            reply = perf.Reply(self.statuses.get("search", 200), {"places": self.search_places})
        elif path.startswith("/api/v1/routes/r-1/places/"):
            kind = "other"
            reply = perf.Reply(self.statuses.get("place_details", 200), {"place_id": 11})
        else:
            kind = "other"
            reply = perf.Reply(200, {"saved": [], "drafts": []})
        self.now += self.seconds[kind]
        return reply


def trips(n: int = 20, *, day_count: int = 3) -> list[dict[str, Any]]:
    return [{"day_count": day_count, "pace": "normal", "start_in_days": 14} for _ in range(n)]


def edits(n: int = 20) -> list[dict[str, Any]]:
    return [
        {
            "text": f"edit {i}",
            "language": "en",
            "operation": "set_budget",
            "triggers_regeneration": False,
            "exercises_validation": False,
            "expected_statuses": ["applied"],
        }
        for i in range(n)
    ]


def run(api: FakeApi, **kwargs: Any) -> perf.MeasurementResult:
    return perf.measure(
        api.send,
        api.clock,
        trips=kwargs.get("trips", trips()),
        edits=kwargs.get("edits", edits()),
        today=kwargs.get("today", date(2026, 12, 23)),
        rounds=kwargs.get("rounds", 5),
    )


def test_twenty_generations_are_timed_after_one_untimed_warm_up() -> None:
    api = FakeApi()

    result = run(api)

    assert api.generations == 21
    generation = [t for t in result.timings if t.group == "NFR-01"]
    assert len(generation) == 20
    assert all(t.seconds == 10.0 and t.ok and t.http_status == 201 for t in generation)
    assert result.warm_up["ok"] is True
    assert result.warm_up["http_status"] == 201


def test_the_start_date_is_set_from_the_day_of_the_run() -> None:
    api = FakeApi()

    result = run(api)

    body = api.calls[0][2]
    assert body["start_date"] == "2027-01-06"  # 14 days after 23 Dec
    assert "start_in_days" not in body
    assert result.sample_dates[0]["start_date"] == "2027-01-06"
    assert len(result.sample_dates) == 20


def test_the_edits_follow_the_route_version() -> None:
    api = FakeApi()

    result = run(api)

    sent = [body["version"] for _, path, body in api.calls if path.endswith("/text-edits")]
    assert sent == list(range(1, 21))
    assert sum(t.group == "NFR-02" for t in result.timings) == 20


def test_nfr02_checks_application_edit_status_not_just_http_200() -> None:
    api = FakeApi()
    api.edit_statuses = ["rejected", "clarification"]

    result = run(api, trips=trips(1), edits=edits(2), rounds=1)

    nfr02 = [t for t in result.timings if t.group == "NFR-02"]
    assert [(t.http_status, t.edit_status, t.ok, t.error) for t in nfr02] == [
        (200, "rejected", False, "unexpected_edit_status"),
        (200, "clarification", False, "unexpected_edit_status"),
    ]


def test_nfr02_accepts_expected_validation_statuses_and_sends_language() -> None:
    api = FakeApi()
    api.edit_statuses = ["unchanged", "rejected"]
    sample_edits = [
        {
            "text": "Yürüyüş en fazla 30 dakika olsun",
            "language": "tr",
            "operation": "set_max_walking",
            "triggers_regeneration": False,
            "exercises_validation": True,
            "expected_statuses": ["unchanged"],
        },
        {
            "text": "Make the trip 10 days",
            "language": "en",
            "operation": "set_day_count",
            "triggers_regeneration": False,
            "exercises_validation": True,
            "expected_statuses": ["rejected"],
        },
    ]

    result = run(api, trips=trips(1), edits=sample_edits, rounds=1)

    bodies = [body for _, path, body in api.calls if path.endswith("/text-edits")]
    assert bodies[0]["language"] == "tr"
    assert bodies[1]["language"] == "en"
    nfr02 = [t for t in result.timings if t.group == "NFR-02"]
    assert all(t.ok and t.http_status == 200 for t in nfr02)
    assert [t.edit_status for t in nfr02] == ["unchanged", "rejected"]


def test_nfr02_counts_a_grounded_reply_as_an_edit_answer() -> None:
    """CR-16: a `reply` leaves the route as it is and is a valid answer when expected."""
    api = FakeApi()
    api.edit_statuses = ["reply", "reply"]
    reply_sample = {
        "text": "Which of my places are indoors?",
        "language": "en",
        "operation": "reply",
        "triggers_regeneration": False,
        "exercises_validation": False,
        "expected_statuses": ["reply"],
    }
    change_sample = {**reply_sample, "operation": "set_budget", "expected_statuses": ["applied"]}

    result = run(api, trips=trips(1), edits=[reply_sample, change_sample], rounds=1)

    nfr02 = [t for t in result.timings if t.group == "NFR-02"]
    assert [(t.ok, t.edit_status, t.error) for t in nfr02] == [
        (True, "reply", None),
        (False, "reply", "unexpected_edit_status"),
    ]


def test_other_requests_and_manual_edits_are_timed_with_add_and_remove() -> None:
    api = FakeApi()

    result = run(api, rounds=2)

    assert sum(t.group == "NFR-03" for t in result.timings) == 2 * 4
    assert sum(t.group == "NFR-03 manual" for t in result.timings) == 2 * 4
    moves = [body["direction"] for _, path, body in api.calls if path.endswith("/move")]
    assert moves == ["down", "up", "down", "up"]
    adds = [
        body for method, path, body in api.calls if method == "POST" and path.endswith("/visits")
    ]
    removes = [path for method, path, _ in api.calls if method == "DELETE" and "/visits/" in path]
    assert len(adds) == 2
    assert adds[0]["place_id"] == 99
    assert adds[0]["day"] == 1
    assert len(removes) == 2
    assert "/visits/99?version=" in removes[0]


def test_verdicts_include_manual_edits_in_overall_nfr03_and_separately() -> None:
    api = FakeApi()

    result = run(api, rounds=2)

    lines = perf.verdicts(result)
    assert "NFR-03: 16 of 16 within 2 s (target 95%): PASS" in lines
    assert "NFR-03 manual: 8 of 8 within 2 s (target 95%): PASS" in lines


def test_slow_manual_edits_affect_overall_nfr03_verdict() -> None:
    slow_manual = (
        [perf.Timing("NFR-01", f"trip {i}", 5.0, True, 201) for i in range(1, 21)]
        + [
            perf.Timing("NFR-02", f"edit {i}", 5.0, True, 200, edit_status="applied")
            for i in range(1, 21)
        ]
        + [perf.Timing("NFR-03", "read route", 0.2, True, 200) for _ in range(8)]
        + [perf.Timing("NFR-03 manual", "move down", 3.0, True, 200) for _ in range(4)]
    )
    result = perf.MeasurementResult(timings=slow_manual)

    lines = perf.verdicts(result)
    assert "NFR-03: 8 of 12 within 2 s (target 95%): FAIL" in lines
    assert "NFR-03 manual: 0 of 4 within 2 s (target 95%): FAIL" in lines


def test_verdicts_report_missing_groups_as_incomplete() -> None:
    api = FakeApi()
    api.statuses["generate"] = 503

    result = run(api, edits=[])

    lines = perf.verdicts(result)
    assert "NFR-01: 0 of 20 within 30 s (target 18): FAIL" in lines
    assert "NFR-02: 0 of 0 within 30 s (target 18): INCOMPLETE" in lines
    assert "NFR-03: 0 of 0 within 2 s (target 95%): INCOMPLETE" in lines
    assert "NFR-03 manual: 0 of 0 within 2 s (target 95%): INCOMPLETE" in lines


def test_rounds_must_be_at_least_one() -> None:
    api = FakeApi()

    with pytest.raises(ValueError, match="rounds"):
        run(api, rounds=0)
    with pytest.raises(ValueError, match="rounds"):
        run(api, rounds=-2)
    with pytest.raises(SystemExit) as exc_info:
        perf.main(["--email", "t@example.com", "--output", "out.json", "--rounds", "0"])
    assert exc_info.value.code == 2


def test_manual_move_selects_first_day_with_at_least_two_visits() -> None:
    api = FakeApi()
    api.days_template = [
        {"day_number": 1, "stops": [{"kind": "visit", "place_id": 11}]},
        {
            "day_number": 2,
            "stops": [
                {"kind": "visit", "place_id": 21},
                {"kind": "meal", "place_id": None},
                {"kind": "visit", "place_id": 22},
            ],
        },
    ]

    result = run(api, trips=trips(1), edits=[], rounds=1)

    move_paths = [path for _, path, _ in api.calls if path.endswith("/move")]
    assert move_paths == [
        "/api/v1/routes/r-1/visits/21/move",
        "/api/v1/routes/r-1/visits/21/move",
    ]
    adds = [
        body for method, path, body in api.calls if method == "POST" and path.endswith("/visits")
    ]
    assert adds[0]["day"] == 2
    assert any(t.group == "NFR-03 manual" for t in result.timings)


def test_failed_get_preserves_latest_route_version() -> None:
    api = FakeApi()
    api.fail_get_after_edits = 2

    result = run(api, trips=trips(1), edits=edits(2), rounds=1)

    move_versions = [body["version"] for _, path, body in api.calls if path.endswith("/move")]
    assert move_versions == [3, 4]
    read_timings = [t for t in result.timings if t.label == "read route"]
    assert read_timings[0].ok is False
    assert read_timings[0].http_status == 500


def test_failed_initial_move_skips_reverse_move() -> None:
    api = FakeApi()
    api.statuses["move"] = 500

    result = run(api, trips=trips(1), edits=[], rounds=1)

    moves = [body["direction"] for _, path, body in api.calls if path.endswith("/move")]
    assert moves == ["down"]
    manual_moves = [t for t in result.timings if t.label.startswith("move ")]
    assert len(manual_moves) == 1
    assert manual_moves[0].ok is False


def test_failed_add_visit_skips_remove_visit() -> None:
    api = FakeApi()
    api.statuses["add_visit"] = 422

    result = run(api, trips=trips(1), edits=[], rounds=1)

    adds = [path for method, path, _ in api.calls if method == "POST" and path.endswith("/visits")]
    removes = [path for method, path, _ in api.calls if method == "DELETE" and "/visits/" in path]
    assert len(adds) == 1
    assert removes == []
    assert any(t.label == "add visit" and not t.ok for t in result.timings)


def test_failed_warm_up_is_recorded_and_does_not_crash() -> None:
    api = FakeApi()
    api.warm_up_status = 503

    result = run(api, trips=trips(2), edits=[], rounds=1)

    assert result.warm_up["ok"] is False
    assert result.warm_up["http_status"] == 503
    nfr01 = [t for t in result.timings if t.group == "NFR-01"]
    assert len(nfr01) == 2
    assert all(t.ok for t in nfr01)


def test_malformed_json_response_is_handled_safely(monkeypatch: pytest.MonkeyPatch) -> None:
    class _FakeResponse:
        status = 200

        def read(self) -> bytes:
            return b"{not valid json"

        def __enter__(self) -> "_FakeResponse":
            return self

        def __exit__(self, *args: object) -> None:
            return None

    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout=None: _FakeResponse())
    send = perf.http_send("https://rotala-api.onrender.com", "secret-token")

    reply = send("GET", "/api/v1/routes")

    assert reply.status == 200
    assert reply.body is None
    assert reply.error == "malformed_json"


def test_malformed_json_in_measure_marks_timing_failed() -> None:
    api = FakeApi()
    api.override_bodies["get_route"] = None
    api.override_errors["get_route"] = "malformed_json"

    result = run(api, trips=trips(1), edits=[], rounds=1)

    read = next(t for t in result.timings if t.label == "read route")
    assert read.ok is False
    assert read.http_status == 200
    assert read.error == "malformed_json"


def test_429_preserves_partial_results_and_marks_aborted(tmp_path: Path) -> None:
    api = FakeApi()
    api.stop_429_at_call = 4  # warm-up (1), trip 1 (2), trip 2 (3), trip 3 -> 429

    with pytest.raises(perf.LimitReachedError) as exc_info:
        run(api, trips=trips(5), edits=edits(2), rounds=1)

    partial = exc_info.value.result
    assert partial is not None
    assert partial.aborted is True
    assert partial.aborted_at == "trip 3"
    assert [t.label for t in partial.timings] == ["trip 1", "trip 2"]

    out = tmp_path / "aborted.json"
    perf.write_results(out, partial, api_url="https://rotala-api.onrender.com")
    saved = json.loads(out.read_text(encoding="utf-8"))
    assert saved["status"] == "aborted"
    assert saved["aborted"] is True
    assert saved["aborted_at"] == "trip 3"
    assert len(saved["timings"]) == 2
    assert any("INCOMPLETE" in line for line in saved["verdicts"])


def test_deterministic_fallback_is_recorded_separately_and_remains_ok() -> None:
    api = FakeApi()
    api.fallback_on_generations = {3}  # generation 1 is warm-up, 2 is trip 1, 3 is trip 2
    api.fallback_on_edits = {1}

    result = run(api, trips=trips(2), edits=edits(1), rounds=1)

    trip2 = next(t for t in result.timings if t.label == "trip 2")
    edit1 = next(t for t in result.timings if t.label == "edit 1")
    assert trip2.ok is True
    assert trip2.fallback_used is True
    assert edit1.ok is True
    assert edit1.fallback_used is True
    summary = perf.fallback_summary(result.timings)
    assert summary["NFR-01"] == {"count": 1, "labels": ["trip 2"]}
    assert summary["NFR-02"] == {"count": 1, "labels": ["edit 1"]}
    assert any("FR-26 fallback" in line for line in perf.verdicts(result))


def test_other_trip_lengths_recorded_separately_from_nfr01() -> None:
    api = FakeApi()
    mixed_trips = trips(2, day_count=3) + trips(1, day_count=1) + trips(1, day_count=7)

    result = run(api, trips=mixed_trips, edits=[], rounds=1)

    nfr01 = [t for t in result.timings if t.group == "NFR-01"]
    other = [t for t in result.timings if t.group == "NFR-01 other"]
    assert len(nfr01) == 2
    assert len(other) == 2
    lines = perf.verdicts(result)
    assert any(line.startswith("NFR-01: 2 of 2 ") for line in lines)
    assert any(line.startswith("NFR-01 other lengths: 2 recorded") for line in lines)


def test_partial_manual_group_cannot_pass() -> None:
    api = FakeApi()
    api.search_places = []

    result = run(api, rounds=2)

    lines = perf.verdicts(result)
    assert "NFR-03: 12 of 12 within 2 s (target 95%, expected 16): INCOMPLETE" in lines
    assert "NFR-03 manual: 4 of 4 within 2 s (target 95%, expected 8): INCOMPLETE" in lines
    assert not perf._all_passed(lines, aborted=False)


@pytest.mark.parametrize(
    "route",
    [
        None,
        {"id": "r-1", "version": 2, "route": {"days": []}},
        {"id": "r-1", "version": 1, "route": {"days": [{}]}},
        {"id": "r-1", "version": 3, "route": {"days": [{}]}},
        {"id": "another-route", "version": 2, "route": {"days": [{}]}},
    ],
)
def test_applied_edit_requires_next_version_of_same_route(route: Any) -> None:
    api = FakeApi()
    api.override_bodies["edit"] = {"status": "applied", "route": route}

    result = run(api, trips=trips(1), edits=edits(1), rounds=1)

    edit = next(t for t in result.timings if t.group == "NFR-02")
    assert edit.edit_status == "applied"
    assert not edit.ok
    assert edit.error == "invalid_payload"


def test_failed_warm_up_invalidates_otherwise_passing_run(tmp_path: Path) -> None:
    api = FakeApi()
    api.warm_up_status = 503

    result = run(api)
    lines = perf.verdicts(result)

    assert all(line.endswith("PASS") for line in lines[:4])
    assert "Warm-up: FAILED (measurement invalid)" in lines
    assert not perf._all_passed(lines, aborted=False)

    out = tmp_path / "failed-warm-up.json"
    perf.write_results(out, result, api_url="https://rotala-api.onrender.com")
    assert json.loads(out.read_text(encoding="utf-8"))["status"] == "incomplete"


def test_short_fixed_sample_sets_cannot_pass() -> None:
    result = run(FakeApi(), trips=trips(18), edits=edits(18), rounds=1)

    lines = perf.verdicts(result)
    assert "NFR-01: 18 of 18 within 30 s (target 18, expected 20): INCOMPLETE" in lines
    assert "NFR-02: 18 of 18 within 30 s (target 18, expected 20): INCOMPLETE" in lines
    assert not perf._all_passed(lines, aborted=False)


def test_the_verdicts_use_the_targets_of_the_requirements() -> None:
    fast = run(FakeApi())
    slow = run(FakeApi({"generate": 31.0, "other": 2.5}))

    lines = perf.verdicts(fast)
    assert lines[:4] == [
        "NFR-01: 20 of 20 within 30 s (target 18): PASS",
        "NFR-02: 20 of 20 within 30 s (target 18): PASS",
        "NFR-03: 40 of 40 within 2 s (target 95%): PASS",
        "NFR-03 manual: 20 of 20 within 2 s (target 95%): PASS",
    ]
    assert "NFR-01: 0 of 20 within 30 s (target 18): FAIL" in perf.verdicts(slow)
    assert "NFR-03: 0 of 40 within 2 s (target 95%): FAIL" in perf.verdicts(slow)


def test_the_results_record_evidence_and_no_personal_data(tmp_path: Path) -> None:
    result = run(FakeApi())
    out = tmp_path / "results.json"

    perf.write_results(
        out,
        result,
        api_url="https://rotala-api.onrender.com",
        deployment_commit="abc1234",
        deployment_version="1.0.0",
        configuration={"ROUTE_GENERATIONS_PER_DAY": "25", "TEXT_EDITS_PER_DAY": "25"},
    )

    saved = json.loads(out.read_text(encoding="utf-8"))
    assert saved["status"] == "complete"
    assert saved["aborted"] is False
    assert saved["deployment"] == {"commit": "abc1234", "version": "1.0.0"}
    assert saved["configuration"] == {"ROUTE_GENERATIONS_PER_DAY": "25", "TEXT_EDITS_PER_DAY": "25"}
    assert len(saved["sample_dates"]) == 20
    assert "fallback_summary" in saved
    assert saved["verdicts"] == perf.verdicts(result)
    assert {
        "group",
        "label",
        "seconds",
        "http_status",
        "edit_status",
        "ok",
        "fallback_used",
        "error",
    } <= set(saved["timings"][0])
    assert "token" not in out.read_text(encoding="utf-8").lower()
    assert "password" not in out.read_text(encoding="utf-8").lower()


def test_non_allowlisted_config_key_is_rejected() -> None:
    with pytest.raises(ValueError, match="not allowed"):
        perf.parse_config_entries(["GEMINI_API_KEY=secret"])


def test_main_writes_partial_results_and_exits_nonzero_on_429(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    api = FakeApi()
    api.stop_429_at_call = 3

    def fake_http_send(api_url: str, token: str | None) -> perf.Send:
        if token is None:
            return lambda m, p, b=None: perf.Reply(200, {"access_token": "tok"})
        return api.send

    monkeypatch.setattr(perf, "http_send", fake_http_send)
    monkeypatch.setenv(perf.PASSWORD_VARIABLE, "dummy-pass")
    out = tmp_path / "perf.json"

    code = perf.main(["--email", "tester@example.com", "--output", str(out), "--rounds", "1"])

    assert code == 1
    saved = json.loads(out.read_text(encoding="utf-8"))
    assert saved["status"] == "aborted"
    assert saved["aborted"] is True
    assert "tester@example.com" not in out.read_text(encoding="utf-8")
    assert "dummy-pass" not in out.read_text(encoding="utf-8")
    assert "tok" not in out.read_text(encoding="utf-8")


def test_the_samples_cover_balanced_trips_and_supported_fr45_edits() -> None:
    """NFR-01/NFR-02 measurement rules: balanced 20 3-day trips and 20 valid FR-45 edits,
    with CR-16's public transport trips, new actions and a grounded reply."""
    sample_trips = json.loads((SAMPLES / "sample_trips.json").read_text(encoding="utf-8"))
    sample_edits = json.loads((SAMPLES / "sample_edits.json").read_text(encoding="utf-8"))

    assert len(sample_trips) == 20
    assert len(sample_edits) == 20
    assert {t["pace"] for t in sample_trips} == {"relaxed", "normal", "intensive"}
    assert {t["budget_level"] for t in sample_trips} == {"economy", "mid_range", "high"}
    assert {t["visitor_type"] for t in sample_trips} == {"foreign", "citizen"}
    assert all(t["day_count"] == 3 for t in sample_trips)
    # Accommodation and visitor type must not be confounded.
    combos = {(t["visitor_type"], "accommodation" in t): 0 for t in sample_trips}
    for trip in sample_trips:
        combos[(trip["visitor_type"], "accommodation" in trip)] += 1
    assert combos == {
        ("foreign", True): 5,
        ("foreign", False): 5,
        ("citizen", True): 5,
        ("citizen", False): 5,
    }

    # CR-16: one public transport trip per visitor type and accommodation combination.
    transit = [t for t in sample_trips if t.get("transport_mode") == "transit"]
    assert {(t["visitor_type"], "accommodation" in t) for t in transit} == set(combos)
    assert len(transit) == 4
    assert sample_trips[0].get("transport_mode", "driving") == "driving"  # the edited route

    core_ops = {
        "set_budget",
        "set_category_weight",
        "set_max_walking",
        "set_day_count",
        "add_place",
        "remove_place",
    }
    cr16_ops = {"set_pace", "set_day_hours", "swap_days", "reply"}
    supported_ops = core_ops | cr16_ops
    valid_statuses = {"applied", "unchanged", "clarification", "rejected", "reply"}
    for item in sample_edits:
        assert isinstance(item, dict)
        assert isinstance(item["text"], str)
        assert item["text"].strip()
        assert item["language"] in {"en", "tr"}
        assert item["operation"] in supported_ops
        assert isinstance(item["triggers_regeneration"], bool)
        assert isinstance(item["exercises_validation"], bool)
        assert item["expected_statuses"]
        assert set(item["expected_statuses"]) <= valid_statuses
    assert {item["operation"] for item in sample_edits} == supported_ops
    assert any(item["triggers_regeneration"] for item in sample_edits)
    assert any(item["exercises_validation"] for item in sample_edits)
    assert any(item["language"] == "tr" for item in sample_edits)
    assert any("reply" in item["expected_statuses"] for item in sample_edits)


def test_every_sample_trip_is_a_valid_trip_request() -> None:
    from app.schemas.trip import TripRequest

    sample_trips = json.loads((SAMPLES / "sample_trips.json").read_text(encoding="utf-8"))
    for sample in sample_trips:
        TripRequest.model_validate(perf.trip_request(sample, today=date(2026, 12, 23)))


def test_readme_updates_nfr15_evidence_references() -> None:
    readme = (SAMPLES / "README.md").read_text(encoding="utf-8")
    for expected in (
        "test_llm_prompts.py",
        "test_llm_edit_prompts.py",
        "test_llm_masking.py",
        "test_llm_edit_parser.py",
        "test_request_log.py",
        "test_login.py",
        "test_edit_routing.py",
    ):
        assert expected in readme


def test_stale_get_version_is_ignored() -> None:
    api = FakeApi()
    api.override_bodies["get_route"] = {
        "id": "r-1",
        "version": 1,
        "route": {
            "days": [
                {
                    "day_number": 1,
                    "stops": [
                        {"kind": "visit", "place_id": 11},
                        {"kind": "visit", "place_id": 12},
                    ],
                }
            ],
            "warnings": [],
        },
    }

    run(api, trips=trips(1), edits=edits(2), rounds=1)

    move_versions = [body["version"] for _, path, body in api.calls if path.endswith("/move")]
    assert move_versions == [3, 4]


def test_no_day_with_two_visits_skips_manual_move() -> None:
    api = FakeApi()
    api.days_template = [{"day_number": 1, "stops": [{"kind": "visit", "place_id": 11}]}]
    api.search_places = []

    result = run(api, trips=trips(1), edits=[], rounds=1)

    assert not any(path.endswith("/move") for _, path, _ in api.calls)
    assert not any(t.group == "NFR-03 manual" for t in result.timings)
    assert any(
        line == "NFR-03 manual: 0 of 0 within 2 s (target 95%): INCOMPLETE"
        for line in perf.verdicts(result)
    )


def test_429_during_warm_up_marks_aborted_with_empty_timings() -> None:
    api = FakeApi()
    api.stop_429_at_call = 1

    with pytest.raises(perf.LimitReachedError) as exc_info:
        run(api, trips=trips(3), edits=edits(1), rounds=1)

    partial = exc_info.value.result
    assert partial is not None
    assert partial.aborted is True
    assert partial.aborted_at == "warm-up"
    assert partial.timings == []
    assert partial.warm_up["http_status"] == 429


def test_main_returns_nonzero_for_incomplete_or_login_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    api = FakeApi()
    api.statuses["generate"] = 503

    def fake_send_incomplete(api_url: str, token: str | None) -> perf.Send:
        if token is None:
            return lambda m, p, b=None: perf.Reply(200, {"access_token": "tok"})
        return api.send

    monkeypatch.setattr(perf, "http_send", fake_send_incomplete)
    monkeypatch.setenv(perf.PASSWORD_VARIABLE, "dummy-pass")
    out = tmp_path / "incomplete.json"
    assert perf.main(["--email", "t@example.com", "--output", str(out), "--rounds", "1"]) == 1
    saved = json.loads(out.read_text(encoding="utf-8"))
    assert saved["status"] == "incomplete"

    def fake_send_bad_login(api_url: str, token: str | None) -> perf.Send:
        return lambda m, p, b=None: perf.Reply(200, None, error="malformed_json")

    monkeypatch.setattr(perf, "http_send", fake_send_bad_login)
    assert perf.main(["--email", "t@example.com", "--output", str(out), "--rounds", "1"]) == 1


def test_http_send_handles_timeout_and_http_error_safely(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import urllib.error

    def raise_timeout(req: Any, timeout: float | None = None) -> Any:
        raise TimeoutError("timed out")

    monkeypatch.setattr(urllib.request, "urlopen", raise_timeout)
    send = perf.http_send("https://rotala-api.onrender.com", None)
    assert send("GET", "/health") == perf.Reply(0, None, error="timeout")

    def raise_http(req: Any, timeout: float | None = None) -> Any:
        raise urllib.error.HTTPError("https://rotala-api.onrender.com/x", 502, "bad", {}, None)

    monkeypatch.setattr(urllib.request, "urlopen", raise_http)
    assert send("GET", "/health") == perf.Reply(502, None, error="http_error")
