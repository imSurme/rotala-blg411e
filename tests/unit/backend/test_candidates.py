"""Unit tests for candidate place selection and scoring (WBS-4.2, FR-22, FR-23, FR-15, BR-01).

Covers:
- Schema validation for `RouteConstraints` (8 category codes, weights 0/1/2, `max_walking_minutes`
  0-20, disjoint `required_place_ids` and `removed_place_ids`), `CandidateQueryParams`, and
  `CandidatePlace`, with no `get_settings()` call at import time.
- District resolution (`resolve_district`) from comma-separated OSM address segments (scanning
  from the end with word boundaries), neighborhood aliases, and WGS84 coordinates across all
  Istanbul mainland districts and the Princes' Islands (`Adalar`, excluding Maltepe/Dragos coast).
- Closed weekday resolution (`resolve_closed_weekdays`, Issue #26) strictly from real known
  opening hours (`'verified'` or `'osm'`), never from `'default'` or `'unknown'`.
- Prompt candidate dictionary conversion (`to_prompt_candidate_dict`, WBS-4.3 compatibility).
- Matching traveler interests against both `category_code` and `extra_categories` (Q-13, FR-22).
- City-wide FR-22 ranking without radius tiers: ranking all qualifying places together with a
  two-pass per-district soft cap (`max_per_district`, default 20) and overflow backfill up to
  60 while preserving every active required place (`FR-23`) and excluding removed places,
  Princes' Islands on mainland trips (`Q-38`), and unverified "Korugan" bunker ruins.
- Mandatory `user_id` route ownership check (`FR-15`) and dynamic `Settings.eur_try_rate` lookup
  at call time (`BR-01`, `NFR-28`).
"""

from __future__ import annotations

import ast
import uuid
from decimal import Decimal
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest
from pydantic import ValidationError

import app.schemas.candidate as candidate_schema_module
import app.schemas.trip as trip_schema_module
from app.candidates import (
    CANDIDATE_QUERY_SQL,
    compute_candidate_score,
    effective_category_weight,
    is_princes_island,
    rank_and_select_candidates,
    resolve_closed_weekdays,
    resolve_district,
    select_candidates,
    select_candidates_for_route,
    to_prompt_candidate_dict,
)
from app.core.config import get_settings
from app.schemas.candidate import (
    CandidatePlace,
    CandidateQueryParams,
    RouteConstraints,
)


def test_candidate_schema_module_stays_logic_free() -> None:
    assert not hasattr(candidate_schema_module, "get_settings")
    assert CandidateQueryParams(interests=["museum"]).eur_try_rate is None


def test_candidate_schema_reuses_shared_trip_types() -> None:
    # Q-56: CategoryCode and VisitorType must be imported from app.schemas.trip, not redefined
    # (typing caches equal Literals, so verify AST imports and assignments too).
    assert candidate_schema_module.CategoryCode is trip_schema_module.CategoryCode
    assert candidate_schema_module.VisitorType is trip_schema_module.VisitorType
    assert CandidateQueryParams.model_fields["visitor_type"].annotation is (
        trip_schema_module.VisitorType
    )

    names = {"CategoryCode", "VisitorType"}
    assert candidate_schema_module.__file__ is not None
    tree = ast.parse(Path(candidate_schema_module.__file__).read_text(encoding="utf-8"))
    imported = {
        alias.asname or alias.name
        for node in tree.body
        if isinstance(node, ast.ImportFrom) and node.module == "app.schemas.trip"
        for alias in node.names
    }
    defined = {
        target.id
        for node in tree.body
        if isinstance(node, ast.Assign | ast.AnnAssign | ast.TypeAlias)
        for target in (node.targets if isinstance(node, ast.Assign) else [node.target])
        if isinstance(target, ast.Name)
    }
    assert names <= imported
    assert not (names & defined)


