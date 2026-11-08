"""Unit tests for candidate place selection and scoring (WBS-4.2, Issue #26, Q-38).

Covers:
- Schema validation for `RouteConstraints`, `CandidateQueryParams`, and `CandidatePlace`.
- District resolution (`resolve_district`) from OSM address tags, neighborhood aliases,
  and WGS84 coordinates across European, Anatolian, and Princes' Islands districts.
- Closed weekday resolution (`resolve_closed_weekdays`, Issue #26) strictly from real known
  opening hours (`'verified'` or `'osm'`), never from `'default'` or `'unknown'`.
- Prompt candidate dictionary conversion (`to_prompt_candidate_dict`, WBS-4.3 compatibility).
- Matching traveler interests against both `category_code` and `extra_categories` (Q-13).
- Applying `category_weights`, excluding `removed_place_ids`, prioritizing `required_place_ids`.
- Q-38: Excluding Princes' Islands (`Adalar`) places for mainland trips unless required.
- Excludes Princes' Islands (`Adalar`) places by default for mainland trips (`exclude_islands=True`,
  Q-38) and filters generic bunker ruins ("Korugan").
- Progressive radius expansion (`initial_radius_meters` -> `expanded_radius_meters` -> city-wide).
"""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any
from unittest.mock import MagicMock

import pytest
from pydantic import ValidationError

from app.schemas.candidate import (
    CandidatePlace,
    CandidateQueryParams,
    RouteConstraints,
)
from app.services.candidates import (
    compute_candidate_score,
    effective_category_weight,
    is_princes_island,
    rank_and_select_candidates,
    resolve_closed_weekdays,
    resolve_district,
    resolve_fee_try,
    select_candidates,
    select_candidates_for_route,
    to_prompt_candidate_dict,
)


def test_route_constraints_rejects_unknown_keys() -> None:
    c = RouteConstraints(
        category_weights={"museum": 0.0, "park": 1.5},
        max_walking_minutes=20,
        required_place_ids=[1, 2],
        removed_place_ids=[3],
    )
    assert c.category_weights["museum"] == 0.0
    assert c.required_place_ids == [1, 2]

    with pytest.raises(ValidationError):
        RouteConstraints.model_validate({"unknown_key": 123})


def test_candidate_query_params_validation() -> None:
    with pytest.raises(ValidationError, match="must be provided together"):
        CandidateQueryParams(interests=["museum"], accommodation_lon=28.98)

    with pytest.raises(ValidationError, match="min_candidates cannot exceed max_candidates"):
        CandidateQueryParams(interests=["museum"], min_candidates=50, max_candidates=40)

    with pytest.raises(ValidationError, match="expanded_radius_meters must be >="):
        CandidateQueryParams(
            interests=["museum"],
            initial_radius_meters=10000.0,
            expanded_radius_meters=5000.0,
        )


def test_resolve_district_from_address_and_coordinates() -> None:
    # Explicit district in address
    assert resolve_district("Soğukçeşme Sk, Fatih", 41.008, 28.980) == "Fatih"
    assert resolve_district("Bostan Mah., Beyoğlu", 41.038, 28.977) == "Beyoğlu"
    assert resolve_district("Yeşilpınar, Eyüp", 41.070, 28.921) == "Eyüpsultan"

    # Arnavutköy neighborhood in Beşiktaş vs northern Arnavutköy district
    assert resolve_district("Arnavutköy, İstanbul", 41.068, 29.043) == "Beşiktaş"
    assert resolve_district("Arnavutköy Merkez", 41.185, 28.740) == "Arnavutköy"

    # Neighborhood alias in address
    assert resolve_district("Bankalar Caddesi 11, Karaköy", 41.0238, 28.9736) == "Beyoğlu"
    assert resolve_district("Divanyolu, Sultanahmet", 41.0085, 28.9768) == "Fatih"
    assert resolve_district("Caferağa, Moda", 40.9850, 29.0250) == "Kadıköy"

    # Coordinate-only fallback (when address is None or lacks district/neighborhood)
    assert resolve_district(None, 41.0086, 28.9802) == "Fatih"  # Ayasofya
    assert resolve_district("İstiklal Caddesi 160", 41.0303, 28.9754) == "Beyoğlu"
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
    assert is_princes_island(40.8542, 29.1186) is True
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
    params = CandidateQueryParams(interests=["palace"], min_candidates=1, max_candidates=10)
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
        [rec_default], CandidateQueryParams(interests=["park"], min_candidates=1)
    )[0]
    assert cand_default.closed_weekdays == []
    assert "closed_weekdays" not in to_prompt_candidate_dict(cand_default)


