"""Candidate place selection and scoring subsystem.

Implements T-04 (WBS-4.2, FR-04, FR-15, FR-22, FR-23, FR-24, FR-35, BR-01, BR-06, NFR-28),
Issue #26, Q-38, Q-59, and DatabaseSchema.md §3.3, §3.7(b)-(c), §4.2:
- Selects up to 60 active places (all of them when fewer than 30 qualify) matching the traveler's
  chosen interests with a weight above zero across `places.category_code` and
  `place_extra_categories.category_code` (Q-13, FR-22).
- Ranks all qualifying places city-wide by the FR-22 score (popularity, closeness to
  `accommodation_location` via PostGIS `ST_Distance`, and `category_weights`), applies a two-pass
  per-district soft cap (`max_per_district`, default 20) so one dense district (e.g. Fatih) does
  not crowd out other districts, and backfills remaining slots up to `max_candidates` (60) in
  score order without radius tier cutoffs.
- Resolves `district` (from OSM address segments scanned from the end with word boundaries, or
  WGS84 coordinates across Istanbul's 39 districts) so the LLM can disambiguate identically named
  places and group nearby stops on the same day (WBS-4.3, FR-24).
- Computes `closed_weekdays` from `place_opening_hours` strictly for places with known real hours
  (`hours_status` in `'verified'`, `'osm'`), never from category defaults (`'default'`, `'unknown'`,
  Issue #26, BR-02, BR-03).
- Excludes Princes' Islands (`Adalar`) places for mainland trips unless the accommodation is on
  the islands or the place is explicitly required (`exclude_islands=True`, Q-38, FR-22, FR-23),
  and filters generic bunker ruins ("Korugan").
- Preserves every active `required_place_ids` entry (including outside interests and beyond 60)
  and never returns `removed_place_ids` (FR-23, BR-06).
- Enforces mandatory `user_id` route ownership on route queries (FR-15, DatabaseSchema.md §4.2),
  converts EUR fees to TRY in SQL using `Settings.eur_try_rate` read at call time (BR-01, NFR-28),
  resolves `places.fee_status = 'default'` to `COALESCE(categories.default_fee_try, 0.00)` for
  gateless open-air monuments (CR-14, #195), and suppresses `categories.default_fee_try` when
  `places.fee_status = 'unknown'` and no matching `place_fees` row exists (FR-04, FR-35, Q-59).
"""

from __future__ import annotations

import json
import math
import re
import uuid
from collections.abc import Mapping, Sequence
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.text import fold, joined
from app.schemas.candidate import (
    DEFAULT_MAX_CANDIDATES,
    DEFAULT_REFERENCE_RADIUS_METERS,
    WEEKDAY_NAMES,
    CandidatePlace,
    CandidateQueryParams,
    RouteConstraints,
    WeekdayName,
)

ISTANBUL_DISTRICTS: tuple[str, ...] = (
    "Adalar",
    "Arnavutköy",
    "Ataşehir",
    "Avcılar",
    "Bağcılar",
    "Bahçelievler",
    "Bakırköy",
    "Başakşehir",
    "Bayrampaşa",
    "Beşiktaş",
    "Beykoz",
    "Beylikdüzü",
    "Beyoğlu",
    "Büyükçekmece",
    "Çatalca",
    "Çekmeköy",
    "Esenler",
    "Esenyurt",
    "Eyüpsultan",
    "Fatih",
    "Gaziosmanpaşa",
    "Güngören",
    "Kadıköy",
    "Kağıthane",
    "Kartal",
    "Küçükçekmece",
    "Maltepe",
    "Pendik",
    "Sancaktepe",
    "Sarıyer",
    "Silivri",
    "Sultanbeyli",
    "Sultangazi",
    "Şile",
    "Şişli",
    "Tuzla",
    "Ümraniye",
    "Üsküdar",
    "Zeytinburnu",
)