def test_candidate_query_sql_suppresses_category_default_for_unknown_fee_status() -> None:
    # Q-59 + CR-14 (FR-04, FR-35, BR-01): fee_status = 'default' resolves to
    # COALESCE(c.default_fee_try, 0.00) while fee_status = 'unknown' stays NULL.
    normalized_sql = " ".join(CANDIDATE_QUERY_SQL.split())
    assert (
        "CASE WHEN p.fee_status = 'default' THEN COALESCE(c.default_fee_try, "
        "CAST(0.00 AS numeric(10, 2))) WHEN p.fee_status <> 'unknown' THEN c.default_fee_try END"
        in normalized_sql
    )

    records = [
        _make_record(
            1,
            name="Paid Arboretum",
            category_code="park",
            fee_status="unknown",
            estimated_fee_try=None,
        ),
        _make_record(
            2,
            name="Gülhane Parkı",
            category_code="park",
            fee_status="default",
            estimated_fee_try=Decimal("0.00"),
        ),
    ]
    result = rank_and_select_candidates(records, CandidateQueryParams(interests=["park"]))
    by_name = {c.name: c for c in result}
    assert by_name["Paid Arboretum"].estimated_fee_try is None
    assert by_name["Paid Arboretum"].fee_status == "unknown"
    assert by_name["Gülhane Parkı"].estimated_fee_try == Decimal("0.00")


def test_route_constraints_validates_categories_weights_walking_and_overlap() -> None:
    c = RouteConstraints(
        category_weights={"museum": 0, "park": 1, "palace": 2},
        max_walking_minutes=20,
        required_place_ids=[1, 2],
        removed_place_ids=[3],
    )
    assert c.category_weights == {"museum": 0, "park": 1, "palace": 2}
    assert c.max_walking_minutes == 20
    assert c.required_place_ids == [1, 2]
    for lowest in (0, 1):  # -1 is refused below (BR-13)
        assert RouteConstraints(max_walking_minutes=lowest).max_walking_minutes == lowest

    # Unknown top-level keys rejected (extra="forbid")
    with pytest.raises(ValidationError):
        RouteConstraints.model_validate({"unknown_key": 123})

    # Unknown category code rejected
    with pytest.raises(ValidationError):
        RouteConstraints.model_validate({"category_weights": {"shopping": 1}})

    # Weights outside {0, 1, 2} or non-StrictInt rejected
    for bad_weight in (-1, 3, 1.5, True, "1"):
        with pytest.raises(ValidationError):
            RouteConstraints.model_validate({"category_weights": {"museum": bad_weight}})

    # max_walking_minutes outside 0..20 (BR-11, BR-13) or non-StrictInt rejected
    for bad_walk in (-1, 21, 30, 15.5, True, "15"):
        with pytest.raises(ValidationError):
            RouteConstraints.model_validate({"max_walking_minutes": bad_walk})

    # Overlapping required_place_ids and removed_place_ids rejected
    with pytest.raises(ValidationError, match="must not overlap"):
        RouteConstraints(required_place_ids=[1, 2], removed_place_ids=[2, 3])


def test_candidate_query_params_validation() -> None:
    with pytest.raises(ValidationError, match="must be provided together"):
        CandidateQueryParams(interests=["museum"], accommodation_lon=28.98)

    with pytest.raises(ValidationError):
        CandidateQueryParams(interests=["unknown_category"])  # type: ignore[list-item]

    with pytest.raises(ValidationError):
        CandidateQueryParams(interests=["museum"], eur_try_rate=Decimal("0"))

    assert CandidateQueryParams(interests=["museum"]).max_per_district == 20
    for bad_cap in (0, -1, 101, 20.5, True, "20"):
        with pytest.raises(ValidationError):
            CandidateQueryParams.model_validate(
                {"interests": ["museum"], "max_per_district": bad_cap}
            )