def test_compute_candidate_score() -> None:
    assert compute_candidate_score(0.8, distance_meters=None, category_weight=1.0) == 0.8
    assert compute_candidate_score(0.8, distance_meters=None, category_weight=1.5) == 1.2
    assert compute_candidate_score(0.8, distance_meters=None, category_weight=0.0) == 0.0

    near = compute_candidate_score(0.8, distance_meters=500.0, category_weight=1.0)
    far = compute_candidate_score(0.8, distance_meters=12000.0, category_weight=1.0)
    assert near > far


def test_effective_category_weight_matches_main_and_extra_categories() -> None:
    assert effective_category_weight("museum", [], ["museum"], {}) == 1.0
    assert effective_category_weight("palace", ["museum"], ["museum"], {}) == 1.0
    # FR-22: if extra category matches chosen interest with weight > 0, place qualifies
    # even if main category weight is 0.0
    assert effective_category_weight("museum", ["historic"], ["historic"], {"museum": 0.0}) == 1.0
    assert effective_category_weight("palace", ["museum"], ["museum"], {"museum": 0.0}) == 0.0
    assert effective_category_weight("park", [], ["museum"], {}) == 0.0


def test_resolve_fee_try_matches_schema_rules() -> None:
    rate = Decimal("55.67")
    fees = [
        {"visitor_type": "foreign", "amount": Decimal("50.00"), "currency": "EUR"},
        {"visitor_type": "standard", "amount": Decimal("600.00"), "currency": "TRY"},
    ]
    assert resolve_fee_try(
        fees, visitor_type="foreign", default_fee_try=None, eur_try_rate=rate
    ) == Decimal("2783.50")

    assert resolve_fee_try(
        fees, visitor_type="citizen", default_fee_try=None, eur_try_rate=rate
    ) == Decimal("600.00")

    assert resolve_fee_try(
        [], visitor_type="foreign", default_fee_try=Decimal("0.00"), eur_try_rate=rate
    ) == Decimal("0.00")
    assert (
        resolve_fee_try([], visitor_type="foreign", default_fee_try=None, eur_try_rate=rate) is None
    )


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
    open_weekdays: list[int] | None = None,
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
        "estimated_fee_try": Decimal("0.00"),
        "fee_status": "default",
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
        min_candidates=1,
        max_candidates=10,
        expand_radius_if_needed=False,
    )

    result = rank_and_select_candidates(records, params)
    assert [c.name for c in result] == ["Required Park", "Topkapı Sarayı"]
    assert result[0].is_required is True
    assert result[1].is_required is False

    # FR-23: Every active required place is included even beyond max_candidates
    params_strict_cap = CandidateQueryParams(
        interests=["museum"],
        constraints=RouteConstraints(required_place_ids=[1, 3]),
        min_candidates=1,
        max_candidates=1,
    )
    res_strict = rank_and_select_candidates(records, params_strict_cap)
    assert [c.id for c in res_strict] == [1, 3]


def test_rank_and_select_candidates_excludes_islands_and_korugan() -> None:
    records = [
        # Mainland historic landmark with Wikidata
        _make_record(
            1,
            name="Galata Kulesi",
            category_code="historic",
            wikidata_id="Q189456",
            popularity_score=0.90,
            lat=41.0256,
            lon=28.9742,
        ),
        # Generic "Korugan" bunker ruin without Wikidata -> excluded
        _make_record(
            2,
            name="Korugan",
            category_code="historic",
            wikidata_id=None,
            popularity_score=0.14,
        ),
        # Historic place without Wikidata
        _make_record(
            3,
            name="Minor Ruin",
            category_code="historic",
            wikidata_id=None,
            popularity_score=0.20,
        ),
        # Princes' Islands place (Büyükada) -> excluded when accommodation is on mainland (Q-38)
        _make_record(
            4,
            name="Aya Yorgi Kilisesi",
            category_code="historic",
            wikidata_id="Q4800",
            popularity_score=0.85,
            lat=40.8542,
            lon=29.1186,
        ),
    ]

    params = CandidateQueryParams(
        interests=["historic"],
        accommodation_lon=28.98,
        accommodation_lat=41.01,
        min_candidates=1,
        max_candidates=10,
    )
    result = rank_and_select_candidates(records, params)
    assert [c.name for c in result] == ["Galata Kulesi", "Minor Ruin"]
    assert result[0].district == "Beyoğlu"
    assert result[1].score > 0.10

    # When accommodation is on the islands, island places are included
    island_params = params.model_copy(
        update={"accommodation_lon": 29.12, "accommodation_lat": 40.86}
    )
    island_result = rank_and_select_candidates(records, island_params)
    assert "Aya Yorgi Kilisesi" in [c.name for c in island_result]


