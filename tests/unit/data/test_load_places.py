"""Unit tests for database place loader (WBS-1.2)."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from data.scripts.load_places import load_places_to_db, run_load_pipeline


def test_load_places_to_db_upsert_and_deactivate_missing() -> None:
    session = MagicMock()
    session.scalars.return_value.all.return_value = ["park", "museum", "historic"]
    session.scalar.return_value = 101

    # Simulate an existing active place in DB that is missing from the new batch
    session.execute.return_value.all.return_value = [
        SimpleNamespace(id=101, osm_type="way", osm_id=123),
        SimpleNamespace(id=999, osm_type="node", osm_id=88888),
    ]

    sample_places = [
        {
            "osm_type": "way",
            "osm_id": 123,
            "wikidata_id": "Q101",
            "name": "Test Park",
            "name_en": "Test Park EN",
            "description": "A beautiful park",
            "category_code": "park",
            "extra_categories": ["historic", "historic", "park"],
            "lat": 41.01,
            "lon": 28.97,
            "address": "Fatih",
            "website": "www.example.com",
            "wikidata_sitelinks": 20,
            "popularity_score": 0.75,
            "visit_minutes": 60,
            "opening_hours_raw": "24/7",
            "hours_status": "default",
            "fee_status": "osm",
            "is_active": True,
            "opening_hours_intervals": [{"weekday": 0, "opens_minute": 0, "closes_minute": 1440}],
            "fees": [
                {"visitor_type": "standard", "amount": 0.0, "currency": "TRY"},
                {"visitor_type": "standard", "amount": 10.0, "currency": "TRY"},
            ],
        },
        # Unknown category -> skipped
        {
            "osm_type": "node",
            "osm_id": 456,
            "name": "Unknown Cat",
            "category_code": "unknown_cat",
            "lat": 41.01,
            "lon": 28.97,
        },
        # Empty name -> skipped
        {
            "osm_type": "node",
            "osm_id": 457,
            "name": "   ",
            "category_code": "park",
            "lat": 41.01,
            "lon": 28.97,
        },
        # Outside Istanbul bounding box -> skipped
        {
            "osm_type": "node",
            "osm_id": 458,
            "name": "Swapped Coords",
            "category_code": "park",
            "lat": 28.97,
            "lon": 41.01,
        },
    ]

    stats = load_places_to_db(sample_places, session, deactivate_missing=True)

    assert stats["places_upserted"] == 1
    assert stats["places_deactivated"] == 1
    assert stats["extra_categories_inserted"] == 1
    assert stats["opening_hours_inserted"] == 1
    assert stats["fees_inserted"] == 1
    assert session.commit.called

    # Verify PlaceFee received a Decimal amount, not a float
    fee_batches = [
        call.args[1]
        for call in session.execute.call_args_list
        if len(call.args) > 1
        and isinstance(call.args[1], list)
        and call.args[1]
        and "amount" in call.args[1][0]
    ]
    assert len(fee_batches) == 1
    assert isinstance(fee_batches[0][0]["amount"], Decimal)
    assert fee_batches[0][0]["amount"] == Decimal("0.0")


def test_run_load_pipeline_reads_json_and_calls_session(tmp_path: Path) -> None:
    json_file = tmp_path / "cleaned_places.json"
    json_file.write_text(
        json.dumps(
            [
                {
                    "osm_type": "node",
                    "osm_id": 10,
                    "name": "Galata Kulesi",
                    "category_code": "historic",
                    "lat": 41.0256,
                    "lon": 28.9741,
                    "popularity_score": 0.9,
                    "hours_status": "osm",
                    "fee_status": "unknown",
                    "is_active": True,
                }
            ]
        ),
        encoding="utf-8",
    )

    mock_session = MagicMock()
    mock_session.__enter__.return_value = mock_session
    mock_session.scalars.return_value.all.return_value = ["historic"]
    mock_session.scalar.return_value = 1
    mock_session.execute.return_value.all.return_value = []

    mock_factory = MagicMock(return_value=mock_session)

    with patch("data.scripts.load_places.get_sessionmaker", return_value=mock_factory):
        stats = run_load_pipeline(json_file)
        assert stats["places_upserted"] == 1

    with pytest.raises(FileNotFoundError):
        run_load_pipeline(tmp_path / "missing.json")


def test_load_places_to_db_skips_deactivation_for_rejected_categories_per_fr06() -> None:
    """Verify that categories with rejected records are excluded from deactivation (FR-06)."""
    session = MagicMock()
    # Database currently knows only 'park'
    session.scalars.return_value.all.return_value = ["park"]
    session.scalar.return_value = 101

    # Active places in DB: one park, one unknown category (e.g. unmigrated category 'beach')
    session.execute.return_value.all.return_value = [
        SimpleNamespace(id=101, osm_type="way", osm_id=123, category_code="park"),
    ]

    sample_places = [
        # Record with unknown category 'beach'
        {
            "osm_type": "node",
            "osm_id": 999,
            "name": "Kilyos Beach",
            "category_code": "beach",
            "lat": 41.25,
            "lon": 29.03,
        },
        # Valid park
        {
            "osm_type": "way",
            "osm_id": 123,
            "name": "Valid Park",
            "category_code": "park",
            "lat": 41.01,
            "lon": 28.97,
            "is_active": True,
        },
    ]

    stats = load_places_to_db(sample_places, session, deactivate_missing=True)
    assert stats["places_upserted"] == 1
    assert stats["places_deactivated"] == 0

    # Ensure deactivation query filtered out the skipped category 'beach'
    deact_calls = [
        call.args[0]
        for call in session.execute.call_args_list
        if hasattr(call.args[0], "whereclause")
    ]
    assert any("category_code NOT IN" in str(c) for c in deact_calls)

    # Also verify explicit `incomplete_categories` parameter protects categories per FR-06 (@SC-06)
    session.reset_mock()
    session.scalars.return_value.all.return_value = ["park", "market"]
    session.scalar.return_value = 101
    session.execute.return_value.all.return_value = []
    stats_inc = load_places_to_db(
        [sample_places[1]],
        session,
        deactivate_missing=True,
        incomplete_categories={"market"},
    )
    assert stats_inc["places_upserted"] == 1
    assert stats_inc["places_deactivated"] == 0