def test_resolve_district_from_address_and_coordinates() -> None:
    # Explicit district in address
    assert resolve_district("Soğukçeşme Sk, Fatih", 41.008, 28.980) == "Fatih"
    assert resolve_district("Bostan Mah., Beyoğlu", 41.038, 28.977) == "Beyoğlu"
    assert resolve_district("Yeşilpınar, Eyüp", 41.070, 28.921) == "Eyüpsultan"

    # Scanning from the end + ignoring street names: "Fatih Sokak" does not beat trailing Kadıköy
    assert (
        resolve_district("Fatih Sokak 1, Acıbadem Mahallesi, Kadıköy", 40.9996, 29.0315)
        == "Kadıköy"
    )
    # Word boundaries: "Feneryolu" does not match neighborhood alias "fener" (Fatih)
    assert resolve_district("Perçem Sokak, Feneryolu Mahallesi", 40.9793, 29.0564) == "Kadıköy"

    # Arnavutköy neighborhood in Beşiktaş vs northern Arnavutköy district
    assert resolve_district("Arnavutköy, İstanbul", 41.068, 29.043) == "Beşiktaş"
    assert resolve_district("Arnavutköy Merkez", 41.185, 28.740) == "Arnavutköy"

    # Neighborhood alias in address
    assert resolve_district("Bankalar Caddesi 11, Karaköy", 41.0238, 28.9736) == "Beyoğlu"
    assert resolve_district("Divanyolu, Sultanahmet", 41.0085, 28.9768) == "Fatih"
    assert resolve_district("Caferağa, Moda", 40.9850, 29.0250) == "Kadıköy"

    # Mainland Maltepe / Dragos coast is NOT misclassified as Adalar (Princes' Islands)
    assert is_princes_island(40.9202, 29.1298) is False  # Feyzullah Efendi Cami (Maltepe)
    assert resolve_district("Maltepe", 40.9202, 29.1298) == "Maltepe"
    assert is_princes_island(40.9041, 29.1412) is False  # Dragos Sahili
    assert resolve_district(None, 40.9041, 29.1412) == "Maltepe"

    # Coordinate-only fallback (when address is None or lacks known district/neighborhood)
    assert resolve_district(None, 41.0086, 28.9802) == "Fatih"  # Ayasofya
    assert resolve_district("İstiklal Caddesi 160", 41.0303, 28.9754) == "Beyoğlu"
    assert resolve_district("Bilinmeyen Mahalle, İstanbul", 41.0303, 28.9754) == "Beyoğlu"
    assert resolve_district(None, 41.0395, 28.9600) == "Beyoğlu"  # Upper Golden Horn North
    assert resolve_district(None, 41.0392, 29.0005) == "Beşiktaş"  # Dolmabahçe
    assert resolve_district(None, 41.0211, 29.0041) == "Üsküdar"  # Kız Kulesi
    assert resolve_district(None, 40.9900, 29.0250) == "Kadıköy"
    assert resolve_district(None, 41.1080, 29.0550) == "Sarıyer"  # Emirgan
    assert resolve_district(None, 41.1900, 29.0550) == "Sarıyer"  # Northern Bosphorus West
    assert resolve_district(None, 41.0600, 29.0550) == "Üsküdar"  # Mid-Bosphorus East
    assert resolve_district(None, 41.1350, 29.0920) == "Beykoz"
    assert resolve_district(None, 41.1900, 29.1200) == "Beykoz"  # Northern Bosphorus East
    assert resolve_district(None, 41.1750, 29.6100) == "Şile"
    assert resolve_district(None, 40.8542, 29.1186) == "Adalar"  # Büyükada
    assert resolve_district(None, 40.8650, 28.9932) == "Adalar"  # Yassıada
    assert is_princes_island(40.8542, 29.1186) is True
    assert is_princes_island(40.9077, 29.0564) is True  # Kınalıada
    assert is_princes_island(41.0086, 28.9802) is False


def test_resolve_closed_weekdays_only_for_real_hours_issue_26() -> None:
    # Real OSM or verified hours: Tuesday (1) missing -> ["Tuesday"]
    assert resolve_closed_weekdays("osm", [0, 2, 3, 4, 5, 6]) == ["Tuesday"]
    # Real verified hours: Monday (0) missing -> ["Monday"]
    assert resolve_closed_weekdays("verified", [1, 2, 3, 4, 5, 6]) == ["Monday"]
    # Real hours open all 7 days -> []
    assert resolve_closed_weekdays("osm", [0, 1, 2, 3, 4, 5, 6]) == []

    # Issue #26 rule: category default or unknown hours MUST return []
    assert resolve_closed_weekdays("default", [1, 2, 3, 4, 5, 6]) == []
    assert resolve_closed_weekdays("unknown", [1, 2, 3, 4, 5, 6]) == []
    assert resolve_closed_weekdays("osm", []) == []
    assert resolve_closed_weekdays("osm", [-1, 7]) == []


def test_to_prompt_candidate_dict_and_aliases() -> None:
    rec = _make_record(
        42,
        name="Topkapı Sarayı",
        category_code="palace",
        extra_categories=["museum"],
        hours_status="osm",
        open_weekdays=[0, 2, 3, 4, 5, 6],
    )
    params = CandidateQueryParams(interests=["palace"], max_candidates=10)
    cand = rank_and_select_candidates([rec], params)[0]

    assert cand.place_id == 42
    assert cand.main_category == "palace"
    assert cand.district == "Fatih"
    assert cand.closed_weekdays == ["Tuesday"]

    prompt_dict = to_prompt_candidate_dict(cand)
    assert prompt_dict == {
        "place_id": 42,
        "name": "Topkapı Sarayı",
        "name_en": "Place 42 EN",
        "main_category": "palace",
        "extra_categories": ["museum"],
        "district": "Fatih",
        "visit_minutes": 60,
        "description": "Historic landmark",
        "closed_weekdays": ["Tuesday"],
    }

    # When closed_weekdays is empty (e.g. default hours), closed_weekdays is omitted from dict
    rec_default = _make_record(43, name="Gülhane Parkı", category_code="park")
    cand_default = rank_and_select_candidates(
        [rec_default], CandidateQueryParams(interests=["park"])
    )[0]
    assert cand_default.closed_weekdays == []
    assert "closed_weekdays" not in to_prompt_candidate_dict(cand_default)


