"""Non-persistent Google Places hours/status verification (WBS-1.4, FR-07, NFR-30, US-04, UC-10).

Looks up selected Istanbul places in Google Places API (New) and prints a transient report of
places whose opening hours differ from stored data or that Google reports as closed. Nothing from
Google Places is ever written to the database, repository, or local JSON files (NFR-30).
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from http.client import HTTPException
from pathlib import Path
from typing import Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

DEFAULT_PLACES_PATH = Path("data/processed/cleaned_places.json")
GOOGLE_SEARCH_TEXT_URL = "https://places.googleapis.com/v1/places:searchText"
GOOGLE_FIELD_MASK = "places.businessStatus,places.location,places.regularOpeningHours.periods"
MAX_MATCH_DISTANCE_METERS = 300.0
_EARTH_RADIUS_METERS = 6_371_000.0
_MINUTES_PER_DAY = 1440
_ISTANBUL_TZ = timezone(timedelta(hours=3))


def _is_finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Return great-circle distance in meters between two WGS84 coordinates."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2
    return 2 * _EARTH_RADIUS_METERS * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def _today_in_istanbul() -> date:
    """Return today's date in Istanbul time (UTC+3 all year, NFR-28, BR-02)."""
    return datetime.now(_ISTANBUL_TZ).date()


def _parse_iso_date(value: Any) -> date | None:
    """Parse an optional ISO YYYY-MM-DD string or date object."""
    if value is None or value == "":
        return None
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, str):
        return date.fromisoformat(value)
    return None


def _resolve_api_key(env_path: Path = Path(".env")) -> str:
    """Read GOOGLE_PLACES_API_KEY from the environment, falling back to a local .env file."""
    env_key = os.environ.get("GOOGLE_PLACES_API_KEY", "").strip()
    if env_key:
        return env_key
    if not env_path.is_file():
        return ""
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        if "=" not in line:
            continue
        key, _, val = line.partition("=")
        if key.strip() != "GOOGLE_PLACES_API_KEY":
            continue
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
            return val[1:-1].strip()
        return val.split("#", 1)[0].strip()
    return ""


class GooglePlacesError(RuntimeError):
    """Transient or non-quota error from the Google Places API."""


class GoogleQuotaError(GooglePlacesError):
    """Raised when Google Places reports quota exhaustion (HTTP 429 / RESOURCE_EXHAUSTED)."""


class GooglePlacesLookup(Protocol):
    """Protocol for a read-only Google Places lookup client."""

    def lookup_place(self, place: Mapping[str, Any]) -> Mapping[str, Any] | None: ...


@dataclass(frozen=True)
class PlaceCheckResult:
    """Comparison outcome for a single place (transient, never persisted per NFR-30)."""

    osm_key: str
    place_name: str
    status: str  # match|hours_differ|permanently_closed|temporarily_closed|no_google_hours|...
    detail: str = ""
    hours_status: str = ""


@dataclass
class VerificationReport:
    """Summary of a non-persistent Google Places verification run (FR-07, UC-10)."""

    results: list[PlaceCheckResult] = field(default_factory=list)
    unchecked: list[dict[str, str]] = field(default_factory=list)
    quota_reached: bool = False


def google_periods_to_intervals(periods: Sequence[Mapping[str, Any]]) -> list[dict[str, int]]:
    """Convert Google Places `regularOpeningHours.periods` to Rotala weekday/minute intervals.

    Google uses 0=Sunday..6=Saturday; Rotala uses 0=Monday..6=Sunday.
    """
    if not periods:
        return []

    # Google represents 24/7 venues as one period with open.day=0, 00:00 and no close key
    if len(periods) == 1 and periods[0].get("close") is None:
        open_info = periods[0].get("open")
        open_day = open_info.get("day") if isinstance(open_info, Mapping) else None
        if (
            isinstance(open_info, Mapping)
            and not isinstance(open_day, bool)
            and open_day == 0
            and int(open_info.get("hour") or 0) == 0
            and int(open_info.get("minute") or 0) == 0
        ):
            return [
                {"weekday": d, "opens_minute": 0, "closes_minute": _MINUTES_PER_DAY}
                for d in range(7)
            ]
        return []

    intervals: list[dict[str, int]] = []
    for period in periods:
        open_info = period.get("open")
        close_info = period.get("close")
        if (
            not isinstance(open_info, Mapping)
            or not isinstance(close_info, Mapping)
            or "day" not in open_info
            or "day" not in close_info
        ):
            continue
        g_open_day = int(open_info["day"])
        g_close_day = int(close_info["day"])
        weekday = (g_open_day - 1) % 7
        opens_minute = int(open_info.get("hour", 0)) * 60 + int(open_info.get("minute", 0))
        closes_minute = int(close_info.get("hour", 0)) * 60 + int(close_info.get("minute", 0))
        day_delta = (g_close_day - g_open_day) % 7
        if day_delta > 0 or closes_minute <= opens_minute:
            closes_minute += max(day_delta, 1) * _MINUTES_PER_DAY
        intervals.append(
            {
                "weekday": weekday,
                "opens_minute": opens_minute,
                "closes_minute": closes_minute,
            }
        )

    intervals.sort(key=lambda iv: (iv["weekday"], iv["opens_minute"], iv["closes_minute"]))
    return intervals


