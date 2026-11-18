"""Is a point in Istanbul? The province boundary from #17 (WBS-3.1, issue #41; FR-19, Q-58)."""

from pathlib import Path

import pytest

from app.geo import istanbul

REPOSITORY = Path(__file__).resolve().parents[3]
DATA_BOUNDARY = REPOSITORY / "data" / "scripts" / "istanbul_boundary.json"

# ck_routes_accommodation_in_istanbul (app/models/rules.py: inside_istanbul)
DATABASE_BOX = {"lon": (27.9, 30.0), "lat": (40.7, 41.7)}


@pytest.mark.parametrize(
    ("place", "lat", "lon"),
    [
        ("Taksim", 41.0369, 28.9850),
        ("Sultanahmet", 41.0054, 28.9768),
        ("Kadıköy", 40.9900, 29.0300),
        ("Büyükada (Princes' Islands)", 40.8580, 29.1220),
        ("Şile", 41.1750, 29.6130),
        ("Silivri", 41.0739, 28.2464),
    ],
)
def test_places_in_istanbul_are_inside(place: str, lat: float, lon: float) -> None:
    assert istanbul.is_in_istanbul(lat, lon), place


@pytest.mark.parametrize(
    ("place", "lat", "lon"),
    [
        ("Ankara", 39.93, 32.86),
        ("Gebze (Kocaeli, inside the database's box)", 40.8027, 29.4307),
        ("İzmit (Kocaeli, inside the database's box)", 40.7654, 29.9408),
        ("Marmara Ereğlisi (Tekirdağ, inside the database's box)", 40.9700, 27.9550),
        ("Çorlu (Tekirdağ)", 41.1590, 27.8000),
        ("lat and lon swapped (Taksim)", 28.9850, 41.0369),
    ],
)
def test_places_outside_istanbul_are_outside(place: str, lat: float, lon: float) -> None:
    assert not istanbul.is_in_istanbul(lat, lon), place


def test_every_point_inside_also_passes_the_database_check() -> None:
    # The box is convex, so a ring whose corners all lie in it lies in it as a whole.
    ring = istanbul.boundary_ring()

    assert len(ring) > 1000
    assert all(DATABASE_BOX["lon"][0] <= lon <= DATABASE_BOX["lon"][1] for lon, _ in ring)
    assert all(DATABASE_BOX["lat"][0] <= lat <= DATABASE_BOX["lat"][1] for _, lat in ring)


def test_the_backend_copy_matches_the_data_file() -> None:
    # The Docker image holds only backend/, so the boundary is copied. When #17's file
    # changes, copy it again: cp data/scripts/istanbul_boundary.json backend/app/geo/
    assert istanbul.BOUNDARY_PATH.read_bytes() == DATA_BOUNDARY.read_bytes()
