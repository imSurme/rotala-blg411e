"""Acceptance test: @SC-06 Google Places check scenario of place_data.feature (WBS-1.4)."""

from __future__ import annotations

import copy
from typing import Any

from data.scripts.check_google_places import check_places, format_verification_report


def test_SC06_google_check_lists_differences_without_storing_google_data() -> None:
    """Implements @SC-06 @US-04 @FR-07 @NFR-30 from tests/acceptance/features/place_data.feature."""
    # Given the stored hours of "Place X" are Tuesday to Sunday 09:00-17:00
    place_x: dict[str, Any] = {
        "osm_type": "way",
        "osm_id": 1001,
        "name": "Place X",
        "category_code": "museum",
        "lat": 41.0115,
        "lon": 28.9833,
        "popularity_score": 0.9,
        "is_active": True,
        "hours_status": "verified",
        "opening_hours_intervals": [
            {"weekday": d, "opens_minute": 540, "closes_minute": 1020} for d in (1, 2, 3, 4, 5, 6)
        ],
    }
    snapshot = copy.deepcopy(place_x)

    # And Google Places reports Monday to Sunday 09:00-19:00 for "Place X"
    google_response = {
        "displayName": {"text": "Place X"},
        "businessStatus": "OPERATIONAL",
        "regularOpeningHours": {
            "periods": [
                {
                    "open": {"day": d, "hour": 9, "minute": 0},
                    "close": {"day": d, "hour": 19, "minute": 0},
                }
                for d in range(7)
            ]
        },
    }

    class FakeGoogleClient:
        def lookup_place(self, place: dict[str, Any]) -> dict[str, Any] | None:
            assert place["name"] == "Place X"
            return google_response

    # When the data maintainer runs the Google check for "Place X"
    report = check_places([place_x], FakeGoogleClient())
    output = format_verification_report(report)

    # Then "Place X" is listed as "hours differ"
    assert len(report.results) == 1
    assert report.results[0].status == "hours_differ"
    assert "Place X" in output
    assert "hours differ" in output.lower()

    # And nothing from Google Places is written to the database or stored in place records (NFR-30)
    assert place_x == snapshot
    assert "not stored" in output.lower()