def normalize_intervals_for_compare(
    intervals: Sequence[Mapping[str, Any]],
    *,
    check_date: date | None = None,
) -> list[tuple[int, int, int]]:
    """Return sorted, merged `(weekday, opens_minute, closes_minute)` tuples for comparison.

    When `check_date` is provided, seasonal intervals with `valid_from`/`valid_to` bounds are
    filtered to those active on `check_date` (BR-02, UC-10).
    """
    by_day: dict[int, list[tuple[int, int]]] = {}
    for iv in intervals:
        if check_date is not None:
            valid_from = _parse_iso_date(iv.get("valid_from"))
            valid_to = _parse_iso_date(iv.get("valid_to"))
            if valid_from is not None and check_date < valid_from:
                continue
            if valid_to is not None and check_date > valid_to:
                continue
        day = int(iv["weekday"])
        by_day.setdefault(day, []).append((int(iv["opens_minute"]), int(iv["closes_minute"])))

    normalized: list[tuple[int, int, int]] = []
    for day in sorted(by_day):
        merged: list[list[int]] = []
        for start, end in sorted(by_day[day]):
            if merged and start <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], end)
            else:
                merged.append([start, end])
        for start, end in merged:
            normalized.append((day, start, end))
    return normalized


def compare_place_with_google(
    place: Mapping[str, Any],
    google_place: Mapping[str, Any] | None,
    *,
    check_date: date | None = None,
) -> PlaceCheckResult:
    """Compare one stored place against a transient Google Places lookup (FR-07, NFR-30)."""
    osm_key = f"{place['osm_type']}/{int(place['osm_id'])}"
    name = str(place.get("name") or osm_key)
    hours_status = str(place.get("hours_status") or "")

    if google_place is None:
        return PlaceCheckResult(
            osm_key=osm_key, place_name=name, status="not_found", hours_status=hours_status
        )

    google_loc = google_place.get("location")
    if isinstance(google_loc, Mapping):
        stored_lat, stored_lon = place.get("lat"), place.get("lon")
        g_lat, g_lon = google_loc.get("latitude"), google_loc.get("longitude")
        if (
            _is_finite_number(stored_lat)
            and _is_finite_number(stored_lon)
            and _is_finite_number(g_lat)
            and _is_finite_number(g_lon)
            and _haversine_meters(float(stored_lat), float(stored_lon), float(g_lat), float(g_lon))
            > MAX_MATCH_DISTANCE_METERS
        ):
            return PlaceCheckResult(
                osm_key=osm_key,
                place_name=name,
                status="not_found",
                hours_status=hours_status,
            )

    biz_status = str(google_place.get("businessStatus") or "OPERATIONAL")
    if biz_status == "CLOSED_PERMANENTLY":
        return PlaceCheckResult(
            osm_key=osm_key,
            place_name=name,
            status="permanently_closed",
            detail="Google reports CLOSED_PERMANENTLY",
            hours_status=hours_status,
        )
    if biz_status == "CLOSED_TEMPORARILY":
        return PlaceCheckResult(
            osm_key=osm_key,
            place_name=name,
            status="temporarily_closed",
            detail="Google reports CLOSED_TEMPORARILY",
            hours_status=hours_status,
        )

    reg_hours = google_place.get("regularOpeningHours")
    periods = reg_hours.get("periods") if isinstance(reg_hours, Mapping) else None
    if not isinstance(periods, Sequence) or isinstance(periods, (str, bytes)) or not periods:
        return PlaceCheckResult(
            osm_key=osm_key, place_name=name, status="no_google_hours", hours_status=hours_status
        )

    google_norm = normalize_intervals_for_compare(google_periods_to_intervals(periods))
    if not google_norm:
        return PlaceCheckResult(
            osm_key=osm_key, place_name=name, status="no_google_hours", hours_status=hours_status
        )

    effective_date = check_date if check_date is not None else _today_in_istanbul()
    stored_norm = normalize_intervals_for_compare(
        place.get("opening_hours_intervals") or [],
        check_date=effective_date,
    )
    if stored_norm != google_norm:
        if len(stored_norm) == len(google_norm):
            detail = f"opening/closing times differ across {len(stored_norm)} intervals"
        else:
            detail = f"stored={len(stored_norm)} intervals vs google={len(google_norm)} intervals"
        return PlaceCheckResult(
            osm_key=osm_key,
            place_name=name,
            status="hours_differ",
            detail=detail,
            hours_status=hours_status,
        )

    return PlaceCheckResult(
        osm_key=osm_key, place_name=name, status="match", hours_status=hours_status
    )


