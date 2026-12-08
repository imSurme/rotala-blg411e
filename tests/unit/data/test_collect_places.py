"""Unit tests for WBS-1.1 Istanbul place data collection scripts (T-01, D-01, R-08)."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import httpx2
import pytest

from data.scripts.collect_places import (
    CATEGORIES,
    ISTANBUL_BBOX,
    MAX_WIKIDATA_DISTANCE_KM,
    CategoryCoverage,
    CollectedPlaceRecord,
    CollectionError,
    OverpassCollector,
    RawOsmPlace,
    WikidataAuditResult,
    WikidataCollector,
    WikidataEntity,
    WikidataValidationIssue,
    audit_places_wikidata,
    build_coverage_report,
    build_overpass_query,
    build_wikidata_sparql_query,
    classify_osm_tags,
    collect_istanbul_places,
    compute_osm_tag_completeness,
    count_unchecked_wikidata_coords,
    extract_address,
    format_coverage_report,
    format_wikidata_audit_report,
    haversine_km,
    labels_conflict,
    main,
    merge_osm_and_wikidata,
    normalize_http_url,
    normalize_wikidata_id,
    parse_overpass_element,
    parse_overpass_response,
    parse_wikidata_response,
    parse_wkt_point,
    validate_wikidata_links,
)

# ---------------------------------------------------------------------------
# 1. Category classification & extra categories (Schema §3.1 & Q-13)
# ---------------------------------------------------------------------------


def test_categories_constant_matches_schema() -> None:
    expected = (
        "museum",
        "palace",
        "historic",
        "place_of_worship",
        "viewpoint",
        "park",
        "market",
        "attraction",
    )
    assert expected == CATEGORIES


@pytest.mark.parametrize(
    ("tags", "expected_main", "expected_extra"),
    [
        (
            {"historic": "palace", "tourism": "museum", "name": "Topkapı Sarayı"},
            "palace",
            ["museum"],
        ),
        (
            {"tourism": "museum", "historic": "monument", "name": "Arkeoloji Müzesi"},
            "museum",
            ["historic"],
        ),
        (
            {
                "amenity": "place_of_worship",
                "building": "mosque",
                "tourism": "museum",
                "historic": "monument",
                "name": "Ayasofya",
            },
            "place_of_worship",
            ["museum", "historic"],
        ),
        (
            {"tourism": "museum", "amenity": "marketplace", "name": "Müze Çarşı"},
            "museum",
            ["market"],
        ),
        (
            {"amenity": "marketplace", "leisure": "park", "tourism": "viewpoint"},
            "market",
            ["park", "viewpoint"],
        ),
        (
            {"leisure": "park", "tourism": "viewpoint", "historic": "tower"},
            "park",
            ["viewpoint", "historic"],
        ),
        (
            {"tourism": "viewpoint", "historic": "tower"},
            "viewpoint",
            ["historic"],
        ),
        (
            {"leisure": "park", "tourism": "attraction"},
            "park",
            ["attraction"],
        ),
        (
            {"amenity": "marketplace", "historic": "yes", "tourism": "attraction"},
            "market",
            ["historic", "attraction"],
        ),
        (
            {"historic": "cistern", "name": "Yerebatan Sarnıcı"},
            "historic",
            [],
        ),
        (
            {"tourism": "attraction", "name": "Miniatürk"},
            "attraction",
            [],
        ),
        (
            {"tourism": "theme_park", "name": "Vialand"},
            "attraction",
            [],
        ),
        (
            {"shop": "mall", "name": "Kapalıçarşı"},
            "market",
            [],
        ),
    ],
)
def test_classify_osm_tags_priority_and_extras(
    tags: dict[str, str],
    expected_main: str,
    expected_extra: list[str],
) -> None:
    result = classify_osm_tags(tags)
    assert result is not None
    main_cat, extra_cats = result
    assert main_cat == expected_main
    assert extra_cats == expected_extra
    assert main_cat not in extra_cats


@pytest.mark.parametrize(
    "tags",
    [
        {},
        {"amenity": "bank", "name": "Ziraat"},
        {"historic": "no", "tourism": "hotel"},
        {"leisure": "pitch", "sport": "soccer"},
        {"building": "retail", "name": "Generic Shop"},
    ],
)
def test_classify_osm_tags_returns_none_for_unmatched(tags: dict[str, str]) -> None:
    assert classify_osm_tags(tags) is None


# ---------------------------------------------------------------------------
# 2. Bounding box & spatial checks (Schema §3.1)
# ---------------------------------------------------------------------------


def test_istanbul_bbox_contains_and_overpass_format() -> None:
    assert ISTANBUL_BBOX.to_overpass_bbox() == "40.7,27.9,41.7,30.0"
    # Sultanahmet (lat=41.0086, lon=28.9802)
    assert ISTANBUL_BBOX.contains(41.0086, 28.9802) is True
    # Swapped coordinates (lat=28.9802, lon=41.0086) must be rejected
    assert ISTANBUL_BBOX.contains(28.9802, 41.0086) is False
    # Ankara (lat=39.9334, lon=32.8597) must be rejected
    assert ISTANBUL_BBOX.contains(39.9334, 32.8597) is False


# ---------------------------------------------------------------------------
# 3. Field normalization helpers (Wikidata ID, URLs, Address)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Q47476", "Q47476"),
        ("  Q12345  ", "Q12345"),
        ("https://www.wikidata.org/entity/Q47476", "Q47476"),
        ("http://www.wikidata.org/wiki/Q8597", "Q8597"),
        ("Q47476;Q99999", "Q47476"),
        ("Q0", None),
        ("P31", None),
        ("", None),
        (None, None),
        ("not-a-qid", None),
    ],
)
def test_normalize_wikidata_id(raw: str | None, expected: str | None) -> None:
    assert normalize_wikidata_id(raw) == expected


@pytest.mark.parametrize(
    ("raw_url", "expected"),
    [
        ("https://muze.gov.tr", "https://muze.gov.tr"),
        ("http://istanbul.gov.tr/page", "http://istanbul.gov.tr/page"),
        ("www.millisaraylar.gov.tr", "https://www.millisaraylar.gov.tr"),
        ("  muze.gov.tr/topkapi  ", "https://muze.gov.tr/topkapi"),
        ("javascript:alert(1)", None),
        ("data:text/html,<h1>x</h1>", None),
        ("mailto:info@example.com", None),
        ("", None),
        ("   ", None),
        (None, None),
    ],
)
def test_normalize_http_url(raw_url: str | None, expected: str | None) -> None:
    assert normalize_http_url(raw_url) == expected


def test_extract_address_formats_and_truncates() -> None:
    assert extract_address({}) is None
    assert extract_address({"addr:full": "  Cankurtaran, 34122 Fatih/İstanbul  "}) == (
        "Cankurtaran, 34122 Fatih/İstanbul"
    )
    tags = {
        "addr:street": "Alemdar Caddesi",
        "addr:housenumber": "1",
        "addr:suburb": "Cankurtaran",
        "addr:district": "Fatih",
    }
    assert extract_address(tags) == "Alemdar Caddesi 1, Cankurtaran, Fatih"

    long_address = "A" * 250
    result = extract_address({"addr:full": long_address})
    assert result is not None
    assert len(result) == 200


# ---------------------------------------------------------------------------
# 4. Overpass query building & element parsing
# ---------------------------------------------------------------------------


def test_build_overpass_query_includes_bbox_and_categories() -> None:
    query = build_overpass_query(ISTANBUL_BBOX, timeout_seconds=60)
    assert "[out:json][timeout:60]" in query
    assert "40.7,27.9,41.7,30.0" in query
    assert 'area["ISO3166-2"="TR-34"]->.ist;' in query
    assert 'nwr["tourism"="museum"](area.ist);' in query
    assert 'nwr["historic"="palace"](area.ist);' in query
    assert 'nwr["amenity"="place_of_worship"]["wikidata"](area.ist);' in query
    assert 'nwr["tourism"="viewpoint"](area.ist);' in query
    assert 'nwr["leisure"="park"]["wikidata"](area.ist);' in query
    assert 'nwr["amenity"="marketplace"](area.ist);' in query
    assert "out center tags;" in query


def test_parse_overpass_element_node_way_and_relation() -> None:
    node_el = {
        "type": "node",
        "id": 1001,
        "lat": 41.0086,
        "lon": 28.9802,
        "tags": {
            "name": "Ayasofya-i Kebir Cami-i Şerifi",
            "name:en": "Hagia Sophia",
            "amenity": "place_of_worship",
            "tourism": "museum",
            "wikidata": "Q12506",
            "opening_hours": "24/7",
            "fee": "yes",
            "website": "ayasofyacamii.gov.tr",
        },
    }
    parsed_node = parse_overpass_element(node_el)
    assert parsed_node is not None
    assert parsed_node.osm_type == "node"
    assert parsed_node.osm_id == 1001
    assert parsed_node.name == "Ayasofya-i Kebir Cami-i Şerifi"
    assert parsed_node.name_en == "Hagia Sophia"
    assert parsed_node.category_code == "place_of_worship"
    assert parsed_node.extra_categories == ["museum"]
    assert parsed_node.wikidata_id == "Q12506"
    assert parsed_node.opening_hours_raw == "24/7"
    assert parsed_node.fee_raw == "yes"
    assert parsed_node.website == "https://ayasofyacamii.gov.tr"

    way_el = {
        "type": "way",
        "id": 2002,
        "center": {"lat": 41.0115, "lon": 28.9833},
        "tags": {
            "name:tr": "Topkapı Sarayı",
            "int_name": "Topkapi Palace",
            "historic": "palace",
            "tourism": "museum",
            "wikidata": "http://www.wikidata.org/entity/Q47476",
        },
    }
    parsed_way = parse_overpass_element(way_el)
    assert parsed_way is not None
    assert parsed_way.osm_type == "way"
    assert parsed_way.osm_id == 2002
    assert parsed_way.name == "Topkapı Sarayı"
    assert parsed_way.name_en == "Topkapi Palace"
    assert parsed_way.category_code == "palace"
    assert parsed_way.extra_categories == ["museum"]
    assert parsed_way.wikidata_id == "Q47476"


@pytest.mark.parametrize(
    "invalid_el",
    [
        # Invalid type
        {
            "type": "area",
            "id": 10,
            "lat": 41.0,
            "lon": 29.0,
            "tags": {"name": "X", "leisure": "park"},
        },
        # Non-positive ID
        {
            "type": "node",
            "id": 0,
            "lat": 41.0,
            "lon": 29.0,
            "tags": {"name": "X", "leisure": "park"},
        },
        # Missing coordinates
        {"type": "way", "id": 10, "tags": {"name": "X", "leisure": "park"}},
        # Outside Istanbul bbox
        {
            "type": "node",
            "id": 10,
            "lat": 39.0,
            "lon": 32.0,
            "tags": {"name": "X", "leisure": "park"},
        },
        # Missing name
        {"type": "node", "id": 10, "lat": 41.0, "lon": 29.0, "tags": {"leisure": "park"}},
        # Unmatched category
        {
            "type": "node",
            "id": 10,
            "lat": 41.0,
            "lon": 29.0,
            "tags": {"name": "X", "amenity": "atm"},
        },
    ],
)
def test_parse_overpass_element_rejects_invalid_elements(invalid_el: dict[str, Any]) -> None:
    assert parse_overpass_element(invalid_el) is None


def test_parse_overpass_response_deduplicates_and_sorts() -> None:
    payload = {
        "elements": [
            {
                "type": "way",
                "id": 50,
                "center": {"lat": 41.01, "lon": 28.98},
                "tags": {"name": "Gülhane Parkı", "leisure": "park"},
            },
            {
                "type": "node",
                "id": 10,
                "lat": 41.0256,
                "lon": 28.9741,
                "tags": {"name": "Galata Kulesi", "tourism": "viewpoint", "historic": "tower"},
            },
            # Duplicate of node/10
            {
                "type": "node",
                "id": 10,
                "lat": 41.0256,
                "lon": 28.9741,
                "tags": {"name": "Galata Kulesi", "tourism": "viewpoint"},
            },
        ]
    }
    places = parse_overpass_response(payload)
    assert len(places) == 2
    assert [(p.osm_type, p.osm_id) for p in places] == [("node", 10), ("way", 50)]


# ---------------------------------------------------------------------------
# 5. OverpassCollector: caching, rate limits, fallback (Risk R-08)
# ---------------------------------------------------------------------------


def test_overpass_collector_fetches_and_uses_cache(tmp_path: Path) -> None:
    cache_file = tmp_path / "overpass_places.json"
    call_count = 0

    sample_payload = {
        "elements": [
            {
                "type": "node",
                "id": 101,
                "lat": 41.0086,
                "lon": 28.9802,
                "tags": {"name": "Yerebatan Sarnıcı", "historic": "cistern", "wikidata": "Q8597"},
            }
        ]
    }

    def handler(request: httpx2.Request) -> httpx2.Response:
        nonlocal call_count
        call_count += 1
        assert "user-agent" in request.headers
        return httpx2.Response(200, json=sample_payload)

    client = httpx2.Client(transport=httpx2.MockTransport(handler))
    collector = OverpassCollector(cache_path=cache_file, client=client, sleep_fn=lambda _: None)

    # First run fetches from API and writes cache
    places_first = collector.collect(use_cache=True)
    assert call_count == 1
    assert cache_file.exists()
    assert len(places_first) == 1
    assert places_first[0].name == "Yerebatan Sarnıcı"

    # Second run reads from cache without calling API
    places_second = collector.collect(use_cache=True)
    assert call_count == 1
    assert places_second == places_first

    # Force refresh calls API again
    collector.collect(use_cache=False)
    assert call_count == 2


def test_overpass_collector_retries_on_rate_limit_and_falls_back(tmp_path: Path) -> None:
    attempts: list[str] = []
    sleeps: list[float] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        attempts.append(str(request.url))
        if len(attempts) == 1:
            return httpx2.Response(429, text="Too Many Requests")
        if len(attempts) == 2:
            raise httpx2.ReadTimeout("Timeout on primary endpoint")
        return httpx2.Response(
            200,
            json={
                "elements": [
                    {
                        "type": "node",
                        "id": 202,
                        "lat": 41.04,
                        "lon": 29.00,
                        "tags": {"name": "Dolmabahçe Sarayı", "historic": "palace"},
                    }
                ]
            },
        )

    client = httpx2.Client(transport=httpx2.MockTransport(handler))
    collector = OverpassCollector(
        cache_path=tmp_path / "overpass.json",
        client=client,
        endpoints=("https://overpass-1.example/api", "https://overpass-2.example/api"),
        max_retries_per_endpoint=2,
        sleep_fn=sleeps.append,
    )

    places = collector.collect(use_cache=False)
    assert len(places) == 1
    assert places[0].name == "Dolmabahçe Sarayı"
    assert len(attempts) == 3
    assert attempts[0] == "https://overpass-1.example/api"
    assert attempts[1] == "https://overpass-1.example/api"
    assert attempts[2] == "https://overpass-2.example/api"
    assert len(sleeps) >= 1


def test_overpass_collector_raises_when_all_endpoints_fail(tmp_path: Path) -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(503, text="Service Unavailable")

    client = httpx2.Client(transport=httpx2.MockTransport(handler))
    collector = OverpassCollector(
        cache_path=tmp_path / "overpass.json",
        client=client,
        endpoints=("https://overpass-1.example/api",),
        max_retries_per_endpoint=2,
        sleep_fn=lambda _: None,
    )

    with pytest.raises(CollectionError, match="Overpass"):
        collector.collect(use_cache=False)


# ---------------------------------------------------------------------------
# 6. Wikidata SPARQL query, parsing & collector
# ---------------------------------------------------------------------------


def test_build_wikidata_sparql_query_includes_values() -> None:
    query = build_wikidata_sparql_query(["Q47476", "Q12506"])
    assert "VALUES ?item { wd:Q47476 wd:Q12506 }" in query
    assert "wikibase:sitelinks" in query
    assert "wdt:P856" in query
    assert "wdt:P31 wd:Q5" in query
    assert "wdt:P625" in query


def test_build_wikidata_sparql_query_rejects_empty() -> None:
    with pytest.raises(ValueError, match="at least one"):
        build_wikidata_sparql_query([])


def test_parse_wikidata_response_extracts_entities() -> None:
    payload = {
        "results": {
            "bindings": [
                {
                    "item": {"type": "uri", "value": "http://www.wikidata.org/entity/Q47476"},
                    "label_tr": {"type": "literal", "value": "Topkapı Sarayı"},
                    "label_en": {"type": "literal", "value": "Topkapı Palace"},
                    "desc_en": {
                        "type": "literal",
                        "value": "Historic palace and museum in Istanbul, Turkey",
                    },
                    "desc_tr": {"type": "literal", "value": "İstanbul'da tarihi saray"},
                    "sitelinks": {"type": "literal", "value": "88"},
                    "website": {"type": "uri", "value": "https://www.millisaraylar.gov.tr"},
                    "coord": {"type": "literal", "value": "Point(28.9833 41.0115)"},
                }
            ]
        }
    }
    entities = parse_wikidata_response(payload)
    assert "Q47476" in entities
    entity = entities["Q47476"]
    assert entity.wikidata_id == "Q47476"
    assert entity.label_tr == "Topkapı Sarayı"
    assert entity.label_en == "Topkapı Palace"
    assert entity.description_en == "Historic palace and museum in Istanbul, Turkey"
    assert entity.sitelinks == 88
    assert entity.official_website == "https://www.millisaraylar.gov.tr"
    assert entity.coord_lat == pytest.approx(41.0115)
    assert entity.coord_lon == pytest.approx(28.9833)


def test_wikidata_collector_batches_and_caches(tmp_path: Path) -> None:
    cache_file = tmp_path / "wikidata_entities.json"
    call_count = 0

    def handler(request: httpx2.Request) -> httpx2.Response:
        nonlocal call_count
        call_count += 1
        # Return entity matching whichever Q-IDs were requested
        query_text = request.url.params.get("query", "")
        bindings = []
        for qid in ("Q1", "Q2", "Q3"):
            if f"wd:{qid}" in query_text:
                bindings.append(
                    {
                        "item": {"type": "uri", "value": f"http://www.wikidata.org/entity/{qid}"},
                        "label_en": {"type": "literal", "value": f"Place {qid}"},
                        "desc_en": {"type": "literal", "value": f"Description for {qid}"},
                        "sitelinks": {"type": "literal", "value": "42"},
                    }
                )
        return httpx2.Response(200, json={"results": {"bindings": bindings}})

    client = httpx2.Client(transport=httpx2.MockTransport(handler))
    collector = WikidataCollector(
        cache_path=cache_file,
        client=client,
        batch_size=2,
        sleep_fn=lambda _: None,
    )

    # 3 unique valid Q-IDs with batch_size=2 -> 2 HTTP calls
    result = collector.collect(["Q1", "Q2", "Q1", "Q3", "invalid"], use_cache=True)
    assert call_count == 2
    assert set(result.keys()) == {"Q1", "Q2", "Q3"}
    assert result["Q1"].sitelinks == 42
    assert cache_file.exists()

    # Subsequent call uses cache -> 0 additional HTTP calls
    cached_result = collector.collect(["Q1", "Q2", "Q3"], use_cache=True)
    assert call_count == 2
    assert cached_result == result


def test_wikidata_collector_empty_input_makes_no_calls(tmp_path: Path) -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise AssertionError("Should not be called for empty Q-ID list")

    client = httpx2.Client(transport=httpx2.MockTransport(handler))
    collector = WikidataCollector(cache_path=tmp_path / "wd.json", client=client)
    assert collector.collect([], use_cache=False) == {}


def test_wikidata_collector_retries_and_raises_on_persistent_error(tmp_path: Path) -> None:
    calls = 0

    def handler(request: httpx2.Request) -> httpx2.Response:
        nonlocal calls
        calls += 1
        return httpx2.Response(429, text="Rate limit")

    client = httpx2.Client(transport=httpx2.MockTransport(handler))
    collector = WikidataCollector(
        cache_path=tmp_path / "wd.json",
        client=client,
        max_retries=2,
        sleep_fn=lambda _: None,
    )
    with pytest.raises(CollectionError, match="Wikidata"):
        collector.collect(["Q47476"], use_cache=False)
    assert calls == 2


# ---------------------------------------------------------------------------
# 7. Tag completeness, merging, end-to-end pipeline & CLI
# ---------------------------------------------------------------------------


def test_compute_osm_tag_completeness() -> None:
    empty_score = compute_osm_tag_completeness({})
    assert empty_score == 0.0

    full_tags = {
        "name": "Topkapı Sarayı",
        "name:en": "Topkapi Palace",
        "wikidata": "Q47476",
        "opening_hours": "Mo,We-Su 09:00-18:00",
        "website": "https://millisaraylar.gov.tr",
        "fee": "yes",
        "addr:district": "Fatih",
    }
    full_score = compute_osm_tag_completeness(full_tags)
    assert full_score == 1.0


def test_brand_wikidata_is_ignored_for_place_identity_and_completeness() -> None:
    mall_el = {
        "type": "way",
        "id": 9999,
        "center": {"lat": 41.05, "lon": 29.01},
        "tags": {
            "name": "Örnek AVM",
            "shop": "mall",
            "brand:wikidata": "Q55555",
        },
    }
    parsed = parse_overpass_element(mall_el)
    assert parsed is not None
    assert parsed.wikidata_id is None
    # Only `name` is present (1/7 tags); `brand:wikidata` must not count as place `wikidata`
    assert compute_osm_tag_completeness(mall_el["tags"]) == round(1 / 7, 4)


def test_build_and_format_coverage_report() -> None:
    records = [
        CollectedPlaceRecord(
            osm_type="way",
            osm_id=1,
            wikidata_id="Q47476",
            name="Topkapı Sarayı",
            category_code="palace",
            lat=41.01,
            lon=28.98,
            opening_hours_raw="09:00-18:00",
            fee_raw="yes",
        ),
        CollectedPlaceRecord(
            osm_type="node",
            osm_id=2,
            wikidata_id=None,
            name="Küçük Müzesi",
            category_code="museum",
            lat=41.02,
            lon=28.99,
            opening_hours_raw="10:00-17:00",
            fee_raw=None,
        ),
    ]
    report = build_coverage_report(records)
    by_cat = {row.category_code: row for row in report}
    assert isinstance(by_cat["palace"], CategoryCoverage)
    assert by_cat["palace"].place_count == 1
    assert by_cat["palace"].with_opening_hours == 1
    assert by_cat["palace"].with_fee_info == 1
    assert by_cat["palace"].with_wikidata_id == 1

    assert by_cat["museum"].place_count == 1
    assert by_cat["museum"].with_opening_hours == 1
    assert by_cat["museum"].with_fee_info == 0
    assert by_cat["museum"].with_wikidata_id == 0

    formatted = format_coverage_report(report)
    assert "palace" in formatted
    assert "museum" in formatted
    assert "Total" in formatted


def test_merge_osm_and_wikidata_enriches_fields() -> None:
    osm_place = RawOsmPlace(
        osm_type="way",
        osm_id=2002,
        name="Topkapı Sarayı",
        name_en=None,
        category_code="palace",
        extra_categories=["museum"],
        lat=41.0115,
        lon=28.9833,
        wikidata_id="Q47476",
        opening_hours_raw="Mo,We-Su 09:00-18:00",
        fee_raw="yes",
        website=None,
        address="Fatih",
        raw_tags={"name": "Topkapı Sarayı", "wikidata": "Q47476"},
    )
    wd_entity = WikidataEntity(
        wikidata_id="Q47476",
        label_tr="Topkapı Sarayı",
        label_en="Topkapi Palace",
        description_en="Historic Ottoman palace in Istanbul",
        description_tr="İstanbul'da Osmanlı sarayı",
        sitelinks=88,
        official_website="https://www.millisaraylar.gov.tr",
    )

    merged = merge_osm_and_wikidata([osm_place], {"Q47476": wd_entity})
    assert len(merged) == 1
    record: CollectedPlaceRecord = merged[0]
    assert record.name == "Topkapı Sarayı"
    assert record.name_en == "Topkapi Palace"
    assert record.description == "Historic Ottoman palace in Istanbul"
    assert record.wikidata_sitelinks == 88
    assert record.website == "https://www.millisaraylar.gov.tr"
    assert 0.0 < record.osm_tag_completeness <= 1.0


def test_collect_istanbul_places_end_to_end_and_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    overpass_payload = {
        "elements": [
            {
                "type": "way",
                "id": 2002,
                "center": {"lat": 41.0115, "lon": 28.9833},
                "tags": {
                    "name": "Topkapı Sarayı",
                    "historic": "palace",
                    "tourism": "museum",
                    "wikidata": "Q47476",
                },
            },
            {
                "type": "node",
                "id": 3003,
                "lat": 41.0128,
                "lon": 28.9850,
                "tags": {
                    "name": "Gülhane Parkı",
                    "leisure": "park",
                },
            },
        ]
    }
    wikidata_payload = {
        "results": {
            "bindings": [
                {
                    "item": {"type": "uri", "value": "http://www.wikidata.org/entity/Q47476"},
                    "label_en": {"type": "literal", "value": "Topkapi Palace"},
                    "desc_en": {"type": "literal", "value": "Museum and palace in Istanbul"},
                    "sitelinks": {"type": "literal", "value": "88"},
                }
            ]
        }
    }

    def handler(request: httpx2.Request) -> httpx2.Response:
        if "wikidata" in str(request.url):
            return httpx2.Response(200, json=wikidata_payload)
        return httpx2.Response(200, json=overpass_payload)

    client = httpx2.Client(transport=httpx2.MockTransport(handler))
    test_date = date(2026, 11, 1)
    records = collect_istanbul_places(
        output_dir=tmp_path,
        use_cache=False,
        collection_date=test_date,
        client=client,
        sleep_fn=lambda _: None,
    )

    assert len(records) == 2
    assert (tmp_path / "overpass_places_2026-11-01.json").exists()
    assert (tmp_path / "wikidata_entities_2026-11-01.json").exists()
    assert (tmp_path / "collected_places.json").exists()
    assert (tmp_path / "coverage_report.json").exists()
    assert (tmp_path / "wikidata_audit_report.json").exists()
    step_out = capsys.readouterr().out
    assert "Audited Wikidata links: 0 issue(s)" in step_out
    assert "wikidata_audit_report.json" in step_out

    # Verify CLI main() runs cleanly from the populated cache without network calls
    exit_code = main(["--output-dir", str(tmp_path), "--date", "2026-11-01"])
    assert exit_code == 0

    saved_records = json.loads((tmp_path / "collected_places.json").read_text(encoding="utf-8"))
    assert len(saved_records) == 2


def test_parse_wikidata_response_edge_cases_and_multiple_rows() -> None:
    assert parse_wikidata_response({}) == {}
    assert parse_wikidata_response({"results": {"bindings": "not-a-list"}}) == {}

    payload = {
        "results": {
            "bindings": [
                "invalid-row",
                {"item": {"type": "uri", "value": "invalid-qid"}},
                {
                    "item": {"type": "uri", "value": "http://www.wikidata.org/entity/Q47476"},
                    "sitelinks": {"type": "literal", "value": "not-an-int"},
                    "label_tr": {"type": "literal", "value": 123},
                },
                {
                    "item": {"type": "uri", "value": "http://www.wikidata.org/entity/Q47476"},
                    "sitelinks": {"type": "literal", "value": "90"},
                    "website": {"type": "uri", "value": "https://millisaraylar.gov.tr"},
                },
            ]
        }
    }
    entities = parse_wikidata_response(payload)
    assert entities["Q47476"].sitelinks == 90
    assert entities["Q47476"].official_website == "https://millisaraylar.gov.tr"


def test_non_retryable_status_codes_abort_immediately(tmp_path: Path) -> None:
    overpass_calls = 0

    def overpass_400(request: httpx2.Request) -> httpx2.Response:
        nonlocal overpass_calls
        overpass_calls += 1
        return httpx2.Response(400, text="Bad Request")

    client_op = httpx2.Client(transport=httpx2.MockTransport(overpass_400))
    op_collector = OverpassCollector(
        cache_path=tmp_path / "op.json",
        client=client_op,
        endpoints=("https://overpass-1.example/api",),
        max_retries_per_endpoint=3,
    )
    with pytest.raises(CollectionError, match="HTTP 400"):
        op_collector.collect(use_cache=False)
    assert overpass_calls == 1

    wd_calls = 0

    def wd_400(request: httpx2.Request) -> httpx2.Response:
        nonlocal wd_calls
        wd_calls += 1
        return httpx2.Response(400, text="Bad Request")

    client_wd = httpx2.Client(transport=httpx2.MockTransport(wd_400))
    wd_collector = WikidataCollector(
        cache_path=tmp_path / "wd.json",
        client=client_wd,
        max_retries=3,
    )
    with pytest.raises(CollectionError, match="HTTP 400"):
        wd_collector.collect(["Q47476"], use_cache=False)
    assert wd_calls == 1


def test_parse_overpass_response_handles_malformed_elements() -> None:
    assert parse_overpass_response({}) == []
    assert (
        parse_overpass_response(
            {"elements": ["not-a-dict", {"type": "node", "id": 1, "tags": "bad"}]}
        )
        == []
    )


def test_collect_istanbul_places_cache_fallback_and_incomplete_report(tmp_path: Path) -> None:
    """Verify UC-09 A1 / FR-06: failed live fetch falls back to cache and marks incomplete."""
    # Seed a prior snapshot from 2026-11-01
    (tmp_path / "overpass_places_2026-11-01.json").write_text(
        json.dumps(
            {
                "elements": [
                    {
                        "type": "way",
                        "id": 100,
                        "center": {"lat": 41.01, "lon": 28.98},
                        "tags": {
                            "name": "Kapalı Çarşı",
                            "historic": "bazaar",
                            "wikidata": "Q505954",
                        },
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "wikidata_entities_2026-11-01.json").write_text(
        json.dumps(
            {
                "Q505954": {
                    "wikidata_id": "Q505954",
                    "label_tr": "Kapalı Çarşı",
                    "label_en": "Grand Bazaar",
                    "description_en": "bazaar in Istanbul",
                    "description_tr": None,
                    "sitelinks": 46,
                    "official_website": None,
                }
            }
        ),
        encoding="utf-8",
    )

    def failing_handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(503, text="Service Unavailable")

    client = httpx2.Client(transport=httpx2.MockTransport(failing_handler))
    records = collect_istanbul_places(
        output_dir=tmp_path,
        use_cache=False,
        collection_date=date(2026, 11, 16),
        client=client,
        sleep_fn=lambda _: None,
    )
    assert len(records) == 1
    report = json.loads((tmp_path / "coverage_report.json").read_text(encoding="utf-8"))
    by_cat = {r["category_code"]: r for r in report}
    assert by_cat["market"]["is_complete"] is False
    assert by_cat["market"]["used_cached_files"] is True
    assert "used cached raw files" in by_cat["market"]["status_note"]

    # Also verify cached-files formatting in format_coverage_report
    direct_report = build_coverage_report(records, used_cached_files=True)
    md = format_coverage_report(direct_report)
    assert "used cached raw files" in md
    assert "Incomplete categories (no deactivation per FR-06):" in md

    # Without any cached snapshot, live failure still raises CollectionError
    empty_dir = tmp_path / "empty"
    with pytest.raises(CollectionError):
        collect_istanbul_places(
            output_dir=empty_dir,
            use_cache=False,
            collection_date=date(2026, 11, 16),
            client=client,
            sleep_fn=lambda _: None,
        )


# ---------------------------------------------------------------------------
# 8. Wikidata link validation: P31=Q5, P625 coordinate distance & label conflict (#33)
# ---------------------------------------------------------------------------


def test_parse_wkt_point_and_haversine_km() -> None:
    """Issue #33: parse Wikidata P625 WKT Point(lon lat) into (lat, lon) and compute distance."""
    assert parse_wkt_point("Point(28.9833 41.0115)") == pytest.approx((41.0115, 28.9833))
    assert parse_wkt_point("  POINT(-73.9857 40.7484) ") == pytest.approx((40.7484, -73.9857))
    assert parse_wkt_point(None) is None
    assert parse_wkt_point("Polygon((0 0, 1 1, 0 0))") is None
    assert parse_wkt_point("Point(200.0 41.0)") is None
    assert parse_wkt_point("Point(28.9 95.0)") is None

    assert haversine_km(41.0115, 28.9833, 41.0115, 28.9833) == pytest.approx(0.0, abs=1e-9)
    # ~0.01 deg latitude is ~1.11 km (> 1 km threshold)
    dist = haversine_km(41.0115, 28.9833, 41.0215, 28.9833)
    assert 1.05 < dist < 1.15


