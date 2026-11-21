"""Is a point in Istanbul? (WBS-3.1, issue #41; FR-19, Q-58)

The check uses the boundary of Istanbul province from #17, OpenStreetMap relation 223474
(ODbL, © OpenStreetMap contributors). `istanbul_boundary.json` is a byte-for-byte copy of
`data/scripts/istanbul_boundary.json`, because the Docker image holds only `backend/`; a test
fails when the two differ.

The province boundary includes the islands and the province's waters, so a point in the sea
off Istanbul counts as in Istanbul. Every corner of the boundary lies inside the database's
box (`ck_routes_accommodation_in_istanbul`), so a point accepted here is also accepted there.
"""

import json
from functools import cache
from pathlib import Path

BOUNDARY_PATH = Path(__file__).with_name("istanbul_boundary.json")

Ring = tuple[tuple[float, float], ...]  # (lon, lat) corners, as in GeoJSON


@cache
def boundary_ring() -> Ring:
    """The outer ring of the province (one GeoJSON Polygon), read once."""
    geometry = json.loads(BOUNDARY_PATH.read_text(encoding="utf-8"))
    return tuple((float(lon), float(lat)) for lon, lat in geometry["coordinates"][0])


def is_in_istanbul(lat: float, lon: float) -> bool:
    """Whether the point lies inside Istanbul province. Implements FR-19 (accommodation)."""
    return _inside(lon, lat, boundary_ring())


def _inside(x: float, y: float, ring: Ring) -> bool:
    """Ray casting: a ray from the point crosses the ring's edges an odd number of times."""
    inside = False
    x1, y1 = ring[-1]
    for x2, y2 in ring:
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
        x1, y1 = x2, y2
    return inside