_NEIGHBORHOOD_TO_DISTRICT: tuple[tuple[str, str], ...] = (
    ("sultanahmet", "Fatih"),
    ("eminönü", "Fatih"),
    ("sirkeci", "Fatih"),
    ("cankurtaran", "Fatih"),
    ("alemdar", "Fatih"),
    ("balat", "Fatih"),
    ("fener", "Fatih"),
    ("ayvansaray", "Fatih"),
    ("aksaray", "Fatih"),
    ("laleli", "Fatih"),
    ("beyazıt", "Fatih"),
    ("süleymaniye", "Fatih"),
    ("samatya", "Fatih"),
    ("yedikule", "Fatih"),
    ("kumkapı", "Fatih"),
    ("vefa", "Fatih"),
    ("zeyrek", "Fatih"),
    ("karaköy", "Beyoğlu"),
    ("galata", "Beyoğlu"),
    ("taksim", "Beyoğlu"),
    ("cihangir", "Beyoğlu"),
    ("kabataş", "Beyoğlu"),
    ("tophane", "Beyoğlu"),
    ("kasımpaşa", "Beyoğlu"),
    ("hasköy", "Beyoğlu"),
    ("sütlüce", "Beyoğlu"),
    ("dolapdere", "Beyoğlu"),
    ("ortaköy", "Beşiktaş"),
    ("bebek", "Beşiktaş"),
    ("dolmabahçe", "Beşiktaş"),
    ("kuruçeşme", "Beşiktaş"),
    ("etiler", "Beşiktaş"),
    ("levent", "Beşiktaş"),
    ("nişantaşı", "Şişli"),
    ("teşvikiye", "Şişli"),
    ("harbiye", "Şişli"),
    ("mecidiyeköy", "Şişli"),
    ("bomonti", "Şişli"),
    ("moda", "Kadıköy"),
    ("fenerbahçe", "Kadıköy"),
    ("feneryolu", "Kadıköy"),
    ("caddebostan", "Kadıköy"),
    ("bostancı", "Kadıköy"),
    ("göztepe", "Kadıköy"),
    ("suadiye", "Kadıköy"),
    ("kozyatağı", "Kadıköy"),
    ("caferağa", "Kadıköy"),
    ("osmanağa", "Kadıköy"),
    ("kuzguncuk", "Üsküdar"),
    ("çengelköy", "Üsküdar"),
    ("beylerbeyi", "Üsküdar"),
    ("kandilli", "Üsküdar"),
    ("çamlıca", "Üsküdar"),
    ("salacak", "Üsküdar"),
    ("altunizade", "Üsküdar"),
    ("acıbadem", "Üsküdar"),
    ("emirgan", "Sarıyer"),
    ("istinye", "Sarıyer"),
    ("tarabya", "Sarıyer"),
    ("yeniköy", "Sarıyer"),
    ("rumelihisarı", "Sarıyer"),
    ("kilyos", "Sarıyer"),
    ("bahçeköy", "Sarıyer"),
    ("büyükdere", "Sarıyer"),
    ("anadoluhisarı", "Beykoz"),
    ("kanlıca", "Beykoz"),
    ("polonezköy", "Beykoz"),
    ("çubuklu", "Beykoz"),
    ("paşabahçe", "Beykoz"),
    ("büyükada", "Adalar"),
    ("heybeliada", "Adalar"),
    ("burgazada", "Adalar"),
    ("kınalıada", "Adalar"),
    ("sedefadası", "Adalar"),
    ("yeşilköy", "Bakırköy"),
    ("florya", "Bakırköy"),
    ("ataköy", "Bakırköy"),
    ("göktürk", "Eyüpsultan"),
    ("kemerburgaz", "Eyüpsultan"),
)

# Neighborhoods whose name means a landmark first: who searches for one of them wants the mosque or
# the palace, not the district around it.
_LANDMARK_NEIGHBORHOODS = frozenset({"süleymaniye", "dolmabahçe"})
_AREA_DISTRICTS: dict[str, str] = {
    **{
        joined(fold(n)): d for n, d in _NEIGHBORHOOD_TO_DISTRICT if n not in _LANDMARK_NEIGHBORHOODS
    },
    "eyup": "Eyüpsultan",
    **{joined(fold(d)): d for d in ISTANBUL_DISTRICTS},
}


