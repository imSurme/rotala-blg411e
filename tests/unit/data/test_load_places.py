"""Unit tests for database place loader (WBS-1.2)."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import column

from app.models.place import Place
from data.scripts.collect_places import CATEGORIES
from data.scripts.load_places import (
    format_load_report,
    load_places_to_db,
    main,
    parse_incomplete_categories_from_report,
    run_load_pipeline,
)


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
    assert stats["places_rejected"] == 3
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


def test_parse_incomplete_categories_and_coverage_report_guard(tmp_path: Path) -> None:
    """Verify FR-06 coverage_report.json protection and error handling (#34)."""
    with pytest.raises(FileNotFoundError):
        parse_incomplete_categories_from_report(tmp_path / "missing_report.json")

    bad_root = tmp_path / "bad_root.json"
    bad_root.write_text('"not-a-list-or-dict"', encoding="utf-8")
    with pytest.raises(ValueError, match="Unexpected JSON structure"):
        parse_incomplete_categories_from_report(bad_root)

    bad_entry = tmp_path / "bad_entry.json"
    bad_entry.write_text('["not-a-mapping"]', encoding="utf-8")
    with pytest.raises(ValueError, match="Invalid category entry"):
        parse_incomplete_categories_from_report(bad_entry)

    bad_cats = tmp_path / "bad_cats.json"
    bad_cats.write_text('{"categories": "invalid"}', encoding="utf-8")
    with pytest.raises(ValueError, match="Invalid 'categories' list"):
        parse_incomplete_categories_from_report(bad_cats)

    empty_report = tmp_path / "empty_report.json"
    empty_report.write_text("[]", encoding="utf-8")
    assert parse_incomplete_categories_from_report(empty_report) == set(CATEGORIES)

    # Complete report except 'market' failed (`is_complete = false`)
    report_rows = [
        {
            "category_code": cat,
            "place_count": 10 if cat != "market" else 5,
            "with_opening_hours": 1,
            "with_fee_info": 1,
            "with_wikidata_id": 1,
            "is_complete": cat != "market",
            "used_cached_files": False,
        }
        for cat in CATEGORIES
    ]
    report_file = tmp_path / "coverage_report.json"
    report_file.write_text(json.dumps(report_rows), encoding="utf-8")

    assert parse_incomplete_categories_from_report(report_file) == {"market"}

    # Wrapper dict format + missing category from CATEGORIES + 0-count category
    wrapper_file = tmp_path / "wrapper_report.json"
    wrapper_file.write_text(
        json.dumps(
            {
                "incomplete_categories": ["viewpoint"],
                "categories": [
                    {"category_code": "park", "place_count": 0, "is_complete": True},
                    {"category_code": "palace", "place_count": 3, "used_cached_files": True},
                ],
            }
        ),
        encoding="utf-8",
    )
    inc_wrapper = parse_incomplete_categories_from_report(wrapper_file)
    assert {"viewpoint", "park", "palace"} <= inc_wrapper
    # Categories omitted from `categories` are also protected
    assert "museum" in inc_wrapper

    # End-to-end loader guard with `coverage_report_path` (place_data.feature @FR-06)
    session = MagicMock()
    session.scalars.return_value.all.return_value = list(CATEGORIES)
    session.scalar.return_value = 101
    session.execute.return_value.all.return_value = []

    sample = [
        {
            "osm_type": "way",
            "osm_id": 123,
            "name": "Gülhane Parkı",
            "category_code": "park",
            "lat": 41.01,
            "lon": 28.98,
            "is_active": True,
        }
    ]
    stats = load_places_to_db(
        sample,
        session,
        deactivate_missing=True,
        coverage_report_path=report_file,
    )
    assert stats["incomplete_categories_count"] == 1
    report_text = format_load_report(stats, ["market"])
    assert "market" in report_text
    assert "All categories complete." in format_load_report(stats, [])


def test_preserve_admin_deactivations_and_cli_main(tmp_path: Path) -> None:
    """Verify Q-34 / FR-65 admin deactivation preservation and CLI entry point (#34)."""
    session = MagicMock()
    session.scalars.return_value.all.return_value = ["park"]
    session.scalar.return_value = 101
    session.execute.return_value.all.return_value = []

    sample = [
        {
            "osm_type": "way",
            "osm_id": 555,
            "name": "Admin Closed Park",
            "category_code": "park",
            "lat": 41.01,
            "lon": 28.98,
            "is_active": True,
        }
    ]

    with patch.object(Place, "admin_deactivated", column("admin_deactivated"), create=True):
        stats = load_places_to_db(
            sample,
            session,
            deactivate_missing=False,
            admin_deactivated_osm_keys={("way", 555)},
        )
    assert stats["places_upserted"] == 1
    upsert_stmt = session.scalar.call_args.args[0]
    assert "CASE WHEN" in str(upsert_stmt)

    # Test CLI main() with --input and --coverage-report
    cleaned_path = tmp_path / "cleaned.json"
    cleaned_path.write_text(json.dumps(sample), encoding="utf-8")
    cov_path = tmp_path / "cov.json"
    cov_path.write_text(
        json.dumps(
            [{"category_code": c, "place_count": 5, "is_complete": True} for c in CATEGORIES]
        ),
        encoding="utf-8",
    )

    mock_session = MagicMock()
    mock_session.__enter__.return_value = mock_session
    mock_session.scalars.return_value.all.return_value = list(CATEGORIES)
    mock_session.scalar.return_value = 1
    mock_session.execute.return_value.all.return_value = []
    mock_factory = MagicMock(return_value=mock_session)

    with patch("data.scripts.load_places.get_sessionmaker", return_value=mock_factory):
        rc = main(["--input", str(cleaned_path), "--coverage-report", str(cov_path)])
    assert rc == 0
