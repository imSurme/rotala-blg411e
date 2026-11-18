"""Place cleaning, deduplication, and normalization pipeline.

Implements T-01 (WBS-1.2, D-01, FR-01, FR-02, FR-04) and R-07 mitigation
(DatabaseSchema.md §3.1). Transforms collected place records into schema-compliant records
ready for PostgreSQL/PostGIS loading.

Province Boundary (`data/scripts/istanbul_boundary.json`):
- Source: OpenStreetMap administrative boundary relation #223474
  (`name="İstanbul"`, `admin_level="4"`, `ISO3166-2="TR-34"`).
- Downloaded: 2026-11-07 via Nominatim/Overpass (`polygon_geojson=1`).
- License: Open Data Commons Open Database License (ODbL), © OpenStreetMap contributors.
"""

from __future__ import annotations

import json
import logging
import math
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from data.scripts.collect_places import ISTANBUL_BBOX

logger = logging.getLogger(__name__)

# Category defaults from DatabaseSchema.md v1.2 & Migration 0003
CATEGORY_DEFAULTS: dict[str, dict[str, Any]] = {
    "museum": {
        "default_visit_minutes": 90,
        "default_fee_try": None,
        "default_opening_hours": "Tu-Su 10:00-17:00",
    },
    "palace": {
        "default_visit_minutes": 120,
        "default_fee_try": None,
        "default_opening_hours": "Tu-Su 09:00-17:00",
    },
    "historic": {
        "default_visit_minutes": 30,
        "default_fee_try": None,
        "default_opening_hours": "Mo-Su 09:00-17:00",
    },
    "place_of_worship": {
        "default_visit_minutes": 30,
        "default_fee_try": 0.0,
        "default_opening_hours": "Mo-Su 09:00-17:00",
    },
    "viewpoint": {
        "default_visit_minutes": 30,
        "default_fee_try": 0.0,
        "default_opening_hours": "Mo-Su 09:00-22:00",
    },
    "park": {
        "default_visit_minutes": 60,
        "default_fee_try": 0.0,
        "default_opening_hours": "Mo-Su 09:00-22:00",
    },
    "market": {
        "default_visit_minutes": 60,
        "default_fee_try": 0.0,
        "default_opening_hours": None,
    },
    "attraction": {
        "default_visit_minutes": 60,
        "default_fee_try": None,
        "default_opening_hours": None,
    },
}

DAY_MAP = {
    "mo": 0,
    "tu": 1,
    "we": 2,
    "th": 3,
    "fr": 4,
    "sa": 5,
    "su": 6,
}

_FORBIDDEN_SCHEMES = ("javascript:", "data:", "vbscript:", "mailto:", "tel:", "file:", "ftp:")
_FEE_NUMERIC_RE = re.compile(
    r"^\s*(\d+(?:[.,]\d{1,2})?)\s*(try|tl|₺|eur|€)?\s*$",
    re.IGNORECASE,
)


# Known OSM Wikidata tag corrections identified during PR #17 data audit (imSurme):
# - node/1620494633 ("Hatice Turhan Sultan Türbesi") is tagged in OSM with the person Q621548
#   instead of the tomb's own Wikidata item Q66537010.
# - node/6271751254 ("Aziz Yahya Kilisesi") is wrongly linked to Q25477759
#   ("Karaköy Aya Nikola Kilisesi").
_WIKIDATA_OVERRIDES: dict[tuple[str, int], dict[str, Any]] = {
    ("node", 1620494633): {
        "wikidata_id": "Q66537010",
        "description": "Ottoman imperial tomb in Fatih, Istanbul",
        "wikidata_sitelinks": 4,
    },
    ("node", 6271751254): {
        "wikidata_id": None,
        "description": "Turkish Orthodox church in Beyoğlu, Istanbul",
        "wikidata_sitelinks": None,
    },
}