def district_of_area(text: str) -> str | None:
    """The district that `text` names, or whose neighborhood it names; None for any other text.

    Only the whole name counts, in any spelling that `fold` and `joined` ignore. Implements the
    area search of FR-52 (CR-24).
    """
    return _AREA_DISTRICTS.get(joined(fold(text)))


_STREET_SEGMENT_RE = re.compile(
    r"(?<!\w)(sokak|sokağı|sk\.?|caddesi|cad\.?|cd\.?|bulvarı|blv\.?)(?!\w)"
)

# Representative anchor points (lat, lon, district, side='eu'|'as')
# Separating European ('eu') and Anatolian ('as') sides prevents cross-strait mismatches.
_DISTRICT_ANCHORS: tuple[tuple[float, float, str, str], ...] = (
    # Historical Peninsula (Fatih)
    (41.0082, 28.9784, "Fatih", "eu"),
    (41.0165, 28.9705, "Fatih", "eu"),
    (41.0160, 28.9500, "Fatih", "eu"),
    (41.0290, 28.9490, "Fatih", "eu"),
    (41.0010, 28.9320, "Fatih", "eu"),
    (41.0210, 28.9320, "Fatih", "eu"),
    # Beyoğlu (North of Golden Horn)
    (41.0256, 28.9742, "Beyoğlu", "eu"),
    (41.0350, 28.9830, "Beyoğlu", "eu"),
    (41.0330, 28.9600, "Beyoğlu", "eu"),
    (41.0420, 28.9480, "Beyoğlu", "eu"),
    # Beşiktaş
    (41.0392, 29.0005, "Beşiktaş", "eu"),
    (41.0480, 29.0260, "Beşiktaş", "eu"),
    (41.0770, 29.0430, "Beşiktaş", "eu"),
    (41.0780, 29.0130, "Beşiktaş", "eu"),
    # Şişli
    (41.0480, 28.9870, "Şişli", "eu"),
    (41.0610, 28.9870, "Şişli", "eu"),
    # Sarıyer
    (41.0880, 29.0560, "Sarıyer", "eu"),
    (41.1080, 29.0550, "Sarıyer", "eu"),
    (41.1260, 29.0680, "Sarıyer", "eu"),
    (41.1400, 29.0570, "Sarıyer", "eu"),
    (41.1680, 29.0570, "Sarıyer", "eu"),
    (41.1800, 28.9850, "Sarıyer", "eu"),
    (41.2150, 29.1100, "Sarıyer", "eu"),
    (41.2450, 29.0350, "Sarıyer", "eu"),
    # Eyüpsultan & Kağıthane
    (41.0480, 28.9340, "Eyüpsultan", "eu"),
    (41.0700, 28.9220, "Eyüpsultan", "eu"),
    (41.1800, 28.8900, "Eyüpsultan", "eu"),
    (41.0800, 28.9730, "Kağıthane", "eu"),
    # Inner & Outer European districts
    (40.9940, 28.9040, "Zeytinburnu", "eu"),
    (41.0150, 28.9160, "Zeytinburnu", "eu"),
    (40.9780, 28.8720, "Bakırköy", "eu"),
    (40.9630, 28.8250, "Bakırköy", "eu"),
    (41.0450, 28.9020, "Bayrampaşa", "eu"),
    (41.0650, 28.9120, "Gaziosmanpaşa", "eu"),
    (41.0180, 28.8850, "Güngören", "eu"),
    (41.0000, 28.8600, "Bahçelievler", "eu"),
    (41.0390, 28.8560, "Bağcılar", "eu"),
    (41.0430, 28.8760, "Esenler", "eu"),
    (41.1050, 28.8650, "Sultangazi", "eu"),
    (41.0020, 28.7750, "Küçükçekmece", "eu"),
    (41.0950, 28.7750, "Başakşehir", "eu"),
    (40.9800, 28.7200, "Avcılar", "eu"),
    (41.0350, 28.6750, "Esenyurt", "eu"),
    (41.0010, 28.6400, "Beylikdüzü", "eu"),
    (41.0200, 28.5800, "Büyükçekmece", "eu"),
    (41.1850, 28.7400, "Arnavutköy", "eu"),
    (41.1430, 28.4600, "Çatalca", "eu"),
    (41.0730, 28.2460, "Silivri", "eu"),
    # Anatolian side: Üsküdar
    (41.0211, 29.0041, "Üsküdar", "as"),
    (41.0260, 29.0150, "Üsküdar", "as"),
    (41.0350, 29.0300, "Üsküdar", "as"),
    (41.0430, 29.0400, "Üsküdar", "as"),
    (41.0510, 29.0520, "Üsküdar", "as"),
    (41.0740, 29.0580, "Üsküdar", "as"),
    (41.0270, 29.0680, "Üsküdar", "as"),
    # Anatolian side: Kadıköy
    (40.9900, 29.0250, "Kadıköy", "as"),
    (40.9780, 29.0420, "Kadıköy", "as"),
    (40.9680, 29.0650, "Kadıköy", "as"),
    (40.9580, 29.0920, "Kadıköy", "as"),
    # Anatolian side: Beykoz
    (41.0850, 29.0670, "Beykoz", "as"),
    (41.1000, 29.0650, "Beykoz", "as"),
    (41.1350, 29.0920, "Beykoz", "as"),
    (41.1780, 29.0900, "Beykoz", "as"),
    (41.2200, 29.2200, "Beykoz", "as"),
    (41.1130, 29.2100, "Beykoz", "as"),
    # Other Anatolian districts
    (40.9920, 29.1240, "Ataşehir", "as"),
    (41.0250, 29.1150, "Ümraniye", "as"),
    (41.0350, 29.1800, "Çekmeköy", "as"),
    (41.0000, 29.2300, "Sancaktepe", "as"),
    (40.9650, 29.2650, "Sultanbeyli", "as"),
    (40.9250, 29.1330, "Maltepe", "as"),
    (40.8900, 29.1900, "Kartal", "as"),
    (40.8750, 29.2350, "Pendik", "as"),
    (40.8160, 29.3000, "Tuzla", "as"),
    (41.1750, 29.6100, "Şile", "as"),
)

