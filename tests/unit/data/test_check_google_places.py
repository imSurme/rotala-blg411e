"""Unit tests for WBS-1.4 Google Places verification (FR-07, NFR-30, US-04, UC-10)."""

from __future__ import annotations

import io
import json
import math
from datetime import date
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError, URLError

import pytest

from data.scripts.check_google_places import (
    GooglePlacesClient,
    GooglePlacesError,
    GoogleQuotaError,
    check_places,
    compare_place_with_google,
    format_verification_report,
    google_periods_to_intervals,
    main,
    select_places_for_check,
)


def _google_period(
    open_day: int,
    open_hour: int,
    open_min: int,
    close_day: int,
    close_hour: int,
    close_min: int,
) -> dict[str, Any]:
    return {
        "open": {"day": open_day, "hour": open_hour, "minute": open_min},
        "close": {"day": close_day, "hour": close_hour, "minute": close_min},
    }


def _sample_place(
    osm_id: int = 1001,
    name: str = "Place X",
    *,
    weekdays: tuple[int, ...] = (1, 2, 3, 4, 5, 6),
    opens: int = 540,
    closes: int = 1020,
    popularity_score: float = 0.9,
) -> dict[str, Any]:
    return {
        "osm_type": "way",
        "osm_id": osm_id,
        "name": name,
        "category_code": "museum",
        "lat": 41.0115,
        "lon": 28.9833,
        "popularity_score": popularity_score,
        "is_active": True,
        "hours_status": "verified",
        "opening_hours_intervals": [
            {"weekday": d, "opens_minute": opens, "closes_minute": closes} for d in weekdays
        ],
    }


def test_google_periods_to_intervals_maps_weekdays_overnight_and_24_7() -> None:
    """Google day 0=Sunday..6=Saturday maps to Rotala 0=Monday..6=Sunday."""
    periods = [
        _google_period(0, 9, 0, 0, 17, 0),  # Sunday -> weekday 6
        _google_period(1, 10, 30, 1, 18, 45),  # Monday -> weekday 0
        _google_period(5, 18, 0, 6, 2, 0),  # Friday 18:00 to Saturday 02:00 -> 1080..1560
    ]
    assert google_periods_to_intervals(periods) == [
        {"weekday": 0, "opens_minute": 630, "closes_minute": 1125},
        {"weekday": 4, "opens_minute": 1080, "closes_minute": 1560},
        {"weekday": 6, "opens_minute": 540, "closes_minute": 1020},
    ]

    # 24/7 single open period without close key (Google Places API New format)
    open_24_7 = [{"open": {"day": 0, "hour": 0, "minute": 0}}]
    assert google_periods_to_intervals(open_24_7) == [
        {"weekday": d, "opens_minute": 0, "closes_minute": 1440} for d in range(7)
    ]

    # Malformed periods missing "day" or partial single period without close are NOT 24/7
    assert google_periods_to_intervals([{}]) == []
    assert google_periods_to_intervals([{"open": {"day": 1, "hour": 9, "minute": 0}}]) == []
    assert google_periods_to_intervals([{"open": {"hour": 9}, "close": {"hour": 17}}]) == []
    assert google_periods_to_intervals([]) == []


def test_format_verification_report_accounts_for_not_found_and_no_google_hours() -> None:
    """Every checked place is accounted for in matched or flagged and shows stored hours_status."""
    places = [
        {**_sample_place(osm_id=1, name="Place A"), "hours_status": "verified"},
        {**_sample_place(osm_id=2, name="Place B"), "hours_status": "default"},
    ]

    class SparseClient:
        def lookup_place(self, place: dict[str, Any]) -> dict[str, Any] | None:
            return None if place["osm_id"] == 1 else {"businessStatus": "OPERATIONAL"}

    report = check_places(places, SparseClient())
    text = format_verification_report(report)
    assert "Checked: 2 | Matched: 0 | Flagged: 2 | Unchecked: 0" in text
    assert "not found on Google" in text
    assert "no Google hours" in text
    assert "hours: verified" in text
    assert "hours: default" in text