class GooglePlacesClient:
    """Minimal HTTPS client for Google Places API (New) Text Search (FR-07, NFR-30)."""

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = GOOGLE_SEARCH_TEXT_URL,
        timeout_seconds: float = 10.0,
    ) -> None:
        cleaned_key = api_key.strip()
        if not cleaned_key:
            raise ValueError("Google Places API key must not be empty")
        if not base_url.startswith("https://"):
            raise ValueError("Google Places base_url must start with https://")
        self._api_key = cleaned_key
        self._base_url = base_url
        self._timeout = timeout_seconds

    def lookup_place(self, place: Mapping[str, Any]) -> Mapping[str, Any] | None:
        """Query Google Places Text Search biased around the place's Istanbul coordinates."""
        payload: dict[str, Any] = {
            "textQuery": f"{place['name']}, Istanbul",
            "maxResultCount": 1,
        }
        lat = place.get("lat")
        lon = place.get("lon")
        if lat is not None and lon is not None:
            payload["locationBias"] = {
                "circle": {
                    "center": {"latitude": float(lat), "longitude": float(lon)},
                    "radius": 500.0,
                }
            }

        # base_url is verified to use https:// in __init__
        req = Request(  # noqa: S310
            self._base_url,
            data=json.dumps(payload).encode("utf-8"),
            method="POST",
            headers={
                "Content-Type": "application/json",
                "X-Goog-Api-Key": self._api_key,
                "X-Goog-FieldMask": GOOGLE_FIELD_MASK,
            },
        )
        try:
            # base_url is verified to use https:// in __init__
            with urlopen(req, timeout=self._timeout) as resp:  # noqa: S310
                body = json.loads(resp.read().decode("utf-8"))
        except HTTPError as exc:
            err_body = ""
            try:
                err_body = exc.read().decode("utf-8", errors="replace")
            except OSError:
                err_body = ""
            if exc.code == 429 or any(
                marker in err_body
                for marker in ("RESOURCE_EXHAUSTED", "RATE_LIMIT_EXCEEDED", "QUOTA_EXCEEDED")
            ):
                raise GoogleQuotaError(f"Google Places quota reached (HTTP {exc.code})") from exc
            raise GooglePlacesError(f"Google Places HTTP {exc.code}") from exc
        except (URLError, HTTPException, TimeoutError, OSError, json.JSONDecodeError) as exc:
            raise GooglePlacesError(f"Google Places request failed: {exc}") from exc

        places = body.get("places") if isinstance(body, Mapping) else None
        if not places:
            return None
        first = places[0]
        return first if isinstance(first, Mapping) else None


def select_places_for_check(
    places: Sequence[Mapping[str, Any]],
    *,
    limit: int = 100,
    osm_keys: Sequence[str] | None = None,
) -> list[Mapping[str, Any]]:
    """Select active places by explicit OSM keys or top-N popularity_score (FR-07)."""
    active = [p for p in places if p.get("is_active") is True]
    if osm_keys:
        wanted = set(osm_keys)
        return [p for p in active if f"{p['osm_type']}/{int(p['osm_id'])}" in wanted]
    ranked = sorted(
        active,
        key=lambda p: (
            -float(p.get("popularity_score") or 0.0),
            str(p["osm_type"]),
            int(p["osm_id"]),
        ),
    )
    return ranked[: max(limit, 0)]


