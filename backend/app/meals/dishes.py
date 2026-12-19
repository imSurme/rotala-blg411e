"""The dishes a meal break can suggest (CR-06, issue #178, R18).

A fixed list written by the team, in Turkish and English: the name of a dish, never a restaurant
and never a price (the charter: Rotala does not invent places or prices; the cost of a break stays
the meal estimate of the budget level, BR-11). Each entry is a dish to order, not a spread of
small plates or a soup alone (#220 review), and is for lunch or for dinner. A dish with areas
belongs to those areas of `app.llm.areas` (#194); a dish without areas is city-wide and fills in
where an area has no dish of its own. The list order is the order of choice.

The team checks the list: the Turkish names (Deniz), and that each area dish is one the area is
known for.
"""

from dataclasses import dataclass
from typing import Literal

from app.llm.areas import AreaName
from app.schemas.trip import BudgetLevel

Meal = Literal["Lunch", "Dinner"]  # the labels of the route engine's meal breaks (FR-37)

ECONOMY: BudgetLevel = "economy"
MID: BudgetLevel = "mid_range"
HIGH: BudgetLevel = "high"


@dataclass(frozen=True)
class Dish:
    code: str
    name: str  # Turkish
    name_en: str
    meals: tuple[Meal, ...]
    levels: tuple[BudgetLevel, ...]
    areas: tuple[AreaName, ...] = ()  # empty: city-wide


def _lunch(
    code: str, name: str, name_en: str, levels: tuple[BudgetLevel, ...], *areas: AreaName
) -> Dish:
    return Dish(code, name, name_en, ("Lunch",), levels, areas)


def _dinner(
    code: str, name: str, name_en: str, levels: tuple[BudgetLevel, ...], *areas: AreaName
) -> Dish:
    return Dish(code, name, name_en, ("Dinner",), levels, areas)


AREA_DISHES: tuple[Dish, ...] = (
    # Lunch
    _lunch(
        "balik_ekmek",
        "balık ekmek",
        "fish sandwich",
        (ECONOMY, MID),
        "Historic Peninsula",
        "Beyoğlu-Galata",
        "Üsküdar",
    ),
    _lunch(
        "kuru_fasulye",
        "kuru fasulye ve pilav",
        "white bean stew with rice",
        (ECONOMY, MID),
        "Historic Peninsula",
    ),
    _lunch(
        "hunkar_begendi",
        "hünkâr beğendi",
        "lamb stew on smoky aubergine purée",
        (MID, HIGH),
        "Historic Peninsula",
    ),
    _lunch(
        "kokorec",
        "kokoreç",
        "kokoreç, grilled lamb offal in bread",
        (ECONOMY,),
        "Beyoğlu-Galata",
        "Kadıköy",
    ),
    _lunch("kumpir", "kumpir", "stuffed baked potato", (ECONOMY, MID), "Beşiktaş-Ortaköy"),
    _lunch(
        "sariyer_boregi",
        "Sarıyer böreği",
        "Sarıyer börek, a flaky meat pastry",
        (ECONOMY, MID),
        "Upper Bosphorus",
    ),
    _lunch(
        "midye_tava",
        "midye tava",
        "fried mussels",
        (ECONOMY, MID),
        "Upper Bosphorus",
        "Asian Bosphorus",
        "Princes' Islands",
    ),
    # Dinner
    _dinner(
        "kofte_piyaz",
        "köfte ve piyaz",
        "grilled meatballs with white bean salad",
        (ECONOMY, MID),
        "Historic Peninsula",
    ),
    _dinner(
        "izgara_balik",
        "ızgara balık",
        "grilled fish",
        (MID, HIGH),
        "Historic Peninsula",
        "Upper Bosphorus",
        "Asian Bosphorus",
        "Princes' Islands",
    ),
    _dinner("islak_hamburger", "ıslak hamburger", "wet burger", (ECONOMY,), "Beyoğlu-Galata"),
    _dinner(
        "hamsi_tava", "hamsi tava", "fried anchovies", (MID, HIGH), "Beyoğlu-Galata", "Kadıköy"
    ),
    _dinner("midye_dolma", "midye dolma", "stuffed mussels", (ECONOMY,), "Kadıköy"),
)

CITY_WIDE: tuple[Dish, ...] = (
    # Lunch
    _lunch("etli_nohut", "etli nohut ve pilav", "chickpea and lamb stew with rice", (ECONOMY,)),
    _lunch("lahmacun", "lahmacun", "lahmacun, thin flatbread with minced meat", (ECONOMY, MID)),
    _lunch("pide", "pide", "pide, Turkish flatbread with toppings", (ECONOMY, MID)),
    _lunch("manti", "mantı", "Turkish dumplings with yoghurt", (MID, HIGH)),
    _lunch("iskender", "İskender kebap", "İskender kebab", (MID, HIGH)),
    # Dinner
    _dinner("doner", "döner", "döner kebab", (ECONOMY, MID)),
    _dinner("tavuk_sis", "tavuk şiş", "chicken skewers", (ECONOMY, MID)),
    _dinner("adana", "Adana kebap", "Adana kebab", (MID, HIGH)),
    _dinner("karisik_izgara", "karışık ızgara", "mixed grill", (MID, HIGH)),
    _dinner("kuzu_tandir", "kuzu tandır", "slow-roasted lamb", (HIGH,)),
    _dinner("tantuni", "tantuni", "tantuni, a wrap of finely chopped beef", (ECONOMY, MID)),
)

DISHES: tuple[Dish, ...] = AREA_DISHES + CITY_WIDE
