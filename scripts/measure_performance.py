"""Performance measurement of NFR-01 to NFR-03 on the deployed system (WBS-10.3, #151).

Follows the measurement rules of the Requirements Specification (notes on NFR-01 to NFR-03): the
20 sample trips and 20 sample edits of `tests/performance/` are sent one after another, after one
untimed warm-up generation; the time runs from sending a request to receiving the whole answer at
this client, and a failed or timed-out request counts as slower than the target. Trips of other
lengths (not 3 days) are recorded separately from NFR-01's acceptance calculation. Then the other
API requests are timed in rounds (reading a route, the route list, a place search and a place's
details), together with manual edits (move down/up under FR-51 and add/remove under FR-50/FR-52).
NFR-03 evaluates all other requests including manual edits, and also evaluates manual edits on
their own.

    uv run python scripts/measure_performance.py --email <test account> --output results.json

Wake the API first with `scripts/warm_up.py`: a cold start of the free tier is excluded from the
targets (EI-08). The run needs 21 generations and 20 text edits of one account, more than FR-29
allows a day, so raise `ROUTE_GENERATIONS_PER_DAY` and `TEXT_EDITS_PER_DAY` on staging to 25 for
the run and set them back afterwards; a 429 stops the run, preserves partial results and marks
the run as aborted. The password comes from `ROTALA_PERF_PASSWORD` or is asked for without
showing it. The output and the results file hold timings, safe status codes, metadata and verdicts
only: never the e-mail address, password, token or an answer's body. Only the standard library is
used.
"""

import argparse
import getpass
import http.client
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

API_URL = "https://rotala-api.onrender.com"
SAMPLES = Path(__file__).resolve().parent.parent / "tests" / "performance"
PASSWORD_VARIABLE = "ROTALA_PERF_PASSWORD"  # noqa: S105 - a variable name, not a password
TIMEOUT = 60.0  # seconds; a slower answer counts as failed
GENERATION_SECONDS = 30.0  # NFR-01, NFR-02
OTHER_SECONDS = 2.0  # NFR-03
FALLBACK_WARNING = "EXPLANATIONS_UNAVAILABLE"  # FR-26
WARM_UP_FAILED = "Warm-up: FAILED (measurement invalid)"
# `reply` (CR-16): a grounded answer that leaves the route unchanged.
EDIT_STATUSES = frozenset({"applied", "unchanged", "clarification", "rejected", "reply"})
# Explicit allowlist so no secret or credential can ever be recorded under configuration metadata.
ALLOWED_CONFIG_KEYS = frozenset(
    {
        "ROUTE_GENERATIONS_PER_DAY",
        "TEXT_EDITS_PER_DAY",
        "LLM_ROUTE_MODELS",
        "LLM_EDIT_MODELS",
        "CAR_RIDE_EXTRA_MINUTES",
        "DAY_WINDOW_START",
        "DAY_WINDOW_END",
        "WEATHER_ENABLED",
        "STRAIGHT_LINE_DETOUR",
        "STRAIGHT_LINE_WALKING_KMH",
        "STRAIGHT_LINE_DRIVING_KMH",
    }
)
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
    error: str | None = None


@dataclass(frozen=True)
class Timing:
    group: str  # the requirement it measures
    label: str  # what was sent, without personal data
    seconds: float
    ok: bool  # expected HTTP and application-level outcome
    http_status: int = 0
    edit_status: str | None = None
    fallback_used: bool = False
    error: str | None = None
    language: str | None = None
    operation: str | None = None
    triggers_regeneration: bool | None = None
    exercises_validation: bool | None = None


@dataclass
class MeasurementResult:
    timings: list[Timing] = field(default_factory=list)
    warm_up: dict[str, Any] = field(default_factory=dict)
    sample_dates: list[dict[str, Any]] = field(default_factory=list)
    expected_counts: dict[str, int] = field(default_factory=dict)
    aborted: bool = False
    aborted_at: str | None = None


class LimitReachedError(Exception):
    """A daily limit (FR-29) answered 429: the run stops and preserves partial results."""

    def __init__(self, label: str, result: MeasurementResult | None = None) -> None:
        super().__init__(label)
        self.label = label
        self.result = result


Send = Callable[[str, str, Any], Reply]