def test_compute_candidate_score() -> None:
    assert compute_candidate_score(0.8, distance_meters=None, category_weight=1) == 0.8
    assert compute_candidate_score(0.8, distance_meters=None, category_weight=2) == 1.6
    assert compute_candidate_score(0.8, distance_meters=None, category_weight=0) == 0.0

    near = compute_candidate_score(0.8, distance_meters=500.0, category_weight=1)
    far = compute_candidate_score(0.8, distance_meters=12000.0, category_weight=1)
    assert near > far


def test_effective_category_weight_matches_main_and_extra_categories() -> None:
    assert effective_category_weight("museum", [], ["museum"], {}) == 1
    assert effective_category_weight("palace", ["museum"], ["museum"], {}) == 1
    # FR-22: if extra category matches chosen interest with weight > 0, place qualifies
    # even if main category weight is 0
    assert effective_category_weight("museum", ["historic"], ["historic"], {"museum": 0}) == 1
    assert (
        effective_category_weight("palace", ["museum"], ["museum"], {"palace": 0, "museum": 2}) == 2
    )
    assert effective_category_weight("palace", ["museum"], ["museum"], {"museum": 0}) == 0
    assert effective_category_weight("park", [], ["museum"], {}) == 0


def _make_record(
    place_id: int,
    *,
    name: str | None = None,
    category_code: str = "museum",
    extra_categories: list[str] | None = None,
    popularity_score: float = 0.5,
    distance_meters: float | None = 1000.0,
    lat: float = 41.01,
    lon: float = 28.98,
    address: str | None = None,
    wikidata_id: str | None = "Q100",
    hours_status: str = "default",
    fee_status: str = "default",
    open_weekdays: list[int] | None = None,
    estimated_fee_try: Decimal | None = Decimal("0.00"),
    is_active: bool = True,
) -> dict[str, Any]:
    return {
        "id": place_id,
        "name": name or f"Place {place_id}",
        "name_en": f"Place {place_id} EN",
        "description": "Historic landmark",
        "address": address,
        "wikidata_id": wikidata_id,
        "category_code": category_code,
        "extra_categories": extra_categories or [],
        "open_weekdays": open_weekdays if open_weekdays is not None else [0, 1, 2, 3, 4, 5, 6],
        "lat": lat,
        "lon": lon,
        "visit_minutes": 60,
        "estimated_fee_try": estimated_fee_try,
        "fee_status": fee_status,
        "hours_status": hours_status,
        "opening_hours_raw": "Mo-Su 09:00-17:00",
        "popularity_score": popularity_score,
        "distance_meters": distance_meters,
        "is_active": is_active,
    }


def test_rank_and_select_candidates_handles_required_removed_and_extra_categories() -> None:
    records = [
        _make_record(
            1,
            name="Topkapı Sarayı",
            category_code="palace",
            extra_categories=["museum"],
            popularity_score=0.98,
            distance_meters=800.0,
            estimated_fee_try=None,
        ),
        _make_record(
            2,
            name="Removed Museum",
            category_code="museum",
            popularity_score=0.95,
            distance_meters=500.0,
        ),
        _make_record(
            3,
            name="Required Park",
            category_code="park",
            popularity_score=0.60,
            distance_meters=12000.0,
        ),
        _make_record(
            4,
            name="Inactive Museum",
            category_code="museum",
            popularity_score=0.99,
            is_active=False,
        ),
        _make_record(
            5,
            name="Unmatched Park",
            category_code="park",
            popularity_score=0.80,
        ),
    ]

    params = CandidateQueryParams(
        interests=["museum"],
        accommodation_lon=28.98,
        accommodation_lat=41.01,
        constraints=RouteConstraints(
            required_place_ids=[3],
            removed_place_ids=[2],
        ),
        max_candidates=10,
    )

    result = rank_and_select_candidates(records, params)
    assert [c.name for c in result] == ["Required Park", "Topkapı Sarayı"]
    assert result[0].is_required is True
    assert result[1].is_required is False
    assert result[1].estimated_fee_try is None

    # FR-23: Every active required place is included even beyond max_candidates
    params_strict_cap = CandidateQueryParams(
        interests=["museum"],
        constraints=RouteConstraints(required_place_ids=[1, 3]),
        max_candidates=1,
    )
    res_strict = rank_and_select_candidates(records, params_strict_cap)
    assert [c.id for c in res_strict] == [1, 3]


