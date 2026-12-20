"""Issue #189 (WBS-4.3): area labels for the route prompt, computed from a place's location."""

import pytest

from app.llm.areas import (
    AREA_NAMES,
    NEIGHBOURS,
    OUTER_ASIAN,
    OUTER_EUROPEAN,
    area_neighbours,
    area_of,
    is_asian_side,
)

# Real places with their coordinates in our database (15 Dec), rounded to 4 decimals.
KNOWN_PLACES = [
    # Historic Peninsula
    ("Ayasofya", 41.0085, 28.9800, "Historic Peninsula"),
    ("Topkapı Sarayı", 41.0128, 28.9840, "Historic Peninsula"),
    ("Gülhane Parkı", 41.0131, 28.9823, "Historic Peninsula"),
    ("Gotlar Sütunu", 41.0146, 28.9857, "Historic Peninsula"),
    ("Kapalı Çarşı", 41.0110, 28.9683, "Historic Peninsula"),
    ("Mısır Çarşısı", 41.0165, 28.9711, "Historic Peninsula"),
    ("Rüstem Paşa Camii", 41.0177, 28.9687, "Historic Peninsula"),
    ("İstanbul Demiryolu Müzesi", 41.0152, 28.9767, "Historic Peninsula"),
    ("Süleymaniye Camii", 41.0162, 28.9638, "Historic Peninsula"),
    ("Zeyrek Molla Camii", 41.0197, 28.9572, "Historic Peninsula"),
    ("Arkadyos Sütunu", 41.0077, 28.9431, "Historic Peninsula"),
    ("Yedikule Zindanları", 40.9930, 28.9232, "Historic Peninsula"),
    # Fener-Balat-Eyüp
    ("Kariye Camii", 41.0312, 28.9390, "Fener-Balat-Eyüp"),
    ("Fethiye Camii", 41.0291, 28.9464, "Fener-Balat-Eyüp"),
    ("Tekfur Sarayı Müzesi", 41.0340, 28.9405, "Fener-Balat-Eyüp"),
    ("Eyüp Sultan Camii", 41.0480, 28.9337, "Fener-Balat-Eyüp"),
    ("Rahmi M. Koç Müzesi", 41.0421, 28.9485, "Fener-Balat-Eyüp"),
    ("Miniatürk", 41.0599, 28.9488, "Fener-Balat-Eyüp"),
    # Beyoğlu-Galata
    ("Galata Kulesi", 41.0256, 28.9742, "Beyoğlu-Galata"),
    ("Pera Müzesi", 41.0318, 28.9752, "Beyoğlu-Galata"),
    ("İstanbul Modern", 41.0259, 28.9828, "Beyoğlu-Galata"),
    ("Masumiyet Müzesi", 41.0309, 28.9798, "Beyoğlu-Galata"),
    ("Galatasaray Müzesi", 41.0335, 28.9769, "Beyoğlu-Galata"),
    # Beşiktaş-Ortaköy
    ("Dolmabahçe Sarayı", 41.0390, 28.9996, "Beşiktaş-Ortaköy"),
    ("Deniz Müzesi", 41.0411, 29.0057, "Beşiktaş-Ortaköy"),
    ("Çırağan Sarayı", 41.0435, 29.0153, "Beşiktaş-Ortaköy"),
    ("Yıldız Sarayı", 41.0507, 29.0117, "Beşiktaş-Ortaköy"),
    ("Ortaköy Camii", 41.0473, 29.0272, "Beşiktaş-Ortaköy"),
    # Upper Bosphorus (European shore)
    ("Rumeli Hisarı", 41.0849, 29.0561, "Upper Bosphorus"),
    ("Aşiyan Müzesi", 41.0827, 29.0535, "Upper Bosphorus"),
    ("Sakıp Sabancı Müzesi", 41.1060, 29.0556, "Upper Bosphorus"),
    ("Emirgan Korusu", 41.1090, 29.0528, "Upper Bosphorus"),
    ("Maslak Kasrı", 41.1192, 29.0261, "Upper Bosphorus"),
    # Üsküdar
    ("Kız Kulesi", 41.0211, 29.0041, "Üsküdar"),
    ("Yeni Valide Camii", 41.0248, 29.0150, "Üsküdar"),
    ("Beylerbeyi Sarayı", 41.0427, 29.0400, "Üsküdar"),
    ("Çamlıca Tepesi", 41.0270, 29.0690, "Üsküdar"),
    # Kadıköy
    ("Haydarpaşa Garı", 40.9966, 29.0190, "Kadıköy"),
    ("Moda Sahili", 40.9820, 29.0240, "Kadıköy"),
    ("Müze Gazhane", 40.9967, 29.0429, "Kadıköy"),
    ("İstanbul Oyuncak Müzesi", 40.9760, 29.0707, "Kadıköy"),
    # Asian Bosphorus
    ("Küçüksu Kasrı", 41.0784, 29.0649, "Asian Bosphorus"),
    ("Anadolu Hisarı", 41.0821, 29.0670, "Asian Bosphorus"),
    ("Yoros Kalesi", 41.1785, 29.0948, "Asian Bosphorus"),  # our district says Sarıyer
    # Princes' Islands
    ("Büyükada", 40.8570, 29.1200, "Princes' Islands"),
    ("Heybeliada", 40.8770, 29.0950, "Princes' Islands"),
    # Outer districts
    ("İstanbul Havacılık Müzesi", 40.9642, 28.8255, OUTER_EUROPEAN),
    ("Kilyos", 41.2500, 29.0300, OUTER_EUROPEAN),
    ("Bostancı Sahili", 40.9550, 29.0950, OUTER_ASIAN),
    ("Şile Feneri", 41.1780, 29.6100, OUTER_ASIAN),
]