def test_compare_place_with_google_rejects_distant_namesake_over_300m() -> None:
    """PR #88 review (UC-10 A3): a namesake > 300 m away must become not_found, not closed."""
    place = _sample_place(osm_id=77, name="Galata Venue")  # lat=41.0115, lon=28.9833

    # ~5.2 km away and CLOSED_PERMANENTLY -> must be rejected as not_found (no false deactivation)
    distant_closed = {
        "businessStatus": "CLOSED_PERMANENTLY",
        "location": {"latitude": 41.0500, "longitude": 29.0200},
    }
    far_res = compare_place_with_google(place, distant_closed)
    assert far_res.status == "not_found"
    # NFR-30: Google coordinates must never appear in transient result or report text
    assert "41.05" not in far_res.detail
    assert "29.02" not in far_res.detail

    # ~125 m away (within 300 m) -> accepted and flagged as permanently_closed
    nearby_closed = {
        "businessStatus": "CLOSED_PERMANENTLY",
        "location": {"latitude": 41.0125, "longitude": 28.9840},
    }
    near_res = compare_place_with_google(place, nearby_closed)
    assert near_res.status == "permanently_closed"
    assert near_res.hours_status == "verified"


@pytest.mark.parametrize(
    ("meters", "status"),
    [(299, "permanently_closed"), (300, "permanently_closed"), (301, "not_found")],
)
def test_compare_place_with_google_accepts_a_match_up_to_300_m_away(
    meters: int, status: str
) -> None:
    """UC-10: three points around the limit, due north of the stored position."""
    place = _sample_place()
    found = {
        "businessStatus": "CLOSED_PERMANENTLY",
        "location": {
            "latitude": place["lat"] + math.degrees(meters / 6_371_000),
            "longitude": place["lon"],
        },
    }

    assert compare_place_with_google(place, found).status == status


def test_compare_place_with_google_covers_all_statuses() -> None:
    """Verify match, closed statuses, missing Google hours, and not_found (FR-07)."""
    place = _sample_place(weekdays=(0, 1, 2, 3, 4, 5, 6), opens=540, closes=1020)
    matching_periods = [_google_period(d, 9, 0, d, 17, 0) for d in range(7)]

    assert (
        compare_place_with_google(
            place,
            {
                "businessStatus": "OPERATIONAL",
                "regularOpeningHours": {"periods": matching_periods},
            },
        ).status
        == "match"
    )
    # Same interval count but different times gives clear detail message
    diff_same_count = compare_place_with_google(
        place,
        {
            "businessStatus": "OPERATIONAL",
            "regularOpeningHours": {
                "periods": [_google_period(d, 10, 0, d, 18, 0) for d in range(7)]
            },
        },
    )
    assert diff_same_count.status == "hours_differ"
    assert "differ across 7 intervals" in diff_same_count.detail

    assert (
        compare_place_with_google(place, {"businessStatus": "CLOSED_PERMANENTLY"}).status
        == "permanently_closed"
    )
    assert (
        compare_place_with_google(place, {"businessStatus": "CLOSED_TEMPORARILY"}).status
        == "temporarily_closed"
    )
    assert compare_place_with_google(place, {"businessStatus": "OPERATIONAL"}).status == (
        "no_google_hours"
    )
    # Malformed periods that yield zero intervals must report no_google_hours (never false match
    # or false hours_differ) for both stored-hours and empty-stored-hours places
    malformed_google = {
        "businessStatus": "OPERATIONAL",
        "regularOpeningHours": {"periods": [{}]},
    }
    assert compare_place_with_google(place, malformed_google).status == "no_google_hours"
    unknown_hours_place = {
        **_sample_place(weekdays=()),
        "hours_status": "unknown",
        "opening_hours_intervals": [],
    }
    assert (
        compare_place_with_google(unknown_hours_place, malformed_google).status == "no_google_hours"
    )
    assert compare_place_with_google(place, None).status == "not_found"


def test_compare_place_with_google_filters_seasonal_intervals_by_check_date() -> None:
    """UC-10 / BR-02: only stored intervals valid on check_date are compared against Google."""
    seasonal_place = {
        **_sample_place(osm_id=50, name="Topkapı Sarayı", weekdays=()),
        "opening_hours_intervals": [
            {
                "weekday": 0,
                "opens_minute": 540,
                "closes_minute": 1080,
                "valid_from": "2026-04-01",
                "valid_to": "2026-10-31",
            },
            {
                "weekday": 0,
                "opens_minute": 540,
                "closes_minute": 1020,
                "valid_from": "2026-11-01",
                "valid_to": "2027-03-31",
            },
        ],
    }
    google_winter = {
        "businessStatus": "OPERATIONAL",
        "regularOpeningHours": {"periods": [_google_period(1, 9, 0, 1, 17, 0)]},
    }
    assert (
        compare_place_with_google(
            seasonal_place, google_winter, check_date=date(2026, 12, 1)
        ).status
        == "match"
    )
    assert (
        compare_place_with_google(
            seasonal_place, google_winter, check_date=date(2026, 7, 15)
        ).status
        == "hours_differ"
    )


