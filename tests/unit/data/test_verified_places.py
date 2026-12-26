"""Unit and artifact verification tests for WBS-1.3 (#55: FR-03, FR-05, @SC-06)."""

from __future__ import annotations

import copy
import json
import re
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from data.scripts.clean_places import (
    apply_verified_and_museum_data,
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


def test_verified_entries_and_top100_places_have_honest_hours_and_fees() -> None:
    """Verify strict provenance on all verified entries and honest fallbacks on Top 100."""
    assert VERIFIED_PLACES_PATH.is_file(), "data/manual/verified_places.json must exist"
    verified_raw = json.loads(VERIFIED_PLACES_PATH.read_text(encoding="utf-8"))["places"]
    places = json.loads(CLEANED_PLACES_PATH.read_text(encoding="utf-8"))
    active = [p for p in places if p.get("is_active") is True]
    all_keys = {f"{p['osm_type']}/{int(p['osm_id'])}" for p in active}
    assert set(verified_raw).issubset(all_keys), (
        f"Unmatched keys in verified_places.json: {set(verified_raw) - all_keys}"
    )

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

    union_top = [
        p
        for p in active
        if float(p["popularity_score"]) >= popularity_cutoff
        or (sitelinks_cutoff > 0 and int(p.get("wikidata_sitelinks") or 0) >= sitelinks_cutoff)
    ]
    assert len(union_top) >= 100

    # Global provenance invariant: every verified hours/fee record has a real non-Google URL + date.
    verified_hours_count = 0
    verified_fees_count = 0
    for p in active:
        label = f"{p['osm_type']}/{p['osm_id']} ({p['name']})"
        is_museum = p["category_code"] == "museum" or "museum" in (p.get("extra_categories") or [])

        if p["hours_status"] == "verified":
            verified_hours_count += 1
            src = p.get("hours_source_url")
            assert isinstance(src, str), f"{label} missing hours_source_url"
            assert HTTP_RE.match(src), f"{label} invalid hours_source_url"
            assert "google." not in src.lower(), f"{label} must not store Google URL (NFR-30)"
            checked = p.get("hours_checked_at")
            assert isinstance(checked, str), f"{label} missing hours_checked_at"
            assert date.fromisoformat(checked), f"{label} invalid hours_checked_at"
            intervals = p.get("opening_hours_intervals") or []
            assert len(intervals) > 0, f"{label} verified place must have opening intervals"
            for iv in intervals:
                le = iv.get("last_entry_minute")
                if le is not None:
                    assert iv["opens_minute"] <= le < iv["closes_minute"], f"{label} bad last_entry"
        else:
            assert p.get("hours_source_url") is None, f"{label} unverified hours has source_url"
            assert p.get("hours_checked_at") is None, f"{label} unverified hours has checked_at"

        fee_status = p["fee_status"]
        fees = p.get("fees") or []
        assert fee_status in ("verified", "osm", "default", "synthetic", "unknown"), (
            f"{label} unexpected fee_status '{fee_status}'"
        )
        if fee_status == "verified":
            verified_fees_count += 1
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
        elif fee_status == "osm":
            for f in fees:
                assert not f.get("is_synthetic", False), f"{label} osm fee cannot be synthetic"
        elif fee_status == "synthetic":
            assert is_museum, f"{label} non-museum cannot have synthetic fee_status (FR-03, FR-05)"
            assert len(fees) > 0
            assert any(f["is_synthetic"] is True for f in fees)
            for f in fees:
                if f["is_synthetic"]:
                    assert f["amount"] > 0
                    assert f.get("source_url") is None
                    assert f.get("checked_at") is None
        else:  # unknown or default
            assert fees == [], f"{label} {fee_status} fee_status must have no fee rows"

    assert verified_hours_count >= 35
    assert verified_fees_count >= 25

    # PO spot-check regressions on PR #59
    by_osm = {(p["osm_type"], int(p["osm_id"])): p for p in active}
    saray_kol = by_osm[("node", 6180706492)]
    assert saray_kol["fee_status"] == "verified"
    saray_fees = {f["visitor_type"]: f["amount"] for f in saray_kol["fees"]}
    assert saray_fees == {"foreign": 280.0, "citizen": 80.0}

    # DÖSİMM Müzekart-only citizen venues: verified foreign fee + synthetic citizen fee (FR-03/05)
    galata = by_osm[("way", 23236783)]
    assert galata["category_code"] == "museum"
    assert galata["extra_categories"] == ["attraction", "historic", "viewpoint"]

    for osm_key, expected_citizen_try in (
        (("way", 23236783), 100.0),
        (("way", 335374188), 100.0),
        (("node", 5113500256), 100.0),
        (("relation", 7318154), 100.0),
        (("node", 5113620695), 100.0),
        (("way", 165718178), 100.0),
    ):
        dosim_place = by_osm[osm_key]
        assert dosim_place["fee_status"] == "synthetic"
        dosim_fees = {f["visitor_type"]: f for f in dosim_place["fees"]}
        assert dosim_fees["foreign"]["is_synthetic"] is False
        assert dosim_fees["foreign"]["source_url"] is not None
        assert dosim_fees["citizen"]["is_synthetic"] is True
        assert dosim_fees["citizen"]["amount"] == expected_citizen_try
        assert dosim_fees["citizen"]["source_url"] is None
        assert dosim_fees["citizen"]["checked_at"] is None

    # Issue #167 (Q-54): Archaeology Museums complex gets 120-min estimated highlights visit;
    # Çinili Köşk (way/103339339) and Eski Şark Eserleri Müzesi (way/103339340) are inactive.
    assert by_osm[("way", 335374188)]["visit_minutes"] == 120
    assert ("way", 103339339) not in by_osm
    assert ("way", 103339340) not in by_osm

    trump_avm = by_osm[("way", 163629174)]
    assert trump_avm["hours_status"] == "osm"
    assert trump_avm["hours_source_url"] is None
    assert trump_avm["fee_status"] == "default"

    zorlu = by_osm[("relation", 4840435)]
    assert zorlu["hours_status"] == "verified"
    assert zorlu["fee_status"] == "default"
    assert zorlu["fees"] == []

    # PR #190 review (FR-03): 3 newly-entered Top-100 museums at cutoff 0.5484
    oyuncak = by_osm[("way", 573564519)]
    assert oyuncak["hours_status"] == "verified"
    assert oyuncak["hours_source_url"] == "https://istanbuloyuncakmuzesi.com/pages/sss"
    assert oyuncak["hours_checked_at"] == "2026-12-16"
    assert oyuncak["fee_status"] == "verified"
    oyuncak_fees = {f["visitor_type"]: f["amount"] for f in oyuncak["fees"]}
    assert oyuncak_fees == {"foreign": 420.0, "citizen": 350.0}

    ataturk_sisli = by_osm[("way", 698165879)]
    assert ataturk_sisli["hours_status"] == "verified"
    assert ataturk_sisli["hours_checked_at"] == "2026-12-16"
    assert ataturk_sisli["fee_status"] == "verified"
    ataturk_fees = {f["visitor_type"]: f["amount"] for f in ataturk_sisli["fees"]}
    assert ataturk_fees == {"foreign": 0.0, "citizen": 0.0}

    aviation = by_osm[("way", 1508373585)]
    assert aviation["hours_status"] == "verified"
    assert aviation["hours_checked_at"] == "2026-12-16"
    assert aviation["fee_status"] == "synthetic"
    aviation_fees = {f["visitor_type"]: f for f in aviation["fees"]}
    assert aviation_fees["foreign"]["is_synthetic"] is True
    assert aviation_fees["citizen"]["is_synthetic"] is True

    # Artifact must match re-applying verified_places.json through apply_verified_and_museum_data
    reapplied = apply_verified_and_museum_data(copy.deepcopy(places), verified_raw)
    assert reapplied == places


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

    # Issue #33 P625 audit: Sultanahmet Firuz Ağa Camii (way/132277802) uses Q2565317,
    # leaving Beyoğlu Firuzağa Camisi (way/246685201, Q127418248) active and distinct
    assert by_osm[("way", 132277802)]["wikidata_id"] == "Q2565317"
    assert by_osm[("way", 132277802)]["description"] == "Historic mosque in Fatih, Istanbul"
    assert by_osm[("way", 132277802)]["is_active"] is True
    assert by_osm[("way", 246685201)]["wikidata_id"] == "Q127418248"
    assert by_osm[("way", 246685201)]["is_active"] is True

    # Gezi protests node, File Market supermarket, and closed/restoration museums are inactive
    assert by_osm[("node", 13313649957)]["is_active"] is False
    assert by_osm[("node", 13313649957)]["wikidata_id"] is None
    assert by_osm[("node", 12002547773)]["is_active"] is False
    assert by_osm[("way", 1153966162)]["is_active"] is False
    assert by_osm[("node", 3254468506)]["is_active"] is False

    for p in places:
        if p.get("wikidata_id"):
            assert p["wikidata_id"] != "Q114749"


def test_wikidata_sparql_strips_human_qids() -> None:
    """Verify collector P31=Q5 filter strips human Wikidata Q-IDs."""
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


@pytest.mark.parametrize("minutes", [1, 2, 32766, 32767])
def test_visit_minutes_from_1_to_32767_are_accepted(minutes: int) -> None:
    """The points inside both limits; the next test refuses 0 and 32768."""
    place = {
        "osm_type": "way",
        "osm_id": 100,
        "name": "Test Park",
        "category_code": "park",
        "extra_categories": [],
        "is_active": True,
        "fee_status": "default",
        "fees": [],
    }

    apply_verified_and_museum_data([place], {"way/100": {"visit_minutes": minutes}})

    assert place["visit_minutes"] == minutes


@pytest.mark.parametrize(("amount", "accepted"), [(-0.01, False), (0, False), (0.01, True)])
def test_a_synthetic_fee_is_above_0(amount: float, accepted: bool) -> None:
    """FR-05: three points around the limit."""
    place = {
        "osm_type": "way",
        "osm_id": 100,
        "name": "Test Museum",
        "category_code": "museum",
        "extra_categories": [],
        "is_active": True,
        "fee_status": "unknown",
        "fees": [],
    }
    fees = [{"visitor_type": "foreign", "amount": amount, "is_synthetic": True}]
    verified = {"way/100": {"fee_status": "synthetic", "fees": fees}}

    if accepted:
        apply_verified_and_museum_data([place], verified)
        assert [f["amount"] for f in place["fees"] if f["visitor_type"] == "foreign"] == [amount]
    else:
        with pytest.raises(ValueError, match="must be positive"):
            apply_verified_and_museum_data([place], verified)


@pytest.mark.parametrize(
    "proof", [{"source_url": "https://muze.gov.tr"}, {"checked_at": "2026-11-18"}]
)
def test_a_synthetic_fee_has_no_source(proof: dict[str, str]) -> None:
    """FR-05: a fee with a source or a date of checking is not synthetic."""
    fee = {"visitor_type": "foreign", "amount": 10.0, "is_synthetic": True, **proof}
    place = {
        "osm_type": "way",
        "osm_id": 100,
        "name": "Test Museum",
        "category_code": "museum",
        "extra_categories": [],
        "is_active": True,
        "fee_status": "unknown",
        "fees": [],
    }

    with pytest.raises(ValueError, match="cannot be verified or sourced"):
        apply_verified_and_museum_data(
            [place], {"way/100": {"fee_status": "synthetic", "fees": [fee]}}
        )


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
        ({**base_entry, "visit_minutes": 0}, "visit_minutes must be in 1..32767"),
        ({**base_entry, "visit_minutes": -15}, "visit_minutes must be in 1..32767"),
        ({**base_entry, "visit_minutes": 32768}, "visit_minutes must be in 1..32767"),
        ({**base_entry, "visit_minutes": True}, "Invalid visit_minutes"),
        ({**base_entry, "visit_minutes": "120"}, "Invalid visit_minutes"),
        ({**base_entry, "opening_hours": "by appointment"}, "no intervals"),
        ({**base_entry, "last_entry_minute": 1100}, "last_entry_minute"),
        ({**base_entry, "fee_status": "bogus"}, "fee_status"),
        ({**base_entry, "fee_status": "default"}, "cannot have fee rows"),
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

    valid_place = dict(sample_place)
    apply_verified_and_museum_data([valid_place], {"way/100": {**base_entry, "visit_minutes": 120}})
    assert valid_place["visit_minutes"] == 120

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

    # Verify valid verified overlay (`last_entry_offset_minutes`), hours-only / fees-only
    # overlays, and synthetic museum fallbacks
    batch = [
        dict(sample_place, osm_id=101, name="Modern Art"),
        dict(sample_place, osm_id=102, name="Free Gallery", fee_raw="no"),
        dict(sample_place, osm_id=103, name="Örnek Kasrı"),
        dict(sample_place, osm_id=104, name="District Museum"),
        dict(sample_place, osm_id=105, name="Test Mall", category_code="market"),
        dict(sample_place, osm_id=106, name="Toy Museum", hours_status="osm"),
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
            },
            "way/105": {
                "opening_hours": "Mo-Su 10:00-22:00",
                "hours_source_url": "https://example.com/faq",
                "hours_checked_at": "2026-11-24",
                "fee_status": "default",
                "fees": [],
            },
            "way/106": {
                "fee_status": "verified",
                "fees": [
                    {
                        "visitor_type": "foreign",
                        "amount": 350.0,
                        "currency": "TRY",
                        "is_synthetic": False,
                        "source_url": "https://example.com/tickets",
                        "checked_at": "2026-11-24",
                    },
                    {
                        "visitor_type": "citizen",
                        "amount": 350.0,
                        "currency": "TRY",
                        "is_synthetic": False,
                        "source_url": "https://example.com/tickets",
                        "checked_at": "2026-11-24",
                    },
                ],
            },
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
    assert batch[4]["hours_status"] == "verified"
    assert batch[4]["fee_status"] == "default"
    assert batch[4]["fees"] == []
    assert batch[5]["hours_status"] == "osm"
    assert batch[5]["fee_status"] == "verified"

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


def test_cr14_verified_venues_and_gateless_monuments_match_cleaned_dataset() -> None:
    """CR-14 (#195): 8 verified venues match verified_places.json; gated sites stay unknown."""
    verified_doc = json.loads(VERIFIED_PLACES_PATH.read_text(encoding="utf-8"))
    verified_places = verified_doc["places"]
    cleaned = json.loads(CLEANED_PLACES_PATH.read_text(encoding="utf-8"))
    by_key = {f"{p['osm_type']}/{p['osm_id']}": p for p in cleaned}

    expected_verified = {
        "relation/7614527": (20.0, "EUR", 0.0, "TRY", None),
        "relation/13234926": (570.0, "TRY", 160.0, "TRY", 1050),
        "way/315607041": (1500.0, "TRY", 1000.0, "TRY", None),
        "way/412141123": (0.0, "TRY", 0.0, "TRY", None),
        "way/520568808": (250.0, "TRY", 250.0, "TRY", 1050),
        "way/884165212": (350.0, "TRY", 350.0, "TRY", 1080),
        "way/1035943038": (400.0, "TRY", 50.0, "TRY", None),
        "way/1033333873": (0.0, "TRY", 0.0, "TRY", None),
    }
    for key, (f_amt, f_cur, c_amt, c_cur, last_entry) in expected_verified.items():
        v_entry = verified_places[key]
        c_entry = by_key[key]
        assert c_entry["is_active"] is True
        assert c_entry["fee_status"] == "verified"
        assert c_entry["fees"] == v_entry["fees"]
        fees_by_type = {f["visitor_type"]: f for f in c_entry["fees"]}
        assert fees_by_type["foreign"]["amount"] == f_amt
        assert fees_by_type["foreign"]["currency"] == f_cur
        assert fees_by_type["citizen"]["amount"] == c_amt
        assert fees_by_type["citizen"]["currency"] == c_cur
        for fee_row in c_entry["fees"]:
            assert fee_row["is_synthetic"] is False
            assert fee_row["source_url"].startswith("https://")
            assert fee_row["checked_at"] == "2026-12-17"
        if last_entry is not None:
            assert c_entry["hours_status"] == "verified"
            assert all(
                iv["last_entry_minute"] == last_entry for iv in c_entry["opening_hours_intervals"]
            )

    # Kariye keeps OSM hours; Akvaryum preserves previously verified hours
    assert by_key["relation/7614527"]["hours_status"] == "osm"
    assert by_key["way/315607041"]["hours_status"] == "verified"
    assert by_key["way/315607041"]["hours_checked_at"] == "2026-11-24"

    # Gateless open-air monuments are default with no fee rows; gated Top-100 sites stay unknown
    assert by_key["relation/4473230"]["fee_status"] == "default"
    assert by_key["relation/4473230"]["fees"] == []
    assert by_key["way/1120852417"]["fee_status"] == "default"
    assert by_key["way/1120852417"]["fees"] == []
    assert by_key["node/5602054323"]["fee_status"] == "default"
    assert by_key["node/5602054323"]["fees"] == []
    assert by_key["way/151790453"]["is_active"] is False
    assert by_key["relation/4297528"]["is_active"] is False
    assert by_key["way/722961117"]["fee_status"] == "unknown"
    assert by_key["way/722961117"]["fees"] == []
