"""Area labels for the route prompt, computed from a place's location (WBS-4.3, issue #189).

The prompt used to carry only district names, so the LLM guessed which districts are near each
other, and days mixed far-apart places. Each candidate now gets the name of an area: a small,
fixed set of named areas, each with one or more centres. A place belongs to the area of the
nearest centre on its side of the Bosphorus; a place farther than `OUTER_RADIUS_KM` from every
centre belongs to the outer districts of its side. The Princes' Islands come from candidate
selection's island test (`is_princes_island`, Q-38).

Only the label reaches the LLM, never the coordinates (NFR-15: no location data beyond what the
prompt needs). `NEIGHBOURS` tells the LLM which areas can share a day: next to each other on
land, or across the Bosphorus where a ferry or a bridge is right there.
"""

import math
from collections.abc import Iterable
from itertools import pairwise
from typing import Literal

from app.candidates.selection import is_princes_island

AreaName = Literal[
    "Historic Peninsula",
    "Fener-Balat-Eyüp",
    "Beyoğlu-Galata",
    "Beşiktaş-Ortaköy",
    "Upper Bosphorus",
    "Üsküdar",
    "Kadıköy",
    "Asian Bosphorus",
    "Princes' Islands",
    "Outer districts (European side)",
    "Outer districts (Asian side)",
]

OUTER_EUROPEAN: AreaName = "Outer districts (European side)"
OUTER_ASIAN: AreaName = "Outer districts (Asian side)"
ISLANDS: AreaName = "Princes' Islands"

# A place farther than this from every centre of its side is in the outer districts.
OUTER_RADIUS_KM = 4.0
_KM_PER_DEGREE = 111.2

# Centres (lat, lon) of each area, by side; several centres follow an area's shape.
_EUROPEAN_CENTRES: dict[AreaName, tuple[tuple[float, float], ...]] = {
    "Historic Peninsula": ((41.0080, 28.9770), (41.0160, 28.9580), (41.0000, 28.9320)),
    "Fener-Balat-Eyüp": ((41.0300, 28.9480), (41.0480, 28.9340)),
    "Beyoğlu-Galata": ((41.0290, 28.9770), (41.0360, 28.9850)),
    "Beşiktaş-Ortaköy": ((41.0430, 29.0080), (41.0480, 29.0260)),
    "Upper Bosphorus": ((41.0800, 29.0450), (41.1100, 29.0550), (41.1650, 29.0570)),
}
_ASIAN_CENTRES: dict[AreaName, tuple[tuple[float, float], ...]] = {
    "Üsküdar": ((41.0260, 29.0150), (41.0420, 29.0380)),
    "Kadıköy": ((40.9900, 29.0250), (40.9750, 29.0550)),
    "Asian Bosphorus": ((41.0800, 29.0660), (41.1350, 29.0950), (41.1750, 29.0900)),
}

# The middle of the Bosphorus as (lat, lon) points from south to north; east of it is Asia.
# South of the first point the line goes on to the Sea of Marmara, north of the last to the
# Black Sea.
_BOSPHORUS = (
    (41.010, 28.995),
    (41.025, 28.993),
    (41.040, 29.018),
    (41.047, 29.035),
    (41.070, 29.053),
    (41.085, 29.062),  # Rumeli Hisarı / Anadolu Hisarı
    (41.100, 29.061),  # Emirgan / Kanlıca: the strait bends west here (Celil on #194)
    (41.110, 29.068),
    (41.140, 29.080),
    (41.170, 29.077),
    (41.230, 29.125),
)

NEIGHBOURS: dict[AreaName, tuple[AreaName, ...]] = {
    "Historic Peninsula": ("Fener-Balat-Eyüp", "Beyoğlu-Galata"),
    "Fener-Balat-Eyüp": ("Historic Peninsula", "Beyoğlu-Galata"),
    "Beyoğlu-Galata": ("Historic Peninsula", "Fener-Balat-Eyüp", "Beşiktaş-Ortaköy"),
    "Beşiktaş-Ortaköy": ("Beyoğlu-Galata", "Upper Bosphorus", "Üsküdar"),
    "Upper Bosphorus": ("Beşiktaş-Ortaköy", "Asian Bosphorus"),
    "Üsküdar": ("Beşiktaş-Ortaköy", "Kadıköy", "Asian Bosphorus"),
    "Kadıköy": ("Üsküdar",),
    "Asian Bosphorus": ("Upper Bosphorus", "Üsküdar"),
    ISLANDS: (),
    OUTER_EUROPEAN: (),
    OUTER_ASIAN: (),
}
AREA_NAMES: tuple[AreaName, ...] = tuple(NEIGHBOURS)


def is_asian_side(lat: float, lon: float) -> bool:
    """Whether a point lies east of the middle of the Bosphorus (or of its line into the seas)."""
    if lat <= _BOSPHORUS[0][0]:
        return lon > _BOSPHORUS[0][1]
    for (lat1, lon1), (lat2, lon2) in pairwise(_BOSPHORUS):
        if lat <= lat2:
            return lon > lon1 + (lat - lat1) / (lat2 - lat1) * (lon2 - lon1)
    return lon > _BOSPHORUS[-1][1]


def _km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    # Equirectangular: exact enough within a city.
    dx = (lon2 - lon1) * math.cos(math.radians((lat1 + lat2) / 2))
    return math.hypot(lat2 - lat1, dx) * _KM_PER_DEGREE


def area_of(lat: float, lon: float) -> AreaName:
    """The area of a place: the nearest centre on its side of the Bosphorus. Implements FR-24
    (issue #189: areas computed by code, not guessed by the LLM)."""
    if is_princes_island(lat, lon):
        return ISLANDS
    asian = is_asian_side(lat, lon)
    centres = _ASIAN_CENTRES if asian else _EUROPEAN_CENTRES
    distance, area = min(
        (_km(lat, lon, c_lat, c_lon), name)
        for name, points in centres.items()
        for c_lat, c_lon in points
    )
    if distance > OUTER_RADIUS_KM:
        return OUTER_ASIAN if asian else OUTER_EUROPEAN
    return area


def area_neighbours(areas: Iterable[AreaName]) -> dict[AreaName, list[AreaName]]:
    """The neighbours of each given area among the given areas, in `AREA_NAMES` order, for the
    prompt (only the areas of the candidates, to keep it small)."""
    present = set(areas)
    return {
        area: [n for n in NEIGHBOURS[area] if n in present]
        for area in AREA_NAMES
        if area in present
    }