def test_labels_conflict_handles_turkish_diacritics_compounds_and_real_mismatches() -> None:
    """Issue #33: avoid Turkish/English false positives while catching genuine label conflicts."""
    # Matching with diacritics / spacing / language variants -> no conflict
    assert labels_conflict(["Topkapı Sarayı"], ["Topkapı Sarayı", "Topkapi Palace"]) is False
    assert labels_conflict(["Kapalı Çarşı"], ["Kapalıçarşı", "Grand Bazaar"]) is False
    assert (
        labels_conflict(["Ayasofya"], ["Ayasofya-i Kebir Cami-i Şerifi", "Hagia Sophia"]) is False
    )
    assert labels_conflict(["Gülhane Parkı", "Gulhane Park"], [None, "Gülhane Park"]) is False
    # Missing Wikidata labels -> cannot assert conflict
    assert labels_conflict(["Topkapı Sarayı"], [None, None]) is False
    # Genuine mislinks (different entity/person/building) -> conflict
    assert labels_conflict(["Aziz Yahya Kilisesi"], ["Aziz Georgios", "Saint George"]) is True
    assert labels_conflict(["Sultan Ahmet Türbesi"], ["I. Ahmed", "Ahmed I"]) is True


def test_validate_wikidata_links_flags_human_distant_coords_and_label_conflicts() -> None:
    """Issue #33 (WBS-1.3): flag P31=Q5 humans, P625 distance > 1 km, and label conflicts."""
    assert MAX_WIKIDATA_DISTANCE_KM == 1.0

    places = [
        RawOsmPlace(
            osm_type="way",
            osm_id=1,
            name="Topkapı Sarayı",
            category_code="palace",
            lat=41.0115,
            lon=28.9833,
            wikidata_id="Q170495",
        ),
        RawOsmPlace(
            osm_type="way",
            osm_id=2,
            name="Sultan Ahmet Türbesi",
            category_code="historic",
            lat=41.0063,
            lon=28.9769,
            wikidata_id="Q114749",
        ),
        RawOsmPlace(
            osm_type="node",
            osm_id=3,
            name="Aziz Yahya Kilisesi",
            category_code="place_of_worship",
            lat=41.0255,
            lon=28.9784,
            wikidata_id="Q25477759",
        ),
    ]
    wikidata_map = {
        "Q170495": WikidataEntity(
            wikidata_id="Q170495",
            label_tr="Topkapı Sarayı",
            label_en="Topkapi Palace",
            coord_lat=41.0116,
            coord_lon=28.9834,
        ),
        "Q114749": WikidataEntity(
            wikidata_id="Q114749",
            label_tr="I. Ahmed",
            label_en="Ahmed I",
            is_human=True,
        ),
        "Q25477759": WikidataEntity(
            wikidata_id="Q25477759",
            label_tr="Bambaşka Bir Yapı",
            label_en="Unrelated Distant Building",
            coord_lat=41.0600,
            coord_lon=29.0200,
        ),
    }

    issues = validate_wikidata_links(places, wikidata_map)
    assert all(isinstance(item, WikidataValidationIssue) for item in issues)
    by_pair = {(item.osm_id, item.issue_type): item for item in issues}

    # Valid Topkapı Sarayı produces no issues
    assert all(item.osm_id != 1 for item in issues)
    # Human Q-ID is flagged
    assert (2, "is_human") in by_pair
    # Distant P625 (> 1 km) and label conflict are both flagged for node/3
    assert (3, "coordinate_mismatch") in by_pair
    assert by_pair[(3, "coordinate_mismatch")].distance_km is not None
    assert by_pair[(3, "coordinate_mismatch")].distance_km > 1.0
    assert (3, "label_conflict") in by_pair

    md = format_wikidata_audit_report(issues)
    assert "Q114749" in md
    assert "Q25477759" in md
    assert "is_human" in md
    assert "coordinate_mismatch" in md
    assert "label_conflict" in md
    assert "No Wikidata link issues" in format_wikidata_audit_report([])