def test_check_places_stops_cleanly_on_quota_error_and_lists_unchecked() -> None:
    """Implements UC-10 A2: stop cleanly on quota error and list unchecked places."""
    places = [
        _sample_place(osm_id=1, name="Topkapı Sarayı"),
        _sample_place(osm_id=2, name="Galata Kulesi"),
        _sample_place(osm_id=3, name="Dolmabahçe Sarayı"),
    ]

    class QuotaClient:
        def __init__(self) -> None:
            self.calls = 0

        def lookup_place(self, place: dict[str, Any]) -> dict[str, Any] | None:
            self.calls += 1
            if self.calls == 1:
                return {"businessStatus": "CLOSED_PERMANENTLY"}
            raise GoogleQuotaError("HTTP 429 quota exceeded")

    client = QuotaClient()
    report = check_places(places, client)

    assert client.calls == 2
    assert report.quota_reached is True
    assert [r.place_name for r in report.results] == ["Topkapı Sarayı"]
    assert report.results[0].status == "permanently_closed"
    assert [u["name"] for u in report.unchecked] == ["Galata Kulesi", "Dolmabahçe Sarayı"]

    formatted = format_verification_report(report)
    assert "permanently closed" in formatted.lower()
    assert "Galata Kulesi" in formatted
    assert "Dolmabahçe Sarayı" in formatted
    assert "unchecked" in formatted.lower()


def test_check_places_records_transient_error_and_continues() -> None:
    """A single lookup network error is recorded without crashing the batch."""
    places = [
        _sample_place(osm_id=1, name="Broken Lookup"),
        _sample_place(osm_id=2, name="Healthy Place"),
    ]

    class FlakyClient:
        def lookup_place(self, place: dict[str, Any]) -> dict[str, Any] | None:
            if place["osm_id"] == 1:
                raise GooglePlacesError("timeout")
            return {"businessStatus": "CLOSED_TEMPORARILY"}

    report = check_places(places, FlakyClient())
    assert [r.status for r in report.results] == ["error", "temporarily_closed"]
    assert report.unchecked == []


def test_google_places_client_request_and_error_handling() -> None:
    """Verify HTTPS enforcement, minimal field mask, 429 quota handling, and network errors."""
    with pytest.raises(ValueError, match="https://"):
        GooglePlacesClient(api_key="test-key", base_url="http://places.googleapis.com")
    with pytest.raises(ValueError, match="API key"):
        GooglePlacesClient(api_key="   ")

    client = GooglePlacesClient(api_key="test-key", timeout_seconds=5.0)
    place = _sample_place(name="Topkapı Sarayı")

    fake_resp = MagicMock()
    fake_resp.read.return_value = json.dumps(
        {"places": [{"businessStatus": "OPERATIONAL"}]}
    ).encode("utf-8")
    fake_resp.__enter__.return_value = fake_resp

    with patch("data.scripts.check_google_places.urlopen", return_value=fake_resp) as mock_open:
        result = client.lookup_place(place)
        assert result is not None
        assert result["businessStatus"] == "OPERATIONAL"
        req = mock_open.call_args.args[0]
        assert req.full_url.startswith("https://places.googleapis.com/v1/places:searchText")
        assert req.get_header("X-goog-api-key") == "test-key"
        field_mask = req.get_header("X-goog-fieldmask")
        assert "places.businessStatus" in field_mask
        assert "places.regularOpeningHours.periods" in field_mask
        assert "places.location" in field_mask
        assert "places.displayName" not in field_mask

    # Empty places list -> None
    empty_resp = MagicMock()
    empty_resp.read.return_value = json.dumps({"places": []}).encode("utf-8")
    empty_resp.__enter__.return_value = empty_resp
    with patch("data.scripts.check_google_places.urlopen", return_value=empty_resp):
        assert client.lookup_place(place) is None

    # Invalid JSON body -> GooglePlacesError (never leaking API key)
    bad_json_resp = MagicMock()
    bad_json_resp.read.return_value = b"not-json"
    bad_json_resp.__enter__.return_value = bad_json_resp
    with (
        patch("data.scripts.check_google_places.urlopen", return_value=bad_json_resp),
        pytest.raises(GooglePlacesError) as exc_info,
    ):
        client.lookup_place(place)
    assert "test-key" not in str(exc_info.value)

    # HTTP 429 -> GoogleQuotaError
    err_429 = HTTPError(
        url="https://places.googleapis.com/v1/places:searchText",
        code=429,
        msg="Too Many Requests",
        hdrs=None,  # type: ignore[arg-type]
        fp=io.BytesIO(b'{"error": {"status": "RESOURCE_EXHAUSTED"}}'),
    )
    with (
        patch("data.scripts.check_google_places.urlopen", side_effect=err_429),
        pytest.raises(GoogleQuotaError),
    ):
        client.lookup_place(place)

    # HTTP 403 with QUOTA_EXCEEDED -> GoogleQuotaError
    err_403_quota = HTTPError(
        url="https://places.googleapis.com/v1/places:searchText",
        code=403,
        msg="Forbidden",
        hdrs=None,  # type: ignore[arg-type]
        fp=io.BytesIO(b'{"error": {"status": "QUOTA_EXCEEDED"}}'),
    )
    with (
        patch("data.scripts.check_google_places.urlopen", side_effect=err_403_quota),
        pytest.raises(GoogleQuotaError),
    ):
        client.lookup_place(place)

    # HTTP 500 -> GooglePlacesError
    err_500 = HTTPError(
        url="https://places.googleapis.com/v1/places:searchText",
        code=500,
        msg="Internal Server Error",
        hdrs=None,  # type: ignore[arg-type]
        fp=io.BytesIO(b"error"),
    )
    with (
        patch("data.scripts.check_google_places.urlopen", side_effect=err_500),
        pytest.raises(GooglePlacesError),
    ):
        client.lookup_place(place)

    # Network error -> GooglePlacesError
    with (
        patch("data.scripts.check_google_places.urlopen", side_effect=URLError("offline")),
        pytest.raises(GooglePlacesError),
    ):
        client.lookup_place(place)


