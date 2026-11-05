"""Candidate place selection and scoring service.

Implements T-04 (WBS-4.2) and DatabaseSchema.md §3.7(b)-(c):
- Selects 30-60 active places matching the traveler's chosen interests across both
  `places.category_code` and `place_extra_categories.category_code` (Q-13).
- Filters by proximity to `accommodation_location` via PostGIS (`ST_DWithin` / `ST_Distance`),
  with progressive radius expansion (5 km -> 15 km -> city-wide) when needed to reach 30 candidates.
- Respects `routes.constraints` (`removed_place_ids`, `required_place_ids`, `category_weights`).
- Resolves entry fees in Turkish Lira (`TRY`) for the traveler's `visitor_type` with fallback to
  `'standard'` and `categories.default_fee_try`, converting `EUR` at `eur_try_rate`.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Mapping, Sequence
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas.candidate import (
    DEFAULT_EUR_TRY_RATE,
    DEFAULT_EXPANDED_RADIUS_METERS,
    DEFAULT_INITIAL_RADIUS_METERS,
    DEFAULT_MAX_CANDIDATES,
    DEFAULT_MIN_CANDIDATES,
    CandidatePlace,
    CandidateQueryParams,
    RouteConstraints,
)

CANDIDATE_QUERY_SQL = """
SELECT
  p.id,
  p.name,
  p.name_en,
  p.description,
  p.category_code,
  COALESCE(
    ARRAY(
      SELECT e.category_code
      FROM place_extra_categories e
      WHERE e.place_id = p.id
      ORDER BY e.category_code
    ),
    ARRAY[]::text[]
  ) AS extra_categories,
  ST_Y(p.location::geometry) AS lat,
  ST_X(p.location::geometry) AS lon,
  COALESCE(p.visit_minutes, c.default_visit_minutes) AS visit_minutes,
  COALESCE(
    (SELECT round(f.amount * CASE f.currency WHEN 'EUR' THEN CAST(:eur_try_rate AS numeric)
                                  ELSE 1 END, 2)
     FROM place_fees f
     WHERE f.place_id = p.id AND f.visitor_type IN (:visitor_type, 'standard')
     ORDER BY f.visitor_type = 'standard'
     LIMIT 1),
    c.default_fee_try
  ) AS estimated_fee_try,
  p.fee_status,
  p.hours_status,
  p.opening_hours_raw,
  p.popularity_score,
  CASE
    WHEN CAST(:acc_lon AS double precision) IS NOT NULL
     AND CAST(:acc_lat AS double precision) IS NOT NULL THEN
      ST_Distance(
        p.location,
        ST_SetSRID(
          ST_MakePoint(CAST(:acc_lon AS double precision), CAST(:acc_lat AS double precision)),
          4326
        )::geography
      )
    ELSE NULL
  END AS distance_meters,
  p.is_active
FROM places p
JOIN categories c ON c.code = p.category_code
WHERE p.is_active = TRUE
  AND NOT (CAST(:removed_ids_json AS jsonb) @> to_jsonb(p.id))
  AND (
    (CAST(:required_ids_json AS jsonb) @> to_jsonb(p.id))
    OR p.category_code = ANY(CAST(:interests AS text[]))
    OR EXISTS (
      SELECT 1
      FROM place_extra_categories e
      WHERE e.place_id = p.id
        AND e.category_code = ANY(CAST(:interests AS text[]))
    )
  )
  AND (
    CAST(:enforce_strict_radius AS boolean) = FALSE
    OR CAST(:acc_lon AS double precision) IS NULL
    OR (CAST(:required_ids_json AS jsonb) @> to_jsonb(p.id))
    OR ST_DWithin(
      p.location,
      ST_SetSRID(
        ST_MakePoint(CAST(:acc_lon AS double precision), CAST(:acc_lat AS double precision)),
        4326
      )::geography,
      CAST(:initial_radius_meters AS double precision)
    )
  )
ORDER BY p.popularity_score DESC, p.id ASC
"""

ROUTE_METADATA_SQL = """
SELECT
  r.visitor_type,
  ST_X(r.accommodation_location::geometry) AS acc_lon,
  ST_Y(r.accommodation_location::geometry) AS acc_lat,
  r.constraints