def test_rank_and_select_candidates_excludes_islands_and_korugan_keeps_maltepe() -> None:
    records = [
        _make_record(
            1,
            name="Galata Kulesi",
            category_code="historic",
            wikidata_id="Q189456",
            popularity_score=0.90,
            lat=41.0256,
            lon=28.9742,
        ),
        _make_record(
            2,
            name="Korugan",
            category_code="historic",
            wikidata_id=None,
            popularity_score=0.14,
        ),
        _make_record(
            3,
            name="Dragos Sahili",
            category_code="park",
            wikidata_id=None,
            popularity_score=0.40,
            lat=40.9041,
            lon=29.1412,
        ),
        _make_record(
            4,
            name="Feyzullah Efendi Cami",
            category_code="place_of_worship",
            address="Maltepe",
            wikidata_id=None,
            popularity_score=0.35,
            lat=40.9202,
            lon=29.1298,
        ),
        _make_record(
            5,
            name="Aya Yorgi Kilisesi",
            category_code="historic",
            wikidata_id="Q4800",
            popularity_score=0.85,
            lat=40.8542,
            lon=29.1186,
        ),
    ]

    params = CandidateQueryParams(
        interests=["historic", "park", "place_of_worship"],
        accommodation_lon=28.98,
        accommodation_lat=41.01,
        max_candidates=10,
    )
    result = rank_and_select_candidates(records, params)
    assert [c.name for c in result] == ["Galata Kulesi", "Dragos Sahili", "Feyzullah Efendi Cami"]
    assert result[0].district == "Beyoğlu"
    assert result[1].district == "Maltepe"
    assert result[2].district == "Maltepe"

    # When accommodation is on the islands, island places are included (Q-38, FR-22)
    island_params = params.model_copy(
        update={"accommodation_lon": 29.12, "accommodation_lat": 40.86}
    )
    island_result = rank_and_select_candidates(records, island_params)
    assert "Aya Yorgi Kilisesi" in [c.name for c in island_result]


def test_a_required_place_on_an_island_is_a_candidate_of_a_mainland_trip() -> None:
    # FR-22, FR-23 (Q-38): the island rule leaves out only places nobody asked for.
    records = [
        _make_record(place_id, category_code="historic", lat=40.8542, lon=29.1186)
        for place_id in (1, 2)
    ]
    params = CandidateQueryParams(
        interests=["historic"], constraints=RouteConstraints(required_place_ids=[2])
    )
    assert [c.id for c in rank_and_select_candidates(records, params)] == [2]


def test_rank_all_qualifying_places_together_and_take_top_60_without_radius_tier() -> None:
    # PO & Celil decision (FR-22): 35 nearby low-popularity places within 4 km of Bakırköy
    # must NOT crowd out high-popularity city landmarks ~10 km away; top 60 ranked together.
    local_places = [
        _make_record(
            i,
            name=f"Local Place {i}",
            category_code="park",
            popularity_score=0.25,
            distance_meters=2000.0 + i * 50.0,
            lat=40.978,
            lon=28.872,
        )
        for i in range(1, 71)
    ]
    ayasofya = _make_record(
        101,
        name="Ayasofya",
        category_code="place_of_worship",
        extra_categories=["museum", "historic"],
        popularity_score=0.99,
        distance_meters=9800.0,
        lat=41.0086,
        lon=28.9802,
    )
    topkapi = _make_record(
        102,
        name="Topkapı Sarayı",
        category_code="palace",
        extra_categories=["museum"],
        popularity_score=0.97,
        distance_meters=10200.0,
        lat=41.0115,
        lon=28.9834,
    )

    params = CandidateQueryParams(
        interests=["park", "museum", "palace", "place_of_worship"],
        accommodation_lon=28.8720,
        accommodation_lat=40.9780,
        max_candidates=60,
    )
    selected = rank_and_select_candidates([*local_places, ayasofya, topkapi], params)
    assert len(selected) == 60
    assert selected[0].name == "Ayasofya"
    assert selected[1].name == "Topkapı Sarayı"