def test_parse_wikidata_response_skips_dead_or_redirected_rows() -> None:
    """PR #122 review: bare VALUES rows without metadata are omitted so dead Q-IDs are flagged."""
    payload = {
        "results": {
            "bindings": [
                {
                    "item": {"type": "uri", "value": "http://www.wikidata.org/entity/Q999999999"},
                    "is_human": {"type": "literal", "value": "false"},
                },
                {
                    "item": {"type": "uri", "value": "http://www.wikidata.org/entity/Q123456"},
                    "sitelinks": {"type": "literal", "value": "0"},
                    "is_human": {"type": "literal", "value": "false"},
                },
            ]
        }
    }
    entities = parse_wikidata_response(payload)
    assert "Q999999999" not in entities
    assert "Q123456" in entities
    assert entities["Q123456"].sitelinks == 0


def test_validate_wikidata_links_flags_not_found_and_counts_unchecked_coords() -> None:
    """PR #122 review: separate dead Q-IDs (`not_found`) from live entities lacking P625."""
    places = [
        RawOsmPlace(
            osm_type="way",
            osm_id=1,
            name="Topkapı Sarayı",
            category_code="palace",
            lat=41.0115,
            lon=28.9833,
            wikidata_id="Q170495",
        ),
        RawOsmPlace(
            osm_type="way",
            osm_id=2,
            name="Sultan Ahmet Türbesi",
            category_code="historic",
            lat=41.0063,
            lon=28.9769,
            wikidata_id="Q114749",
        ),
        RawOsmPlace(
            osm_type="way",
            osm_id=3,
            name="Bebek Parkı",
            category_code="park",
            lat=41.0767,
            lon=29.0439,
            wikidata_id="Q65219281",
        ),
        RawOsmPlace(
            osm_type="node",
            osm_id=4,
            name="Redirected Place",
            category_code="historic",
            lat=41.0100,
            lon=28.9800,
            wikidata_id="Q999999999",
        ),
    ]
    wikidata_map = {
        "Q170495": WikidataEntity(
            wikidata_id="Q170495",
            label_tr="Topkapı Sarayı",
            coord_lat=41.0115,
            coord_lon=28.9833,
        ),
        "Q114749": WikidataEntity(
            wikidata_id="Q114749",
            label_tr="I. Ahmed",
            is_human=True,
        ),
        "Q65219281": WikidataEntity(
            wikidata_id="Q65219281",
            label_tr="Bebek Parkı",
            coord_lat=None,
            coord_lon=None,
        ),
    }

    issues = validate_wikidata_links(places, wikidata_map)
    by_pair = {(item.osm_id, item.issue_type): item for item in issues}
    assert (4, "not_found") in by_pair
    assert (2, "is_human") in by_pair
    assert all(item.osm_id != 3 for item in issues)
    # Only live non-human entity without P625 (way/3) counts as unchecked for P625
    assert count_unchecked_wikidata_coords(places, wikidata_map) == 1