def test_select_places_for_check_and_cli_main(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify selection ordering, --osm-key filtering, missing key error, and read-only CLI."""
    p1 = _sample_place(osm_id=10, name="Low Pop", popularity_score=0.2)
    p2 = _sample_place(osm_id=20, name="High Pop", popularity_score=0.95)
    p3 = {**_sample_place(osm_id=30, name="Inactive", popularity_score=0.99), "is_active": False}

    selected = select_places_for_check([p1, p2, p3], limit=1)
    assert [p["name"] for p in selected] == ["High Pop"]

    filtered = select_places_for_check([p1, p2, p3], osm_keys=["way/10"])
    assert [p["name"] for p in filtered] == ["Low Pop"]

    data_file = tmp_path / "cleaned.json"
    original_json = json.dumps([p1, p2, p3])
    data_file.write_text(original_json, encoding="utf-8")

    # Missing GOOGLE_PLACES_API_KEY (in env and .env) fails cleanly
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("GOOGLE_PLACES_API_KEY", raising=False)
    assert main(["--input", str(data_file), "--limit", "1"]) == 2
    assert "GOOGLE_PLACES_API_KEY" in capsys.readouterr().err

    # Key set in .env works when environment variable is unset, and key is never printed
    (tmp_path / ".env").write_text('GOOGLE_PLACES_API_KEY="secret-dotenv-key"\n', encoding="utf-8")
    with patch("data.scripts.check_google_places.GooglePlacesClient.lookup_place") as mock_lookup:
        mock_lookup.return_value = {"businessStatus": "CLOSED_TEMPORARILY"}
        assert main(["--input", str(data_file), "--limit", "1"]) == 0
    dotenv_captured = capsys.readouterr()
    assert "secret-dotenv-key" not in dotenv_captured.out
    assert "secret-dotenv-key" not in dotenv_captured.err

    # Invalid JSON --input fails cleanly with exit code 2
    bad_input = tmp_path / "broken.json"
    bad_input.write_text("{not valid json", encoding="utf-8")
    assert main(["--input", str(bad_input)]) == 2
    assert "invalid json" in capsys.readouterr().err.lower()

    # Missing input file fails cleanly with exit code 2
    monkeypatch.setenv("GOOGLE_PLACES_API_KEY", "fake-key")
    assert main(["--input", str(tmp_path / "missing.json")]) == 2
    assert "not found" in capsys.readouterr().err.lower()

    # Valid run with mocked client prints report and warns on unmatched --osm-key (NFR-30)
    with patch("data.scripts.check_google_places.GooglePlacesClient.lookup_place") as mock_lookup:
        mock_lookup.return_value = {"businessStatus": "CLOSED_TEMPORARILY"}
        rc = main(["--input", str(data_file), "--osm-key", "way/20", "--osm-key", "way/999"])
        assert rc == 0
    captured = capsys.readouterr()
    assert "High Pop" in captured.out
    assert "temporarily closed" in captured.out.lower()
    assert "way/999" in captured.err
    assert data_file.read_text(encoding="utf-8") == original_json