FROM routes r
WHERE r.id = :route_id
"""

ROUTE_INTERESTS_SQL = """
SELECT category_code
FROM route_interests
WHERE route_id = :route_id
ORDER BY category_code
"""


def compute_candidate_score(
    popularity_score: float,
    *,
    distance_meters: float | None = None,
    category_weight: float = 1.0,
    reference_radius_meters: float = DEFAULT_EXPANDED_RADIUS_METERS,
) -> float:
    """Compute composite ranking score for a candidate place (Implements T-04, WBS-4.2)."""
    if category_weight <= 0.0:
        return 0.0

    pop = min(max(float(popularity_score), 0.0), 1.0)
    if distance_meters is not None and reference_radius_meters > 0.0:
        proximity = max(0.0, 1.0 - (float(distance_meters) / float(reference_radius_meters)))
        base = (0.85 * pop) + (0.15 * proximity)
    else:
        base = pop

    return round(base * float(category_weight), 4)


def effective_category_weight(
    category_code: str,
    extra_categories: Sequence[str],
    interests: Sequence[str],
    category_weights: Mapping[str, float],
) -> float:
    """Compute effective category multiplier for a place (DatabaseSchema.md §3.1 Q-13 & §3.3)."""
    # If the place's main category is explicitly suppressed (e.g. {"museum": 0}), exclude it
    if category_code in category_weights and float(category_weights[category_code]) <= 0.0:
        return 0.0

    interest_set = set(interests)
    place_categories = [category_code, *extra_categories]
    matching_weights = [
        float(category_weights.get(cat, 1.0))
        for cat in place_categories
        if cat in interest_set and float(category_weights.get(cat, 1.0)) > 0.0
    ]

    if not matching_weights:
        return 0.0
    return max(matching_weights)


def resolve_fee_try(
    fees: Sequence[Mapping[str, Any]],
    *,
    visitor_type: str,
    default_fee_try: Decimal | None,
    eur_try_rate: Decimal = DEFAULT_EUR_TRY_RATE,
) -> Decimal | None:
    """Resolve place entry fee in TRY for `visitor_type` (DatabaseSchema.md §3.1 & §3.7b)."""
    chosen: Mapping[str, Any] | None = None
    for row in fees:
        if row.get("visitor_type") == visitor_type:
            chosen = row
            break
    if chosen is None:
        for row in fees:
            if row.get("visitor_type") == "standard":
                chosen = row
                break

    if chosen is not None:
        amount = Decimal(str(chosen["amount"]))
        currency = str(chosen.get("currency", "TRY")).upper()
        if currency == "EUR":
            amount = amount * Decimal(str(eur_try_rate))
        return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    if default_fee_try is not None:
        return Decimal(str(default_fee_try)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return None


def _to_candidate_place(
    record: Mapping[str, Any],
    *,
    score: float,
    is_required: bool,
) -> CandidatePlace:
    fee_raw = record.get("estimated_fee_try")
    fee_dec = (
        Decimal(str(fee_raw)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if fee_raw is not None
        else None
    )
    dist_raw = record.get("distance_meters")
    dist_float = round(float(dist_raw), 2) if dist_raw is not None else None

    return CandidatePlace(
        id=int(record["id"]),
        name=str(record["name"]),
        name_en=record.get("name_en"),
        description=record.get("description"),
        category_code=str(record["category_code"]),
        extra_categories=list(record.get("extra_categories") or []),
        lat=float(record["lat"]),
        lon=float(record["lon"]),
        visit_minutes=int(record["visit_minutes"]),
        estimated_fee_try=fee_dec,
        fee_status=record.get("fee_status") or "unknown",
        hours_status=record.get("hours_status") or "unknown",
        opening_hours_raw=record.get("opening_hours_raw"),
        popularity_score=float(record["popularity_score"]),
        distance_meters=dist_float,
        is_required=is_required,
        score=score,
    )


def rank_and_select_candidates(
    records: Sequence[Mapping[str, Any]],
    params: CandidateQueryParams,
) -> list[CandidatePlace]:
    """Filter, score, and select 30-60 candidate places (Implements T-04, WBS-4.2)."""
    removed_ids = set(params.constraints.removed_place_ids)
    required_ids = set(params.constraints.required_place_ids) - removed_ids

    required_candidates: list[CandidatePlace] = []
    tier_initial: list[CandidatePlace] = []
    tier_expanded: list[CandidatePlace] = []
    tier_citywide: list[CandidatePlace] = []

    has_accommodation = (
        params.accommodation_lon is not None and params.accommodation_lat is not None
    )

    for rec in records:
        if not rec.get("is_active", True):
            continue
        place_id = int(rec["id"])
        if place_id in removed_ids:
            continue

        dist = rec.get("distance_meters")
        dist_val = float(dist) if dist is not None else None

        if place_id in required_ids:
            req_score = compute_candidate_score(
                float(rec["popularity_score"]),
                distance_meters=dist_val,
                category_weight=1.0,
                reference_radius_meters=params.expanded_radius_meters,
            )
            required_candidates.append(_to_candidate_place(rec, score=req_score, is_required=True))
            continue

        weight = effective_category_weight(
            str(rec["category_code"]),
            rec.get("extra_categories") or [],
            params.interests,
            params.constraints.category_weights,
        )
        if weight <= 0.0:
            continue

        score = compute_candidate_score(
            float(rec["popularity_score"]),
            distance_meters=dist_val if has_accommodation else None,
            category_weight=weight,
            reference_radius_meters=params.expanded_radius_meters,
        )
        candidate = _to_candidate_place(rec, score=score, is_required=False)

        if not has_accommodation or dist_val is None or dist_val <= params.initial_radius_meters:
            tier_initial.append(candidate)
        elif dist_val <= params.expanded_radius_meters:
            tier_expanded.append(candidate)
        else:
            tier_citywide.append(candidate)

    sort_key = lambda c: (-c.score, -c.popularity_score, c.id)  # noqa: E731
    required_candidates.sort(key=sort_key)
    tier_initial.sort(key=sort_key)
    tier_expanded.sort(key=sort_key)
    tier_citywide.sort(key=sort_key)

    selected: list[CandidatePlace] = [*required_candidates, *tier_initial]

    if params.expand_radius_if_needed and len(selected) < params.min_candidates:
        selected.extend(tier_expanded)
    if params.expand_radius_if_needed and len(selected) < params.min_candidates:
        selected.extend(tier_citywide)

    return selected[: params.max_candidates]


def select_candidates(
    session: Session,
    params: CandidateQueryParams,
) -> list[CandidatePlace]:
    """Query PostgreSQL/PostGIS and return ranked candidate places (Implements T-04, WBS-4.2)."""
    sql_params = {
        "interests": list(params.interests),
        "visitor_type": params.visitor_type,
        "acc_lon": params.accommodation_lon,
        "acc_lat": params.accommodation_lat,
        "removed_ids_json": json.dumps(list(params.constraints.removed_place_ids)),
        "required_ids_json": json.dumps(list(params.constraints.required_place_ids)),
        "enforce_strict_radius": not params.expand_radius_if_needed,
        "initial_radius_meters": float(params.initial_radius_meters),
        "eur_try_rate": str(params.eur_try_rate),
    }
    rows = session.execute(text(CANDIDATE_QUERY_SQL), sql_params).mappings().all()
    return rank_and_select_candidates(rows, params)


def select_candidates_for_route(
    session: Session,
    route_id: uuid.UUID,
    *,
    min_candidates: int = DEFAULT_MIN_CANDIDATES,
    max_candidates: int = DEFAULT_MAX_CANDIDATES,
    initial_radius_meters: float = DEFAULT_INITIAL_RADIUS_METERS,
    expanded_radius_meters: float = DEFAULT_EXPANDED_RADIUS_METERS,
    expand_radius_if_needed: bool = True,
    eur_try_rate: Decimal = DEFAULT_EUR_TRY_RATE,
) -> list[CandidatePlace]:
    """Select candidate places for a stored route ID (DatabaseSchema.md §3.7c, WBS-4.2)."""
    route_row = session.execute(text(ROUTE_METADATA_SQL), {"route_id": route_id}).mappings().first()
    if route_row is None:
        raise ValueError(f"Route {route_id} not found")

    interests = list(
        session.execute(text(ROUTE_INTERESTS_SQL), {"route_id": route_id}).scalars().all()
    )
    if not interests:
        raise ValueError(f"Route {route_id} has no configured route_interests")

    raw_constraints = route_row.get("constraints") or {}
    constraints = RouteConstraints.model_validate(raw_constraints)

    params = CandidateQueryParams(
        interests=interests,
        visitor_type=route_row["visitor_type"],
        accommodation_lon=route_row["acc_lon"],
        accommodation_lat=route_row["acc_lat"],
        constraints=constraints,
        min_candidates=min_candidates,
        max_candidates=max_candidates,
        initial_radius_meters=initial_radius_meters,
        expanded_radius_meters=expanded_radius_meters,
        expand_radius_if_needed=expand_radius_if_needed,
        eur_try_rate=eur_try_rate,
    )
    return select_candidates(session, params)