def test_audit_places_wikidata_and_cli_mode(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Issue #33: --audit-cleaned validates active cleaned_places.json records against SPARQL."""
    cleaned = [
        {
            "osm_type": "way",
            "osm_id": 10,
            "name": "Topkapı Sarayı",
            "name_en": "Topkapi Palace",
            "category_code": "palace",
            "lat": 41.0115,
            "lon": 28.9833,
            "wikidata_id": "Q170495",
            "is_active": True,
        },
        {
            "osm_type": "node",
            "osm_id": 20,
            "name": "Yanlış Bağlantılı Yer",
            "name_en": None,
            "category_code": "historic",
            "lat": 41.0100,
            "lon": 28.9800,
            "wikidata_id": "Q999999",
            "is_active": True,
        },
        {
            "osm_type": "way",
            "osm_id": 25,
            "name": "Bebek Parkı",
            "name_en": None,
            "category_code": "park",
            "lat": 41.0767,
            "lon": 29.0439,
            "wikidata_id": "Q65219281",
            "is_active": True,
        },
        {
            "osm_type": "node",
            "osm_id": 26,
            "name": "Silinmiş Kayıt",
            "name_en": None,
            "category_code": "historic",
            "lat": 41.0100,
            "lon": 28.9800,
            "wikidata_id": "Q888888888",
            "is_active": True,
        },
        {
            "osm_type": "node",
            "osm_id": 30,
            "name": "Inactive Place",
            "category_code": "museum",
            "lat": 41.0100,
            "lon": 28.9800,
            "wikidata_id": "Q999999",
            "is_active": False,
        },
    ]
    wd_payload = {
        "results": {
            "bindings": [
                {
                    "item": {"value": "http://www.wikidata.org/entity/Q170495"},
                    "label_tr": {"value": "Topkapı Sarayı"},
                    "label_en": {"value": "Topkapi Palace"},
                    "coord": {"value": "Point(28.9833 41.0115)"},
                },
                {
                    "item": {"value": "http://www.wikidata.org/entity/Q999999"},
                    "label_tr": {"value": "Uzak Kişi"},
                    "label_en": {"value": "Distant Person"},
                    "is_human": {"value": "true"},
                    "coord": {"value": "Point(32.8597 39.9334)"},
                },
                {
                    "item": {"value": "http://www.wikidata.org/entity/Q65219281"},
                    "label_tr": {"value": "Bebek Parkı"},
                    "sitelinks": {"value": "1"},
                },
            ]
        }
    }

    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json=wd_payload)

    client = httpx2.Client(transport=httpx2.MockTransport(handler))
    cache_path = tmp_path / "wikidata_entities_2026-12-04.json"
    audit = audit_places_wikidata(
        cleaned,
        cache_path=cache_path,
        use_cache=False,
        client=client,
        sleep_fn=lambda _: None,
    )
    assert isinstance(audit, WikidataAuditResult)
    assert audit.unchecked_coords == 1
    # Active node/20 (3 issues) + active node/26 (not_found); inactive node/30 & valid way/10 skip
    assert {item.osm_id for item in audit.issues} == {20, 26}
    assert {item.issue_type for item in audit.issues} == {
        "is_human",
        "coordinate_mismatch",
        "label_conflict",
        "not_found",
    }

    cleaned_file = tmp_path / "cleaned_places.json"
    cleaned_file.write_text(json.dumps(cleaned), encoding="utf-8")
    # Reuse the cached SPARQL file populated above via CLI --audit-cleaned
    # Omit Q888888888 from cleaned_file for cache-only CLI check, and keep Bebek Parkı unchecked
    cleaned_cached = [p for p in cleaned if p["osm_id"] != 26]
    cleaned_file.write_text(json.dumps(cleaned_cached), encoding="utf-8")
    rc = main(
        [
            "--output-dir",
            str(tmp_path),
            "--date",
            "2026-12-04",
            "--audit-cleaned",
            str(cleaned_file),
        ]
    )
    assert rc == 0
    out = capsys.readouterr().out
    assert "Q999999" in out
    assert "coordinate_mismatch" in out
    assert "Unchecked for P625 coordinates (no Wikidata coordinate): 1" in out