def trip_request(sample: Mapping[str, Any], *, today: date) -> dict[str, Any]:
    """The sample as a trip request, starting `start_in_days` after the day of the run."""
    request = {k: v for k, v in sample.items() if k != "start_in_days"}
    request["start_date"] = (today + timedelta(days=sample["start_in_days"])).isoformat()
    return request


def parse_config_entries(entries: Sequence[str]) -> dict[str, str]:
    """Parse allowlisted non-secret `KEY=VALUE` pairs for reproducibility metadata."""
    config: dict[str, str] = {}
    for entry in entries:
        if "=" not in entry:
            raise ValueError("configuration entry must use KEY=VALUE format")
        key, value = entry.split("=", 1)
        key = key.strip()
        if key not in ALLOWED_CONFIG_KEYS:
            raise ValueError(f"configuration key {key!r} is not allowed in results")
        config[key] = value.strip()
    return config


def _normalize_edit(item: str | Mapping[str, Any]) -> dict[str, Any]:
    if isinstance(item, str):
        return {
            "text": item,
            "language": None,
            "operation": None,
            "triggers_regeneration": None,
            "exercises_validation": None,
            "expected_statuses": ("applied", "unchanged"),
        }
    text = item.get("text")
    expected = item.get("expected_statuses")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("sample edit text must be a non-empty string")
    if not isinstance(expected, Sequence) or isinstance(expected, (str, bytes)) or not expected:
        raise ValueError("sample edit expected_statuses must be a non-empty sequence")
    statuses = tuple(expected)
    if not set(statuses) <= EDIT_STATUSES:
        raise ValueError(f"sample edit has unsupported expected_statuses: {statuses}")
    return {
        "text": text,
        "language": item.get("language"),
        "operation": item.get("operation"),
        "triggers_regeneration": item.get("triggers_regeneration"),
        "exercises_validation": item.get("exercises_validation"),
        "expected_statuses": statuses,
    }


def _is_valid_route(body: Any) -> bool:
    if not isinstance(body, dict):
        return False
    version = body.get("version")
    route = body.get("route")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        return False
    if not isinstance(body.get("id"), str) or not body["id"]:
        return False
    return isinstance(route, dict) and isinstance(route.get("days"), list) and bool(route["days"])


def _is_next_route(body: Any, route_id: str, version: int) -> bool:
    """An applied edit must return the same route at its next version (BR-10, FR-63)."""
    return _is_valid_route(body) and body.get("id") == route_id and body["version"] == version + 1


def _has_fallback(route_body: Any) -> bool:
    if not isinstance(route_body, dict):
        return False
    route = route_body.get("route")
    if not isinstance(route, dict):
        return False
    warnings = route.get("warnings")
    if not isinstance(warnings, list):
        return False
    return any(isinstance(w, dict) and w.get("code") == FALLBACK_WARNING for w in warnings)


def _visit_ids(day: Any) -> list[int]:
    if not isinstance(day, dict):
        return []
    stops = day.get("stops")
    if not isinstance(stops, list):
        return []
    return [
        stop["place_id"]
        for stop in stops
        if isinstance(stop, dict)
        and stop.get("kind") == "visit"
        and isinstance(stop.get("place_id"), int)
        and not isinstance(stop.get("place_id"), bool)
    ]


def _find_day_with_visits(
    route_body: Mapping[str, Any], *, min_visits: int
) -> tuple[int, list[int]] | None:
    route = route_body.get("route")
    if not isinstance(route, dict):
        return None
    days = route.get("days")
    if not isinstance(days, list):
        return None
    for index, day in enumerate(days, 1):
        visits = _visit_ids(day)
        if len(visits) >= min_visits:
            day_number = day.get("day_number") if isinstance(day, dict) else None
            if not isinstance(day_number, int) or isinstance(day_number, bool):
                day_number = index
            return day_number, visits
    return None


def _reply_error(reply: Reply, *, default_ok: bool) -> str | None:
    if reply.error is not None:
        return reply.error
    if reply.status == 0:
        return "network_error"
    if not default_ok:
        return "http_error"
    return None


def _safe_edit_status(body: Any) -> str | None:
    if not isinstance(body, dict):
        return None
    status = body.get("status")
    return status if isinstance(status, str) and status in EDIT_STATUSES else None