_AREA_CENTERS: dict[str, tuple[float, float]] = {"Adalar": (40.8740, 29.1280)}
for _lat, _lon, _district, _ in _DISTRICT_ANCHORS:
    _AREA_CENTERS.setdefault(_district, (_lat, _lon))

# Folded area/neighborhood tokens (longest first) mapped to (display_name, lat, lon).
# Used by zero-cost PostGIS retrieval in the assistant (CR-16) when a traveler names a district
# or neighborhood (e.g. "Maltepe'ye yakın mekanlar", "Moda'da ne var"); arbitrary landmarks are
# resolved dynamically via the `places` table and 1-hop `lookup_area`.
_AREA_TOKENS: tuple[tuple[str, str, float, float], ...] = tuple(
    sorted(
        [
            *((fold(d), d, *_AREA_CENTERS[d]) for d in ISTANBUL_DISTRICTS if d in _AREA_CENTERS),
            *(
                (fold(n), d, *_AREA_CENTERS[d])
                for n, d in _NEIGHBORHOOD_TO_DISTRICT
                if d in _AREA_CENTERS
            ),
        ],
        key=lambda item: len(item[0]),
        reverse=True,
    )
)
_TR_AREA_SUFFIX = (
    r"(?:daki|deki|taki|teki|dan|den|tan|ten|nin|nun|da|de|ta|te|ya|ye|yi|yu|in|un|li|lu|a|e|i|u)?"
)
_AREA_TOKEN_PATTERNS: tuple[tuple[re.Pattern[str], str, float, float], ...] = tuple(
    (re.compile(rf"(?:^|\W){re.escape(token)}{_TR_AREA_SUFFIX}(?=\W|$)"), name, lat, lon)
    for token, name, lat, lon in _AREA_TOKENS
    if token
)


