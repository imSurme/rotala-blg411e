"""Unit and artifact verification tests for WBS-1.3 (#55: FR-03, FR-05, @SC-06)."""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from data.scripts.clean_places import (
    apply_verified_and_museum_data,
    clean_places_dataset,
    rank_top_places,
)
from data.scripts.collect_places import (
    RawOsmPlace,
    build_wikidata_sparql_query,
    merge_osm_and_wikidata,
    parse_wikidata_response,
)
from data.scripts.load_places import load_places_to_db

REPO_ROOT = Path(__file__).resolve().parents[3]
CLEANED_PLACES_PATH = REPO_ROOT / "data" / "processed" / "cleaned_places.json"
VERIFIED_PLACES_PATH = REPO_ROOT / "data" / "manual" / "verified_places.json"

HTTP_RE = re.compile(r"^https?://\S+$", re.IGNORECASE)
HUMAN_DESC_RE = re.compile(
    r"\b(sultan of|emperor of|politician|statesman|grand vizier|human)\b",
    re.IGNORECASE,
)


def test_top100_places_have_verified_hours_and_checked_fees() -> None:
    """Verify FR-03 and @SC-06 across the top 100 places under both tie-breaking orders."""
    assert VERIFIED_PLACES_PATH.is_file(), "data/manual/verified_places.json must exist"
    verified_raw = json.loads(VERIFIED_PLACES_PATH.read_text(encoding="utf-8"))["places"]
    places = json.loads(CLEANED_PLACES_PATH.read_text(encoding="utf-8"))
    all_keys = {f"{p['osm_type']}/{int(p['osm_id'])}" for p in places if p.get("is_active")}
    assert set(verified_raw).issubset(all_keys), (
        f"Unmatched keys in verified_places.json: {set(verified_raw) - all_keys}"
    )
    active = [p for p in places if p.get("is_active") is True]

    top_asc = rank_top_places(active, limit=100)
    assert len(top_asc) == 100
    popularity_cutoff = float(top_asc[99]["popularity_score"])

    by_sitelinks = sorted(
        active,
        key=lambda p: (
            -int(p.get("wikidata_sitelinks") or 0),
            -float(p["popularity_score"]),
        ),
    )
    sitelinks_cutoff = int(by_sitelinks[99].get("wikidata_sitelinks") or 0)

    # Every active place at or above the 100th popularity_score (and 100th wikidata_sitelinks)
    # must satisfy FR-03 so ANY SQL tie-breaking order returns 100% verified places.
    union_top = [
        p
        for p in active
        if float(p["popularity_score"]) >= popularity_cutoff
        or (sitelinks_cutoff > 0 and int(p.get("wikidata_sitelinks") or 0) >= sitelinks_cutoff)
    ]
    assert len(union_top) >= 100

    unverified = [
        f"{p['osm_type']}/{p['osm_id']} ({p['name']}, cat={p['category_code']})"
        for p in union_top
        if p["hours_status"] != "verified"
    ]
    assert unverified == [], f"Unverified top/tied places ({len(unverified)}): {unverified}"

    for p in union_top:
        label = f"{p['osm_type']}/{p['osm_id']} ({p['name']})"
        # 1. Verified opening hours with official source URL and check date
        assert p["hours_status"] == "verified", f"{label} must have verified hours"
        src = p.get("hours_source_url")
        assert isinstance(src, str), f"{label} missing hours_source_url"
        assert HTTP_RE.match(src), f"{label} invalid hours_source_url"
        assert "google." not in src.lower(), f"{label} must not store Google Places URL (NFR-30)"
        checked = p.get("hours_checked_at")
        assert isinstance(checked, str), f"{label} missing hours_checked_at"
        assert date.fromisoformat(checked), f"{label} invalid hours_checked_at"
        intervals = p.get("opening_hours_intervals") or []
        assert len(intervals) > 0, f"{label} verified place must have opening intervals"
        for iv in intervals:
            le = iv.get("last_entry_minute")
            if le is not None:
                assert iv["opens_minute"] <= le < iv["closes_minute"], f"{label} bad last_entry"

        # 2. Checked entry fees: verified with source+date, synthetic without source, or unknown
        fee_status = p["fee_status"]
        fees = p.get("fees") or []
        assert fee_status in ("verified", "synthetic", "unknown"), (
            f"{label} top-100 fee_status cannot remain '{fee_status}'"
        )
        if fee_status == "verified":
            assert len(fees) > 0, f"{label} verified fee_status requires place_fees rows"
            for f in fees:
                assert f["is_synthetic"] is False, f"{label} synthetic fee marked verified"
                f_src = f.get("source_url")
                assert isinstance(f_src, str), f"{label} verified fee missing source_url"
                assert HTTP_RE.match(f_src), f"{label} verified fee invalid source_url"
                assert "google." not in f_src.lower()
                f_chk = f.get("checked_at")
                assert isinstance(f_chk, str)
                assert date.fromisoformat(f_chk)
        elif fee_status == "synthetic":
            is_museum = p["category_code"] == "museum" or "museum" in (
                p.get("extra_categories") or []
            )
            assert is_museum, f"{label} non-museum cannot have synthetic fee_status (FR-03, FR-05)"
            assert len(fees) > 0
            assert any(f["is_synthetic"] is True for f in fees)
            for f in fees:
                if f["is_synthetic"]:
                    assert f["amount"] > 0
                    assert f.get("source_url") is None
                    assert f.get("checked_at") is None
        else:  # unknown
            assert fees == [], f"{label} unknown fee_status must have no fee rows"

    # Global invariant across active places: synthetic fees only exist on museums with amount > 0
    for p in active:
        is_museum = p["category_code"] == "museum" or "museum" in (p.get("extra_categories") or [])
        if p["fee_status"] == "synthetic":
            assert is_museum, f"{p['name']} non-museum has fee_status='synthetic'"
        for f in p.get("fees") or []:
            if f.get("is_synthetic"):
                assert is_museum, f"{p['name']} non-museum has synthetic fee row"
                assert f["amount"] > 0, f"{p['name']} synthetic fee must have amount > 0"