def measure(
    send: Send,
    clock: Callable[[], float],
    *,
    trips: Sequence[Mapping[str, Any]],
    edits: Sequence[str | Mapping[str, Any]],
    today: date,
    rounds: int = 5,
) -> MeasurementResult:
    """Time the generations (NFR-01), text edits (NFR-02) and other requests (NFR-03)."""
    if rounds < 1:
        raise ValueError("rounds must be at least 1")

    normalized_edits = [_normalize_edit(item) for item in edits]
    three_day_count = sum(1 for sample in trips if sample.get("day_count") == 3)
    sample_dates = [
        {
            "label": f"trip {number}",
            "day_count": sample.get("day_count"),
            "start_date": trip_request(sample, today=today)["start_date"],
        }
        for number, sample in enumerate(trips, 1)
    ]
    result = MeasurementResult(
        sample_dates=sample_dates,
        expected_counts={
            "NFR-01": max(20, three_day_count),
            "NFR-02": max(20, len(normalized_edits)),
            "NFR-03": rounds * 8,
            "NFR-03 manual": rounds * 4,
        },
    )

    def abort(label: str) -> LimitReachedError:
        result.aborted = True
        result.aborted_at = label
        return LimitReachedError(label, result)

    def timed(
        group: str,
        label: str,
        method: str,
        path: str,
        body: Any = None,
        *,
        evaluate: Callable[[Reply], tuple[bool, str | None, bool, str | None]] | None = None,
        meta: Mapping[str, Any] | None = None,
    ) -> Reply:
        start = clock()
        reply = send(method, path, body)
        elapsed = clock() - start
        if reply.status == 429:
            raise abort(label)
        if evaluate is None:
            http_ok = 200 <= reply.status < 300 and reply.error is None
            ok = http_ok
            error = _reply_error(reply, default_ok=http_ok)
            edit_status = None
            fallback = False
        else:
            ok, edit_status, fallback, error = evaluate(reply)
        result.timings.append(
            Timing(
                group=group,
                label=label,
                seconds=elapsed,
                ok=ok,
                http_status=reply.status,
                edit_status=edit_status,
                fallback_used=fallback,
                error=error,
                **(meta or {}),
            )
        )
        return reply

    def eval_generation(reply: Reply) -> tuple[bool, str | None, bool, str | None]:
        if reply.error is not None:
            return False, None, False, reply.error
        if reply.status != 201:
            return False, None, False, _reply_error(reply, default_ok=False)
        if not _is_valid_route(reply.body):
            return False, None, False, "invalid_payload"
        return True, None, _has_fallback(reply.body), None

    def eval_route_response(reply: Reply) -> tuple[bool, str | None, bool, str | None]:
        if reply.error is not None:
            return False, None, False, reply.error
        if reply.status != 200:
            return False, None, False, _reply_error(reply, default_ok=False)
        if not _is_valid_route(reply.body):
            return False, None, False, "invalid_payload"
        return True, None, _has_fallback(reply.body), None

    def eval_dict_response(reply: Reply) -> tuple[bool, str | None, bool, str | None]:
        if reply.error is not None:
            return False, None, False, reply.error
        if reply.status != 200:
            return False, None, False, _reply_error(reply, default_ok=False)
        if not isinstance(reply.body, dict):
            return False, None, False, "invalid_payload"
        return True, None, False, None

    if trips:
        warm_up_reply = send("POST", "/api/v1/routes", trip_request(trips[0], today=today))
        if warm_up_reply.status == 429:
            result.warm_up = {"http_status": 429, "ok": False, "error": "rate_limited"}
            raise abort("warm-up")
        warm_ok, _, warm_fallback, warm_error = eval_generation(warm_up_reply)
        result.warm_up = {
            "http_status": warm_up_reply.status,
            "ok": warm_ok,
            "fallback_used": warm_fallback,
            "error": warm_error,
        }

    route: dict[str, Any] | None = None
    for number, sample in enumerate(trips, 1):
        group = "NFR-01" if sample.get("day_count") == 3 else "NFR-01 other"
        reply = timed(
            group,
            f"trip {number}",
            "POST",
            "/api/v1/routes",
            trip_request(sample, today=today),
            evaluate=eval_generation,
        )
        if (
            route is None
            and reply.status == 201
            and reply.error is None
            and _is_valid_route(reply.body)
            and isinstance(reply.body.get("id"), str)
        ):
            route = reply.body

    if route is None:
        return result

    route_id, version = route["id"], route["version"]
    for number, edit in enumerate(normalized_edits, 1):
        expected = edit["expected_statuses"]
        payload: dict[str, Any] = {"version": version, "text": edit["text"]}
        if edit["language"] is not None:
            payload["language"] = edit["language"]

        def eval_edit(
            reply: Reply,
            expected_statuses: tuple[str, ...] = expected,
            before_version: int = version,
        ) -> tuple[bool, str | None, bool, str | None]:
            if reply.error is not None:
                return False, None, False, reply.error
            if reply.status != 200:
                return False, None, False, _reply_error(reply, default_ok=False)
            edit_status = _safe_edit_status(reply.body)
            if edit_status is None:
                return False, None, False, "invalid_payload"
            if edit_status == "applied" and not _is_next_route(
                reply.body.get("route"), route_id, before_version
            ):
                return False, edit_status, False, "invalid_payload"
            fallback = edit_status == "applied" and _has_fallback(reply.body.get("route"))
            if edit_status not in expected_statuses:
                return False, edit_status, fallback, "unexpected_edit_status"
            return True, edit_status, fallback, None

        reply = timed(
            "NFR-02",
            f"edit {number}",
            "POST",
            f"/api/v1/routes/{route_id}/text-edits",
            payload,
            evaluate=eval_edit,
            meta={
                "language": edit["language"],
                "operation": edit["operation"],
                "triggers_regeneration": edit["triggers_regeneration"],
                "exercises_validation": edit["exercises_validation"],
            },
        )
        if (
            reply.status == 200
            and reply.error is None
            and _safe_edit_status(reply.body) == "applied"
            and _is_next_route(reply.body.get("route"), route_id, version)
        ):
            route = reply.body["route"]
            version = route["version"]

    path = f"/api/v1/routes/{route_id}"
    for _ in range(rounds):
        get_reply = timed("NFR-03", "read route", "GET", path, evaluate=eval_route_response)
        if (
            get_reply.status == 200
            and get_reply.error is None
            and _is_valid_route(get_reply.body)
            and get_reply.body["version"] >= version
        ):
            route = get_reply.body
            version = route["version"]

        timed("NFR-03", "list routes", "GET", "/api/v1/routes", evaluate=eval_dict_response)
        query = urllib.parse.urlencode({"route_id": route_id, "category": "museum"})
        search_reply = timed(
            "NFR-03",
            "place search",
            "GET",
            f"/api/v1/places/search?{query}",
            evaluate=eval_dict_response,
        )

        target_day = _find_day_with_visits(route, min_visits=2)
        details_day = target_day or _find_day_with_visits(route, min_visits=1)
        if details_day is not None:
            timed(
                "NFR-03",
                "place details",
                "GET",
                f"{path}/places/{details_day[1][0]}",
                evaluate=eval_dict_response,
            )

        if target_day is not None:
            _day_number, visits = target_day
            move_place_id = visits[0]
            move_down = timed(
                "NFR-03 manual",
                "move down",
                "POST",
                f"{path}/visits/{move_place_id}/move",
                {"version": version, "direction": "down"},
                evaluate=eval_route_response,
            )
            if (
                move_down.status == 200
                and move_down.error is None
                and _is_valid_route(move_down.body)
            ):
                route = move_down.body
                version = route["version"]
                move_up = timed(
                    "NFR-03 manual",
                    "move up",
                    "POST",
                    f"{path}/visits/{move_place_id}/move",
                    {"version": version, "direction": "up"},
                    evaluate=eval_route_response,
                )
                if (
                    move_up.status == 200
                    and move_up.error is None
                    and _is_valid_route(move_up.body)
                ):
                    route = move_up.body
                    version = route["version"]

        candidate_place_id = _first_search_place_id(search_reply)
        add_day = target_day or details_day
        if candidate_place_id is not None and add_day is not None:
            add_reply = timed(
                "NFR-03 manual",
                "add visit",
                "POST",
                f"{path}/visits",
                {"version": version, "place_id": candidate_place_id, "day": add_day[0]},
                evaluate=eval_route_response,
            )
            if (
                add_reply.status == 200
                and add_reply.error is None
                and _is_valid_route(add_reply.body)
            ):
                route = add_reply.body
                version = route["version"]
                remove_reply = timed(
                    "NFR-03 manual",
                    "remove visit",
                    "DELETE",
                    f"{path}/visits/{candidate_place_id}?version={version}",
                    evaluate=eval_route_response,
                )
                if (
                    remove_reply.status == 200
                    and remove_reply.error is None
                    and _is_valid_route(remove_reply.body)
                ):
                    route = remove_reply.body
                    version = route["version"]

    return result


