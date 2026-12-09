"""Collect Istanbul place data from OpenStreetMap (Overpass API) and Wikidata SPARQL.

Implements T-01 (WBS-1.1, D-01, FR-01, FR-02, FR-06) and rate-limit/caching
mitigation for R-08.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import time
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

import httpx2
from pydantic import BaseModel, Field

# Eight fixed place categories defined in the Rotala Database Schema (WBS-2.1 §3.1).
CATEGORIES: tuple[str, ...] = (
    "museum",
    "palace",
    "historic",
    "place_of_worship",
    "viewpoint",
    "park",
    "market",
    "attraction",
)

# Priority order when an OSM element matches multiple categories (Schema §6 Q-13b).
# Most specific first: Topkapı → palace with museum as extra;
# Ayasofya → place_of_worship with museum/historic as extra.
_CATEGORY_PRIORITY: tuple[str, ...] = (
    "palace",
    "place_of_worship",
    "museum",
    "market",
    "park",
    "viewpoint",
    "historic",
    "attraction",
)

OVERPASS_ENDPOINTS: tuple[str, ...] = (
    "https://overpass-api.de/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
)
WIKIDATA_SPARQL_ENDPOINT: str = "https://query.wikidata.org/sparql"
DEFAULT_USER_AGENT: str = (
    "RotalaDataCollector/0.1 "
    "(https://github.com/imSurme/rotala-blg411e; ITU BLG411E student project)"
)

_WIKIDATA_QID_RE = re.compile(r"Q[1-9][0-9]*")
_REQUIRED_WIKIDATA_CACHE_KEYS: tuple[str, ...] = ("is_human", "coord_lat", "coord_lon")
_WKT_POINT_RE = re.compile(
    r"^\s*Point\(\s*([+-]?\d+(?:\.\d+)?)\s+([+-]?\d+(?:\.\d+)?)\s*\)\s*$",
    re.IGNORECASE,
)
MAX_WIKIDATA_DISTANCE_KM: float = 1.0
_EARTH_RADIUS_KM: float = 6371.0
_LABEL_STOPWORDS: frozenset[str] = frozenset(
    {
        "and",
        "aziz",
        "bahce",
        "bahcesi",
        "basilica",
        "bazaar",
        "buyuk",
        "cami",
        "camii",
        "camisi",
        "carsi",
        "carsisi",
        "castle",
        "cathedral",
        "church",
        "efendi",
        "eski",
        "fortress",
        "garden",
        "haci",
        "hamam",
        "hamami",
        "han",
        "hani",
        "hisar",
        "hisari",
        "in",
        "istanbul",
        "kale",
        "kalesi",
        "kilise",
        "kilisesi",
        "kucuk",
        "kule",
        "kulesi",
        "market",
        "mescid",
        "mescidi",
        "mescit",
        "meydan",
        "meydani",
        "monastery",
        "mosque",
        "museum",
        "muze",
        "muzesi",
        "of",
        "palace",
        "park",
        "parki",
        "pasa",
        "saint",
        "saray",
        "sarayi",
        "square",
        "st",
        "sultan",
        "the",
        "tomb",
        "tower",
        "turbe",
        "turbesi",
        "ve",
        "yeni",
    }
)
_RETRYABLE_STATUS_CODES: frozenset[int] = frozenset({408, 429, 500, 502, 503, 504})

_WORSHIP_BUILDINGS: frozenset[str] = frozenset(
    {"mosque", "church", "cathedral", "chapel", "synagogue", "temple", "shrine"}
)
_PARK_LEISURE_VALUES: frozenset[str] = frozenset({"park", "garden", "nature_reserve"})
_MARKET_BUILDING_VALUES: frozenset[str] = frozenset({"bazaar", "marketplace"})
_HISTORIC_EXCLUDED_VALUES: frozenset[str] = frozenset({"no", "false", "0", "palace"})
_ATTRACTION_TOURISM_VALUES: frozenset[str] = frozenset(
    {"attraction", "theme_park", "gallery", "aquarium", "zoo", "artwork"}
)


class CollectionError(RuntimeError):
    """Raised when Overpass or Wikidata data collection fails after retries."""


@dataclass(frozen=True, slots=True)
class BoundingBox:
    """Geographic bounding box in WGS84 degrees (Schema §3.1 Istanbul check)."""

    min_lat: float = 40.7
    min_lon: float = 27.9
    max_lat: float = 41.7
    max_lon: float = 30.0

    def contains(self, lat: float, lon: float) -> bool:
        """Return True if (lat, lon) lies within the bounding box (inclusive)."""
        return self.min_lat <= lat <= self.max_lat and self.min_lon <= lon <= self.max_lon

    def to_overpass_bbox(self) -> str:
        """Format as Overpass QL `(south,west,north,east)` string."""
        return f"{self.min_lat},{self.min_lon},{self.max_lat},{self.max_lon}"


ISTANBUL_BBOX = BoundingBox()


class RawOsmPlace(BaseModel):
    """Normalized OpenStreetMap place extracted from Overpass API response.

    Implements T-01 (WBS-1.1, D-01).
    """

    osm_type: Literal["node", "way", "relation"]
    osm_id: int = Field(gt=0)
    name: str = Field(min_length=1, max_length=200)
    name_en: str | None = Field(default=None, max_length=200)
    category_code: str
    extra_categories: list[str] = Field(default_factory=list)
    lat: float
    lon: float
    wikidata_id: str | None = None
    opening_hours_raw: str | None = None
    fee_raw: str | None = None
    website: str | None = None
    address: str | None = Field(default=None, max_length=200)
    raw_tags: dict[str, str] = Field(default_factory=dict)


class WikidataEntity(BaseModel):
    """Metadata fetched from Wikidata SPARQL for a place entity (`Q...`).

    Implements T-01 (WBS-1.1, D-01).
    """

    wikidata_id: str
    label_tr: str | None = None
    label_en: str | None = None
    description_en: str | None = None
    description_tr: str | None = None
    sitelinks: int = Field(default=0, ge=0)
    official_website: str | None = None
    is_human: bool = False
    coord_lat: float | None = None
    coord_lon: float | None = None


class WikidataValidationIssue(BaseModel):
    """Flagged Wikidata link anomaly (P31=Q5, P625 distance > 1 km, label conflict, or dead Q-ID).

    Implements T-01 (WBS-1.3, FR-03, Issue #33).
    """

    osm_type: Literal["node", "way", "relation"]
    osm_id: int = Field(gt=0)
    place_name: str
    wikidata_id: str
    issue_type: Literal["is_human", "coordinate_mismatch", "label_conflict", "not_found"]
    detail: str
    distance_km: float | None = None


@dataclass(frozen=True, slots=True)
class WikidataAuditResult:
    """Result of auditing active place Wikidata links against SPARQL (Issue #33)."""

    issues: list[WikidataValidationIssue]
    unchecked_coords: int = 0


class CollectedPlaceRecord(BaseModel):
    """Combined OSM + Wikidata place record saved by WBS-1.1 for WBS-1.2 cleaning/loading.

    Implements T-01 (WBS-1.1, D-01).
    """

    osm_type: Literal["node", "way", "relation"]
    osm_id: int = Field(gt=0)
    wikidata_id: str | None = None
    name: str = Field(min_length=1, max_length=200)
    name_en: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=1000)
    category_code: str
    extra_categories: list[str] = Field(default_factory=list)
    lat: float
    lon: float
    address: str | None = Field(default=None, max_length=200)
    website: str | None = None
    wikidata_sitelinks: int | None = Field(default=None, ge=0)
    osm_tag_completeness: float = Field(default=0.0, ge=0.0, le=1.0)
    opening_hours_raw: str | None = None
    fee_raw: str | None = None
    raw_tags: dict[str, str] = Field(default_factory=dict)


def classify_osm_tags(tags: Mapping[str, str]) -> tuple[str, list[str]] | None:
    """Map OSM tags to `(main_category, extra_categories)` across the 8 schema categories.

    Implements T-01 (WBS-1.1, Schema §3.1 Q-13).
    """
    if not tags:
        return None

    tourism = tags.get("tourism", "").strip().lower()
    historic = tags.get("historic", "").strip().lower()
    amenity = tags.get("amenity", "").strip().lower()
    leisure = tags.get("leisure", "").strip().lower()
    building = tags.get("building", "").strip().lower()
    castle_type = tags.get("castle_type", "").strip().lower()
    shop = tags.get("shop", "").strip().lower()

    matched: set[str] = set()

    if historic == "palace" or castle_type == "palace" or building == "palace":
        matched.add("palace")

    if tourism == "museum" or amenity == "museum":
        matched.add("museum")

    if amenity == "place_of_worship" or building in _WORSHIP_BUILDINGS:
        matched.add("place_of_worship")

    if tourism == "viewpoint":
        matched.add("viewpoint")

    if leisure in _PARK_LEISURE_VALUES:
        matched.add("park")

    if (
        amenity == "marketplace"
        or shop == "mall"
        or tourism == "market"
        or historic == "bazaar"
        or building in _MARKET_BUILDING_VALUES
    ):
        matched.add("market")

    if historic and historic not in _HISTORIC_EXCLUDED_VALUES:
        matched.add("historic")

    if tourism in _ATTRACTION_TOURISM_VALUES:
        matched.add("attraction")

    if not matched:
        return None

    ordered = [cat for cat in _CATEGORY_PRIORITY if cat in matched]
    return ordered[0], ordered[1:]


def normalize_wikidata_id(raw_value: str | None) -> str | None:
    """Extract a canonical Wikidata Q-ID (`Q` followed by positive digits) or None.

    Implements T-01 (WBS-1.1, Schema §3.1 `ck_places_wikidata_id`).
    """
    if not raw_value:
        return None
    match = _WIKIDATA_QID_RE.search(raw_value.strip())
    return match.group(0) if match else None


def normalize_http_url(raw_url: str | None) -> str | None:
    """Normalize a URL to `http(s)://...` or return None if empty/unsafe.

    Implements T-01 (WBS-1.1, Schema §3.1 loader rule 4 & §4.2 security).
    """
    if not raw_url:
        return None
    cleaned = raw_url.strip()
    if not cleaned:
        return None

    if "://" not in cleaned:
        if ":" in cleaned.split("/", maxsplit=1)[0]:
            # Rejects schemes without `//` such as `javascript:alert(1)` or `mailto:...`
            return None
        cleaned = f"https://{cleaned}"

    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        return None
    return cleaned


def extract_address(tags: Mapping[str, str]) -> str | None:
    """Assemble a concise address string (<= 200 chars) from OSM `addr:*` tags.

    Implements T-01 (WBS-1.1, Schema §3.1).
    """
    full = tags.get("addr:full", "").strip()
    if full:
        return full[:200]

    street = tags.get("addr:street", "").strip()
    house_number = tags.get("addr:housenumber", "").strip()
    suburb = (tags.get("addr:suburb") or tags.get("addr:neighbourhood") or "").strip()
    district = (tags.get("addr:district") or tags.get("addr:city") or "").strip()

    street_line = f"{street} {house_number}".strip()
    parts = [part for part in (street_line, suburb, district) if part]
    if not parts:
        return None
    return ", ".join(parts)[:200]


def build_overpass_query(
    bbox: BoundingBox = ISTANBUL_BBOX,
    timeout_seconds: int = 60,
    area_code: str = "TR-34",
) -> str:
    """Build an Overpass QL query for all 8 Istanbul place categories scoped to TR-34.

    Uses `nwr` (nodes, ways, relations) with exact `["key"="value"]` tag selectors,
    restricted to the Istanbul administrative province (`area.ist`) together with a
    global `[bbox:...]` header so Overpass uses its primary B-tree tag index.

    Implements T-01 (WBS-1.1, FR-01).
    """
    box = bbox.to_overpass_bbox()
    return (
        f"[out:json][timeout:{timeout_seconds}][bbox:{box}];\n"
        f'area["ISO3166-2"="{area_code}"]->.ist;\n'
        "(\n"
        '  nwr["tourism"="museum"](area.ist);\n'
        '  nwr["historic"="palace"](area.ist);\n'
        '  nwr["castle_type"="palace"](area.ist);\n'
        '  nwr["building"="palace"](area.ist);\n'
        '  nwr["historic"="castle"](area.ist);\n'
        '  nwr["historic"="fort"](area.ist);\n'
        '  nwr["historic"="city_gate"](area.ist);\n'
        '  nwr["historic"="archaeological_site"](area.ist);\n'
        '  nwr["historic"="monument"](area.ist);\n'
        '  nwr["historic"="ruins"](area.ist);\n'
        '  nwr["historic"="aqueduct"](area.ist);\n'
        '  nwr["historic"="cistern"](area.ist);\n'
        '  nwr["historic"="tower"](area.ist);\n'
        '  nwr["amenity"="place_of_worship"]["wikidata"](area.ist);\n'
        '  nwr["tourism"="viewpoint"](area.ist);\n'
        '  nwr["leisure"="park"]["wikidata"](area.ist);\n'
        '  nwr["leisure"="garden"]["wikidata"](area.ist);\n'
        '  nwr["leisure"="nature_reserve"]["wikidata"](area.ist);\n'
        '  nwr["amenity"="marketplace"](area.ist);\n'
        '  nwr["shop"="mall"]["wikidata"](area.ist);\n'
        '  nwr["tourism"="attraction"]["wikidata"](area.ist);\n'
        '  nwr["tourism"="theme_park"](area.ist);\n'
        '  nwr["tourism"="gallery"]["wikidata"](area.ist);\n'
        '  nwr["tourism"="aquarium"](area.ist);\n'
        '  nwr["tourism"="zoo"](area.ist);\n'
        ");\n"
        "out center tags;"
    )


def parse_overpass_element(
    element: Mapping[str, Any],
    bbox: BoundingBox = ISTANBUL_BBOX,
) -> RawOsmPlace | None:
    """Validate and convert a raw Overpass element dict into a `RawOsmPlace` or None.

    Implements T-01 (WBS-1.1, D-01, Schema §3.1).
    """
    osm_type = element.get("type")
    if osm_type not in {"node", "way", "relation"}:
        return None

    raw_id = element.get("id")
    if not isinstance(raw_id, int) or raw_id <= 0:
        return None

    tags_obj = element.get("tags")
    if not isinstance(tags_obj, Mapping):
        return None
    tags: dict[str, str] = {str(k): str(v).strip() for k, v in tags_obj.items() if str(v).strip()}

    name = (tags.get("name") or tags.get("name:tr") or tags.get("name:en") or "").strip()
    if not name:
        return None

    classification = classify_osm_tags(tags)
    if classification is None:
        return None
    category_code, extra_categories = classification

    lat: float | None = None
    lon: float | None = None
    if "lat" in element and "lon" in element:
        lat = float(element["lat"])
        lon = float(element["lon"])
    elif isinstance(element.get("center"), Mapping):
        center = element["center"]
        if "lat" in center and "lon" in center:
            lat = float(center["lat"])
            lon = float(center["lon"])

    if lat is None or lon is None or not bbox.contains(lat, lon):
        return None

    name_en_raw = (tags.get("name:en") or tags.get("int_name") or "").strip()
    name_en = name_en_raw[:200] if name_en_raw else None

    wikidata_id = normalize_wikidata_id(tags.get("wikidata"))
    opening_hours_raw = tags.get("opening_hours") or None
    fee_raw = tags.get("fee") or tags.get("charge") or None
    website = normalize_http_url(
        tags.get("website") or tags.get("contact:website") or tags.get("url")
    )
    address = extract_address(tags)

    return RawOsmPlace(
        osm_type=osm_type,
        osm_id=raw_id,
        name=name[:200],
        name_en=name_en,
        category_code=category_code,
        extra_categories=extra_categories,
        lat=lat,
        lon=lon,
        wikidata_id=wikidata_id,
        opening_hours_raw=opening_hours_raw,
        fee_raw=fee_raw,
        website=website,
        address=address,
        raw_tags=tags,
    )


def parse_overpass_response(
    payload: Mapping[str, Any],
    bbox: BoundingBox = ISTANBUL_BBOX,
) -> list[RawOsmPlace]:
    """Parse an Overpass JSON payload into deduplicated, sorted `RawOsmPlace` items.

    Implements T-01 (WBS-1.1, D-01).
    """
    elements = payload.get("elements")
    if not isinstance(elements, Sequence):
        return []

    by_key: dict[tuple[str, int], RawOsmPlace] = {}
    for item in elements:
        if not isinstance(item, Mapping):
            continue
        parsed = parse_overpass_element(item, bbox=bbox)
        if parsed is not None:
            key = (parsed.osm_type, parsed.osm_id)
            if key not in by_key:
                by_key[key] = parsed

    return [by_key[k] for k in sorted(by_key)]


class OverpassCollector:
    """Collects Istanbul places from Overpass API with local file caching and endpoint fallback.

    Implements T-01 (WBS-1.1, D-01) and R-08 rate-limit mitigation.
    """

    def __init__(
        self,
        cache_path: Path,
        *,
        bbox: BoundingBox = ISTANBUL_BBOX,
        endpoints: Sequence[str] = OVERPASS_ENDPOINTS,
        timeout_seconds: int = 90,
        max_retries_per_endpoint: int = 3,
        backoff_seconds: float = 2.0,
        user_agent: str = DEFAULT_USER_AGENT,
        client: httpx2.Client | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.cache_path = cache_path
        self.bbox = bbox
        self.endpoints = tuple(endpoints)
        self.timeout_seconds = timeout_seconds
        self.max_retries_per_endpoint = max_retries_per_endpoint
        self.backoff_seconds = backoff_seconds
        self.user_agent = user_agent
        self._client = client
        self._sleep = sleep_fn
        self.last_used_cache: bool = False

    def collect(self, *, use_cache: bool = True) -> list[RawOsmPlace]:
        """Return parsed OSM places from cache (if enabled and present) or live Overpass API."""
        if use_cache and self.cache_path.exists():
            self.last_used_cache = True
            raw_payload = json.loads(self.cache_path.read_text(encoding="utf-8"))
            return parse_overpass_response(raw_payload, bbox=self.bbox)

        self.last_used_cache = False
        raw_payload = self._fetch_overpass_payload()
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_path.write_text(
            json.dumps(raw_payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return parse_overpass_response(raw_payload, bbox=self.bbox)

    def _fetch_overpass_payload(self) -> dict[str, Any]:
        query = build_overpass_query(self.bbox, timeout_seconds=self.timeout_seconds)
        headers = {"User-Agent": self.user_agent, "Accept": "application/json"}
        last_error: str = "no endpoints configured"

        owns_client = self._client is None
        client = self._client or httpx2.Client(timeout=float(self.timeout_seconds + 15))
        try:
            for endpoint in self.endpoints:
                for attempt in range(1, self.max_retries_per_endpoint + 1):
                    try:
                        max_att = self.max_retries_per_endpoint
                        print(
                            f"  -> POST {endpoint} (attempt {attempt}/{max_att})...",
                            flush=True,
                        )
                        response = client.post(
                            endpoint,
                            data={"data": query},
                            headers=headers,
                        )
                        if response.status_code == 200:
                            data = response.json()
                            if isinstance(data, dict):
                                return data
                        last_error = f"HTTP {response.status_code} from {endpoint}"
                        if response.status_code not in _RETRYABLE_STATUS_CODES:
                            break
                    except httpx2.HTTPError as exc:
                        last_error = f"{type(exc).__name__} from {endpoint}: {exc}"

                    print(f"  -> Overpass retry needed ({last_error})", flush=True)
                    if attempt < self.max_retries_per_endpoint:
                        self._sleep(self.backoff_seconds * attempt)
        finally:
            if owns_client:
                client.close()

        raise CollectionError(f"Overpass collection failed across all endpoints ({last_error})")


def build_wikidata_sparql_query(wikidata_ids: Sequence[str]) -> str:
    """Build a Wikidata SPARQL query for a batch of Q-IDs.

    Fetches Turkish/English labels, descriptions, sitelink count (`wikibase:sitelinks`),
    official website (`wdt:P856`), human instance check (`wdt:P31 wd:Q5`), and coordinate
    location (`wdt:P625`).

    Implements T-01 (WBS-1.1, WBS-1.3, D-01, Issue #33).
    """
    valid_ids = [qid for qid in (normalize_wikidata_id(x) for x in wikidata_ids) if qid]
    if not valid_ids:
        raise ValueError("build_wikidata_sparql_query requires at least one valid Wikidata Q-ID")

    values_clause = " ".join(f"wd:{qid}" for qid in valid_ids)
    return (
        "SELECT ?item ?label_tr ?label_en ?desc_tr ?desc_en ?sitelinks ?website "
        "?is_human ?coord WHERE {\n"
        f"  VALUES ?item {{ {values_clause} }}\n"
        "  BIND(EXISTS { ?item wdt:P31 wd:Q5 } AS ?is_human)\n"
        "  OPTIONAL { ?item wikibase:sitelinks ?sitelinks . }\n"
        "  OPTIONAL { ?item wdt:P856 ?website . }\n"
        "  OPTIONAL { ?item wdt:P625 ?coord . }\n"
        '  OPTIONAL { ?item rdfs:label ?label_tr FILTER(LANG(?label_tr) = "tr") }\n'
        '  OPTIONAL { ?item rdfs:label ?label_en FILTER(LANG(?label_en) = "en") }\n'
        '  OPTIONAL { ?item schema:description ?desc_tr FILTER(LANG(?desc_tr) = "tr") }\n'
        '  OPTIONAL { ?item schema:description ?desc_en FILTER(LANG(?desc_en) = "en") }\n'
        "}"
    )


def parse_wkt_point(wkt: str | None) -> tuple[float, float] | None:
    """Parse a Wikidata `wdt:P625` WKT `Point(lon lat)` literal into `(lat, lon)` (Issue #33)."""
    if not wkt or not isinstance(wkt, str):
        return None
    match = _WKT_POINT_RE.match(wkt)
    if not match:
        return None
    lon = float(match.group(1))
    lat = float(match.group(2))
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        return None
    return (lat, lon)


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Return great-circle distance in kilometers between two WGS84 points (Issue #33)."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2
    return 2.0 * _EARTH_RADIUS_KM * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def _fold_label(text: str) -> tuple[set[str], str]:
    folded = text.replace("İ", "i").replace("I", "i").replace("ı", "i").lower()
    ascii_text = "".join(
        ch for ch in unicodedata.normalize("NFKD", folded) if unicodedata.category(ch) != "Mn"
    )
    all_tokens = [tok for tok in re.findall(r"[a-z0-9]+", ascii_text) if len(tok) >= 2]
    meaningful = {tok for tok in all_tokens if tok not in _LABEL_STOPWORDS}
    tokens = meaningful if meaningful else set(all_tokens)
    compact = "".join(all_tokens)
    return tokens, compact


def labels_conflict(
    osm_names: Sequence[str | None],
    wikidata_labels: Sequence[str | None],
) -> bool:
    """Return True when OSM names and Wikidata labels share no meaningful tokens (Issue #33)."""
    osm_folded = [_fold_label(name) for name in osm_names if name and name.strip()]
    wd_folded = [_fold_label(lbl) for lbl in wikidata_labels if lbl and lbl.strip()]
    osm_folded = [(t, c) for t, c in osm_folded if t]
    wd_folded = [(t, c) for t, c in wd_folded if t]
    if not osm_folded or not wd_folded:
        return False

    for osm_tokens, osm_compact in osm_folded:
        for wd_tokens, wd_compact in wd_folded:
            if osm_tokens & wd_tokens:
                return False
            if (
                len(osm_compact) >= 4
                and len(wd_compact) >= 4
                and (osm_compact in wd_compact or wd_compact in osm_compact)
            ):
                return False
    return True


def validate_wikidata_links(
    osm_places: Sequence[RawOsmPlace],
    wikidata_map: Mapping[str, WikidataEntity],
    *,
    max_distance_km: float = MAX_WIKIDATA_DISTANCE_KM,
) -> list[WikidataValidationIssue]:
    """Audit linked Wikidata entities for P31=Q5, P625 distance > 1 km, and label conflicts.

    Implements T-01 (WBS-1.3, FR-03, Issue #33).
    """
    issues: list[WikidataValidationIssue] = []
    for place in osm_places:
        if not place.wikidata_id:
            continue
        wd = wikidata_map.get(place.wikidata_id)
        if wd is None:
            issues.append(
                WikidataValidationIssue(
                    osm_type=place.osm_type,
                    osm_id=place.osm_id,
                    place_name=place.name,
                    wikidata_id=place.wikidata_id,
                    issue_type="not_found",
                    detail=(
                        "Wikidata item not found via SPARQL (deleted, redirected, or unknown Q-ID)"
                    ),
                )
            )
            continue

        if wd.is_human:
            issues.append(
                WikidataValidationIssue(
                    osm_type=place.osm_type,
                    osm_id=place.osm_id,
                    place_name=place.name,
                    wikidata_id=wd.wikidata_id,
                    issue_type="is_human",
                    detail="Wikidata item has P31=Q5 (human); unlinked during merge",
                )
            )

        if wd.coord_lat is not None and wd.coord_lon is not None:
            dist_km = haversine_km(place.lat, place.lon, wd.coord_lat, wd.coord_lon)
            if dist_km > max_distance_km:
                issues.append(
                    WikidataValidationIssue(
                        osm_type=place.osm_type,
                        osm_id=place.osm_id,
                        place_name=place.name,
                        wikidata_id=wd.wikidata_id,
                        issue_type="coordinate_mismatch",
                        detail=(
                            f"Wikidata P625 is {dist_km:.2f} km from OSM "
                            f"(limit {max_distance_km:.1f} km)"
                        ),
                        distance_km=round(dist_km, 3),
                    )
                )

        if labels_conflict([place.name, place.name_en], [wd.label_tr, wd.label_en]):
            wd_desc = " / ".join(lbl for lbl in (wd.label_tr, wd.label_en) if lbl)
            issues.append(
                WikidataValidationIssue(
                    osm_type=place.osm_type,
                    osm_id=place.osm_id,
                    place_name=place.name,
                    wikidata_id=wd.wikidata_id,
                    issue_type="label_conflict",
                    detail=f"OSM '{place.name}' conflicts with Wikidata '{wd_desc}'",
                )
            )
    return issues


def count_unchecked_wikidata_coords(
    osm_places: Sequence[RawOsmPlace],
    wikidata_map: Mapping[str, WikidataEntity],
) -> int:
    """Count live non-human linked places lacking Wikidata P625 coordinates (#33)."""
    unchecked = 0
    for place in osm_places:
        if not place.wikidata_id:
            continue
        wd = wikidata_map.get(place.wikidata_id)
        if wd is not None and not wd.is_human and (wd.coord_lat is None or wd.coord_lon is None):
            unchecked += 1
    return unchecked


def format_wikidata_audit_report(
    issues: Sequence[WikidataValidationIssue],
    *,
    unchecked_coords: int = 0,
) -> str:
    """Format Wikidata link validation findings as Markdown (Issue #33)."""
    if not issues:
        if unchecked_coords > 0:
            return (
                f"No Wikidata link issues detected "
                f"({unchecked_coords} linked place(s) unchecked for P625 coordinates)."
            )
        return "No Wikidata link issues detected."
    lines = [
        "| OSM Key | Place | Wikidata ID | Issue | Detail |",
        "|---|---|---|---|---|",
    ]
    for item in issues:
        lines.append(
            f"| `{item.osm_type}/{item.osm_id}` | {item.place_name} | `{item.wikidata_id}` "
            f"| `{item.issue_type}` | {item.detail} |"
        )
    if unchecked_coords > 0:
        lines.append(
            f"\nUnchecked for P625 coordinates (no Wikidata coordinate): {unchecked_coords}"
        )
    return "\n".join(lines)


def _places_to_audit_osm(places: Sequence[Mapping[str, Any]]) -> list[RawOsmPlace]:
    """Build `RawOsmPlace` items for auditing using only independent OSM names (#33, #122).

    `cleaned_places.json` may carry a `name_en` copied from Wikidata during merge, so `name_en`
    is taken only from `raw_tags` (`name:en` / `int_name`) when present and otherwise omitted.
    """
    osm_places: list[RawOsmPlace] = []
    for raw in places:
        if raw.get("is_active") is False:
            continue
        qid = normalize_wikidata_id(raw.get("wikidata_id"))
        if qid is None:
            continue
        raw_tags = raw.get("raw_tags")
        independent_name_en: str | None = None
        if isinstance(raw_tags, Mapping):
            osm_en = (raw_tags.get("name:en") or raw_tags.get("int_name") or "").strip()
            independent_name_en = osm_en[:200] if osm_en else None
        osm_places.append(
            RawOsmPlace(
                osm_type=raw["osm_type"],
                osm_id=int(raw["osm_id"]),
                name=str(raw["name"])[:200],
                name_en=independent_name_en,
                category_code=str(raw.get("category_code") or "historic"),
                lat=float(raw["lat"]),
                lon=float(raw["lon"]),
                wikidata_id=qid,
            )
        )
    return osm_places


def audit_places_wikidata(
    places: Sequence[Mapping[str, Any]],
    *,
    cache_path: Path,
    use_cache: bool = True,
    batch_size: int = 50,
    max_distance_km: float = MAX_WIKIDATA_DISTANCE_KM,
    client: httpx2.Client | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> WikidataAuditResult:
    """Audit active place records (e.g. `cleaned_places.json`) against Wikidata SPARQL.

    Implements T-01 (WBS-1.3, FR-03, Issue #33).
    """
    osm_places = _places_to_audit_osm(places)
    collector = WikidataCollector(
        cache_path=cache_path,
        batch_size=batch_size,
        client=client,
        sleep_fn=sleep_fn,
    )
    qids = [p.wikidata_id for p in osm_places if p.wikidata_id is not None]
    wikidata_map = collector.collect(qids, use_cache=use_cache)
    issues = validate_wikidata_links(osm_places, wikidata_map, max_distance_km=max_distance_km)
    unchecked_coords = count_unchecked_wikidata_coords(osm_places, wikidata_map)
    return WikidataAuditResult(issues=issues, unchecked_coords=unchecked_coords)


def parse_wikidata_response(payload: Mapping[str, Any]) -> dict[str, WikidataEntity]:
    """Parse a Wikidata SPARQL JSON response into `WikidataEntity` objects keyed by Q-ID.

    Implements T-01 (WBS-1.1, WBS-1.3, D-01).
    """
    results = payload.get("results")
    if not isinstance(results, Mapping):
        return {}
    bindings = results.get("bindings")
    if not isinstance(bindings, Sequence):
        return {}

    entities: dict[str, WikidataEntity] = {}
    for row in bindings:
        if not isinstance(row, Mapping):
            continue
        item_uri = _binding_str(row, "item")
        qid = normalize_wikidata_id(item_uri)
        if qid is None:
            continue

        sitelinks_str = _binding_str(row, "sitelinks")
        try:
            sitelinks = max(0, int(sitelinks_str)) if sitelinks_str else 0
        except ValueError:
            sitelinks = 0

        label_tr = _binding_str(row, "label_tr")
        label_en = _binding_str(row, "label_en")
        desc_en = _binding_str(row, "desc_en")
        desc_tr = _binding_str(row, "desc_tr")
        website = normalize_http_url(_binding_str(row, "website"))
        is_human = (_binding_str(row, "is_human") or "").lower() == "true"
        coord = parse_wkt_point(_binding_str(row, "coord"))

        # `VALUES ?item` always emits a row even for deleted or redirected Q-IDs, where every
        # optional binding (including `wikibase:sitelinks`) is absent. Omit those phantom rows so
        # dead links surface as `not_found` during validation (#33, #122).
        if not is_human and not any(
            (sitelinks_str, label_tr, label_en, desc_tr, desc_en, website, coord)
        ):
            continue

        existing = entities.get(qid)
        if existing is None:
            entities[qid] = WikidataEntity(
                wikidata_id=qid,
                label_tr=label_tr[:200] if label_tr else None,
                label_en=label_en[:200] if label_en else None,
                description_en=desc_en[:1000] if desc_en else None,
                description_tr=desc_tr[:1000] if desc_tr else None,
                sitelinks=sitelinks,
                official_website=website,
                is_human=is_human,
                coord_lat=coord[0] if coord is not None else None,
                coord_lon=coord[1] if coord is not None else None,
            )
        else:
            # Merge additional bindings (e.g. multiple P856 website or P625 coord statements)
            if existing.official_website is None and website is not None:
                existing.official_website = website
            if sitelinks > existing.sitelinks:
                existing.sitelinks = sitelinks
            if is_human:
                existing.is_human = True
            if existing.coord_lat is None and coord is not None:
                existing.coord_lat, existing.coord_lon = coord

    return entities


def _binding_str(row: Mapping[str, Any], key: str) -> str | None:
    cell = row.get(key)
    if not isinstance(cell, Mapping):
        return None
    val = cell.get("value")
    if not isinstance(val, str):
        return None
    stripped = val.strip()
    return stripped if stripped else None


class WikidataCollector:
    """Collects Wikidata entity metadata in batches with local caching and retry backoff.

    Implements T-01 (WBS-1.1, D-01) and R-08 rate-limit mitigation.
    """

    def __init__(
        self,
        cache_path: Path,
        *,
        endpoint: str = WIKIDATA_SPARQL_ENDPOINT,
        batch_size: int = 50,
        timeout_seconds: int = 45,
        max_retries: int = 3,
        backoff_seconds: float = 2.0,
        user_agent: str = DEFAULT_USER_AGENT,
        client: httpx2.Client | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.cache_path = cache_path
        self.endpoint = endpoint
        self.batch_size = max(1, batch_size)
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.backoff_seconds = backoff_seconds
        self.user_agent = user_agent
        self._client = client
        self._sleep = sleep_fn
        self.last_used_cache: bool = False

    def collect(
        self,
        wikidata_ids: Sequence[str],
        *,
        use_cache: bool = True,
    ) -> dict[str, WikidataEntity]:
        """Fetch `WikidataEntity` mappings for the given Q-IDs, using cache when available."""
        self.last_used_cache = False
        unique_ids = sorted(
            {qid for qid in (normalize_wikidata_id(x) for x in wikidata_ids) if qid is not None}
        )
        if not unique_ids:
            return {}

        cached: dict[str, WikidataEntity] = {}
        stale_count = 0
        if use_cache and self.cache_path.exists():
            raw_cached = json.loads(self.cache_path.read_text(encoding="utf-8"))
            if isinstance(raw_cached, Mapping):
                for qid, data in raw_cached.items():
                    if not isinstance(data, Mapping):
                        continue
                    if all(key in data for key in _REQUIRED_WIKIDATA_CACHE_KEYS):
                        cached[qid] = WikidataEntity.model_validate(data)
                    else:
                        stale_count += 1
        if stale_count > 0:
            print(
                f"  -> Refreshing {stale_count} legacy cached Wikidata entries lacking "
                f"P31/P625 fields in {self.cache_path.name}...",
                flush=True,
            )

        missing_ids = [qid for qid in unique_ids if qid not in cached]
        if not missing_ids and use_cache:
            self.last_used_cache = True
            return {qid: cached[qid] for qid in unique_ids if qid in cached}

        if use_cache and any(qid in cached for qid in unique_ids):
            self.last_used_cache = True

        ids_to_fetch = missing_ids if use_cache else unique_ids
        fetched = self._fetch_batches(ids_to_fetch)

        combined = {**cached, **fetched} if use_cache else fetched
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        serialized = {qid: combined[qid].model_dump() for qid in sorted(combined)}
        self.cache_path.write_text(
            json.dumps(serialized, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return {qid: combined[qid] for qid in unique_ids if qid in combined}

    def _fetch_batches(self, qids: Sequence[str]) -> dict[str, WikidataEntity]:
        headers = {
            "User-Agent": self.user_agent,
            "Accept": "application/sparql-results+json",
        }
        collected: dict[str, WikidataEntity] = {}

        owns_client = self._client is None
        client = self._client or httpx2.Client(timeout=float(self.timeout_seconds))
        total_batches = (len(qids) + self.batch_size - 1) // self.batch_size
        try:
            for batch_idx, start in enumerate(range(0, len(qids), self.batch_size), start=1):
                batch = qids[start : start + self.batch_size]
                print(
                    f"  -> Wikidata batch {batch_idx}/{total_batches} ({len(batch)} Q-IDs)...",
                    flush=True,
                )
                query = build_wikidata_sparql_query(batch)
                batch_entities = self._execute_batch_query(client, query, headers)
                collected.update(batch_entities)
        finally:
            if owns_client:
                client.close()

        return collected

    def _execute_batch_query(
        self,
        client: httpx2.Client,
        query: str,
        headers: Mapping[str, str],
    ) -> dict[str, WikidataEntity]:
        last_error = "unknown error"
        for attempt in range(1, self.max_retries + 1):
            try:
                response = client.get(
                    self.endpoint,
                    params={"query": query, "format": "json"},
                    headers=headers,
                )
                if response.status_code == 200:
                    payload = response.json()
                    if isinstance(payload, Mapping):
                        return parse_wikidata_response(payload)
                last_error = f"HTTP {response.status_code}"
                if response.status_code not in _RETRYABLE_STATUS_CODES:
                    break
            except httpx2.HTTPError as exc:
                last_error = f"{type(exc).__name__}: {exc}"

            if attempt < self.max_retries:
                self._sleep(self.backoff_seconds * attempt)

        raise CollectionError(f"Wikidata SPARQL query failed after retries ({last_error})")


def compute_osm_tag_completeness(tags: Mapping[str, str]) -> float:
    """Compute a normalized [0.0, 1.0] tag completeness score for D-01 Top-100 ranking.

    Evaluates 7 signals: local name, English name, Wikidata link, opening hours,
    website, fee/charge tag, and address/description.

    Implements T-01 (WBS-1.1, D-01).
    """
    if not tags:
        return 0.0

    checks = (
        bool(tags.get("name") or tags.get("name:tr")),
        bool(tags.get("name:en") or tags.get("int_name")),
        bool(normalize_wikidata_id(tags.get("wikidata"))),
        bool(tags.get("opening_hours")),
        bool(tags.get("website") or tags.get("contact:website") or tags.get("url")),
        bool(tags.get("fee") or tags.get("charge")),
        bool(
            tags.get("addr:street")
            or tags.get("addr:district")
            or tags.get("addr:full")
            or tags.get("description")
        ),
    )
    return round(sum(1 for passed in checks if passed) / len(checks), 4)


class CategoryCoverage(BaseModel):
    """Per-category coverage metrics and completeness status (Issue #8, #34, FR-06)."""

    category_code: str
    place_count: int = Field(ge=0)
    with_opening_hours: int = Field(ge=0)
    with_fee_info: int = Field(ge=0)
    with_wikidata_id: int = Field(ge=0)
    is_complete: bool = True
    used_cached_files: bool = False
    status_note: str | None = None


def build_coverage_report(
    records: Sequence[CollectedPlaceRecord],
    *,
    used_cached_files: bool = False,
) -> list[CategoryCoverage]:
    """Compute per-category counts and FR-06 completeness status.

    A category is marked `is_complete = False` if cached raw files were used (`FR-06`,
    `UC-09` A1) or if 0 places were collected for that category (`FR-02`).

    Implements T-01 (WBS-1.1, WBS-1.2, FR-02, FR-06, Issue #8, Issue #34).
    """
    by_category: dict[str, list[CollectedPlaceRecord]] = {cat: [] for cat in _CATEGORY_PRIORITY}
    for rec in records:
        by_category.setdefault(rec.category_code, []).append(rec)

    report: list[CategoryCoverage] = []
    for cat in _CATEGORY_PRIORITY:
        items = by_category.get(cat, [])
        reasons: list[str] = []
        if used_cached_files:
            reasons.append("used cached raw files")
        if len(items) == 0:
            reasons.append("0 places collected")

        is_complete = len(reasons) == 0
        report.append(
            CategoryCoverage(
                category_code=cat,
                place_count=len(items),
                with_opening_hours=sum(1 for p in items if p.opening_hours_raw is not None),
                with_fee_info=sum(1 for p in items if p.fee_raw is not None),
                with_wikidata_id=sum(1 for p in items if p.wikidata_id is not None),
                is_complete=is_complete,
                used_cached_files=used_cached_files,
                status_note="; ".join(reasons) if reasons else None,
            )
        )
    return report


def format_coverage_report(report: Sequence[CategoryCoverage]) -> str:
    """Format the per-category coverage report and FR-06 completeness status as Markdown."""
    lines = [
        "| Category | Places | Opening Hours | Fee Info | Wikidata ID | Status |",
        "|---|---:|---:|---:|---:|---|",
    ]
    total_places = 0
    total_hours = 0
    total_fees = 0
    total_wikidata = 0
    incomplete_cats: list[str] = []
    for row in report:
        total_places += row.place_count
        total_hours += row.with_opening_hours
        total_fees += row.with_fee_info
        total_wikidata += row.with_wikidata_id
        if row.is_complete:
            status_str = "complete"
        else:
            incomplete_cats.append(row.category_code)
            status_str = f"incomplete ({row.status_note})" if row.status_note else "incomplete"
        lines.append(
            f"| `{row.category_code}` | {row.place_count} | "
            f"{row.with_opening_hours} | {row.with_fee_info} | {row.with_wikidata_id} | "
            f"{status_str} |"
        )
    lines.append(
        f"| **Total** | **{total_places}** | "
        f"**{total_hours}** | **{total_fees}** | **{total_wikidata}** | "
        f"**{'complete' if not incomplete_cats else 'incomplete'}** |"
    )
    if incomplete_cats:
        joined = ", ".join(incomplete_cats)
        lines.append(f"\nIncomplete categories (no deactivation per FR-06): {joined}")
    return "\n".join(lines)


def merge_osm_and_wikidata(
    osm_places: Sequence[RawOsmPlace],
    wikidata_map: Mapping[str, WikidataEntity],
) -> list[CollectedPlaceRecord]:
    """Merge `RawOsmPlace` records with `WikidataEntity` metadata.

    Implements T-01 (WBS-1.1, D-01).
    """
    merged: list[CollectedPlaceRecord] = []
    for place in osm_places:
        wd = wikidata_map.get(place.wikidata_id) if place.wikidata_id else None
        effective_qid = place.wikidata_id
        if wd is not None and wd.is_human:
            effective_qid = None
            wd = None

        name_en = place.name_en or (wd.label_en if wd else None)
        description = (
            (wd.description_en or wd.description_tr)
            if wd
            else (place.raw_tags.get("description:en") or place.raw_tags.get("description"))
        )
        website = place.website or (wd.official_website if wd else None)
        sitelinks = wd.sitelinks if wd is not None else None
        completeness = compute_osm_tag_completeness(place.raw_tags)

        merged.append(
            CollectedPlaceRecord(
                osm_type=place.osm_type,
                osm_id=place.osm_id,
                wikidata_id=effective_qid,
                name=place.name,
                name_en=name_en[:200] if name_en else None,
                description=description[:1000] if description else None,
                category_code=place.category_code,
                extra_categories=list(place.extra_categories),
                lat=place.lat,
                lon=place.lon,
                address=place.address,
                website=website,
                wikidata_sitelinks=sitelinks,
                osm_tag_completeness=completeness,
                opening_hours_raw=place.opening_hours_raw,
                fee_raw=place.fee_raw,
                raw_tags=dict(place.raw_tags),
            )
        )
    return merged


def _find_latest_cached_file(output_dir: Path, prefix: str) -> Path | None:
    """Return the most recent cached JSON file matching `<prefix>*.json` in `output_dir`."""
    candidates = sorted(
        (p for p in output_dir.glob(f"{prefix}*.json") if p.is_file()),
        key=lambda p: p.name,
        reverse=True,
    )
    return candidates[0] if candidates else None


def collect_istanbul_places(
    output_dir: Path,
    *,
    use_cache: bool = True,
    batch_size: int = 50,
    collection_date: date | None = None,
    client: httpx2.Client | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> list[CollectedPlaceRecord]:
    """Execute the full WBS-1.1 collection pipeline (Overpass + Wikidata) and save outputs.

    Writes:
    - `<output_dir>/overpass_places_<YYYY-MM-DD>.json`: dated raw Overpass API response cache
    - `<output_dir>/wikidata_entities_<YYYY-MM-DD>.json`: dated cached Wikidata entity dictionary
    - `<output_dir>/collected_places.json`: merged `CollectedPlaceRecord` list for WBS-1.2
    - `<output_dir>/coverage_report.json`: per-category coverage breakdown and FR-06 status

    Implements T-01 (WBS-1.1, D-01, FR-02, FR-06, UC-09 A1, R-08).
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    date_str = (collection_date or datetime.now(UTC).date()).isoformat()
    overpass_cache = output_dir / f"overpass_places_{date_str}.json"
    wikidata_cache = output_dir / f"wikidata_entities_{date_str}.json"
    combined_output = output_dir / "collected_places.json"
    report_output = output_dir / "coverage_report.json"
    audit_output = output_dir / "wikidata_audit_report.json"
    used_cached_fallback = False

    print("[1/3] Collecting Istanbul OSM places via Overpass...", flush=True)
    overpass_collector = OverpassCollector(
        cache_path=overpass_cache,
        client=client,
        sleep_fn=sleep_fn,
    )
    try:
        osm_places = overpass_collector.collect(use_cache=use_cache)
    except CollectionError:
        fallback_op = _find_latest_cached_file(output_dir, "overpass_places")
        if fallback_op is None:
            raise
        print(f"  -> Overpass failed; falling back to cached {fallback_op} (UC-09 A1)", flush=True)
        used_cached_fallback = True
        raw_payload = json.loads(fallback_op.read_text(encoding="utf-8"))
        osm_places = parse_overpass_response(raw_payload, bbox=overpass_collector.bbox)
    print(f"      Parsed {len(osm_places)} OSM places inside Istanbul bounding box.", flush=True)

    qids = [p.wikidata_id for p in osm_places if p.wikidata_id is not None]
    print(f"[2/3] Enriching {len(set(qids))} unique Wikidata Q-IDs via SPARQL...", flush=True)
    wikidata_collector = WikidataCollector(
        cache_path=wikidata_cache,
        batch_size=batch_size,
        client=client,
        sleep_fn=sleep_fn,
    )
    try:
        wikidata_map = wikidata_collector.collect(qids, use_cache=use_cache)
    except CollectionError:
        fallback_wd = _find_latest_cached_file(output_dir, "wikidata_entities")
        if fallback_wd is None:
            raise
        print(f"  -> Wikidata failed; falling back to cached {fallback_wd} (UC-09 A1)", flush=True)
        used_cached_fallback = True
        raw_wd = json.loads(fallback_wd.read_text(encoding="utf-8"))
        wikidata_map = (
            {
                qid: WikidataEntity.model_validate(data)
                for qid, data in raw_wd.items()
                if isinstance(data, Mapping)
            }
            if isinstance(raw_wd, Mapping)
            else {}
        )

    print("[3/3] Merging OSM and Wikidata records...", flush=True)
    wikidata_issues = validate_wikidata_links(osm_places, wikidata_map)
    audit_output.write_text(
        json.dumps([item.model_dump() for item in wikidata_issues], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(
        f"      Audited Wikidata links: {len(wikidata_issues)} issue(s) -> {audit_output}",
        flush=True,
    )
    records = merge_osm_and_wikidata(osm_places, wikidata_map)
    combined_output.write_text(
        json.dumps([r.model_dump() for r in records], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    used_cached_files = (
        used_cached_fallback
        or overpass_collector.last_used_cache
        or wikidata_collector.last_used_cache
    )
    coverage = build_coverage_report(records, used_cached_files=used_cached_files)
    report_output.write_text(
        json.dumps([row.model_dump() for row in coverage], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print("\n" + format_coverage_report(coverage) + "\n", flush=True)
    print(f"[DONE] Saved {len(records)} places to {combined_output}", flush=True)
    return records


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for WBS-1.1 place data collection."""
    parser = argparse.ArgumentParser(
        description="Collect Istanbul places from OpenStreetMap (Overpass) and Wikidata (WBS-1.1)."
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("data/raw"),
        help="Directory for cached raw responses and collected_places.json (default: data/raw)",
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Bypass existing cache files in --output-dir and fetch fresh data from APIs",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=50,
        help="Number of Wikidata Q-IDs per SPARQL batch query (default: 50)",
    )
    parser.add_argument(
        "--date",
        type=date.fromisoformat,
        default=None,
        help="Collection date in YYYY-MM-DD format for raw cache filenames (default: today UTC)",
    )
    parser.add_argument(
        "--audit-cleaned",
        type=Path,
        default=None,
        help="Audit active Wikidata links in a cleaned_places.json file against SPARQL (#33)",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.audit_cleaned is not None:
        date_str = (args.date or datetime.now(UTC).date()).isoformat()
        raw_places = json.loads(args.audit_cleaned.read_text(encoding="utf-8"))
        audit = audit_places_wikidata(
            raw_places,
            cache_path=args.output_dir / f"wikidata_entities_{date_str}.json",
            use_cache=not args.refresh,
            batch_size=args.batch_size,
        )
        print(
            format_wikidata_audit_report(
                audit.issues,
                unchecked_coords=audit.unchecked_coords,
            )
        )
        return 0

    records = collect_istanbul_places(
        output_dir=args.output_dir,
        use_cache=not args.refresh,
        batch_size=args.batch_size,
        collection_date=args.date,
    )
    with_wikidata = sum(1 for r in records if r.wikidata_id is not None)
    print(
        f"Collected {len(records)} Istanbul places "
        f"({with_wikidata} linked to Wikidata) -> {args.output_dir / 'collected_places.json'}"
    )
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