def find_area_anchor(text: str) -> tuple[str, float, float] | None:
    """Return `(district_name, lat, lon)` if `text` names an Istanbul district or neighborhood."""
    folded = fold(text)
    if not folded:
        return None
    for pattern, name, lat, lon in _AREA_TOKEN_PATTERNS:
        if pattern.search(folded):
            return name, lat, lon
    return None


CANDIDATE_QUERY_SQL = """
SELECT
  p.id,
  p.name,
  p.name_en,
  p.description,
  p.address,
  p.wikidata_id,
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
  COALESCE(
    ARRAY(
      SELECT DISTINCT h.weekday
      FROM place_opening_hours h
      WHERE h.place_id = p.id
      ORDER BY h.weekday
    ),
    ARRAY[]::smallint[]
  ) AS open_weekdays,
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
    CASE
      WHEN p.fee_status = 'default' THEN COALESCE(c.default_fee_try, CAST(0.00 AS numeric(10, 2)))
      WHEN p.fee_status <> 'unknown' THEN c.default_fee_try
    END  -- Q-59, CR-14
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
  AND r.user_id = :user_id
"""

ROUTE_INTERESTS_SQL = """
SELECT ri.category_code
FROM route_interests ri
JOIN routes r ON r.id = ri.route_id
WHERE ri.route_id = :route_id
  AND r.user_id = :user_id
ORDER BY ri.category_code
"""


def _tr_lower(text: str) -> str:
    """Case-fold string with Turkish dotted/dotless I normalization."""
    return text.replace("İ", "i").replace("I", "ı").lower().replace("â", "a")


def _contains_word(segment: str, token: str) -> bool:
    """Return True if `token` appears in `segment` bounded by non-word characters."""
    return re.search(rf"(?<!\w){re.escape(token)}(?!\w)", segment) is not None


def is_princes_island(lat: float, lon: float) -> bool:
    """Return True if `(lat, lon)` lies on the Princes' Islands (`Adalar`, FR-22, Q-38, WBS-4.2).

    Separates the nine Princes' Islands (including Kınalıada, Burgazada, Heybeliada, Büyükada,
    Sedefadası, and Yassıada) from the Maltepe-Dragos-Kartal mainland coast along the Adalar
    strait.
    """
    lat_f = float(lat)
    lon_f = float(lon)
    if not (40.80 <= lat_f <= 40.925 and 28.97 <= lon_f <= 29.155):
        return False
    strait_lat = 40.935 - max(0.0, lon_f - 29.04) * 0.5
    return lat_f <= strait_lat


def _is_anatolian_side(lat: float, lon: float) -> bool:
    """Return True if `(lat, lon)` lies on the Anatolian (Asian) side of the Bosphorus."""
    if lon < 28.995:
        return False
    if lon > 29.13:
        return True
    if lat < 41.023:
        bosphorus_lon = 28.996
    elif lat < 41.045:
        bosphorus_lon = 28.998 + (lat - 41.015) * (0.032 / 0.030)
    elif lat < 41.085:
        bosphorus_lon = 29.030 + (lat - 41.045) * (0.031 / 0.040)
    elif lat < 41.150:
        bosphorus_lon = 29.061 + (lat - 41.085) * (0.017 / 0.065)
    else:
        bosphorus_lon = 29.078 + (lat - 41.150) * (0.042 / 0.070)
    return lon > bosphorus_lon


def _district_from_coordinates(lat: float, lon: float) -> str:
    """Resolve Istanbul district (`ilçe`) from WGS84 `(lat, lon)` coordinates."""
    if is_princes_island(lat, lon):
        return "Adalar"

    side = "as" if _is_anatolian_side(lat, lon) else "eu"
    # Golden Horn (Haliç) separation between Fatih and Beyoğlu
    if side == "eu" and 28.923 <= lon <= 28.988 and 41.000 <= lat <= 41.040:
        halic_lat = 41.020 + max(0.0, (28.972 - lon) * (0.022 / 0.032))
        if lat < halic_lat:
            return "Fatih"
        if lon >= 28.947 and lat <= 41.038:
            return "Beyoğlu"

    best_dist = float("inf")
    best_name = "Fatih"
    cos_lat = math.cos(math.radians(lat))
    for alat, alon, name, aside in _DISTRICT_ANCHORS:
        if aside != side:
            continue
        dist = math.hypot(lat - alat, (lon - alon) * cos_lat)
        if dist < best_dist:
            best_dist = dist
            best_name = name
    return best_name