def _first_search_place_id(reply: Reply) -> int | None:
    if reply.status != 200 or reply.error is not None or not isinstance(reply.body, dict):
        return None
    places = reply.body.get("places")
    if not isinstance(places, list) or not places:
        return None
    first = places[0]
    place_id = first.get("id") if isinstance(first, dict) else None
    if isinstance(place_id, int) and not isinstance(place_id, bool):
        return place_id
    return None


def fallback_summary(timings: Sequence[Timing]) -> dict[str, dict[str, Any]]:
    """Counts and labels of valid FR-26 deterministic fallback routes per group."""
    summary: dict[str, dict[str, Any]] = {}
    for group in ("NFR-01", "NFR-01 other", "NFR-02"):
        group_timings = [t for t in timings if t.group == group]
        if not group_timings and group == "NFR-01 other":
            continue
        labels = [t.label for t in group_timings if t.fallback_used]
        summary[group] = {"count": len(labels), "labels": labels}
    return summary


def verdicts(source: MeasurementResult | Sequence[Timing]) -> list[str]:
    """One line per requirement: counts, PASS, FAIL or INCOMPLETE, plus evidence summaries."""
    if isinstance(source, MeasurementResult):
        timings = source.timings
        expected_counts = source.expected_counts
    else:
        timings = list(source)
        expected_counts = {}

    lines = []
    for group, (seconds, needed) in TARGETS.items():
        if group == "NFR-03":
            # NFR-03 covers the whole API outside NFR-01/NFR-02, including manual edits.
            measured = [t for t in timings if t.group in ("NFR-03", "NFR-03 manual")]
        else:
            measured = [t for t in timings if t.group == group]
        target = "95%" if needed is None else str(needed)
        if not measured:
            lines.append(f"{group}: 0 of 0 within {seconds:g} s (target {target}): INCOMPLETE")
            continue
        within = sum(t.ok and t.seconds <= seconds for t in measured)
        expected = expected_counts.get(group)
        if expected is not None and len(measured) < expected:
            lines.append(
                f"{group}: {within} of {len(measured)} within {seconds:g} s "
                f"(target {target}, expected {expected}): INCOMPLETE"
            )
            continue
        passed = (within >= 0.95 * len(measured)) if needed is None else (within >= needed)
        lines.append(
            f"{group}: {within} of {len(measured)} within {seconds:g} s (target {target}): "
            + ("PASS" if passed else "FAIL")
        )

    if isinstance(source, MeasurementResult) and source.warm_up.get("ok") is False:
        lines.append(WARM_UP_FAILED)

    other_lengths = [t for t in timings if t.group == "NFR-01 other"]
    if other_lengths:
        details = ", ".join(f"{t.label}={t.seconds:.2f}s" for t in other_lengths)
        lines.append(
            f"NFR-01 other lengths: {len(other_lengths)} recorded ({details}); "
            "excluded from NFR-01 target"
        )

    fb = fallback_summary(timings)
    parts = []
    for group in ("NFR-01", "NFR-01 other", "NFR-02"):
        group_total = sum(1 for t in timings if t.group == group)
        if group in fb and (group_total or group != "NFR-01 other"):
            parts.append(f"{group}={fb[group]['count']}/{group_total}")
    if parts:
        lines.append("FR-26 fallback usage: " + ", ".join(parts))
    return lines