@pytest.mark.parametrize(
    ("lat", "lon", "area"),
    [pytest.param(lat, lon, area, id=name) for name, lat, lon, area in KNOWN_PLACES],
)
def test_known_places_get_their_area(lat: float, lon: float, area: str) -> None:
    assert area_of(lat, lon) == area


@pytest.mark.parametrize(
    ("lat", "lon", "asian"),
    [
        pytest.param(41.0211, 29.0041, True, id="maidens-tower"),
        pytest.param(41.0128, 28.9840, False, id="topkapi"),
        pytest.param(41.0435, 29.0153, False, id="ciragan"),
        pytest.param(41.0427, 29.0400, True, id="beylerbeyi"),
        pytest.param(41.0473, 29.0272, False, id="ortakoy"),
        pytest.param(41.0849, 29.0561, False, id="rumeli-hisari"),
        pytest.param(41.0821, 29.0670, True, id="anadolu-hisari"),
        pytest.param(41.1340, 29.0930, True, id="beykoz"),
        pytest.param(41.1810, 29.0750, False, id="rumeli-kavagi"),
        pytest.param(41.1740, 29.0880, True, id="anadolu-kavagi"),
        pytest.param(40.9966, 29.0190, True, id="haydarpasa"),
        pytest.param(40.9642, 28.8255, False, id="bakirkoy"),
    ],
)
def test_the_bosphorus_separates_the_sides(lat: float, lon: float, asian: bool) -> None:
    assert is_asian_side(lat, lon) is asian


# Celil's review of #194: places on both shores where the strait is narrow (41.06 to 41.13), from
# our database (16 Dec) and candidate selection's Beykoz/Kanlıca anchor, which was European.
@pytest.mark.parametrize(
    ("lat", "lon", "asian"),
    [
        pytest.param(41.1000, 29.0650, True, id="beykoz-kanlica-anchor"),
        pytest.param(41.0999, 29.0660, True, id="kanlica-mosque"),
        pytest.param(41.0851, 29.0675, True, id="anadolu-hisari-mosque"),
        pytest.param(41.0818, 29.0668, True, id="anadolu-hisari-namazgah"),
        pytest.param(41.0741, 29.0582, True, id="kandilli-mosque"),
        pytest.param(41.0641, 29.0552, True, id="vanikoy-mosque"),
        pytest.param(41.0784, 29.0649, True, id="kucuksu-pavilion"),
        pytest.param(41.0768, 29.0441, False, id="bebek-mosque"),
        pytest.param(41.0759, 29.0438, False, id="bebek-park"),
        pytest.param(41.0682, 29.0436, False, id="arnavutkoy-church"),
        pytest.param(41.0827, 29.0535, False, id="asiyan-museum"),
        pytest.param(41.1045, 29.0563, False, id="emirgan-mosque"),
        pytest.param(41.1060, 29.0556, False, id="sakip-sabanci-museum"),
        pytest.param(41.1150, 29.0550, False, id="istinye-mosque"),
        pytest.param(41.1192, 29.0652, False, id="yenikoy-mosque"),
        pytest.param(41.1261, 29.0703, False, id="palais-yenikoy"),
        pytest.param(41.1160, 29.0951, True, id="pasabahce-mosque"),
    ],
)
def test_coastal_places_on_the_narrow_bosphorus_are_on_their_shore(
    lat: float, lon: float, asian: bool
) -> None:
    assert is_asian_side(lat, lon) is asian


def test_the_beykoz_kanlica_anchor_is_on_the_asian_bosphorus() -> None:
    assert area_of(41.1000, 29.0650) == "Asian Bosphorus"


def test_every_area_is_named_and_has_known_neighbours() -> None:
    assert set(NEIGHBOURS) == set(AREA_NAMES)
    for area, neighbours in NEIGHBOURS.items():
        assert area not in neighbours
        for other in neighbours:
            assert area in NEIGHBOURS[other], f"{area} -> {other} is not symmetric"


def test_islands_and_outer_districts_have_no_neighbours() -> None:
    for area in ("Princes' Islands", OUTER_EUROPEAN, OUTER_ASIAN):
        assert NEIGHBOURS[area] == ()


def test_area_neighbours_lists_only_the_areas_given_in_a_fixed_order() -> None:
    present = ["Kadıköy", "Historic Peninsula", "Üsküdar", "Beyoğlu-Galata", "Kadıköy"]

    assert area_neighbours(present) == {
        "Historic Peninsula": ["Beyoğlu-Galata"],
        "Beyoğlu-Galata": ["Historic Peninsula"],
        "Üsküdar": ["Kadıköy"],
        "Kadıköy": ["Üsküdar"],
    }