def test_ranking_equal_distance_ranks_more_popular_first() -> None:
    # FR-22: at equal distance, the more popular place ranks higher
    r1 = _make_record(1, name="Popular", popularity_score=0.90, distance_meters=2000.0)
    r2 = _make_record(2, name="Less Popular", popularity_score=0.50, distance_meters=2000.0)
    params = CandidateQueryParams(
        interests=["museum"],
        accommodation_lon=28.98,
        accommodation_lat=41.01,
    )
    selected = rank_and_select_candidates([r2, r1], params)
    assert [c.id for c in selected] == [1, 2]


def test_ranking_equal_popularity_ranks_closer_first() -> None:
    # FR-22: at equal popularity, the closer place ranks higher (both within and beyond 15 km)
    r_close = _make_record(1, name="Close", popularity_score=0.80, distance_meters=20000.0)
    r_far = _make_record(2, name="Far", popularity_score=0.80, distance_meters=40000.0)
    params = CandidateQueryParams(
        interests=["museum"],
        accommodation_lon=28.98,
        accommodation_lat=41.01,
    )
    selected = rank_and_select_candidates([r_far, r_close], params)
    assert [c.id for c in selected] == [1, 2]


def test_ranking_fewer_than_30_qualifying_uses_all_of_them() -> None:
    # FR-22: when fewer than 30 places qualify, all of them shall be used
    records = [_make_record(i, name=f"Place {i}", popularity_score=0.50) for i in range(1, 15)]
    params = CandidateQueryParams(interests=["museum"], max_candidates=60)
    selected = rank_and_select_candidates(records, params)
    assert len(selected) == 14


@pytest.mark.parametrize(("qualifying", "used"), [(59, 59), (60, 60), (61, 60)])
def test_at_most_the_60_best_qualifying_places_are_candidates(qualifying: int, used: int) -> None:
    # FR-22: three points around the limit; place 61 is the least popular.
    records = [
        _make_record(i, name=f"Place {i}", popularity_score=round(0.99 - i * 0.01, 2))
        for i in range(1, qualifying + 1)
    ]
    params = CandidateQueryParams(interests=["museum"], max_candidates=60)
    selected = rank_and_select_candidates(records, params)
    assert [c.id for c in selected] == list(range(1, used + 1))


@pytest.mark.parametrize(("in_fatih", "used"), [(19, 19), (20, 20), (21, 20)])
def test_a_district_gives_at_most_20_candidates_while_others_fill_the_list(
    in_fatih: int, used: int
) -> None:
    # FR-22 (CR-10): three points around the limit of a district. The places in Fatih are the most
    # popular, and 20 each in Beyoğlu and Kadıköy fill the list of 60.
    districts = [
        ("Fatih", 41.0086, 28.9802, in_fatih, 0.99),
        ("Beyoğlu", 41.0303, 28.9754, 20, 0.65),
        ("Kadıköy", 40.9900, 29.0250, 20, 0.40),
    ]
    records = [
        _make_record(
            100 * number + i,
            name=f"{district} {i}",
            address=district,
            lat=lat,
            lon=lon,
            popularity_score=round(best - i * 0.01, 2),
        )
        for number, (district, lat, lon, places, best) in enumerate(districts)
        for i in range(1, places + 1)
    ]
    params = CandidateQueryParams(interests=["museum"], max_candidates=60)
    selected = rank_and_select_candidates(records, params)
    assert [c.id for c in selected if c.district == "Fatih"] == list(range(1, used + 1))
    assert len(selected) == used + 40


