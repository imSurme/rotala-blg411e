"""Tests for place data cleaning and transformation (WBS-1.2).

Covers:
- Deduplication of OSM elements sharing the same Wikidata Q-ID (uq_places_wikidata_active).
- Merging missing metadata and secondary categories from duplicate Q-IDs into the canonical record.
- Address, text, and URL normalization (<= 200 / 1000 / 2000 characters, http(s):// only).
- Market filter: dropping amenity=marketplace lacking a wikidata_id.
- Popularity score calculation from wikidata_sitelinks and osm_tag_completeness.
- Parsing opening_hours (OSM syntax, multi-rule, day-off, past-midnight) into intervals.
- Category default fallback for hours and fees (DatabaseSchema.md v1.2 §3.1).
- Validation of the full `data/processed/cleaned_places.json` artifact against all schema rules.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from data.scripts.clean_places import (
    CATEGORY_DEFAULTS,
    DEFAULT_VERIFIED_PLACES_PATH,
    apply_verified_and_museum_data,
    clean_places_dataset,
    compute_popularity_score,
    expand_days_range,
    is_within_istanbul_province,
    normalize_address,
    normalize_text,
    normalize_url,
    parse_fee_raw,
    parse_opening_hours_to_intervals,
    point_in_polygon,
    resolve_duplicate_wikidata_places,
    run_clean_pipeline,
    should_keep_place,
)


def test_istanbul_province_boundary_filter_and_no_silent_fallback(tmp_path: Path) -> None:
    square = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0), (0.0, 0.0)]
    assert point_in_polygon(5.0, 5.0, square) is True
    assert point_in_polygon(15.0, 5.0, square) is False

    # Inside Istanbul: Sultanahmet and Büyükada (Princes' Islands)
    assert is_within_istanbul_province(28.9784, 41.0082) is True
    assert is_within_istanbul_province(29.1186, 40.8542) is True

    # Inside ISTANBUL_BBOX but outside Istanbul province: Kasr-ı Hümayun (İzmit) and Kıyıköy
    assert is_within_istanbul_province(29.9197, 40.7636) is False
    assert is_within_istanbul_province(28.0947, 41.6358) is False

    # Outside ISTANBUL_BBOX entirely
    assert is_within_istanbul_province(32.8597, 39.9334) is False

    # No silent fallback when boundary file is missing or malformed
    missing_file = tmp_path / "missing_boundary.json"
    with pytest.raises(FileNotFoundError, match="Istanbul boundary file not found"):
        is_within_istanbul_province(28.9784, 41.0082, boundary_path=missing_file)

    empty_file = tmp_path / "empty_boundary.json"
    empty_file.write_text(json.dumps({"type": "Polygon", "coordinates": [[]]}), encoding="utf-8")
    with pytest.raises(ValueError, match="no coordinates"):
        is_within_istanbul_province(28.9784, 41.0082, boundary_path=empty_file)


def test_should_drop_marketplace_without_wikidata_and_invalid_coords() -> None:
    street_market = {
        "osm_type": "way",
        "osm_id": 12345,
        "name": "Kapaklı Kurban Pazarı",
        "category_code": "market",
        "wikidata_id": None,
        "lat": 41.01,
        "lon": 28.97,
        "raw_tags": {"amenity": "marketplace", "name": "Kapaklı Kurban Pazarı"},
    }
    assert should_keep_place(street_market) is False

    grand_bazaar = {
        "osm_type": "way",
        "osm_id": 54321,
        "name": "Kapalı Çarşı",
        "category_code": "market",
        "wikidata_id": "Q505954",
        "lat": 41.01,
        "lon": 28.97,
        "raw_tags": {"amenity": "marketplace", "name": "Kapalı Çarşı"},
    }
    assert should_keep_place(grand_bazaar) is True

    fountain = {
        "osm_type": "node",
        "osm_id": 99999,
        "name": "Ahmet Çeşmesi",
        "category_code": "historic",
        "wikidata_id": None,
        "lat": 41.01,
        "lon": 28.97,
        "raw_tags": {"historic": "fountain", "name": "Ahmet Çeşmesi"},
    }
    assert should_keep_place(fountain) is True

    # Empty name or out-of-Istanbul coordinates must be rejected
    assert should_keep_place({"name": "   ", "lat": 41.0, "lon": 29.0}) is False
    assert should_keep_place({"name": "Swapped", "lat": 28.97, "lon": 41.01}) is False


def test_normalize_text_address_and_url() -> None:
    assert normalize_text(None) is None
    assert normalize_text("   ") is None
    assert normalize_text("  Hello  ", max_length=3) == "Hel"

    assert normalize_address(None) is None
    assert normalize_address("   ") is None
    short_addr = "Sultanahmet, Fatih, İstanbul"
    assert normalize_address(short_addr) == short_addr
    assert len(normalize_address("A" * 250) or "") == 200

    assert normalize_url(None) is None
    assert normalize_url("   ") is None
    assert normalize_url("www.millisaraylar.gov.tr") == "https://www.millisaraylar.gov.tr"
    assert normalize_url("http://istanbul.gov.tr") == "http://istanbul.gov.tr"
    assert normalize_url("javascript:alert(1)") is None
    assert normalize_url("ftp://files.example.com") is None
    assert normalize_url("https://example.com/" + "a" * 2005) is None


def test_compute_popularity_score_normalization() -> None:
    score_min = compute_popularity_score(sitelinks=0, osm_tag_completeness=0.0, max_sitelinks=100)
    assert score_min == 0.0

    score_max = compute_popularity_score(sitelinks=100, osm_tag_completeness=1.0, max_sitelinks=100)
    assert 0.95 <= score_max <= 1.0

    score_none = compute_popularity_score(
        sitelinks=None, osm_tag_completeness=0.5, max_sitelinks=100
    )
    assert 0.0 < score_none <= 1.0


def test_resolve_duplicate_wikidata_places_merges_categories_and_metadata() -> None:
    p1 = {
        "osm_type": "way",
        "osm_id": 335415778,
        "wikidata_id": "Q170495",
        "name": "Topkapı Sarayı",
        "category_code": "palace",
        "extra_categories": ["historic"],
        "opening_hours_raw": None,
        "fee_raw": None,
        "lat": 41.0115,
        "lon": 28.9833,
    }
    p2 = {
        "osm_type": "node",
        "osm_id": 10284696709,
        "wikidata_id": "Q170495",
        "name": "Topkapı Sarayı",
        "category_code": "museum",
        "extra_categories": ["attraction"],
        "opening_hours_raw": "Mo, We-Su 09:00-18:00",
        "fee_raw": "yes",
        "lat": 41.0116,
        "lon": 28.9834,
    }

    resolved = resolve_duplicate_wikidata_places([p1, p2])
    active = [p for p in resolved if p["is_active"] is True]
    inactive = [p for p in resolved if p["is_active"] is False]
    assert len(active) == 1
    assert len(inactive) == 1

    canonical = active[0]
    assert canonical["osm_type"] == "way"
    assert canonical["extra_categories"] == ["attraction", "historic", "museum"]
    assert canonical["opening_hours_raw"] == "Mo, We-Su 09:00-18:00"
    assert canonical["fee_raw"] == "yes"


def test_expand_days_range_wrap_around_and_invalid() -> None:
    assert expand_days_range("Fr-Mo") == [0, 4, 5, 6]
    assert expand_days_range("Tu, Th, Sa") == [1, 3, 5]
    assert expand_days_range("InvalidDay") == []
    assert expand_days_range("Mo-Invalid") == []


def test_parse_opening_hours_to_intervals_comprehensive() -> None:
    assert parse_opening_hours_to_intervals(None) == []
    assert parse_opening_hours_to_intervals("closed") == []
    assert parse_opening_hours_to_intervals("off") == []
    assert parse_opening_hours_to_intervals("sunrise-sunset") == []

    # 24/7
    intervals_247 = parse_opening_hours_to_intervals("24/7")
    assert len(intervals_247) == 7
    assert all(r["opens_minute"] == 0 and r["closes_minute"] == 1440 for r in intervals_247)

    # Topkapı style: 'Mo, We-Su 09:00-18:00' (closed Tuesday=1)
    topkapi = parse_opening_hours_to_intervals("Mo, We-Su 09:00-18:00")
    assert [r["weekday"] for r in topkapi] == [0, 2, 3, 4, 5, 6]

    # Bare hours without days -> daily (Galata Kulesi style)
    daily = parse_opening_hours_to_intervals("09:00-20:30")
    assert len(daily) == 7
    assert daily[0]["opens_minute"] == 540
    assert daily[0]["closes_minute"] == 1230

    # Multiple intervals on the same day (Sultanahmet Camii style)
    multi = parse_opening_hours_to_intervals("Mo-Su 08:30-12:15, 14:00-16:45")
    assert len(multi) == 14

    # Day override and 'off' rule ('10:00-18:00; Su off' and 'Tu-Su 10:00-19:00, Su 12:00-18:00')
    no_sunday = parse_opening_hours_to_intervals("10:00-18:00; Su off")
    assert [r["weekday"] for r in no_sunday] == [0, 1, 2, 3, 4, 5]

    pera = parse_opening_hours_to_intervals("Tu-Su 10:00-19:00, Su 12:00-18:00")
    sunday_rows = [r for r in pera if r["weekday"] == 6]
    assert len(sunday_rows) == 1
    assert sunday_rows[0]["opens_minute"] == 720
    assert sunday_rows[0]["closes_minute"] == 1080

    # Past midnight: Friday 20:00-02:00 -> weekday 4, 1200-1560
    past_mid = parse_opening_hours_to_intervals("Fr 20:00-02:00")
    assert len(past_mid) == 1
    assert past_mid[0]["weekday"] == 4
    assert past_mid[0]["opens_minute"] == 1200
    assert past_mid[0]["closes_minute"] == 1560

    # In OSM syntax, a later ';' rule replaces the earlier rule for the same day
    override_friday = parse_opening_hours_to_intervals("Mo-Su 09:00-12:00; Fr 14:00-18:00")
    friday_shifts = [r for r in override_friday if r["weekday"] == 4]
    assert [(r["opens_minute"], r["closes_minute"]) for r in friday_shifts] == [(840, 1080)]


def test_parse_fee_raw_cases() -> None:
    assert parse_fee_raw("no", "museum") == (
        "osm",
        [{"visitor_type": "standard", "amount": 0.0, "currency": "TRY"}],
    )
    assert parse_fee_raw("30 EUR", "museum") == (
        "osm",
        [{"visitor_type": "standard", "amount": 30.0, "currency": "EUR"}],
    )
    assert parse_fee_raw("yes", "park") == ("unknown", [])
    assert parse_fee_raw(None, "park") == ("default", [])
    assert parse_fee_raw(None, "museum") == ("unknown", [])


def test_clean_places_dataset_and_pipeline(tmp_path: Path) -> None:
    raw_sample = [
        {
            "osm_type": "way",
            "osm_id": 1,
            "wikidata_id": "Q100",
            "name": "Gülhane Parkı",
            "name_en": "Gulhane Park",
            "description": "Historic urban park",
            "category_code": "park",
            "extra_categories": ["park", "historic"],
            "lat": 41.013,
            "lon": 28.981,
            "address": "Cankurtaran, Fatih",
            "website": "www.istanbul.gov.tr",
            "wikidata_sitelinks": 50,
            "osm_tag_completeness": 0.8,
            "opening_hours_raw": None,
            "fee_raw": None,
            "raw_tags": {},
        },
        {
            "osm_type": "node",
            "osm_id": 2,
            "wikidata_id": None,
            "name": "Semt Pazarı",
            "category_code": "market",
            "lat": 41.0,
            "lon": 29.0,
            "raw_tags": {"amenity": "marketplace"},
        },
    ]

    in_file = tmp_path / "raw.json"
    out_file = tmp_path / "cleaned.json"
    in_file.write_text(json.dumps(raw_sample), encoding="utf-8")

    cleaned = run_clean_pipeline(in_file, out_file)
    assert len(cleaned) == 1
    p = cleaned[0]
    assert p["website"] == "https://www.istanbul.gov.tr"
    assert p["extra_categories"] == ["historic"]
    assert p["hours_status"] == "default"
    assert p["fee_status"] == "default"
    assert p["fees"] == []
    assert len(p["opening_hours_intervals"]) == 7

    with pytest.raises(FileNotFoundError):
        run_clean_pipeline(tmp_path / "nonexistent.json", out_file)


def test_processed_cleaned_places_artifact_complies_with_all_schema_constraints() -> None:
    """Verify the committed `data/processed/cleaned_places.json` against DatabaseSchema.md §3.1."""
    artifact_path = (
        Path(__file__).resolve().parents[3] / "data" / "processed" / "cleaned_places.json"
    )
    assert artifact_path.exists(), "data/processed/cleaned_places.json must exist"

    places = json.loads(artifact_path.read_text(encoding="utf-8"))
    active_places = [p for p in places if p.get("is_active") is True]

    # D-01 acceptance criterion: >= 300 active places in Istanbul
    assert len(active_places) >= 300

    seen_osm: set[tuple[str, int]] = set()
    active_qids: set[str] = set()
    qid_re = re.compile(r"^Q[0-9]+$")
    http_re = re.compile(r"^https?://", re.IGNORECASE)

    for p in places:
        osm_key = (p["osm_type"], int(p["osm_id"]))
        assert osm_key not in seen_osm, f"Duplicate (osm_type, osm_id): {osm_key}"
        seen_osm.add(osm_key)

        assert p["osm_type"] in ("node", "way", "relation")
        assert int(p["osm_id"]) > 0
        assert p["category_code"] in CATEGORY_DEFAULTS
        assert 1 <= len(p["name"]) <= 200
        if p.get("name_en") is not None:
            assert 1 <= len(p["name_en"]) <= 200
        if p.get("description") is not None:
            assert len(p["description"]) <= 1000
        if p.get("address") is not None:
            assert len(p["address"]) <= 200
        if p.get("website") is not None:
            assert http_re.match(p["website"])
            assert len(p["website"]) <= 2000

        assert 27.9 <= float(p["lon"]) <= 30.0
        assert 40.7 <= float(p["lat"]) <= 41.7
        assert 0.0 <= float(p["popularity_score"]) <= 1.0
        assert p["hours_status"] in ("verified", "osm", "default", "unknown")
        assert p["fee_status"] in ("verified", "osm", "default", "synthetic", "unknown")

        qid = p.get("wikidata_id")
        if qid is not None:
            assert qid_re.match(qid)
            if p["is_active"]:
                assert qid not in active_qids, f"Duplicate active wikidata_id: {qid}"
                active_qids.add(qid)

        for ec in p.get("extra_categories") or []:
            assert ec in CATEGORY_DEFAULTS
            assert ec != p["category_code"]

        # Verify no overlapping intervals per weekday (`ex_place_opening_hours_overlap`)
        by_day: dict[int, list[tuple[int, int]]] = {}
        for iv in p.get("opening_hours_intervals") or []:
            d = iv["weekday"]
            o, c = iv["opens_minute"], iv["closes_minute"]
            assert 0 <= d <= 6
            assert 0 <= o < 1440
            assert o < c <= 2880
            for o2, c2 in by_day.get(d, []):
                assert max(o, o2) >= min(c, c2), f"Overlapping hours for {p['name']} on day {d}"
            by_day.setdefault(d, []).append((o, c))

    # Issue #44 (FR-22): major palaces must be discoverable under 'palace'
    by_osm = {(p["osm_type"], int(p["osm_id"])): p for p in active_places}
    dolmabahce = by_osm[("way", 24826707)]
    assert dolmabahce["category_code"] == "palace"
    assert set(dolmabahce["extra_categories"]) == {"museum", "park"}

    beylerbeyi = by_osm[("way", 61736367)]
    assert beylerbeyi["category_code"] == "palace"
    assert beylerbeyi["extra_categories"] == ["museum"]

    yildiz = by_osm[("node", 4477143891)]
    assert yildiz["category_code"] == "palace"
    assert yildiz["extra_categories"] == ["attraction"]

    tekfur = by_osm[("relation", 21597522)]
    assert tekfur["category_code"] == "museum"
    assert set(tekfur["extra_categories"]) == {"historic", "palace"}

    # Issue #40 (FR-04, FR-35): Dolmabahçe and paid viewpoints/parks/monuments must not be 0 TL free
    assert CATEGORY_DEFAULTS[dolmabahce["category_code"]]["default_fee_try"] is None
    assert dolmabahce["fee_status"] != "default"
    assert dolmabahce["fee_status"] == "unknown" or (
        len(dolmabahce["fees"]) > 0 and all(f["amount"] > 0 for f in dolmabahce["fees"])
    )

    aya_irini = by_osm[("relation", 4742554)]
    assert aya_irini["category_code"] == "museum"
    assert set(aya_irini["extra_categories"]) == {"historic", "place_of_worship"}
    assert aya_irini["fee_status"] != "default"
    assert aya_irini["fee_status"] == "unknown" or (
        len(aya_irini["fees"]) > 0 and all(f["amount"] > 0 for f in aya_irini["fees"])
    )

    paid_osm_keys = [
        ("node", 2246566959),  # Istanbul Sapphire observation deck
        ("node", 9217147447),  # Cam Teras
        ("way", 516901046),  # Atatürk Arboretumu
        ("node", 9062385906),  # Falih Rıfkı Atay Tabiat Parkı
        ("way", 883967369),  # Mihrabat Korusu
        ("way", 109862851),  # Ayasofya
        ("relation", 7614527),  # Kariye Camii
    ]
    for osm_key in paid_osm_keys:
        place = by_osm[osm_key]
        assert place["is_active"] is True
        assert place["fee_status"] != "default", f"{place['name']} must not default to 0 TL"
        assert place["fees"] or place["fee_status"] == "unknown"

    # Private hotel terrace and closed rooftop without official visitor access are deactivated
    all_by_osm = {(p["osm_type"], int(p["osm_id"])): p for p in places}
    for osm_key in [("node", 5120269825), ("node", 14333940201)]:
        assert osm_key not in by_osm
        place = all_by_osm[osm_key]
        assert place["is_active"] is False
        assert place["fee_status"] != "default"

    # Q-54 (#44, FR-02, FR-22): palace sub-parts visited on the parent ticket and palace gates
    # (a gate, not a visit of its own) are deactivated, while parent palaces, separately listed
    # verified museums, and Yıldız museums not confirmed on the Yıldız Sarayı ticket stay active.
    deactivated_palace_subparts = [
        # Dolmabahçe Palace complex (parent: way/24826707)
        ("way", 175516451),  # Dolmabahçe Sarayı Selamlık Bölümü
        ("way", 263949137),  # Dolmabahçe Sarayı Harem Bölümü
        ("way", 263949162),  # Dolmabahçe Sarayı Muayede Salonu
        ("way", 914394417),  # Dolmabahçe Sarayı İç Hazine Dairesi
        ("node", 13084855510),  # Dolmabahçe Sarayı Deniz Kapısı (a gate, not a visit of its own)
        ("way", 1423624917),  # Camlı Köşk
        # Beylerbeyi Palace complex (parent: way/61736367)
        ("way", 61736405),  # Beylerbeyi Sarayı Selamlık Sahil Köşkü
        ("way", 61736406),  # Beylerbeyi Sarayı Haremlik Sahil Köşkü
        ("way", 401282988),  # Sarı Köşk (Üsküdar)
        ("way", 1209843521),  # Mermer Köşk
        ("way", 1209845848),  # Ahır Köşkü
        # Topkapı Palace gates (a gate, not a visit of its own) & paid-interior sub-parts
        ("way", 335364925),  # Bâb-ı Hümâyûn (a gate, not a visit of its own)
        ("way", 1272160893),  # Gülhane Kapısı (a gate, not a visit of its own)
        ("node", 13357454659),  # Hasbahçe Kapısı (a gate, not a visit of its own)
        ("way", 261826733),  # Beşir Ağa Camii (inside Topkapı Second Courtyard)
        ("way", 261824325),  # Sofa-i Hümâyûn Camii (inside Topkapı Fourth Courtyard)
        ("way", 1272157516),  # SARNIÇ CISTERN (inside Topkapı Second/Third Courtyard)
        # Yıldız Palace pavilions (parent: node/4477143891)
        ("way", 324022454),  # Büyük Mabeyn Köşkü
        ("way", 324173876),  # Set Köşkü
    ]
    for osm_key in deactivated_palace_subparts:
        assert osm_key not in by_osm, f"Palace sub-part {osm_key} must be inactive (Q-54)"
        assert all_by_osm[osm_key]["is_active"] is False

    active_palaces_and_separate_museums = [
        ("way", 24826707),  # Dolmabahçe Sarayı
        ("way", 175523076),  # Milli Saraylar Resim Müzesi
        ("node", 6180706492),  # Saray Koleksiyonları Müzesi
        ("way", 61736367),  # Beylerbeyi Sarayı
        ("way", 335415778),  # Topkapı Sarayı
        ("relation", 4742554),  # Aya İrini Kilisesi
        ("way", 335374188),  # İstanbul Arkeoloji Müzeleri
        ("node", 4477143891),  # Yıldız Sarayı
        ("way", 326354955),  # Şehir Müzesi (not confirmed on Yıldız Sarayı ticket)
        ("way", 326370631),  # Saray Tiyatrosu ve Sahne Sanatları Müzesi (unconfirmed on ticket)
        ("way", 349521414),  # Edebiyat Müzesi (not confirmed on Yıldız Sarayı ticket)
        ("way", 327560146),  # Şale Kasrı (not confirmed on Yıldız Sarayı ticket)
    ]
    for osm_key in active_palaces_and_separate_museums:
        assert osm_key in by_osm, f"Parent palace or separate museum {osm_key} must stay active"
        assert by_osm[osm_key]["is_active"] is True

    # Issue #154 (WBS-1.2, WBS-1.3): duplicate landmarks, closed venues, non-public hotel/passage,
    # and verified Hagia Sophia / Basilica Cistern fees.
    deactivated_demo_cleanup = [
        ("node", 11006008339),  # Basilica Cistern (Exit) — superseded by cistern way/1184924695
        ("relation", 8120955),  # İbrahim Paşa Sarayı — same building as node/5113500256 museum
        ("way", 23272338),  # Porta Aurea / Golden Gate — duplicate pylon way of way/23272340
        ("node", 12243524937),  # Fethiye Müzesi — closed for restoration on muze.gov.tr (FET01)
        ("node", 3374678647),  # Koca Sinan Paşa Külliyesi — duplicate node of relation/18146537
        ("node", 2514747643),  # Turkuazoo Akvaryum — duplicate & permanently closed (2025-01-01)
        ("node", 4966376521),  # Turkuazoo / SEA LIFE Istanbul — permanently closed (2025-01-01)
        ("way", 498861861),  # Çırağan Sarayı — luxury hotel (Kempinski), not a public sight
        ("way", 895150392),  # Çırağan Sarayı Geçidi — private passage next to the hotel
        ("way", 103339339),  # Çinili Köşk — unit of way/335374188 Archaeology Museums (#167)
        ("way", 103339340),  # Eski Şark Eserleri Müzesi — unit of way/335374188 (#167)
        ("node", 12248507560),  # Dolmabahçe Saat Müzesi — closed for restoration (#176)
    ]
    for osm_key in deactivated_demo_cleanup:
        assert osm_key not in by_osm, f"Cleanup item {osm_key} must be inactive (#154/#167/#176)"
        assert all_by_osm[osm_key]["is_active"] is False
        assert all_by_osm[osm_key]["fees"] == []
        assert all_by_osm[osm_key]["fee_status"] != "synthetic"

    for osm_key in [
        ("way", 1184924695),  # Yerebatan Sarnıcı / Basilica Cistern building polygon
        ("node", 5113500256),  # Türk ve İslam Eserleri Müzesi
        ("way", 23272340),  # Porta Aurea / Golden Gate (single active way)
        ("way", 136456159),  # Fethiye Camii (Pammakaristos Church)
        ("relation", 18146537),  # Koca Sinan Paşa Külliyesi (canonical relation)
        ("way", 335374188),  # İstanbul Arkeoloji Müzeleri (covers all 3 units, #167)
    ]:
        assert osm_key in by_osm, f"Surviving canonical place {osm_key} must stay active (#154)"
        assert by_osm[osm_key]["is_active"] is True

    cistern = by_osm[("way", 1184924695)]
    assert cistern["name_en"] == "Basilica Cistern"
    assert cistern["wikidata_id"] == "Q216511"
    assert cistern["category_code"] == "museum"
    assert cistern["extra_categories"] == ["attraction", "historic"]
    assert cistern["hours_status"] == "verified"
    assert cistern["opening_hours_raw"] == "Mo-Su 09:00-18:00"
    assert cistern["hours_source_url"] == "https://yerebatansarnici.gov.tr/en/buy-ticket/"
    assert cistern["hours_checked_at"] == "2026-12-22"
    assert [
        (iv["weekday"], iv["opens_minute"], iv["closes_minute"])
        for iv in cistern["opening_hours_intervals"]
    ] == [(day, 540, 1080) for day in range(7)]
    assert cistern["fee_status"] == "verified"
    cistern_fees = {f["visitor_type"]: f for f in cistern["fees"]}
    assert cistern_fees["foreign"]["amount"] == 2250.0
    assert cistern_fees["foreign"]["currency"] == "TRY"
    assert cistern_fees["foreign"]["is_synthetic"] is False
    assert cistern_fees["foreign"]["source_url"] == "https://yerebatansarnici.gov.tr/en/buy-ticket/"
    assert cistern_fees["foreign"]["checked_at"] == "2026-12-22"
    assert cistern_fees["citizen"]["amount"] == 2250.0
    assert cistern_fees["citizen"]["currency"] == "TRY"
    assert cistern_fees["citizen"]["is_synthetic"] is False
    assert (
        cistern_fees["citizen"]["source_url"]
        == "https://yerebatansarnici.gov.tr/tr/bilet-satin-al/"
    )
    assert cistern_fees["citizen"]["checked_at"] == "2026-12-22"

    # CR-07 (#176) live-verified tariffs for Yıldız Porcelain & the 3 disputed DÖSİMM museums
    yildiz_porcelain = by_osm[("node", 3254396169)]
    assert yildiz_porcelain["fee_status"] == "verified"
    assert yildiz_porcelain["hours_status"] == "default"
    assert {f["visitor_type"]: (f["amount"], f["currency"]) for f in yildiz_porcelain["fees"]} == {
        "foreign": (300.0, "TRY"),
        "citizen": (100.0, "TRY"),
    }
    airport_museum = by_osm[("node", 8071687535)]
    assert airport_museum["fee_status"] == "verified"
    assert {f["visitor_type"]: (f["amount"], f["currency"]) for f in airport_museum["fees"]} == {
        "foreign": (13.0, "EUR"),
        "citizen": (13.0, "EUR"),
    }
    tombs_museum = by_osm[("node", 8205092817)]
    assert tombs_museum["fee_status"] == "verified"
    assert {f["visitor_type"]: (f["amount"], f["currency"]) for f in tombs_museum["fees"]} == {
        "foreign": (0.0, "TRY"),
        "citizen": (0.0, "TRY"),
    }
    hagia_experience = by_osm[("node", 11867279469)]
    assert hagia_experience["fee_status"] == "verified"
    assert {f["visitor_type"]: (f["amount"], f["currency"]) for f in hagia_experience["fees"]} == {
        "foreign": (25.0, "EUR"),
        "citizen": (12.5, "EUR"),
    }
    hagia_exp_fees = {f["visitor_type"]: f for f in hagia_experience["fees"]}
    assert (
        hagia_exp_fees["citizen"]["source_url"]
        == "https://muze.gov.tr/muze-detay?DistId=MRK&SectionId=YSM01"
    )

    hagia = by_osm[("way", 109862851)]
    assert hagia["fee_status"] == "verified"
    hagia_fees = {f["visitor_type"]: f for f in hagia["fees"]}
    assert hagia_fees["foreign"]["amount"] == 25.0
    assert hagia_fees["foreign"]["currency"] == "EUR"
    assert hagia_fees["foreign"]["is_synthetic"] is False
    assert hagia_fees["foreign"]["checked_at"] == "2026-12-13"
    assert hagia_fees["citizen"]["amount"] == 0.0
    assert hagia_fees["citizen"]["currency"] == "TRY"
    assert hagia_fees["citizen"]["is_synthetic"] is False
    assert hagia_fees["citizen"]["checked_at"] == "2026-12-13"

    assert by_osm[("way", 335374188)]["visit_minutes"] == 120
    assert by_osm[("way", 335374188)]["hours_checked_at"] == "2026-12-15"

    # PR #190 review (FR-03 / @SC-06): 3 newly-entered Top-100 museums at cutoff 0.5484
    toy = by_osm[("way", 573564519)]
    assert toy["hours_status"] == "verified"
    assert toy["opening_hours_raw"] == "Tu-Fr 10:00-18:00; Sa-Su 10:00-18:30"
    assert toy["hours_source_url"] == "https://istanbuloyuncakmuzesi.com/pages/sss"
    assert toy["hours_checked_at"] == "2026-12-16"
    assert [
        (iv["weekday"], iv["opens_minute"], iv["closes_minute"])
        for iv in toy["opening_hours_intervals"]
    ] == [
        (1, 600, 1080),
        (2, 600, 1080),
        (3, 600, 1080),
        (4, 600, 1080),
        (5, 600, 1110),
        (6, 600, 1110),
    ]
    assert toy["fee_status"] == "verified"
    toy_fees = {f["visitor_type"]: f for f in toy["fees"]}
    assert toy_fees["foreign"]["amount"] == 420.0
    assert toy_fees["foreign"]["currency"] == "TRY"
    assert toy_fees["foreign"]["is_synthetic"] is False
    assert toy_fees["foreign"]["source_url"] == "https://istanbuloyuncakmuzesi.com/pages/iletisim"
    assert toy_fees["foreign"]["checked_at"] == "2026-12-16"
    assert toy_fees["citizen"]["amount"] == 350.0
    assert toy_fees["citizen"]["currency"] == "TRY"
    assert toy_fees["citizen"]["is_synthetic"] is False
    assert toy_fees["citizen"]["source_url"] == "https://istanbuloyuncakmuzesi.com/pages/iletisim"
    assert toy_fees["citizen"]["checked_at"] == "2026-12-16"

    ataturk_sisli = by_osm[("way", 698165879)]
    ibb_url = "https://ataturkkitapligi.ibb.gov.tr/tr/Kitaplik/Muzelerimiz/Ataturk-Muzesi/2"
    assert ataturk_sisli["hours_status"] == "verified"
    assert ataturk_sisli["opening_hours_raw"] == "Tu-Su 09:00-17:00"
    assert ataturk_sisli["hours_source_url"] == ibb_url
    assert ataturk_sisli["hours_checked_at"] == "2026-12-16"
    assert [
        (iv["weekday"], iv["opens_minute"], iv["closes_minute"])
        for iv in ataturk_sisli["opening_hours_intervals"]
    ] == [(day, 540, 1020) for day in range(1, 7)]
    assert ataturk_sisli["fee_status"] == "verified"
    ataturk_fees = {f["visitor_type"]: f for f in ataturk_sisli["fees"]}
    for vtype in ("foreign", "citizen"):
        assert ataturk_fees[vtype]["amount"] == 0.0
        assert ataturk_fees[vtype]["currency"] == "TRY"
        assert ataturk_fees[vtype]["is_synthetic"] is False
        assert ataturk_fees[vtype]["source_url"] == ibb_url
        assert ataturk_fees[vtype]["checked_at"] == "2026-12-16"

    aviation = by_osm[("way", 1508373585)]
    eba_url = (
        "https://okuldisiogrenme-cdn-large.eba.gov.tr/"
        "mekan-detay/istanbul-hava-kuvvetleri-muzesi-5611"
    )
    assert aviation["hours_status"] == "verified"
    assert aviation["opening_hours_raw"] == "Tu-Fr 09:00-17:00; Sa-Su 10:00-18:00"
    assert aviation["hours_source_url"] == eba_url
    assert aviation["hours_checked_at"] == "2026-12-16"
    assert [
        (iv["weekday"], iv["opens_minute"], iv["closes_minute"])
        for iv in aviation["opening_hours_intervals"]
    ] == [
        (1, 540, 1020),
        (2, 540, 1020),
        (3, 540, 1020),
        (4, 540, 1020),
        (5, 600, 1080),
        (6, 600, 1080),
    ]
    assert aviation["fee_status"] == "synthetic"
    aviation_fees = {f["visitor_type"]: f for f in aviation["fees"]}
    assert aviation_fees["foreign"]["amount"] == 250.0
    assert aviation_fees["foreign"]["is_synthetic"] is True
    assert aviation_fees["foreign"]["source_url"] is None
    assert aviation_fees["foreign"]["checked_at"] is None
    assert aviation_fees["citizen"]["amount"] == 100.0
    assert aviation_fees["citizen"]["is_synthetic"] is True
    assert aviation_fees["citizen"]["source_url"] is None
    assert aviation_fees["citizen"]["checked_at"] is None

    # Cross-check verified_places.json against cleaned_places.json for #154, #167 & #176 venues
    verified_places = json.loads(DEFAULT_VERIFIED_PLACES_PATH.read_text(encoding="utf-8"))["places"]
    for osm_str, cleaned_place in (
        ("way/1184924695", cistern),
        ("way/109862851", hagia),
        ("way/335374188", by_osm[("way", 335374188)]),
        ("way/573564519", toy),
        ("way/698165879", ataturk_sisli),
        ("way/1508373585", aviation),
        ("relation/4429796", by_osm[("relation", 4429796)]),
        ("node/3254396169", yildiz_porcelain),
        ("node/8071687535", airport_museum),
        ("node/8205092817", tombs_museum),
        ("node/11867279469", hagia_experience),
    ):
        manual = verified_places[osm_str]
        if "opening_hours" in manual:
            assert manual["opening_hours"] == cleaned_place["opening_hours_raw"]
            assert manual["hours_source_url"] == cleaned_place["hours_source_url"]
            assert manual["hours_checked_at"] == cleaned_place["hours_checked_at"]
            expected_intervals = parse_opening_hours_to_intervals(manual["opening_hours"])
            if manual.get("last_entry_minute") is not None:
                for iv in expected_intervals:
                    iv["last_entry_minute"] = int(manual["last_entry_minute"])
            assert expected_intervals == cleaned_place["opening_hours_intervals"]
        else:
            assert cleaned_place["hours_status"] != "verified"
        if "visit_minutes" in manual:
            assert manual["visit_minutes"] == cleaned_place["visit_minutes"]
        if "fee_status" in manual:
            assert manual["fee_status"] == cleaned_place["fee_status"]
            manual_fees = {f["visitor_type"]: f for f in manual["fees"]}
            cleaned_fees = {f["visitor_type"]: f for f in cleaned_place["fees"]}
            assert set(manual_fees) == set(cleaned_fees)
            for vtype, m_fee in manual_fees.items():
                c_fee = cleaned_fees[vtype]
                assert m_fee["amount"] == c_fee["amount"]
                assert m_fee["currency"] == c_fee["currency"]
                assert m_fee["is_synthetic"] is c_fee["is_synthetic"]
                assert m_fee.get("source_url") == c_fee.get("source_url")
                assert m_fee.get("checked_at") == c_fee.get("checked_at")


def test_clean_places_edge_cases_for_full_coverage() -> None:
    """Cover URL schemes, malformed opening hours, overrides, and unknown-hours fallbacks."""
    # normalize_url edge cases
    assert normalize_url("custom://example.com") is None
    assert normalize_url("https://") is None

    # parse_opening_hours_to_intervals edge cases
    assert parse_opening_hours_to_intervals("Xx off") == []
    assert parse_opening_hours_to_intervals("Xx 09:00-17:00") == []
    assert parse_opening_hours_to_intervals("Mo 25:00-26:00") == []
    merged = parse_opening_hours_to_intervals("Mo 09:00-13:00,12:00-17:00")
    assert [(iv["opens_minute"], iv["closes_minute"]) for iv in merged] == [(540, 1020)]

    # clean_places_dataset: _WIKIDATA_OVERRIDES, _CATEGORY_OVERRIDES, _PAID_FEE_OVERRIDES
    sample = [
        {
            "osm_type": "node",
            "osm_id": 1620494633,
            "wikidata_id": "Q621548",
            "name": "Hatice Turhan Sultan Türbesi",
            "category_code": "historic",
            "lat": 41.016,
            "lon": 28.971,
            "opening_hours_raw": "Mo-Fr 09:00-17:00",
        },
        {
            "osm_type": "way",
            "osm_id": 24826707,
            "wikidata_id": "Q274141",
            "name": "Dolmabahçe Sarayı",
            "category_code": "park",
            "lat": 41.039,
            "lon": 28.999,
            "opening_hours_raw": "by appointment",
        },
        {
            "osm_type": "node",
            "osm_id": 2246566959,
            "name": "Istanbul Sapphire",
            "category_code": "viewpoint",
            "lat": 41.0849,
            "lon": 29.0059,
            "fee_raw": None,
        },
        {
            "osm_type": "node",
            "osm_id": 5120269825,
            "name": "Agora hotel terrace",
            "category_code": "viewpoint",
            "lat": 41.0105,
            "lon": 28.9762,
        },
        {
            "osm_type": "node",
            "osm_id": 999999,
            "wikidata_id": "Q999999",
            "name": "Kapalıçarşı Örnek",
            "category_code": "market",
            "lat": 41.010,
            "lon": 28.968,
            "opening_hours_raw": None,
        },
    ]
    cleaned = clean_places_dataset(sample)
    assert len(cleaned) == 5
    by_id = {p["osm_id"]: p for p in cleaned}
    assert by_id[1620494633]["wikidata_id"] == "Q66537010"
    assert by_id[1620494633]["hours_status"] == "osm"
    assert by_id[24826707]["category_code"] == "palace"
    assert by_id[24826707]["hours_status"] == "unknown"
    assert by_id[24826707]["fee_status"] == "unknown"
    assert by_id[2246566959]["fee_status"] == "unknown"
    assert by_id[2246566959]["fee_raw"] is None
    assert by_id[5120269825]["is_active"] is False
    assert by_id[999999]["hours_status"] == "unknown"


def test_clean_places_deactivates_palace_subparts_without_synthetic_fees() -> None:
    """Q-54 (#44, FR-02, FR-22): cleaner deactivates palace sub-parts and skips synthetic fees."""
    sample = [
        {
            "osm_type": "way",
            "osm_id": 24826707,
            "name": "Dolmabahçe Sarayı",
            "category_code": "park",
            "lat": 41.0391,
            "lon": 29.0005,
        },
        {
            "osm_type": "way",
            "osm_id": 175516451,
            "name": "Dolmabahçe Sarayı Selamlık Bölümü",
            "category_code": "palace",
            "extra_categories": ["museum"],
            "lat": 41.0392,
            "lon": 29.0004,
        },
        {
            "osm_type": "way",
            "osm_id": 261824325,
            "name": "Sofa-i Hümâyûn Camii",
            "category_code": "place_of_worship",
            "lat": 41.0134,
            "lon": 28.9856,
        },
        {
            "osm_type": "way",
            "osm_id": 324022454,
            "name": "Büyük Mabeyn Köşkü",
            "category_code": "museum",
            "lat": 41.0494,
            "lon": 29.0114,
        },
        {
            "osm_type": "way",
            "osm_id": 327560146,
            "name": "Şale Kasrı",
            "category_code": "museum",
            "lat": 41.0510,
            "lon": 29.0145,
        },
    ]
    cleaned = clean_places_dataset(sample)
    apply_verified_and_museum_data(cleaned, verified_places={})
    by_id = {p["osm_id"]: p for p in cleaned}

    assert by_id[24826707]["is_active"] is True
    assert by_id[327560146]["is_active"] is True
    for subpart_id in (175516451, 261824325, 324022454):
        assert by_id[subpart_id]["is_active"] is False
        assert by_id[subpart_id]["fees"] == []
        assert by_id[subpart_id]["fee_status"] != "synthetic"


def test_clean_places_dedupes_basilica_cistern_and_deactivates_demo_duplicates() -> None:
    """Issue #154 (FR-02, FR-03, FR-05, FR-22): cistern dedup and demo duplicate deactivation."""
    sample = [
        {
            "osm_type": "way",
            "osm_id": 1184924695,
            "name": "Yerebatan Sarnıcı",
            "category_code": "historic",
            "lat": 41.0088628,
            "lon": 28.9776419,
        },
        {
            "osm_type": "node",
            "osm_id": 11006008339,
            "wikidata_id": "Q216511",
            "wikidata_sitelinks": 41,
            "name": "Yerebatan Sarnıcı",
            "name_en": "Basilica Cistern (Exit)",
            "description": "cistern of Byzantine Constantinople",
            "address": "Yerebatan Caddesi 1, Fatih",
            "category_code": "historic",
            "extra_categories": ["attraction"],
            "lat": 41.0084795,
            "lon": 28.9783826,
        },
        {
            "osm_type": "relation",
            "osm_id": 8120955,
            "name": "İbrahim Paşa Sarayı",
            "category_code": "palace",
            "lat": 41.0063974,
            "lon": 28.9748082,
        },
        {
            "osm_type": "way",
            "osm_id": 23272338,
            "name": "Porta Aurea",
            "category_code": "historic",
            "lat": 40.992913,
            "lon": 28.920749,
        },
        {
            "osm_type": "node",
            "osm_id": 12243524937,
            "name": "Fethiye Müzesi",
            "category_code": "museum",
            "lat": 41.0292105,
            "lon": 28.946518,
        },
        {
            "osm_type": "node",
            "osm_id": 3374678647,
            "name": "Koca Sinan Paşa Külliyesi",
            "category_code": "historic",
            "lat": 41.009128,
            "lon": 28.971119,
        },
        {
            "osm_type": "node",
            "osm_id": 2514747643,
            "name": "Turkuazoo Akvaryum",
            "category_code": "attraction",
            "lat": 41.046281,
            "lon": 28.898114,
        },
        {
            "osm_type": "node",
            "osm_id": 4966376521,
            "name": "Turkuazoo",
            "category_code": "attraction",
            "lat": 41.046205,
            "lon": 28.898071,
        },
        {
            "osm_type": "way",
            "osm_id": 498861861,
            "name": "Çırağan Sarayı",
            "category_code": "palace",
            "lat": 41.0434656,
            "lon": 29.01531,
        },
        {
            "osm_type": "way",
            "osm_id": 895150392,
            "name": "Çırağan Sarayı Geçidi",
            "category_code": "historic",
            "lat": 41.044252,
            "lon": 29.015111,
        },
        {
            "osm_type": "way",
            "osm_id": 103339339,
            "name": "Çinili Köşk",
            "category_code": "museum",
            "lat": 41.0120223,
            "lon": 28.9812383,
        },
        {
            "osm_type": "way",
            "osm_id": 103339340,
            "name": "Eski Şark Eserleri Müzesi",
            "category_code": "museum",
            "lat": 41.011393,
            "lon": 28.9804023,
        },
        {
            "osm_type": "node",
            "osm_id": 12248507560,
            "name": "Dolmabahçe Saat Müzesi",
            "category_code": "museum",
            "lat": 41.0389,
            "lon": 29.0002,
        },
    ]
    cleaned = clean_places_dataset(sample)
    apply_verified_and_museum_data(cleaned, verified_places={})
    by_id = {p["osm_id"]: p for p in cleaned}

    cistern = by_id[1184924695]
    assert cistern["is_active"] is True
    assert cistern["category_code"] == "museum"
    assert cistern["extra_categories"] == ["attraction", "historic"]
    assert cistern["name_en"] == "Basilica Cistern"
    assert cistern["wikidata_id"] == "Q216511"
    assert cistern["wikidata_sitelinks"] == 41
    assert cistern["description"] == "cistern of Byzantine Constantinople"
    assert cistern["website"] == "https://yerebatansarnici.gov.tr/"
    assert cistern["address"] == "Yerebatan Caddesi 1, Fatih"
    assert by_id[11006008339]["is_active"] is False
    for inactive_id in (
        11006008339,
        8120955,
        23272338,
        12243524937,
        3374678647,
        2514747643,
        4966376521,
        498861861,
        895150392,
        103339339,
        103339340,
        12248507560,
    ):
        assert by_id[inactive_id]["is_active"] is False
        assert by_id[inactive_id]["fees"] == []
        assert by_id[inactive_id]["fee_status"] != "synthetic"

    # Exit pin stays inactive via _DEACTIVATED_OVERRIDES even without Q216511 or cistern polygon
    exit_no_qid = [
        sample[0],
        {k: v for k, v in sample[1].items() if k != "wikidata_id"},
    ]
    cleaned_no_qid = {p["osm_id"]: p for p in clean_places_dataset(exit_no_qid)}
    assert cleaned_no_qid[1184924695]["is_active"] is True
    assert cleaned_no_qid[11006008339]["is_active"] is False

    exit_alone = clean_places_dataset([sample[1]])
    assert len(exit_alone) == 1
    assert exit_alone[0]["is_active"] is False


def test_clean_places_marks_gateless_monuments_default_and_keeps_gated_unknown() -> None:
    """CR-14 (#195, FR-03, FR-04): gateless monuments get default; gated stay unknown."""
    sample = [
        {
            "osm_type": "way",
            "osm_id": 999001,
            "name": "Bozdoğan Kemeri",
            "category_code": "historic",
            "lat": 41.0160,
            "lon": 28.9554,
            "raw_tags": {"historic": "aqueduct"},
        },
        {
            "osm_type": "way",
            "osm_id": 1120852417,
            "name": "Dikilitaş",
            "category_code": "historic",
            "lat": 41.0059,
            "lon": 28.9755,
            "raw_tags": {"historic": "monument"},
        },
        {
            "osm_type": "relation",
            "osm_id": 4473230,
            "name": "Taksim Meydanı",
            "category_code": "attraction",
            "lat": 41.0369,
            "lon": 28.9850,
            "raw_tags": {"tourism": "attraction"},
        },
        {
            "osm_type": "way",
            "osm_id": 1035943038,
            "name": "Yedikule Zindanları",
            "category_code": "historic",
            "lat": 40.9931,
            "lon": 28.9234,
            "raw_tags": {"historic": "castle"},
        },
        {
            "osm_type": "way",
            "osm_id": 151790453,
            "name": "Haseki Hürrem Hamamı",
            "category_code": "historic",
            "lat": 41.0068,
            "lon": 28.9776,
            "raw_tags": {"historic": "building"},
        },
        {
            "osm_type": "way",
            "osm_id": 999002,
            "name": "Paid Aqueduct Gate",
            "category_code": "historic",
            "fee_raw": "yes",
            "lat": 41.0162,
            "lon": 28.9558,
            "raw_tags": {"historic": "aqueduct"},
        },
    ]
    cleaned = clean_places_dataset(sample)
    by_id = {p["osm_id"]: p for p in cleaned}

    # Tag rule (aqueduct) + audited overrides (historic monument & attraction square) -> default
    for gateless_id in (999001, 1120852417, 4473230):
        assert by_id[gateless_id]["fee_status"] == "default"
        assert by_id[gateless_id]["fees"] == []

    # Gated historic sites & explicit fee_raw="yes" stay unknown; spa-only hammam deactivated
    for unknown_id in (1035943038, 999002):
        assert by_id[unknown_id]["fee_status"] == "unknown"
        assert by_id[unknown_id]["fees"] == []
    assert by_id[151790453]["is_active"] is False


def test_parse_opening_hours_handles_ph_qualifiers() -> None:
    """OSM `PH` (public holiday) selectors must not break weekday intervals or accept bad syntax."""
    railway = parse_opening_hours_to_intervals("Mo,PH off; Tu-Su 09:30-17:00")
    assert [(iv["weekday"], iv["opens_minute"], iv["closes_minute"]) for iv in railway] == [
        (day, 570, 1020) for day in range(1, 7)
    ]

    daily_ph = parse_opening_hours_to_intervals("Mo-Su,PH 10:00-22:00")
    assert [(iv["weekday"], iv["opens_minute"], iv["closes_minute"]) for iv in daily_ph] == [
        (day, 600, 1320) for day in range(7)
    ]

    ph_only_off = parse_opening_hours_to_intervals("Mo-Fr 09:00-17:00; PH off")
    assert [iv["weekday"] for iv in ph_only_off] == [0, 1, 2, 3, 4]

    weekend_only = parse_opening_hours_to_intervals("Mo-Fr,PH off; Sa-Su 09:00-17:00")
    assert [iv["weekday"] for iv in weekend_only] == [5, 6]

    # Standalone PH rules or malformed day tokens must stay unparsed (empty)
    assert parse_opening_hours_to_intervals("PH off") == []
    assert parse_opening_hours_to_intervals("PH 09:00-17:00") == []
    assert parse_opening_hours_to_intervals("Mo-Fr 09:00-17:00; PH 10:00-14:00") == []
    assert parse_opening_hours_to_intervals("PH, Xx off") == []
    assert parse_opening_hours_to_intervals("Phoney off") == []


def test_clean_places_applies_extra_category_bazaar_hours_and_closed_museum_overrides() -> None:
    """Cleaner unions extra viewpoints, inherits bazaar hours only when blank, and drops fees."""
    sample = [
        {
            "osm_type": "way",
            "osm_id": 303803642,
            "name": "Sandal Bedesten",
            "category_code": "market",
            "lat": 41.0104,
            "lon": 28.9696,
            "opening_hours_raw": None,
        },
        {
            "osm_type": "way",
            "osm_id": 386900455,
            "name": "Rubi Hanı",
            "category_code": "market",
            "lat": 41.0100,
            "lon": 28.9694,
            "opening_hours_raw": "Mo-Fr 10:00-18:00",
        },
        {
            "osm_type": "relation",
            "osm_id": 7318154,
            "name": "Rumeli Hisarı",
            "category_code": "museum",
            "extra_categories": ["historic"],
            "lat": 41.0848,
            "lon": 29.0567,
        },
        {
            "osm_type": "way",
            "osm_id": 110234148,
            "name": "Türk Vakıf Hat Sanatları Müzesi",
            "category_code": "museum",
            "lat": 41.0106,
            "lon": 28.9636,
            "opening_hours_raw": "closed",
        },
    ]
    cleaned = clean_places_dataset(sample)
    apply_verified_and_museum_data(cleaned, verified_places={})
    by_id = {p["osm_id"]: p for p in cleaned}

    # Blank interior bazaar hours inherit Mo-Sa 09:00-19:00; explicit OSM hours are preserved
    assert by_id[303803642]["hours_status"] == "osm"
    assert [iv["weekday"] for iv in by_id[303803642]["opening_hours_intervals"]] == [
        0,
        1,
        2,
        3,
        4,
        5,
    ]
    assert by_id[386900455]["opening_hours_raw"] == "Mo-Fr 10:00-18:00"
    assert [iv["weekday"] for iv in by_id[386900455]["opening_hours_intervals"]] == [0, 1, 2, 3, 4]

    # Additive extra category preserves existing OSM extras without duplicating category_code
    assert by_id[7318154]["extra_categories"] == ["historic", "viewpoint"]

    # Deactivated closed museum receives no synthetic museum fees
    assert by_id[110234148]["is_active"] is False
    assert by_id[110234148]["fees"] == []
    assert by_id[110234148]["fee_status"] != "synthetic"


def test_pre_freeze_viewpoints_grand_bazaar_names_and_closed_museum_cleanup() -> None:
    """Verify viewpoint curation, Kapalıçarşı Sunday hours, clean names, and closed museum."""
    artifact_path = (
        Path(__file__).resolve().parents[3] / "data" / "processed" / "cleaned_places.json"
    )
    places = json.loads(artifact_path.read_text(encoding="utf-8"))
    by_osm = {(p["osm_type"], int(p["osm_id"])): p for p in places}
    active = [p for p in places if p.get("is_active") is True]

    # 1. Junk viewpoints and closed museum are inactive
    for junk_key in (
        ("node", 11108374405),  # Nice wiew
        ("node", 9906506917),  # Plaj / Beach
        ("node", 4318815490),  # McPro Productions
        ("node", 6439176686),  # Dolphins
        ("node", 1697574719),  # Petek
        ("node", 11008622106),  # Best view point
        ("node", 11143992097),  # Terrace
        ("node", 14122364086),  # Eyüp B Fotoğraf Noktası
        ("node", 6715538421),  # Duplicate unlinked Camlica Hill
        ("node", 10899255501),  # Duplicate Yeniköy Seyir Terası
        ("way", 110234148),  # Türk Vakıf Hat Sanatları Müzesi (OSM opening_hours="closed")
    ):
        assert by_osm[junk_key]["is_active"] is False

    # 2. Pierre Loti Hill, renamed viewpoints, and iconic landmarks are discoverable under viewpoint
    pierre_loti = by_osm[("node", 4540946906)]
    assert pierre_loti["is_active"] is True
    assert pierre_loti["category_code"] == "viewpoint"
    assert pierre_loti["name"] == "Pierre Loti Tepesi"
    assert pierre_loti["name_en"] == "Pierre Loti Hill"
    assert pierre_loti["wikidata_id"] == "Q6581129"

    sapphire_deck = by_osm[("node", 2246566959)]
    assert sapphire_deck["is_active"] is True
    assert sapphire_deck["name"] == "Istanbul Sapphire Seyir Terası"
    assert sapphire_deck["name_en"] == "Istanbul Sapphire Observation Deck"

    sarayburnu = by_osm[("node", 5108828689)]
    assert sarayburnu["is_active"] is True
    assert sarayburnu["name_en"] == "Sarayburnu Viewpoint"

    for landmark_key in (
        ("way", 23236783),  # Galata Kulesi
        ("relation", 4429796),  # Kız Kulesi
        ("relation", 9948513),  # Büyük Çamlıca
        ("way", 722961117),  # Çamlıca Televizyon Kulesi
        ("relation", 7318154),  # Rumeli Hisarı
        ("way", 403116670),  # Yoros
        ("way", 48962874),  # Ulus Parkı
        ("way", 883967369),  # Mihrabat Korusu
        ("way", 412141123),  # Aydos (Aetos) Kalesi
    ):
        landmark = by_osm[landmark_key]
        assert landmark["is_active"] is True
        assert "viewpoint" in landmark["extra_categories"]

    # 3. Kapalıçarşı interior places inherit Mo-Sa 09:00-19:00 (closed Sunday)
    for bazaar_key in (
        ("way", 303803642),  # Sandal Bedesten
        ("way", 386900455),  # Rubi Hanı / Rabia Hanı (Kapalıçarşı)
        ("way", 303803638),  # Sepetçi Han
        ("way", 1364844517),  # Kapalıçarşı Çakır Ağa Camii
    ):
        venue = by_osm[bazaar_key]
        assert venue["is_active"] is True
        assert venue["hours_status"] == "osm"
        assert [iv["weekday"] for iv in venue["opening_hours_intervals"]] == [0, 1, 2, 3, 4, 5]

    # 4. Clean Painting Museum name & zero semicolons across active place names
    painting = by_osm[("way", 175523076)]
    assert painting["name"] == "Milli Saraylar Resim Müzesi"
    assert painting["name_en"] == "National Palaces Painting Museum"
    assert not any(";" in p["name"] or ";" in (p.get("name_en") or "") for p in active)

    # 5. PH opening-hours rules parse cleanly for active places
    railway = by_osm[("node", 5108828680)]
    assert railway["hours_status"] == "osm"
    assert [iv["weekday"] for iv in railway["opening_hours_intervals"]] == [1, 2, 3, 4, 5, 6]

    kidzania = by_osm[("node", 5619042727)]
    assert kidzania["hours_status"] == "osm"
    assert [iv["weekday"] for iv in kidzania["opening_hours_intervals"]] == [0, 1, 2, 3, 4, 5, 6]


def test_clean_places_dataset_includes_curated_landmarks_without_duplicating() -> None:
    """include_curated=True appends missing curated landmarks without duplicating (#193)."""
    sample = [
        {
            "osm_type": "way",
            "osm_id": 473151877,
            "name": "Haydarpaşa Garı",
            "name_en": "Haydarpaşa Railway Station",
            "lat": 40.9962166,
            "lon": 29.0192616,
            "category_code": "historic",
            "extra_categories": ["attraction"],
            "wikidata_id": "Q800973",
            "wikidata_sitelinks": 29,
            "osm_tag_completeness": 0.7143,
            "opening_hours_raw": None,
            "fee_raw": None,
        }
    ]
    without_curated = clean_places_dataset(sample)
    assert len(without_curated) == 1

    with_curated = clean_places_dataset(sample, include_curated=True)
    keys = [(p["osm_type"], int(p["osm_id"])) for p in with_curated]
    assert len(keys) == len(set(keys)) == 4
    assert ("way", 473151877) in keys
    assert ("way", 66320564) in keys
    assert ("way", 236502542) in keys
    assert ("way", 549560880) in keys


def test_kadikoy_landmarks_and_catalca_audit() -> None:
    """Verify #193 audit: Kadıköy landmarks, Haydarpaşa restoration closure, and Çatalca noise."""
    artifact_path = (
        Path(__file__).resolve().parents[3] / "data" / "processed" / "cleaned_places.json"
    )
    places = json.loads(artifact_path.read_text(encoding="utf-8"))
    by_osm = {(p["osm_type"], int(p["osm_id"])): p for p in places}

    # 1. Active landmarks from #193 have valid categories, coords, and honest non-OSM statuses
    expected_active = {
        ("way", 66320564): ("Moda Sahili", "park", "default", "default"),
        ("way", 236502542): ("Kadıköy Çarşısı", "market", "unknown", "default"),
        ("way", 549560880): ("Bağdat Caddesi", "attraction", "unknown", "default"),
        ("way", 403116670): ("Yoros", "historic", "default", "default"),
    }
    for osm_key, (
        expected_name,
        expected_cat,
        expected_hours,
        expected_fee,
    ) in expected_active.items():
        place = by_osm[osm_key]
        assert place["is_active"] is True
        assert place["name"] == expected_name
        assert place["category_code"] == expected_cat
        assert 40.7 <= place["lat"] <= 41.7
        assert 27.9 <= place["lon"] <= 30.0
        assert place["hours_status"] == expected_hours
        assert place["fee_status"] == expected_fee

    # Haydarpaşa Garı is kept inactive during ongoing restoration (target opening 2027)
    haydarpasa = by_osm[("way", 473151877)]
    assert haydarpasa["is_active"] is False
    assert haydarpasa["name"] == "Haydarpaşa Garı"
    assert haydarpasa["category_code"] == "historic"
    assert haydarpasa["hours_status"] == "default"
    assert haydarpasa["fee_status"] == "default"
    assert haydarpasa["wikidata_sitelinks"] == 29
    assert by_osm[("way", 549560880)]["wikidata_sitelinks"] == 14

    # 2. All 41 Çatalca "Korugan" concrete pillboxes (11 QID-deduped + 30 newly deactivated) are off
    korugans = [p for p in places if p["name"] == "Korugan"]
    assert len(korugans) == 41
    assert all(p["is_active"] is False for p in korugans)

    # 3. Duplicate Çatalca aqueducts and rural village busts are inactive; canonical heritage active
    for noisy_key in (
        ("node", 10139098103),  # Duplicate Ballıgerme Su kemer
        ("way", 1108097141),  # Duplicate Kurşunlugerme Su Kemeri
        ("node", 7107675458),  # Rural village Atatürk Anıtı (Binkılıç)
        ("node", 6502392074),  # Rural village Atatürk Anıtı (Akören)
    ):
        assert by_osm[noisy_key]["is_active"] is False

    for canonical_key in (
        ("way", 487484995),  # Ballıgerme Su kemeri (Q107007743)
        ("way", 240067842),  # Kurşunlugerme Su Kemeri (historic=aqueduct)
        ("way", 487484996),  # İnceğiz Mağaraları
        ("node", 8204812917),  # Mübadele Müzesi
    ):
        assert by_osm[canonical_key]["is_active"] is True


def test_run_clean_pipeline_curated_path_resolution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """run_clean_pipeline matches DEFAULT_RAW_PLACES_PATH by resolved path and honors flags."""
    sample = [
        {
            "osm_type": "way",
            "osm_id": 1,
            "name": "Gülhane Parkı",
            "lat": 41.013,
            "lon": 28.981,
            "category_code": "park",
        }
    ]
    raw_file = tmp_path / "collected_places.json"
    raw_file.write_text(json.dumps(sample), encoding="utf-8")
    out_file = tmp_path / "cleaned_places.json"

    # Custom path with include_curated=None does not inject curated landmarks
    custom = run_clean_pipeline(raw_file, out_file, verified_path=None)
    assert len(custom) == 1

    # Explicit include_curated=True / False overrides path detection
    forced_on = run_clean_pipeline(raw_file, out_file, verified_path=None, include_curated=True)
    assert len(forced_on) == 5
    forced_off = run_clean_pipeline(raw_file, out_file, verified_path=None, include_curated=False)
    assert len(forced_off) == 1

    # Resolved absolute path matching DEFAULT_RAW_PLACES_PATH enables curated landmarks
    monkeypatch.setattr("data.scripts.clean_places.DEFAULT_RAW_PLACES_PATH", raw_file)
    resolved_default = run_clean_pipeline(raw_file.resolve(), out_file, verified_path=None)
    assert len(resolved_default) == 5
