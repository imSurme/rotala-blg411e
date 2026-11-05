"""Unit tests for candidate place selection and scoring (WBS-4.2).

Covers:
- Schema validation for `RouteConstraints`, `CandidateQueryParams`, and `CandidatePlace`.
- Matching traveler interests against both `category_code` and `extra_categories` (Q-13).
- Applying `category_weights` (e.g. `{"museum": 0}` excludes non-required museums).
- Excluding `removed_place_ids` and prioritizing `required_place_ids`.
- Resolving fees in TRY for `visitor_type` with `'standard'` and `default_fee_try` fallback,
  including EUR conversion (`DatabaseSchema.md` §3.7b).
- Composite scoring from `popularity_score`, proximity to accommodation, and category weights.
- Progressive radius expansion (`initial_radius_meters` -> `expanded_radius_meters` -> city-wide)
  when fewer than `min_candidates` (30) places lie within the initial radius.
- Database query execution via mocked SQLAlchemy `Session` (`select_candidates` and
  `select_candidates_for_route`).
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
    rank_and_select_candidates,
    resolve_fee_try,
    select_candidates,
    select_candidates_for_route,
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
    # Missing one accommodation coordinate must fail
    with pytest.raises(ValidationError, match="must be provided together"):
        CandidateQueryParams(interests=["museum"], accommodation_lon=28.98)

    # min_candidates > max_candidates must fail
    with pytest.raises(ValidationError, match="min_candidates cannot exceed max_candidates"):
        CandidateQueryParams(interests=["museum"], min_candidates=50, max_candidates=40)

    # expanded_radius_meters < initial_radius_meters must fail
    with pytest.raises(ValidationError, match="expanded_radius_meters must be >="):
        CandidateQueryParams(
            interests=["museum"],
            initial_radius_meters=10000.0,
            expanded_radius_meters=5000.0,
        )


def test_compute_candidate_score() -> None:
    # Without accommodation distance: score = popularity_score * category_weight
    assert compute_candidate_score(0.8, distance_meters=None, category_weight=1.0) == 0.8
    assert compute_candidate_score(0.8, distance_meters=None, category_weight=1.5) == 1.2
    assert compute_candidate_score(0.8, distance_meters=None, category_weight=0.0) == 0.0

    # With accommodation distance: closer place scores higher than distant place of same popularity
    near = compute_candidate_score(0.8, distance_meters=500.0, category_weight=1.0)
    far = compute_candidate_score(0.8, distance_meters=12000.0, category_weight=1.0)
    assert near > far


def test_effective_category_weight_matches_main_and_extra_categories() -> None:
    # Direct match on main category
    assert effective_category_weight("museum", [], ["museum"], {}) == 1.0

    # Match via extra_categories (Topkapı: main=palace, extra=[museum], interest=[museum])
    assert effective_category_weight("palace", ["museum"], ["museum"], {}) == 1.0

    # Explicitly zeroed main category ("no more museums": {"museum": 0}) excludes the place
    assert effective_category_weight("museum", ["historic"], ["historic"], {"museum": 0.0}) == 0.0

    # Extra category with zero weight does not match
    assert effective_category_weight("palace", ["museum"], ["museum"], {"museum": 0.0}) == 0.0

    # No interest overlap -> 0.0
    assert effective_category_weight("park", [], ["museum"], {}) == 0.0


def test_resolve_fee_try_matches_schema_rules() -> None:
    rate = Decimal("55.67")
    fees = [
        {"visitor_type": "foreign", "amount": Decimal("50.00"), "currency": "EUR"},
        {"visitor_type": "standard", "amount": Decimal("600.00"), "currency": "TRY"},
    ]
    # Exact visitor_type ('foreign') in EUR -> converted with eur_try_rate
    assert resolve_fee_try(
        fees, visitor_type="foreign", default_fee_try=None, eur_try_rate=rate
    ) == Decimal("2783.50")

    # 'citizen' not present -> falls back to 'standard' row in TRY
    assert resolve_fee_try(
        fees, visitor_type="citizen", default_fee_try=None, eur_try_rate=rate
    ) == Decimal("600.00")

    # No matching row -> falls back to category default_fee_try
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
    is_active: bool = True,
) -> dict[str, Any]:
    return {
        "id": place_id,
        "name": name or f"Place {place_id}",
        "name_en": f"Place {place_id} EN",
        "description": "Historic landmark",
        "category_code": category_code,
        "extra_categories": extra_categories or [],
        "lat": 41.01,
        "lon": 28.98,
        "visit_minutes": 60,
        "estimated_fee_try": Decimal("0.00"),
        "fee_status": "default",
        "hours_status": "default",
        "opening_hours_raw": "Mo-Su 09:00-17:00",
        "popularity_score": popularity_score,
        "distance_meters": distance_meters,
        "is_active": is_active,
    }


def test_rank_and_select_candidates_handles_required_removed_and_extra_categories() -> None:
    records = [
        # Topkapı: main=palace, extra=museum -> matches 'museum' interest
        _make_record(
            1,
            name="Topkapı Sarayı",
            category_code="palace",
            extra_categories=["museum"],
            popularity_score=0.98,
            distance_meters=800.0,
        ),
        # Removed museum -> excluded even though high popularity
        _make_record(
            2,
            name="Removed Museum",
            category_code="museum",
            popularity_score=0.95,
            distance_meters=500.0,
        ),
        # Required park -> included first even though 'park' is not in interests and 12 km away
        _make_record(
            3,
            name="Required Park",
            category_code="park",
            popularity_score=0.60,
            distance_meters=12000.0,
        ),
        # Inactive museum -> excluded
        _make_record(
            4,
            name="Inactive Museum",
            category_code="museum",
            popularity_score=0.99,
            is_active=False,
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


def test_rank_and_select_candidates_progressive_radius_expansion_for_30_to_60_target() -> None:
    # 15 places within 5 km, 15 places between 5 km and 15 km, 15 places > 15 km (total 45)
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

    # With expand_radius_if_needed=True and min_candidates=30, expands to 15 km to reach 30 places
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

    # If min_candidates=35, expands to city-wide tier to include all 45 places
    params_wide = params.model_copy(update={"min_candidates": 35})
    result_wide = rank_and_select_candidates(records, params_wide)
    assert len(result_wide) == 45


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

    # Test select_candidates_for_route when route exists vs missing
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

    # Route with no route_interests raises ValueError
    session.execute.side_effect = [
        MagicMock(
            mappings=MagicMock(return_value=MagicMock(first=MagicMock(return_value=route_row)))
        ),
        MagicMock(scalars=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[])))),
    ]
    with pytest.raises(ValueError, match="no configured route_interests"):
        select_candidates_for_route(session, route_id)

    # Missing route raises ValueError
    session.execute.side_effect = [
        MagicMock(mappings=MagicMock(return_value=MagicMock(first=MagicMock(return_value=None)))),
    ]
    with pytest.raises(ValueError, match="not found"):
        select_candidates_for_route(session, route_id)