# Known OSM category omissions identified in Issues #40 & #44 (FR-04, FR-22, FR-35):
# - way/24826707 ("Dolmabahçe Sarayı") is tagged only `leisure=park` in OSM.
# - way/61736367 ("Beylerbeyi Sarayı") is tagged only `tourism=museum` in OSM.
# - node/4477143891 ("Yıldız Sarayı") is tagged only `tourism=attraction` in OSM.
# - relation/21597522 ("Tekfur Sarayı Müzesi") is a Byzantine palace museum missing `palace`.
# - relation/4742554 ("Aya İrini Kilisesi") is a ticketed museum in Topkapı's courtyard, not free.
_CATEGORY_OVERRIDES: dict[tuple[str, int], dict[str, Any]] = {
    ("way", 24826707): {
        "category_code": "palace",
        "extra_categories": ["museum", "park"],
    },
    ("way", 61736367): {
        "category_code": "palace",
        "extra_categories": ["museum"],
    },
    ("node", 4477143891): {
        "category_code": "palace",
        "extra_categories": ["attraction"],
    },
    ("relation", 21597522): {
        "category_code": "museum",
        "extra_categories": ["historic", "palace"],
    },
    ("relation", 4742554): {
        "category_code": "museum",
        "extra_categories": ["historic", "place_of_worship"],
    },
}

# Paid or restricted viewpoints, parks, and tourist-ticketed mosques missing `fee=yes` in OSM
# (Issue #40, FR-04, FR-35). Setting `fee_status = 'unknown'` when OSM has no fee tag prevents them
# from inheriting a 0 TL (`fee_status = 'default'`) category default until verified fees are loaded.
_PAID_FEE_OVERRIDES: frozenset[tuple[str, int]] = frozenset(
    {
        # Viewpoints with admission or private/paid terrace access
        ("node", 2246566959),  # Istanbul Sapphire (observation deck)
        ("node", 5120269825),  # Agora hotel terrace
        ("node", 9217147447),  # Cam Teras
        ("node", 14333940201),  # Buyuk Valide Han (rooftop)
        # Paid nature parks, arboretums, and restricted botanical gardens
        ("way", 516901046),  # Atatürk Arboretumu
        ("node", 9062385906),  # Falih Rıfkı Atay Tabiat Parkı
        ("way", 883967369),  # Mihrabat Korusu
        ("node", 4763681623),  # Alfred Heilbronn Botanik Bahçesi
        # Mosques charging foreign-visitor gallery admission (verified per-visitor fees in WBS-1.3)
        ("way", 109862851),  # Ayasofya
        ("relation", 7614527),  # Kariye Camii
    }
)

# Private hotel terraces and rooftops without official public visitor access (Issue #40 review)
_DEACTIVATED_OVERRIDES: frozenset[tuple[str, int]] = frozenset(
    {
        ("node", 5120269825),  # Agora hotel terrace (private hotel terrace)
        ("node", 14333940201),  # Buyuk Valide Han (rooftop without official visitor access)
    }
)

_ISTANBUL_BOUNDARY_PATH = Path(__file__).resolve().parent / "istanbul_boundary.json"
_ISTANBUL_POLYGON: list[tuple[float, float]] | None = None


def point_in_polygon(x: float, y: float, poly: Sequence[tuple[float, float]]) -> bool:
    """Ray-casting algorithm to test if point (x, y) is inside polygon."""
    n = len(poly)
    inside = False
    p1x, p1y = poly[0]
    for i in range(n + 1):
        p2x, p2y = poly[i % n]
        if y > min(p1y, p2y) and y <= max(p1y, p2y) and x <= max(p1x, p2x):
            if p1y != p2y:
                xints = (y - p1y) * (p2x - p1x) / (p2y - p1y) + p1x
            if p1x == p2x or x <= xints:
                inside = not inside
        p1x, p1y = p2x, p2y
    return inside


def _get_istanbul_polygon(
    boundary_path: Path = _ISTANBUL_BOUNDARY_PATH,
) -> list[tuple[float, float]]:
    """Load and cache the Istanbul province outer ring polygon from GeoJSON.

    Raises `FileNotFoundError` or `ValueError` if the boundary file is missing or invalid
    so out-of-province places can never silently pass via bounding-box fallback.
    """
    global _ISTANBUL_POLYGON
    if boundary_path == _ISTANBUL_BOUNDARY_PATH and _ISTANBUL_POLYGON is not None:
        return _ISTANBUL_POLYGON
    if not boundary_path.is_file():
        raise FileNotFoundError(f"Istanbul boundary file not found: {boundary_path}")
    with open(boundary_path, encoding="utf-8") as f:
        geom = json.load(f)
    coords = geom.get("coordinates", [[]])[0]
    if not coords:
        raise ValueError(f"Istanbul boundary polygon has no coordinates: {boundary_path}")
    polygon = [(float(pt[0]), float(pt[1])) for pt in coords]
    if boundary_path == _ISTANBUL_BOUNDARY_PATH:
        _ISTANBUL_POLYGON = polygon
    return polygon