def check_places(
    places: Sequence[Mapping[str, Any]],
    client: GooglePlacesLookup,
    *,
    check_date: date | None = None,
) -> VerificationReport:
    """Run read-only Google Places checks and stop cleanly on quota exhaustion (FR-07, UC-10 A2)."""
    report = VerificationReport()
    for idx, place in enumerate(places):
        osm_key = f"{place['osm_type']}/{int(place['osm_id'])}"
        name = str(place.get("name") or osm_key)
        try:
            google_place = client.lookup_place(place)
        except GoogleQuotaError:
            report.quota_reached = True
            for rem in places[idx:]:
                rem_key = f"{rem['osm_type']}/{int(rem['osm_id'])}"
                report.unchecked.append(
                    {"osm_key": rem_key, "name": str(rem.get("name") or rem_key)}
                )
            break
        except GooglePlacesError as exc:
            report.results.append(
                PlaceCheckResult(
                    osm_key=osm_key,
                    place_name=name,
                    status="error",
                    detail=str(exc),
                    hours_status=str(place.get("hours_status") or ""),
                )
            )
            continue

        report.results.append(compare_place_with_google(place, google_place, check_date=check_date))
    return report


_STATUS_LABELS = {
    "hours_differ": "hours differ",
    "permanently_closed": "permanently closed",
    "temporarily_closed": "temporarily closed",
    "not_found": "not found on Google",
    "no_google_hours": "no Google hours",
    "error": "lookup error",
}


def format_verification_report(report: VerificationReport) -> str:
    """Format a transient human-readable discrepancy report (FR-07, NFR-30)."""
    flagged = [r for r in report.results if r.status in _STATUS_LABELS]
    matched = sum(1 for r in report.results if r.status == "match")
    lines = [
        "Google Places Verification Report (transient only; Google data is not stored per NFR-30)",
        f"Checked: {len(report.results)} | Matched: {matched} | Flagged: {len(flagged)} "
        f"| Unchecked: {len(report.unchecked)}",
    ]
    if flagged:
        lines.append("\nFlagged places for manual verification on official websites:")
        for item in flagged:
            label = _STATUS_LABELS[item.status]
            hours_tag = f" | hours: {item.hours_status}" if item.hours_status else ""
            suffix = f" ({item.detail})" if item.detail else ""
            lines.append(f"- [{label}{hours_tag}] {item.osm_key} — {item.place_name}{suffix}")
    if report.unchecked:
        lines.append("\nUnchecked places (stopped cleanly after Google quota limit, UC-10 A2):")
        for rem in report.unchecked:
            lines.append(f"- {rem['osm_key']} — {rem['name']}")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for WBS-1.4 non-persistent Google Places verification (FR-07, NFR-30)."""
    parser = argparse.ArgumentParser(
        description="Check stored Istanbul place hours against Google Places without storing data."
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=DEFAULT_PLACES_PATH,
        help="Read-only path to cleaned_places.json (default: data/processed/cleaned_places.json)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=100,
        help="Number of top active places by popularity_score to check (default: 100)",
    )
    parser.add_argument(
        "--osm-key",
        action="append",
        dest="osm_keys",
        help="Check specific OSM key(s) such as way/335415778 (repeatable)",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)

    api_key = _resolve_api_key()
    if not api_key:
        print(
            "Error: GOOGLE_PLACES_API_KEY is not set. Set it in your environment or .env.",
            file=sys.stderr,
        )
        return 2

    if not args.input.is_file():
        print(f"Error: input file not found: {args.input}", file=sys.stderr)
        return 2

    try:
        places = json.loads(args.input.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"Error: invalid JSON in {args.input}: {exc}", file=sys.stderr)
        return 2
    if not isinstance(places, list):
        print(f"Error: invalid JSON in {args.input}: expected a list of places", file=sys.stderr)
        return 2
    selected = select_places_for_check(places, limit=args.limit, osm_keys=args.osm_keys)
    if args.osm_keys:
        found_keys = {f"{p['osm_type']}/{int(p['osm_id'])}" for p in selected}
        missing_keys = [k for k in args.osm_keys if k not in found_keys]
        if missing_keys:
            print(
                f"Warning: unmatched or inactive OSM key(s): {', '.join(missing_keys)}",
                file=sys.stderr,
            )
    client = GooglePlacesClient(api_key=api_key)
    report = check_places(selected, client)
    print(format_verification_report(report))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