def test_all_active_museums_have_foreign_and_citizen_fees_per_fr05() -> None:
    """Verify FR-05 (Customer Meeting 1 R3) for every active place with main or extra museum."""
    places = json.loads(CLEANED_PLACES_PATH.read_text(encoding="utf-8"))
    active_museums = [
        p
        for p in places
        if p.get("is_active") is True
        and (p["category_code"] == "museum" or "museum" in (p.get("extra_categories") or []))
    ]
    assert len(active_museums) >= 100

    for p in active_museums:
        label = f"{p['osm_type']}/{p['osm_id']} ({p['name']})"
        fees = p.get("fees") or []
        by_vtype = {f["visitor_type"]: f for f in fees}
        assert "foreign" in by_vtype, f"{label} missing foreign visitor fee (FR-05)"
        assert "citizen" in by_vtype, f"{label} missing citizen visitor fee (FR-05)"
        assert p["fee_status"] in ("verified", "synthetic"), (
            f"{label} museum fee_status must be verified or synthetic, got {p['fee_status']}"
        )

        any_synthetic = False
        for vtype in ("foreign", "citizen"):
            f = by_vtype[vtype]
            assert f["amount"] >= 0
            assert f["currency"] in ("TRY", "EUR")
            if f["is_synthetic"]:
                any_synthetic = True
                assert f["amount"] > 0, f"{label} synthetic museum fee must be > 0 (FR-05, FR-42)"
                assert f.get("source_url") is None, (
                    f"{label} synthetic fee must not have a source_url (FR-05)"
                )
                assert f.get("checked_at") is None
            else:
                f_src = f.get("source_url")
                assert isinstance(f_src, str), f"{label} non-synthetic museum fee missing source"
                assert HTTP_RE.match(f_src), f"{label} non-synthetic museum fee bad source_url"
                f_chk = f.get("checked_at")
                assert isinstance(f_chk, str)
                assert date.fromisoformat(f_chk)

        if any_synthetic:
            assert p["fee_status"] == "synthetic", (
                f"{label} museum with synthetic fee must have fee_status='synthetic' (Q-12)"
            )
        else:
            assert p["fee_status"] == "verified"

    # Issue #40/#53 review check: Aya İrini closes on Tuesdays (weekday 1), like Topkapı
    by_osm = {(p["osm_type"], int(p["osm_id"])): p for p in places}
    aya_irini = by_osm[("relation", 4742554)]
    assert aya_irini["hours_status"] == "verified"
    aya_weekdays = {iv["weekday"] for iv in aya_irini["opening_hours_intervals"]}
    assert 1 not in aya_weekdays
    assert {0, 2, 3, 4, 5, 6} <= aya_weekdays


def test_wikidata_links_have_no_human_or_event_qids() -> None:
    """Verify Issue #55 AC 3: Sultan Ahmet Türbesi fixed and no human Q-IDs remain."""
    places = json.loads(CLEANED_PLACES_PATH.read_text(encoding="utf-8"))
    by_osm = {(p["osm_type"], int(p["osm_id"])): p for p in places}

    # Sultan Ahmet Türbesi points to Tomb of Ahmed I (Q55698720), not Sultan Ahmed I (Q114749)
    sultan_ahmet_tomb = by_osm[("way", 103953125)]
    assert sultan_ahmet_tomb["wikidata_id"] == "Q55698720"

    # Gezi protests node, File Market supermarket, and Restoration-closed museums are inactive
    assert by_osm[("node", 13313649957)]["is_active"] is False
    assert by_osm[("node", 13313649957)]["wikidata_id"] is None
    assert by_osm[("node", 12002547773)]["is_active"] is False
    assert by_osm[("way", 1153966162)]["is_active"] is False

    for p in places:
        if p.get("wikidata_id"):
            assert p["wikidata_id"] != "Q114749"
            desc = p.get("description") or ""
            assert not HUMAN_DESC_RE.search(desc), (
                f"{p['osm_type']}/{p['osm_id']} has human description: {desc}"
            )