def resolve_district(address: str | None, lat: float, lon: float) -> str:
    """Resolve Istanbul district for a place from its OSM address or coordinates (FR-22, FR-24).

    Scans comma-separated address segments from the end with word boundaries and skips street
    segments (`Sokak`, `Caddesi`, `Bulvarı`) so street names like `"Fatih Sokak 1, ..., Kadıköy"`
    do not shadow the trailing district and `"Feneryolu"` does not match `"fener"` (WBS-4.2).
    """
    if address and address.strip():
        segments = [seg.strip() for seg in _tr_lower(address).split(",") if seg.strip()]
        area_segments = [seg for seg in reversed(segments) if not _STREET_SEGMENT_RE.search(seg)]

        for seg in area_segments:
            for district in ISTANBUL_DISTRICTS:
                if _contains_word(seg, _tr_lower(district)):
                    # Disambiguate Arnavutköy neighborhood in Beşiktaş vs northern district
                    if district == "Arnavutköy" and lat < 41.10 and lon > 29.00:
                        return "Beşiktaş"
                    return district
            if _contains_word(seg, "eyüp"):
                return "Eyüpsultan"

        for seg in area_segments:
            for neighborhood, district in _NEIGHBORHOOD_TO_DISTRICT:
                if _contains_word(seg, neighborhood):
                    return district

    return _district_from_coordinates(float(lat), float(lon))


def resolve_closed_weekdays(
    hours_status: str | None,
    open_weekdays: Sequence[int] | None,
) -> list[WeekdayName]:
    """Compute English closed weekday names from `place_opening_hours` (FR-24, BR-02, BR-03).

    Implements Issue #26 (WBS-4.2): derives closed days only when `hours_status` is `'verified'`
    or `'osm'` (real known hours). Places with `'default'` or `'unknown'` hours return `[]`.
    """
    if hours_status not in ("verified", "osm") or not open_weekdays:
        return []

    open_set = {int(day) for day in open_weekdays if 0 <= int(day) <= 6}
    if not open_set:
        return []

    return [WEEKDAY_NAMES[day] for day in range(7) if day not in open_set]


def to_prompt_candidate_dict(candidate: CandidatePlace) -> dict[str, Any]:
    """Convert `CandidatePlace` into the dictionary shape for `PromptCandidate` (FR-22, FR-24)."""
    data: dict[str, Any] = {
        "place_id": candidate.id,
        "name": candidate.name,
        "name_en": candidate.name_en,
        "main_category": candidate.category_code,
        "extra_categories": list(candidate.extra_categories),
        "district": candidate.district,
        "visit_minutes": candidate.visit_minutes,
        "description": candidate.description,
    }
    if candidate.closed_weekdays:
        data["closed_weekdays"] = list(candidate.closed_weekdays)
    return data