def _verdict_status(lines: Sequence[str], *, aborted: bool) -> str:
    if aborted:
        return "aborted"
    core = [line for line in lines if any(line.startswith(f"{g}:") for g in TARGETS)]
    if (
        WARM_UP_FAILED in lines
        or len(core) < len(TARGETS)
        or any(line.endswith("INCOMPLETE") for line in core)
    ):
        return "incomplete"
    return "complete"


def _all_passed(lines: Sequence[str], *, aborted: bool) -> bool:
    if aborted or WARM_UP_FAILED in lines:
        return False
    core = [line for line in lines if any(line.startswith(f"{g}:") for g in TARGETS)]
    return len(core) == len(TARGETS) and all(line.endswith("PASS") for line in core)


def write_results(
    path: Path,
    source: MeasurementResult | Sequence[Timing],
    *,
    api_url: str,
    deployment_commit: str | None = None,
    deployment_version: str | None = None,
    configuration: Mapping[str, str] | None = None,
) -> None:
    """Write timings, outcomes, reproducibility metadata and verdicts as JSON."""
    if isinstance(source, MeasurementResult):
        result = source
    else:
        result = MeasurementResult(timings=list(source))
    lines = verdicts(result)
    document = {
        "api": api_url,
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "status": _verdict_status(lines, aborted=result.aborted),
        "aborted": result.aborted,
        "aborted_at": result.aborted_at,
        "deployment": {
            "commit": deployment_commit,
            "version": deployment_version,
        },
        "configuration": dict(configuration or {}),
        "warm_up": dict(result.warm_up),
        "sample_dates": list(result.sample_dates),
        "expected_counts": dict(result.expected_counts),
        "fallback_summary": fallback_summary(result.timings),
        "verdicts": lines,
        "timings": [asdict(t) for t in result.timings],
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
                if not raw:
                    return Reply(answer.status, None)
                try:
                    return Reply(answer.status, json.loads(raw))
                except (ValueError, UnicodeDecodeError, RecursionError):
                    return Reply(answer.status, None, error="malformed_json")
        except urllib.error.HTTPError as error:
            return Reply(error.code, None, error="http_error")
        except urllib.error.URLError as error:
            if isinstance(error.reason, TimeoutError):
                return Reply(0, None, error="timeout")
            return Reply(0, None, error="network_error")
        except TimeoutError:
            return Reply(0, None, error="timeout")
        except (http.client.HTTPException, OSError):
            return Reply(0, None, error="network_error")

    return send


def main(argv: Sequence[str] | None = None) -> int:  # pragma: no cover - network
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--api", default=API_URL)
    parser.add_argument("--email", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--rounds", type=int, default=5)
    parser.add_argument("--commit", default=None, help="Deployed commit SHA or tag")
    parser.add_argument("--version", default=None, help="Deployed application version")
    parser.add_argument(
        "--config",
        action="append",
        default=[],
        help="Allowlisted non-secret KEY=VALUE configuration metadata (repeatable)",
    )
    parser.add_argument(
        "--other-trips",
        type=Path,
        default=None,
        help="Optional JSON list of non-3-day trips recorded separately from NFR-01",
    )
    args = parser.parse_args(argv)
    if args.rounds < 1:
        parser.error("--rounds must be at least 1")
    try:
        config = parse_config_entries(args.config)
    except ValueError as exc:
        parser.error(str(exc))
    password = os.environ.get(PASSWORD_VARIABLE) or getpass.getpass("Password: ")
    login = http_send(args.api, None)(
        "POST", "/api/v1/auth/login", {"email": args.email, "password": password}
    )
    token = (
        login.body.get("access_token")
        if login.status == 200 and login.error is None and isinstance(login.body, dict)
        else None
    )
    if not isinstance(token, str) or not token:
        print("LOGIN FAILED")
        return 1
    send = http_send(args.api, token)
    trips = json.loads((SAMPLES / "sample_trips.json").read_text(encoding="utf-8"))
    if args.other_trips is not None:
        trips = [*trips, *json.loads(args.other_trips.read_text(encoding="utf-8"))]
    edits = json.loads((SAMPLES / "sample_edits.json").read_text(encoding="utf-8"))
    try:
        result = measure(
            send, time.monotonic, trips=trips, edits=edits, today=date.today(), rounds=args.rounds
        )
    except LimitReachedError as stopped:
        partial = stopped.result or MeasurementResult(aborted=True, aborted_at=stopped.label)
        write_results(
            args.output,
            partial,
            api_url=args.api,
            deployment_commit=args.commit,
            deployment_version=args.version,
            configuration=config,
        )
        for line in verdicts(partial):
            print(line)
        print(
            f"STOPPED: a daily limit answered 429 at {stopped.label}; "
            "partial results were written and marked aborted"
        )
        return 1
    write_results(
        args.output,
        result,
        api_url=args.api,
        deployment_commit=args.commit,
        deployment_version=args.version,
        configuration=config,
    )
    lines = verdicts(result)
    for line in lines:
        print(line)
    return 0 if _all_passed(lines, aborted=result.aborted) else 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