def is_within_istanbul_province(
    lon: float,
    lat: float,
    *,
    boundary_path: Path = _ISTANBUL_BOUNDARY_PATH,
) -> bool:
    """Check if `(lon, lat)` is within the Istanbul province boundary polygon (FR-01)."""
    if not ISTANBUL_BBOX.contains(lat, lon):
        return False
    poly = _get_istanbul_polygon(boundary_path)
    return point_in_polygon(lon, lat, poly)


def should_keep_place(place: dict[str, Any]) -> bool:
    """Filter out noisy or unwanted places (Implements T-01, WBS-1.2, FR-01).

    Drops neighborhood street markets (`amenity=marketplace`) lacking a Wikidata ID,
    records with empty names, or coordinates outside the Istanbul province boundary.
    """
    name = normalize_text(place.get("name"), max_length=200)
    if not name:
        return False

    lat = place.get("lat")
    lon = place.get("lon")
    if (
        not isinstance(lat, (int, float))
        or not isinstance(lon, (int, float))
        or not is_within_istanbul_province(float(lon), float(lat))
    ):
        return False

    category = place.get("category_code")
    wikidata_id = place.get("wikidata_id")
    raw_tags = place.get("raw_tags") or {}

    # Drop amenity=marketplace lacking a Wikidata ID (neighborhood street/livestock markets)
    return not (
        category == "market" and not wikidata_id and raw_tags.get("amenity") == "marketplace"
    )


def normalize_text(text: str | None, max_length: int | None = None) -> str | None:
    """Strip text, convert empty strings to None, and cap length (DatabaseSchema.md §2)."""
    if not text or not isinstance(text, str):
        return None
    cleaned = text.strip()
    if not cleaned:
        return None
    if max_length is not None:
        return cleaned[:max_length]
    return cleaned


def normalize_address(address: str | None, max_length: int = 200) -> str | None:
    """Normalize and cap address length to comply with DatabaseSchema.md <= 200."""
    return normalize_text(address, max_length=max_length)


def normalize_url(url: str | None, max_length: int = 2000) -> str | None:
    """Ensure URLs use http(s):// and do not exceed max_length (DatabaseSchema.md §3.1 Rule 4)."""
    if not url or not isinstance(url, str):
        return None
    candidate = url.strip()
    if not candidate or " " in candidate:
        return None
    lower = candidate.lower()
    if lower.startswith(_FORBIDDEN_SCHEMES):
        return None
    if not lower.startswith(("http://", "https://")):
        if "://" in lower:
            return None
        candidate = f"https://{candidate}"
    parsed = urlparse(candidate)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        return None
    if len(candidate) > max_length:
        return None
    return candidate


def compute_popularity_score(
    sitelinks: int | None,
    osm_tag_completeness: float = 0.0,
    max_sitelinks: int = 150,
) -> float:
    """Calculate normalized popularity_score in [0.0, 1.0] (Implements T-01, WBS-1.2)."""
    sl = sitelinks if (sitelinks is not None and sitelinks > 0) else 0
    # Log-scaled sitelinks so major landmarks scale smoothly
    sitelink_score = math.log1p(sl) / math.log1p(max_sitelinks)
    sitelink_score = min(max(sitelink_score, 0.0), 1.0)

    otc = min(max(osm_tag_completeness, 0.0), 1.0)

    # 85% Wikidata popularity weight, 15% OSM tag completeness
    score = (0.85 * sitelink_score) + (0.15 * otc)
    return round(min(max(score, 0.0), 1.0), 4)


def parse_time_to_minutes(time_str: str) -> int:
    """Parse 'HH:MM' or 'HH.MM' string to minutes after midnight."""
    parts = re.split(r"[:.]", time_str.strip())
    hours = int(parts[0])
    mins = int(parts[1]) if len(parts) > 1 else 0
    return hours * 60 + mins