def test_rank_and_select_candidates_progressive_radius_expansion_for_30_to_60_target() -> None:
    records = [
        *[
            _make_record(i, popularity_score=0.9 - i * 0.01, distance_meters=2000.0)
            for i in range(1, 16)
        ],
        *[
            _make_record(i, popularity_score=0.8 - (i - 15) * 0.01, distance_meters=10000.0)
            for i in range(16, 31)
        ],
        *[
            _make_record(i, popularity_score=0.7 - (i - 30) * 0.01, distance_meters=20000.0)
            for i in range(31, 46)
        ],
    ]

    params = CandidateQueryParams(
        interests=["museum"],
        accommodation_lon=28.98,
        accommodation_lat=41.01,
        min_candidates=30,
        max_candidates=60,
        initial_radius_meters=5000.0,
        expanded_radius_meters=15000.0,
        expand_radius_if_needed=True,
    )
    result = rank_and_select_candidates(records, params)
    assert len(result) == 30
    assert all((c.distance_meters or 0) <= 15000.0 for c in result)

    params_wide = params.model_copy(update={"min_candidates": 35})
    result_wide = rank_and_select_candidates(records, params_wide)
    assert len(result_wide) == 45


def test_effective_category_weight_allows_extra_category_when_main_is_zero() -> None:
    # FR-22: A place with main category weight 0 still qualifies if an extra category
    # matches an interest with weight > 0
    w = effective_category_weight(
        "palace",
        extra_categories=["museum"],
        interests=["museum"],
        category_weights={"palace": 0.0, "museum": 1.2},
    )
    assert w == 1.2


def test_ranking_equal_distance_ranks_more_popular_first() -> None:
    # FR-22: at equal distance, the more popular place ranks higher
    r1 = _make_record(1, name="Popular", popularity_score=0.90, distance_meters=2000.0)
    r2 = _make_record(2, name="Less Popular", popularity_score=0.50, distance_meters=2000.0)
    params = CandidateQueryParams(
        interests=["museum"],
        accommodation_lon=28.98,
        accommodation_lat=41.01,
        min_candidates=2,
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
        min_candidates=2,
        expand_radius_if_needed=True,
    )
    selected = rank_and_select_candidates([r_far, r_close], params)
    assert [c.id for c in selected] == [1, 2]


def test_ranking_fewer_than_30_qualifying_uses_all_of_them() -> None:
    # FR-22: when fewer than 30 places qualify, all of them shall be used
    records = [
        _make_record(i, name=f"Place {i}", popularity_score=0.50)
        for i in range(1, 15)
    ]
    params = CandidateQueryParams(
        interests=["museum"],
        min_candidates=30,
        max_candidates=60,
    )
    selected = rank_and_select_candidates(records, params)
    assert len(selected) == 14


def test_select_candidates_and_for_route_with_mock_session() -> None:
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
        min_candidates=1,
        max_candidates=60,
    )
    candidates = select_candidates(session, params)
    assert len(candidates) == 1
    assert isinstance(candidates[0], CandidatePlace)
    assert candidates[0].name == "Ayasofya"
    assert candidates[0].district == "Fatih"

    route_id = uuid.uuid4()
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
            mappings=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[row_mapping])))
        ),
    ]
    route_candidates = select_candidates_for_route(session, route_id, min_candidates=1)
    assert len(route_candidates) == 1
    assert route_candidates[0].id == 10

    session.execute.side_effect = [
        MagicMock(
            mappings=MagicMock(return_value=MagicMock(first=MagicMock(return_value=route_row)))
        ),
        MagicMock(scalars=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[])))),
    ]
    with pytest.raises(ValueError, match="no configured route_interests"):
        select_candidates_for_route(session, route_id)

    session.execute.side_effect = [
        MagicMock(mappings=MagicMock(return_value=MagicMock(first=MagicMock(return_value=None)))),
    ]
    with pytest.raises(ValueError, match="not found"):
        select_candidates_for_route(session, route_id)