def test_rank_and_select_candidates_caps_district_and_backfills_overflow() -> None:
    # FR-22: two-pass per-district soft cap prevents Fatih from crowding out other districts
    # while backfilling overflow in score order whenever other districts cannot fill max_candidates.
    fatih = [
        _make_record(
            i,
            name=f"Fatih {i}",
            address="Fatih",
            lat=41.0086,
            lon=28.9802,
            popularity_score=round(0.99 - i * 0.01, 4),
        )
        for i in range(1, 31)
    ]
    beyoglu = [
        _make_record(
            100 + i,
            name=f"Beyoglu {i}",
            address="Beyoğlu",
            lat=41.0303,
            lon=28.9754,
            popularity_score=round(0.65 - i * 0.01, 4),
        )
        for i in range(1, 21)
    ]
    kadikoy = [
        _make_record(
            200 + i,
            name=f"Kadikoy {i}",
            address="Kadıköy",
            lat=40.9900,
            lon=29.0250,
            popularity_score=round(0.40 - i * 0.01, 4),
        )
        for i in range(1, 21)
    ]

    # Exact fill without backfill: 20 Fatih + 20 Beyoğlu + 20 Kadıköy (Fatih #21..#30 excluded)
    params = CandidateQueryParams(interests=["museum"], max_candidates=60)
    selected = rank_and_select_candidates([*fatih, *beyoglu, *kadikoy], params)
    assert len(selected) == 60
    by_district: dict[str, list[CandidatePlace]] = {}
    for c in selected:
        by_district.setdefault(c.district, []).append(c)
    assert len(by_district["Fatih"]) == 20
    assert len(by_district["Beyoğlu"]) == 20
    assert len(by_district["Kadıköy"]) == 20
    assert [c.id for c in by_district["Fatih"]] == list(range(1, 21))
    assert [c.score for c in selected] == sorted((c.score for c in selected), reverse=True)

    # Overflow backfill: 30 Fatih + 10 Kadıköy with max_candidates=35 -> 20 Fatih + 10 Kadıköy
    # in pass 1, plus 5 backfilled Fatih (#21..#25) in pass 2, returned in descending score order.
    backfill_params = CandidateQueryParams(
        interests=["museum"], max_candidates=35, max_per_district=20
    )
    backfilled = rank_and_select_candidates([*fatih, *kadikoy[:10]], backfill_params)
    assert len(backfilled) == 35
    assert sum(1 for c in backfilled if c.district == "Fatih") == 25
    assert sum(1 for c in backfilled if c.district == "Kadıköy") == 10
    assert [c.id for c in backfilled if c.district == "Fatih"] == list(range(1, 26))
    assert [c.score for c in backfilled] == sorted((c.score for c in backfilled), reverse=True)

    # Single district only: still returns full top 60 without shrinking below max_candidates
    fatih_70 = [
        _make_record(
            i,
            name=f"Fatih Only {i}",
            address="Fatih",
            lat=41.0086,
            lon=28.9802,
            popularity_score=round(0.99 - i * 0.005, 4),
        )
        for i in range(1, 71)
    ]
    single_district = rank_and_select_candidates(fatih_70, params)
    assert len(single_district) == 60
    assert [c.id for c in single_district] == list(range(1, 61))


def test_rank_and_select_candidates_district_cap_respects_required_places() -> None:
    # FR-23: required places are never dropped by max_per_district and count toward their
    # district's cap so extra slots favor other districts.
    fatih = [
        _make_record(
            i,
            name=f"Fatih {i}",
            address="Fatih",
            lat=41.0086,
            lon=28.9802,
            popularity_score=round(0.95 - i * 0.05, 4),
        )
        for i in range(1, 6)
    ]
    beyoglu = [
        _make_record(
            10 + i,
            name=f"Beyoglu {i}",
            address="Beyoğlu",
            lat=41.0303,
            lon=28.9754,
            popularity_score=round(0.50 - i * 0.05, 4),
        )
        for i in range(1, 4)
    ]
    kadikoy = [
        _make_record(
            20 + i,
            name=f"Kadikoy {i}",
            address="Kadıköy",
            lat=40.9900,
            lon=29.0250,
            popularity_score=round(0.30 - i * 0.05, 4),
        )
        for i in range(1, 4)
    ]

    # 3 required in Fatih > max_per_district=2: all 3 required stay, remaining 2 go to Beyoğlu.
    params = CandidateQueryParams(
        interests=["museum"],
        constraints=RouteConstraints(required_place_ids=[1, 2, 3]),
        max_candidates=5,
        max_per_district=2,
    )
    selected = rank_and_select_candidates([*fatih, *beyoglu, *kadikoy], params)
    assert [c.id for c in selected] == [1, 2, 3, 11, 12]
    assert [c.is_required for c in selected[:3]] == [True, True, True]

    # 1 required in Fatih with max_per_district=2, max_candidates=5 -> 1 extra Fatih + 2 Beyoğlu
    # + 1 Kadıköy (total 5: 2 Fatih, 2 Beyoğlu, 1 Kadıköy).
    params_one_req = CandidateQueryParams(
        interests=["museum"],
        constraints=RouteConstraints(required_place_ids=[1]),
        max_candidates=5,
        max_per_district=2,
    )
    selected_one = rank_and_select_candidates([*fatih, *beyoglu, *kadikoy], params_one_req)
    assert [c.id for c in selected_one] == [1, 2, 11, 12, 21]

    # Required places saturate Fatih AND other districts have too few places -> overflow backfills.
    params_req_backfill = CandidateQueryParams(
        interests=["museum"],
        constraints=RouteConstraints(required_place_ids=[1, 2]),
        max_candidates=5,
        max_per_district=2,
    )
    selected_req_bf = rank_and_select_candidates([*fatih, beyoglu[0]], params_req_backfill)
    assert [c.id for c in selected_req_bf] == [1, 2, 3, 4, 11]

    # Exact slots == 0 boundary (len(required) == max_candidates) and max_per_district == 1.
    params_exact_req = CandidateQueryParams(
        interests=["museum"],
        constraints=RouteConstraints(required_place_ids=[1, 2]),
        max_candidates=2,
        max_per_district=1,
    )
    assert [c.id for c in rank_and_select_candidates([*fatih, *beyoglu], params_exact_req)] == [
        1,
        2,
    ]

    params_cap_one = CandidateQueryParams(
        interests=["museum"], max_candidates=3, max_per_district=1
    )
    assert [
        c.id for c in rank_and_select_candidates([*fatih, *beyoglu, *kadikoy], params_cap_one)
    ] == [1, 11, 21]