def expand_days_range(days_str: str) -> list[int]:
    """Parse day ranges like 'Mo-Su', 'Tu, Th, Fr', 'Sa-Su' into weekday integers (0=Monday)."""
    days_str = days_str.strip().lower()
    if days_str in ("mo-su", "daily"):
        return list(range(7))

    result: set[int] = set()
    parts = [p.strip() for p in days_str.split(",") if p.strip()]
    for part in parts:
        if "-" in part:
            start_str, end_str = part.split("-", 1)
            start_day = DAY_MAP.get(start_str.strip()[:2])
            end_day = DAY_MAP.get(end_str.strip()[:2])
            if start_day is None or end_day is None:
                return []
            if start_day <= end_day:
                result.update(range(start_day, end_day + 1))
            else:  # e.g. Fr-Mo wraps around
                result.update(range(start_day, 7))
                result.update(range(0, end_day + 1))
        else:
            day = DAY_MAP.get(part[:2])
            if day is None:
                return []
            result.add(day)

    return sorted(result)


def parse_opening_hours_to_intervals(raw_hours: str | None) -> list[dict[str, Any]]:
    """Parse OSM opening_hours syntax into non-overlapping weekday/minute intervals.

    Implements T-01 (WBS-1.2) and R-07 mitigation.
    Guarantees compliance with PlaceOpeningHours check constraints and
    `ex_place_opening_hours_overlap` (no overlapping intervals on the same weekday).
    """
    if not raw_hours or not isinstance(raw_hours, str):
        return []

    text_clean = raw_hours.strip()
    if not text_clean or text_clean.lower() in ("closed", "off"):
        return []

    if text_clean == "24/7":
        return [
            {
                "weekday": day,
                "opens_minute": 0,
                "closes_minute": 1440,
                "last_entry_minute": None,
                "valid_from": None,
                "valid_to": None,
            }
            for day in range(7)
        ]

    # Normalize comma-separated day-override rules like 'Tu-Su 10:00-19:00, Su 12:00-18:00'
    normalized = re.sub(r"(\d)\s*,\s*([A-Za-z])", r"\1; \2", text_clean)
    rule_sections = [s.strip() for s in normalized.split(";") if s.strip()]

    off_re = re.compile(r"^([A-Za-z,\-\s]+?)\s+(?:off|closed)$", re.IGNORECASE)
    times_re = re.compile(
        r"^(?:([A-Za-z,\-\s]+?)\s+)?"
        r"(\d{1,2}[:.]\d{2}\s*-\s*\d{1,2}[:.]\d{2}"
        r"(?:\s*,\s*\d{1,2}[:.]\d{2}\s*-\s*\d{1,2}[:.]\d{2})*)$"
    )
    single_time_re = re.compile(r"(\d{1,2}[:.]\d{2})\s*-\s*(\d{1,2}[:.]\d{2})")

    by_day: dict[int, list[tuple[int, int]]] = {}

    for section in rule_sections:
        m_off = off_re.match(section)
        if m_off:
            off_days = expand_days_range(m_off.group(1))
            if not off_days:
                return []
            for d in off_days:
                by_day.pop(d, None)
            continue

        m = times_re.match(section)
        if not m:
            return []
        days_part, times_part = m.groups()
        days = expand_days_range(days_part) if days_part else list(range(7))
        if not days:
            return []

        day_intervals: list[tuple[int, int]] = []
        for tm in single_time_re.finditer(times_part):
            opens = parse_time_to_minutes(tm.group(1))
            closes = parse_time_to_minutes(tm.group(2))
            if closes <= opens:
                closes += 1440
            if not (0 <= opens < 1440 and opens < closes <= 2880):
                return []
            day_intervals.append((opens, closes))

        # Sort and merge any overlapping intervals within the same rule section
        day_intervals.sort()
        merged: list[tuple[int, int]] = []
        for o, c in day_intervals:
            if merged and o < merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], c))
            else:
                merged.append((o, c))

        for day in days:
            by_day[day] = list(merged)

    intervals: list[dict[str, Any]] = []
    for day in sorted(by_day):
        for opens, closes in by_day[day]:
            intervals.append(
                {
                    "weekday": day,
                    "opens_minute": opens,
                    "closes_minute": closes,
                    "last_entry_minute": None,
                    "valid_from": None,
                    "valid_to": None,
                }
            )

    return intervals