def compute_candidate_score(
    popularity_score: float,
    *,
    distance_meters: float | None = None,
    category_weight: float = 1,
    reference_radius_meters: float = DEFAULT_REFERENCE_RADIUS_METERS,
) -> float:
    """Compute composite FR-22 ranking score for a candidate place (FR-22, WBS-4.2)."""
    if category_weight <= 0:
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
    category_weights: Mapping[str, int | float],
) -> int | float:
    """Compute effective category multiplier for a place (FR-22, FR-23, DatabaseSchema.md §3.3).

    Per FR-22, a place qualifies if its main category or any extra category matches
    a chosen interest with a weight above zero (`1` default or `2` preferred).
    """
    interest_set = set(interests)
    place_categories = [category_code, *extra_categories]
    matching_weights = [
        category_weights.get(cat, 1)
        for cat in place_categories
        if cat in interest_set and category_weights.get(cat, 1) > 0
    ]

    if not matching_weights:
        return 0
    return max(matching_weights)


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
    lat = float(record["lat"])
    lon = float(record["lon"])
    hours_status = record.get("hours_status") or "unknown"

    district = record.get("district") or resolve_district(record.get("address"), lat, lon)
    closed_weekdays = (
        list(record["closed_weekdays"])
        if "closed_weekdays" in record and record["closed_weekdays"] is not None
        else resolve_closed_weekdays(hours_status, record.get("open_weekdays"))
    )

    return CandidatePlace(
        id=int(record["id"]),
        name=str(record["name"]),
        name_en=record.get("name_en"),
        description=record.get("description"),
        category_code=record["category_code"],
        extra_categories=list(record.get("extra_categories") or []),
        district=str(district),
        closed_weekdays=closed_weekdays,
        lat=lat,
        lon=lon,
        visit_minutes=int(record["visit_minutes"]),
        estimated_fee_try=fee_dec,
        fee_status=record.get("fee_status") or "unknown",
        hours_status=hours_status,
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
    """Filter, rank city-wide by the FR-22 score, and select up to 60 candidates (FR-22, FR-23).

    Implements T-04 (WBS-4.2): ranks all qualifying places across Istanbul together without
    radius tiers, applies a two-pass per-district soft cap (`max_per_district`, default 20)
    with overflow backfill in score order so no single district crowds out the rest of the city,
    preserves every active required place (even outside interests or beyond 60, counting them
    toward their district's cap for extra slots), and excludes removed places and mainland-trip
    Princes' Islands places (Q-38).
    """
    removed_ids = set(params.constraints.removed_place_ids)
    required_ids = set(params.constraints.required_place_ids)

    required_candidates: list[CandidatePlace] = []
    qualifying_candidates: list[CandidatePlace] = []

    has_accommodation = (
        params.accommodation_lon is not None and params.accommodation_lat is not None
    )
    acc_on_island = (
        has_accommodation
        and params.accommodation_lat is not None
        and params.accommodation_lon is not None
        and is_princes_island(params.accommodation_lat, params.accommodation_lon)
    )

    for rec in records:
        if not rec.get("is_active", True):
            continue
        place_id = int(rec["id"])
        if place_id in removed_ids:
            continue

        dist = rec.get("distance_meters")
        dist_val = float(dist) if dist is not None else None
        lat = float(rec["lat"])
        lon = float(rec["lon"])

        if place_id in required_ids:
            req_score = compute_candidate_score(
                float(rec["popularity_score"]),
                distance_meters=dist_val if has_accommodation else None,
                category_weight=1,
                reference_radius_meters=params.reference_radius_meters,
            )
            required_candidates.append(_to_candidate_place(rec, score=req_score, is_required=True))
            continue

        # Q-38 (FR-22): Exclude Princes' Islands places for mainland trips unless required
        if params.exclude_islands and not acc_on_island:
            district = rec.get("district") or resolve_district(rec.get("address"), lat, lon)
            if district == "Adalar":
                continue

        # PR #17 review: Filter out generic "Korugan" bunker ruins lacking a Wikidata ID
        cat_code = str(rec["category_code"])
        name_clean = str(rec.get("name") or "").strip()
        has_wikidata = bool(rec.get("wikidata_id"))
        if cat_code == "historic" and not has_wikidata and _tr_lower(name_clean) == "korugan":
            continue

        weight = effective_category_weight(
            cat_code,
            rec.get("extra_categories") or [],
            params.interests,
            params.constraints.category_weights,
        )
        if weight <= 0:
            continue

        score = compute_candidate_score(
            float(rec["popularity_score"]),
            distance_meters=dist_val if has_accommodation else None,
            category_weight=weight,
            reference_radius_meters=params.reference_radius_meters,
        )
        qualifying_candidates.append(_to_candidate_place(rec, score=score, is_required=False))

    def _sort_key(c: CandidatePlace) -> tuple[float, float, float, int]:
        return (
            -c.score,
            -c.popularity_score,
            c.distance_meters if c.distance_meters is not None else float("inf"),
            c.id,
        )

    required_candidates.sort(key=_sort_key)
    qualifying_candidates.sort(key=_sort_key)

    slots = max(params.max_candidates - len(required_candidates), 0)
    if slots == 0:
        return list(required_candidates)

    district_counts: dict[str, int] = {}
    for req in required_candidates:
        district_counts[req.district] = district_counts.get(req.district, 0) + 1

    primary: list[CandidatePlace] = []
    overflow: list[CandidatePlace] = []
    for candidate in qualifying_candidates:
        count = district_counts.get(candidate.district, 0)
        if count < params.max_per_district:
            primary.append(candidate)
            district_counts[candidate.district] = count + 1
            if len(primary) == slots:
                break
        else:
            overflow.append(candidate)

    if len(primary) < slots and overflow:
        primary.extend(overflow[: slots - len(primary)])
        primary.sort(key=_sort_key)

    return [*required_candidates, *primary]


def select_candidates(
    session: Session,
    params: CandidateQueryParams,
) -> list[CandidatePlace]:
    """Query PostgreSQL/PostGIS and return ranked candidates (FR-04, FR-22, FR-23, FR-35, BR-01,
    Q-59, WBS-4.2).

    Own `place_fees` rows take precedence; otherwise `categories.default_fee_try` is applied only
    when `places.fee_status <> 'unknown'` (Q-59).
    """
    eur_try_rate = (
        params.eur_try_rate if params.eur_try_rate is not None else get_settings().eur_try_rate
    )
    sql_params = {
        "interests": list(params.interests),
        "visitor_type": params.visitor_type,
        "acc_lon": params.accommodation_lon,
        "acc_lat": params.accommodation_lat,
        "removed_ids_json": json.dumps(list(params.constraints.removed_place_ids)),
        "required_ids_json": json.dumps(list(params.constraints.required_place_ids)),
        "eur_try_rate": str(eur_try_rate),
    }
    rows = session.execute(text(CANDIDATE_QUERY_SQL), sql_params).mappings().all()
    return rank_and_select_candidates(rows, params)


def select_candidates_for_route(
    session: Session,
    route_id: uuid.UUID,
    *,
    user_id: uuid.UUID,
    max_candidates: int = DEFAULT_MAX_CANDIDATES,
    reference_radius_meters: float = DEFAULT_REFERENCE_RADIUS_METERS,
    exclude_islands: bool = True,
    eur_try_rate: Decimal | None = None,
) -> list[CandidatePlace]:
    """Select candidate places for a stored route owned by `user_id` (FR-15, FR-22, FR-23, BR-01).

    Implements WBS-4.2 and DatabaseSchema.md §3.3, §3.7(c), and §4.2: filters by both `route_id`
    and `user_id` so a caller cannot read another user's route.
    """
    if not isinstance(user_id, uuid.UUID):
        raise TypeError("user_id must be a UUID")

    route_row = (
        session.execute(
            text(ROUTE_METADATA_SQL),
            {"route_id": route_id, "user_id": user_id},
        )
        .mappings()
        .first()
    )
    if route_row is None:
        raise ValueError(f"Route {route_id} not found")

    interests = list(
        session.execute(
            text(ROUTE_INTERESTS_SQL),
            {"route_id": route_id, "user_id": user_id},
        )
        .scalars()
        .all()
    )
    if not interests:
        raise ValueError(f"Route {route_id} has no configured route_interests")

    raw_constraints = route_row.get("constraints") or {}
    constraints = RouteConstraints.model_validate(raw_constraints)
    resolved_rate = eur_try_rate if eur_try_rate is not None else get_settings().eur_try_rate

    params = CandidateQueryParams(
        interests=interests,
        visitor_type=route_row["visitor_type"],
        accommodation_lon=route_row["acc_lon"],
        accommodation_lat=route_row["acc_lat"],
        constraints=constraints,
        max_candidates=max_candidates,
        reference_radius_meters=reference_radius_meters,
        exclude_islands=exclude_islands,
        eur_try_rate=resolved_rate,
    )
    return select_candidates(session, params)