def test_select_candidates_and_for_route_require_user_id_and_read_eur_rate_dynamically(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("EUR_TRY_RATE", "44.25")
    get_settings.cache_clear()
    try:
        session = MagicMock()
        row_mapping = _make_record(
            10,
            name="Ayasofya",
            category_code="place_of_worship",
            extra_categories=["museum", "historic"],
            popularity_score=0.99,
            distance_meters=400.0,
        )
        session.execute.return_value.mappings.return_value.all.return_value = [row_mapping]

        params = CandidateQueryParams(
            interests=["museum"],
            accommodation_lon=28.98,
            accommodation_lat=41.01,
            max_candidates=60,
        )
        candidates = select_candidates(session, params)
        assert len(candidates) == 1
        assert isinstance(candidates[0], CandidatePlace)
        assert candidates[0].name == "Ayasofya"
        assert candidates[0].district == "Fatih"
        executed_sql_params = session.execute.call_args[0][1]
        assert executed_sql_params["eur_try_rate"] == "44.25"

        route_id = uuid.uuid4()
        owner_id = uuid.uuid4()

        # FR-15: user_id is a required keyword argument and cannot be omitted or None
        with pytest.raises(TypeError):
            select_candidates_for_route(session, route_id)  # type: ignore[call-arg]
        with pytest.raises(TypeError, match="user_id"):
            select_candidates_for_route(session, route_id, user_id=None)  # type: ignore[arg-type]

        route_row = {
            "visitor_type": "foreign",
            "acc_lon": 28.98,
            "acc_lat": 41.01,
            "constraints": {"removed_place_ids": [99]},
        }
        session.execute.side_effect = [
            MagicMock(
                mappings=MagicMock(return_value=MagicMock(first=MagicMock(return_value=route_row)))
            ),
            MagicMock(
                scalars=MagicMock(return_value=MagicMock(all=MagicMock(return_value=["museum"])))
            ),
            MagicMock(
                mappings=MagicMock(
                    return_value=MagicMock(all=MagicMock(return_value=[row_mapping]))
                )
            ),
        ]
        route_candidates = select_candidates_for_route(session, route_id, user_id=owner_id)
        assert len(route_candidates) == 1
        assert route_candidates[0].id == 10
        assert session.execute.call_args[0][1]["eur_try_rate"] == "44.25"

        session.execute.side_effect = [
            MagicMock(
                mappings=MagicMock(return_value=MagicMock(first=MagicMock(return_value=route_row)))
            ),
            MagicMock(scalars=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[])))),
        ]
        with pytest.raises(ValueError, match="no configured route_interests"):
            select_candidates_for_route(session, route_id, user_id=owner_id)

        session.execute.side_effect = [
            MagicMock(
                mappings=MagicMock(return_value=MagicMock(first=MagicMock(return_value=None)))
            ),
        ]
        with pytest.raises(ValueError, match="not found"):
            select_candidates_for_route(session, route_id, user_id=owner_id)
    finally:
        get_settings.cache_clear()