def parse_fee_raw(
    raw_fee: str | None,
    category_code: str,
) -> tuple[str, list[dict[str, Any]]]:
    """Determine `(fee_status, fees)` according to DatabaseSchema.md v1.2 §3.1."""
    defaults = CATEGORY_DEFAULTS.get(category_code, {})

    if raw_fee and isinstance(raw_fee, str) and raw_fee.strip():
        cleaned = raw_fee.strip()
        if cleaned.lower() in ("no", "0", "free", "false"):
            return (
                "osm",
                [{"visitor_type": "standard", "amount": 0.0, "currency": "TRY"}],
            )
        m = _FEE_NUMERIC_RE.match(cleaned)
        if m:
            amount = round(float(m.group(1).replace(",", ".")), 2)
            curr_raw = (m.group(2) or "TRY").upper()
            currency = "EUR" if curr_raw in ("EUR", "€") else "TRY"
            return (
                "osm",
                [{"visitor_type": "standard", "amount": amount, "currency": currency}],
            )
        # e.g. fee_raw == 'yes' (OSM reports a fee exists, but amount is unknown)
        return ("unknown", [])

    # No OSM fee tag: fall back to category default_fee_try (DatabaseSchema.md §3.1)
    if defaults.get("default_fee_try") is not None:
        return ("default", [])

    return ("unknown", [])