def test_wikidata_collector_refreshes_legacy_cache_missing_p625(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """PR #122 review: legacy cache lacking P625/P31 keys must refresh, not hide mismatches."""
    legacy_cache = tmp_path / "wikidata_entities_2026-11-01.json"
    legacy_cache.write_text(
        json.dumps(
            {
                "Q555555": {
                    "wikidata_id": "Q555555",
                    "label_tr": "Örnek Yer",
                    "label_en": "Sample Place",
                    "description_en": "place in Istanbul",
                    "description_tr": None,
                    "sitelinks": 10,
                    "official_website": None,
                }
            }
        ),
        encoding="utf-8",
    )
    calls = 0

    def handler(request: httpx2.Request) -> httpx2.Response:
        nonlocal calls
        calls += 1
        return httpx2.Response(
            200,
            json={
                "results": {
                    "bindings": [
                        {
                            "item": {"value": "http://www.wikidata.org/entity/Q555555"},
                            "label_tr": {"value": "Örnek Yer"},
                            "label_en": {"value": "Sample Place"},
                            "coord": {"value": "Point(29.2220 41.0115)"},  # ~20.1 km east
                        }
                    ]
                }
            },
        )

    places = [
        {
            "osm_type": "way",
            "osm_id": 500,
            "name": "Örnek Yer",
            "category_code": "historic",
            "lat": 41.0115,
            "lon": 28.9833,
            "wikidata_id": "Q555555",
            "is_active": True,
        }
    ]
    client = httpx2.Client(transport=httpx2.MockTransport(handler))
    audit = audit_places_wikidata(
        places,
        cache_path=legacy_cache,
        use_cache=True,
        client=client,
        sleep_fn=lambda _: None,
    )
    assert calls == 1
    assert any(item.issue_type == "coordinate_mismatch" for item in audit.issues)
    assert any(item.distance_km and item.distance_km > 19.0 for item in audit.issues)
    refresh_out = capsys.readouterr().out
    assert "Refreshing 1 legacy cached Wikidata" in refresh_out

    # Upgraded cache now holds P625 keys, so a second run reuses it without HTTP calls
    second = audit_places_wikidata(
        places,
        cache_path=legacy_cache,
        use_cache=True,
        client=client,
        sleep_fn=lambda _: None,
    )
    assert calls == 1
    assert second == audit

    # Reporting unchecked entries when coordinates are absent
    report_with_unchecked = format_wikidata_audit_report([], unchecked_coords=2)
    assert "unchecked" in report_with_unchecked.lower()
    assert "2" in report_with_unchecked


def test_audit_places_wikidata_ignores_wikidata_populated_name_en(tmp_path: Path) -> None:
    """PR #122 review: cleaned-data label audit must not let Wikidata-copied name_en mask errors."""
    cache_path = tmp_path / "wikidata_entities_2026-12-07.json"
    cache_path.write_text(
        json.dumps(
            {
                "Q777777": {
                    "wikidata_id": "Q777777",
                    "label_tr": "Alakasız Yapı",
                    "label_en": "Unrelated Building",
                    "description_en": "unrelated",
                    "description_tr": None,
                    "sitelinks": 5,
                    "official_website": None,
                    "is_human": False,
                    "coord_lat": 41.0115,
                    "coord_lon": 28.9833,
                }
            }
        ),
        encoding="utf-8",
    )
    cleaned = [
        {
            "osm_type": "node",
            "osm_id": 700,
            "name": "Tarihi Çeşme",
            # Populated from Q777777 during merge — must NOT hide the label conflict
            "name_en": "Unrelated Building",
            "category_code": "historic",
            "lat": 41.0115,
            "lon": 28.9833,
            "wikidata_id": "Q777777",
            "is_active": True,
        }
    ]
    audit = audit_places_wikidata(cleaned, cache_path=cache_path, use_cache=True)
    assert any(item.issue_type == "label_conflict" for item in audit.issues)