def test_wikidata_sparql_and_cleaner_strip_human_qids() -> None:
    """Verify collector P31=Q5 filter and cleaner human-description guard."""
    sparql = build_wikidata_sparql_query(["Q114749", "Q47476"])
    assert "wdt:P31 wd:Q5" in sparql

    payload = {
        "results": {
            "bindings": [
                {
                    "item": {"value": "http://www.wikidata.org/entity/Q114749"},
                    "label_en": {"value": "Ahmed I"},
                    "desc_en": {"value": "14th Sultan of the Ottoman Empire"},
                    "sitelinks": {"value": "74"},
                    "is_human": {"value": "true"},
                }
            ]
        }
    }
    entities = parse_wikidata_response(payload)
    assert entities["Q114749"].is_human is True

    osm_place = RawOsmPlace(
        osm_type="way",
        osm_id=999,
        wikidata_id="Q114749",
        name="Test Türbe",
        category_code="historic",
        lat=41.01,
        lon=28.98,
    )
    merged = merge_osm_and_wikidata([osm_place], {"Q114749": entities["Q114749"]})
    assert merged[0].wikidata_id is None
    assert merged[0].wikidata_sitelinks is None

    # Cleaner fallback guard when cached raw JSON already contains a human description
    cleaned = clean_places_dataset(
        [
            {
                "osm_type": "node",
                "osm_id": 777777,
                "wikidata_id": "Q99999",
                "wikidata_sitelinks": 50,
                "name": "Örnek Türbe",
                "description": "Ottoman politician and statesman",
                "category_code": "historic",
                "lat": 41.01,
                "lon": 28.98,
            }
        ]
    )
    assert cleaned[0]["wikidata_id"] is None
    assert cleaned[0]["wikidata_sitelinks"] is None