def resolve_duplicate_wikidata_places(places: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Deduplicate places that share the same wikidata_id.

    Implements DatabaseSchema.md §3.1 (`uq_places_wikidata_active`).
    Keeps the canonical place (preferring polygon relation/way over point node) active,
    merges missing metadata and secondary categories from duplicates into the canonical
    place, and sets `is_active = False` on duplicates.
    """
    by_qid: dict[str, list[dict[str, Any]]] = {}
    for p in places:
        qid = p.get("wikidata_id")
        if qid:
            by_qid.setdefault(qid, []).append(p)
        else:
            p["is_active"] = True

    for _qid, group in by_qid.items():
        if len(group) == 1:
            group[0]["is_active"] = True
            continue

        # Multiple OSM elements share this QID: rank by type (relation > way > node)
        type_rank = {"relation": 3, "way": 2, "node": 1}
        sorted_group = sorted(
            group,
            key=lambda x: (
                type_rank.get(x.get("osm_type", ""), 0),
                x.get("wikidata_sitelinks") or 0,
                x.get("osm_tag_completeness") or 0.0,
            ),
            reverse=True,
        )

        canonical = sorted_group[0]
        canonical["is_active"] = True

        # Collect secondary categories and fill missing metadata from duplicates
        merged_extras = set(canonical.get("extra_categories") or [])
        main_cat = canonical.get("category_code")

        for dup in sorted_group[1:]:
            dup["is_active"] = False
            dup_cat = dup.get("category_code")
            if dup_cat and dup_cat != main_cat and dup_cat in CATEGORY_DEFAULTS:
                merged_extras.add(dup_cat)
            for ec in dup.get("extra_categories") or []:
                if ec != main_cat and ec in CATEGORY_DEFAULTS:
                    merged_extras.add(ec)

            for field in (
                "opening_hours_raw",
                "fee_raw",
                "website",
                "address",
                "description",
                "name_en",
                "wikidata_sitelinks",
            ):
                if not canonical.get(field) and dup.get(field):
                    canonical[field] = dup[field]

        canonical["extra_categories"] = sorted(merged_extras)

    return places


def clean_places_dataset(raw_places: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Clean, filter, deduplicate, normalize, and enrich the raw places collection.

    Implements T-01 (WBS-1.2, D-01).
    """
    # Deep-copy dicts so caller input is not mutated in-place unexpectedly
    filtered: list[dict[str, Any]] = []
    for raw in raw_places:
        if not should_keep_place(raw):
            continue
        rec = dict(raw)
        key = (str(rec.get("osm_type", "")), int(rec.get("osm_id", 0)))
        if key in _WIKIDATA_OVERRIDES:
            rec.update(_WIKIDATA_OVERRIDES[key])
        if key in _CATEGORY_OVERRIDES:
            override = _CATEGORY_OVERRIDES[key]
            rec["category_code"] = override["category_code"]
            rec["extra_categories"] = list(override.get("extra_categories", []))
        filtered.append(rec)

    # 1. Deduplicate shared Wikidata Q-IDs first so canonical records inherit missing tags
    deduped = resolve_duplicate_wikidata_places(filtered)

    # Compute max sitelinks for relative normalization
    max_sl = max((p.get("wikidata_sitelinks") or 0 for p in deduped), default=100)
    max_sl = max(max_sl, 50)

    for p in deduped:
        if (str(p.get("osm_type", "")), int(p.get("osm_id", 0))) in _DEACTIVATED_OVERRIDES:
            p["is_active"] = False
        # 2. Text & URL normalization (DatabaseSchema.md §2 & §3.1 Rule 4)
        p["name"] = normalize_text(p.get("name"), max_length=200) or "Unnamed"
        p["name_en"] = normalize_text(p.get("name_en"), max_length=200)
        p["description"] = normalize_text(p.get("description"), max_length=1000)
        p["address"] = normalize_address(p.get("address"), max_length=200)
        p["website"] = normalize_url(p.get("website"))
        p["opening_hours_raw"] = normalize_text(p.get("opening_hours_raw"))
        p["hours_source_url"] = normalize_url(p.get("hours_source_url"))

        cat = p.get("category_code", "")
        p["extra_categories"] = sorted(
            {
                ec
                for ec in (p.get("extra_categories") or [])
                if ec in CATEGORY_DEFAULTS and ec != cat
            }
        )

        # 3. Popularity score calculation
        p["popularity_score"] = compute_popularity_score(
            sitelinks=p.get("wikidata_sitelinks"),
            osm_tag_completeness=p.get("osm_tag_completeness") or 0.0,
            max_sitelinks=max_sl,
        )

        # 4. Hours and hours_status (DatabaseSchema.md §3.1)
        raw_hours = p.get("opening_hours_raw")
        defaults = CATEGORY_DEFAULTS.get(cat, {})

        if raw_hours:
            intervals = parse_opening_hours_to_intervals(raw_hours)
            if intervals:
                p["hours_status"] = "osm"
                p["opening_hours_intervals"] = intervals
            else:
                p["hours_status"] = "unknown"
                p["opening_hours_intervals"] = []
        elif defaults.get("default_opening_hours"):
            p["hours_status"] = "default"
            p["opening_hours_intervals"] = parse_opening_hours_to_intervals(
                defaults["default_opening_hours"]
            )
        else:
            p["hours_status"] = "unknown"
            p["opening_hours_intervals"] = []

        # 5. Fees and fee_status (DatabaseSchema.md §3.1, Issue #40)
        osm_key = (str(p.get("osm_type", "")), int(p.get("osm_id", 0)))
        if not p.get("fee_raw") and osm_key in _PAID_FEE_OVERRIDES:
            fee_status, fees = "unknown", []
        else:
            fee_status, fees = parse_fee_raw(p.get("fee_raw"), cat)
        p["fee_status"] = fee_status
        p["fees"] = fees

        # Omit raw_tags from cleaned output to keep file/diff size small and avoid PII (phone/email)
        p.pop("raw_tags", None)

    return deduped


def run_clean_pipeline(
    input_path: Path = Path("data/raw/collected_places.json"),
    output_path: Path = Path("data/processed/cleaned_places.json"),
) -> list[dict[str, Any]]:
    """Read raw places JSON, clean, and write to processed directory."""
    if not input_path.exists():
        raise FileNotFoundError(f"Input file not found: {input_path}")

    with open(input_path, encoding="utf-8") as f:
        raw_data = json.load(f)

    logger.info("Cleaning %d raw places from %s", len(raw_data), input_path)
    cleaned = clean_places_dataset(raw_data)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(cleaned, f, ensure_ascii=False, indent=2)

    logger.info(
        "Successfully wrote %d cleaned places to %s (dropped %d noisy places)",
        len(cleaned),
        output_path,
        len(raw_data) - len(cleaned),
    )
    return cleaned


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    run_clean_pipeline()