def test_apply_verified_validation_and_loader_date_parsing() -> None:
    """Verify error guards on invalid verified entries and date conversion in load_places_to_db."""
    sample_place = {
        "osm_type": "way",
        "osm_id": 100,
        "name": "Test Museum",
        "category_code": "museum",
        "extra_categories": [],
        "lat": 41.01,
        "lon": 28.98,
        "is_active": True,
        "popularity_score": 0.8,
        "hours_status": "default",
        "opening_hours_intervals": [],
        "fee_status": "unknown",
        "fees": [],
    }
    base_entry = {
        "opening_hours": "Tu-Su 09:00-17:00",
        "hours_source_url": "https://muze.gov.tr",
        "hours_checked_at": "2026-11-18",
        "fee_status": "verified",
        "fees": [
            {
                "visitor_type": "foreign",
                "amount": 100.0,
                "currency": "TRY",
                "is_synthetic": False,
                "source_url": "https://muze.gov.tr",
                "checked_at": "2026-11-18",
            }
        ],
    }
    invalid_cases = [
        ({**base_entry, "hours_source_url": "https://maps.google.com/place"}, "hours_source_url"),
        ({**base_entry, "opening_hours": "by appointment"}, "no intervals"),
        ({**base_entry, "last_entry_minute": 1100}, "last_entry_minute"),
        ({**base_entry, "fee_status": "default"}, "fee_status"),
        (
            {
                **base_entry,
                "fees": [{"visitor_type": "foreign", "amount": 10.0, "is_synthetic": True}],
            },
            "(?i)synthetic",
        ),
        (
            {
                **base_entry,
                "fees": [{"visitor_type": "foreign", "amount": 10.0, "is_synthetic": False}],
            },
            "requires source",
        ),
        ({**base_entry, "fees": []}, "requires fee rows"),
        ({**base_entry, "fee_status": "unknown"}, "cannot have fee rows"),
        ({**base_entry, "fee_status": "synthetic"}, "requires synthetic rows"),
        (
            {
                **base_entry,
                "fee_status": "synthetic",
                "fees": [{"visitor_type": "foreign", "amount": 0.0, "is_synthetic": True}],
            },
            "must be positive",
        ),
    ]
    for bad_entry, pattern in invalid_cases:
        with pytest.raises(ValueError, match=pattern):
            apply_verified_and_museum_data([dict(sample_place)], {"way/100": bad_entry})

    # Reject synthetic fee_status or synthetic fee rows on non-museum places (FR-03, FR-05)
    non_museum = dict(sample_place, category_code="historic")
    with pytest.raises(ValueError, match="non-museum"):
        apply_verified_and_museum_data(
            [dict(non_museum)],
            {
                "way/100": {
                    **base_entry,
                    "fee_status": "synthetic",
                    "fees": [{"visitor_type": "foreign", "amount": 100.0, "is_synthetic": True}],
                }
            },
        )
    with pytest.raises(ValueError, match="non-museum"):
        apply_verified_and_museum_data(
            [dict(non_museum)],
            {
                "way/100": {
                    **base_entry,
                    "fees": [{"visitor_type": "foreign", "amount": 100.0, "is_synthetic": True}],
                }
            },
        )

    # Verify valid verified overlay (`last_entry_offset_minutes`) + synthetic museum fallbacks
    batch = [
        dict(sample_place, osm_id=101, name="Modern Art"),
        dict(sample_place, osm_id=102, name="Free Gallery", fee_raw="no"),
        dict(sample_place, osm_id=103, name="Örnek Kasrı"),
        dict(sample_place, osm_id=104, name="District Museum"),
    ]
    apply_verified_and_museum_data(
        batch,
        {
            "way/101": {
                **base_entry,
                "last_entry_offset_minutes": 30,
                "fees": [
                    *base_entry["fees"],
                    {
                        "visitor_type": "citizen",
                        "amount": 50.0,
                        "currency": "TRY",
                        "is_synthetic": False,
                        "source_url": "https://muze.gov.tr",
                        "checked_at": "2026-11-18",
                    },
                ],
            }
        },
    )
    assert batch[0]["fee_status"] == "verified"
    assert batch[0]["opening_hours_intervals"][0]["last_entry_minute"] == 990
    assert batch[1]["fee_status"] == "synthetic"
    assert [f["amount"] for f in batch[1]["fees"]] == [250.0, 100.0]
    assert batch[2]["fee_status"] == "synthetic"
    assert [f["amount"] for f in batch[2]["fees"]] == [300.0, 120.0]
    assert batch[3]["fee_status"] == "synthetic"
    assert [f["amount"] for f in batch[3]["fees"]] == [250.0, 100.0]

    # Verify load_places_to_db converts ISO date strings to Python `datetime.date` objects
    verified_record = {
        "osm_type": "way",
        "osm_id": 335415778,
        "wikidata_id": "Q170495",
        "name": "Topkapı Sarayı",
        "category_code": "palace",
        "extra_categories": ["museum"],
        "lat": 41.0115,
        "lon": 28.9833,
        "popularity_score": 0.8261,
        "hours_status": "verified",
        "hours_source_url": "https://www.millisaraylar.gov.tr",
        "hours_checked_at": "2026-11-18",
        "fee_status": "verified",
        "is_active": True,
        "opening_hours_intervals": [
            {
                "weekday": 0,
                "opens_minute": 540,
                "closes_minute": 1020,
                "last_entry_minute": 990,
                "valid_from": "2026-01-01",
                "valid_to": "2026-12-31",
            }
        ],
        "fees": [
            {
                "visitor_type": "foreign",
                "amount": 2750.0,
                "currency": "TRY",
                "is_synthetic": False,
                "source_url": "https://www.millisaraylar.gov.tr",
                "checked_at": "2026-11-18",
            },
            {
                "visitor_type": "citizen",
                "amount": 500.0,
                "currency": "TRY",
                "is_synthetic": False,
                "source_url": "https://www.millisaraylar.gov.tr",
                "checked_at": "2026-11-18",
            },
        ],
    }
    session = MagicMock()
    session.scalars.return_value.all.return_value = ["palace", "museum"]
    session.scalar.return_value = 1
    session.execute.return_value.all.return_value = []

    stats = load_places_to_db([verified_record], session, deactivate_missing=False)
    assert stats["places_upserted"] == 1
    assert stats["fees_inserted"] == 2

    hours_batch = next(
        c.args[1]
        for c in session.execute.call_args_list
        if len(c.args) > 1 and isinstance(c.args[1], list) and "opens_minute" in c.args[1][0]
    )
    assert hours_batch[0]["valid_from"] == date(2026, 1, 1)
    assert hours_batch[0]["valid_to"] == date(2026, 12, 31)
    assert hours_batch[0]["last_entry_minute"] == 990

    fee_batch = next(
        c.args[1]
        for c in session.execute.call_args_list
        if len(c.args) > 1 and isinstance(c.args[1], list) and "amount" in c.args[1][0]
    )
    assert fee_batch[0]["checked_at"] == date(2026, 11, 18)
