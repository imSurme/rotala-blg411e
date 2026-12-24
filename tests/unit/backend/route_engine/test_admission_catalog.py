"""Contract and pricing tests for PRODUCTION_CATALOG against cleaned_places.json (CR-07, #176)."""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app.core.config import Settings
from app.route_engine.admission_catalog import (
    MUSEUMPASS_ISTANBUL_CARD,
    MUSEUMPASS_VALIDITY,
    MUZEKART_CARD,
    MUZEKART_VALIDITY,
    PRODUCTION_CATALOG,
    OsmIdentity,
    admission_catalog,
)
from app.route_engine.costs import DayPlanCosts, FeeRow, PlaceFees, check_costs
from app.route_engine.warning_codes import FEE_SYNTHETIC
from app.schemas.admission_pricing import FeeQuote
from app.schemas.route import Route, RouteDay, RouteStop

REPO_ROOT = Path(__file__).resolve().parents[4]
CLEANED_PLACES_PATH = REPO_ROOT / "data" / "processed" / "cleaned_places.json"

D = Decimal
TRIP_START = date(2026, 12, 20)
RATE = D("40")

# Canonical dataset identities referenced in CR-07 / Q-96
TOPKAPI: OsmIdentity = ("way", 335415778)
HAGIA_IRENE: OsmIdentity = ("relation", 4742554)
DOLMABAHCE: OsmIdentity = ("way", 24826707)
PAINTING_MUSEUM: OsmIdentity = ("way", 175523076)
GALATA_TOWER: OsmIdentity = ("way", 23236783)
ARCHAEOLOGY: OsmIdentity = ("way", 335374188)
TIEM: OsmIdentity = ("node", 5113500256)
RUMELI_FORTRESS: OsmIdentity = ("relation", 7318154)
GALATA_MEVLEVI: OsmIdentity = ("way", 165718178)
ISLAMIC_SCIENCE: OsmIdentity = ("node", 5113620695)
MAIDENS_TOWER: OsmIdentity = ("relation", 4429796)
BASILICA_CISTERN: OsmIdentity = ("way", 1184924695)
BEYLERBEYI: OsmIdentity = ("way", 61736367)
YILDIZ_PALACE: OsmIdentity = ("node", 4477143891)
SARAY_KOLEKSIYON: OsmIdentity = ("node", 6180706492)
IHLAMUR_KASRI: OsmIdentity = ("way", 312484207)
KUCUKSU_KASRI: OsmIdentity = ("way", 230687140)
MASLAK_KASRI: OsmIdentity = ("way", 48733129)
YILDIZ_PORCELAIN: OsmIdentity = ("node", 3254396169)
BEYKOZ_GLASS: OsmIdentity = ("way", 1112685777)
AIRPORT_MUSEUM: OsmIdentity = ("node", 8071687535)
AYASOFYA_EXPERIENCE: OsmIdentity = ("node", 11867279469)
TOMBS_MUSEUM: OsmIdentity = ("node", 8205092817)
HAFIZA_15_TEMMUZ: OsmIdentity = ("way", 1114859805)
DOLMABAHCE_CLOCK: OsmIdentity = ("node", 12248507560)


def _load_cleaned_by_identity() -> dict[OsmIdentity, dict]:
    places = json.loads(CLEANED_PLACES_PATH.read_text(encoding="utf-8"))
    return {(p["osm_type"], int(p["osm_id"])): p for p in places}


def _place_fees_from_dataset(
    identities: dict[int, OsmIdentity],
    cleaned: dict[OsmIdentity, dict],
) -> dict[int, PlaceFees]:
    result: dict[int, PlaceFees] = {}
    for place_id, identity in identities.items():
        record = cleaned[identity]
        rows = tuple(
            FeeRow(
                visitor_type=f["visitor_type"],
                amount=Decimal(str(f["amount"])),
                currency=f["currency"],
                is_synthetic=bool(f["is_synthetic"]),
                source_url=f.get("source_url"),
                checked_at=date.fromisoformat(f["checked_at"]) if f.get("checked_at") else None,
            )
            for f in (record.get("fees") or [])
        )
        result[place_id] = PlaceFees(
            rows=rows,
            default_fee_try=None,
            fee_status=record["fee_status"],
            identity=identity,
        )
    return result


def _route_for_days(
    days_spec: list[list[tuple[int, int]]],
) -> Route:
    """Build a Route from per-day lists of `(place_id, arrival_minute)`."""
    days = [
        RouteDay(
            day_number=day_number,
            stops=[
                RouteStop(
                    position=pos,
                    kind="visit",
                    place_id=place_id,
                    arrival_minute=minute,
                    departure_minute=minute + 60,
                )
                for pos, (place_id, minute) in enumerate(day_stops, start=1)
            ],
        )
        for day_number, day_stops in enumerate(days_spec, start=1)
    ]
    return Route(days=days, total_cost_try=D("0.00"), total_travel_minutes=0)


def _run_production_pricing(
    days_spec: list[list[tuple[OsmIdentity, int]]],
    *,
    visitor_type: str,
    rate: Decimal = RATE,
    cleaned: dict[OsmIdentity, dict] | None = None,
):
    dataset = cleaned or _load_cleaned_by_identity()
    identity_to_id: dict[OsmIdentity, int] = {}
    id_to_identity: dict[int, OsmIdentity] = {}
    numeric_days: list[list[tuple[int, int]]] = []
    for day_stops in days_spec:
        row: list[tuple[int, int]] = []
        for identity, minute in day_stops:
            if identity not in identity_to_id:
                place_id = len(identity_to_id) + 1
                identity_to_id[identity] = place_id
                id_to_identity[place_id] = identity
            row.append((identity_to_id[identity], minute))
        numeric_days.append(row)

    route = _route_for_days(numeric_days)
    places = _place_fees_from_dataset(id_to_identity, dataset)
    checked = check_costs(
        route,
        places=places,
        visitor_type=visitor_type,
        budget_try=D("50000.00"),
        plan=DayPlanCosts(D("0.00"), D("0.00"), D("0.00")),
        eur_try_rate=rate,
        start_date=TRIP_START,
        catalog=PRODUCTION_CATALOG,
    )
    checked.route.check_admission_pricing(visitor_type)
    return checked


def test_production_catalog_gating_keeps_flag_off_by_default() -> None:
    """CR-07 (#231): ADMISSION_PRICING_ENABLED defaults to False until UI and timing complete."""
    default_settings = Settings(_env_file=None)
    assert default_settings.admission_pricing_enabled is False
    assert admission_catalog(default_settings) is None
    assert admission_catalog(default_settings, has_snapshot=True) is PRODUCTION_CATALOG
    enabled = default_settings.model_copy(update={"admission_pricing_enabled": True})
    assert admission_catalog(enabled) is PRODUCTION_CATALOG


def test_production_catalog_identities_and_sources_match_cleaned_dataset() -> None:
    """Every catalog identity is active in cleaned_places.json with live official provenance."""
    cleaned = _load_cleaned_by_identity()

    assert set(PRODUCTION_CATALOG.cards) == {"foreign", "citizen"}
    assert MUSEUMPASS_ISTANBUL_CARD.code == "museum_pass_istanbul"
    assert MUSEUMPASS_ISTANBUL_CARD.amount == D("105.00")
    assert MUSEUMPASS_ISTANBUL_CARD.currency == "EUR"
    assert MUSEUMPASS_ISTANBUL_CARD.validity == MUSEUMPASS_VALIDITY
    assert MUSEUMPASS_ISTANBUL_CARD.source is not None
    assert MUSEUMPASS_ISTANBUL_CARD.source.checked_at == date(2026, 12, 22)

    assert MUZEKART_CARD.code == "muze_kart"
    assert MUZEKART_CARD.amount == D("300.00")
    assert MUZEKART_CARD.currency == "TRY"
    assert MUZEKART_CARD.validity == MUZEKART_VALIDITY
    assert MUZEKART_CARD.source is not None
    assert (
        MUZEKART_CARD.source.source_url
        == "https://dosim.ktb.gov.tr/Eklenti/155635,mfiyat-cetvelipdf.pdf?0"
    )
    assert MUZEKART_CARD.source.checked_at == date(2026, 12, 22)

    # Restoration-closed Dolmabahçe Clock Museum stays inactive and out of PRODUCTION_CATALOG
    assert cleaned[DOLMABAHCE_CLOCK]["is_active"] is False
    assert DOLMABAHCE_CLOCK not in MUSEUMPASS_ISTANBUL_CARD.coverage
    assert DOLMABAHCE_CLOCK not in MUZEKART_CARD.coverage

    # MuseumPass İstanbul: exact 9 active DB venues & cutoffs, each with verified foreign ticket
    assert set(MUSEUMPASS_ISTANBUL_CARD.coverage) == {
        ARCHAEOLOGY,
        GALATA_MEVLEVI,
        GALATA_TOWER,
        RUMELI_FORTRESS,
        ISLAMIC_SCIENCE,
        MAIDENS_TOWER,
        TIEM,
        TOPKAPI,
        HAGIA_IRENE,
    }
    assert {
        i: r.latest_entry_minute
        for i, r in MUSEUMPASS_ISTANBUL_CARD.coverage.items()
        if r.latest_entry_minute is not None
    } == {
        GALATA_TOWER: 1094,
        ARCHAEOLOGY: 1125,
        TIEM: 1125,
    }
    for identity, rule in MUSEUMPASS_ISTANBUL_CARD.coverage.items():
        assert rule.confirmed is True
        assert rule.source is not None
        assert rule.source.source_url.startswith("https://")
        assert "google." not in rule.source.source_url.lower()
        assert rule.source.checked_at == date(2026, 12, 22)
        place = cleaned[identity]
        assert place["is_active"] is True
        fees = {f["visitor_type"]: f for f in place["fees"]}
        assert fees["foreign"]["is_synthetic"] is False
        assert fees["foreign"]["amount"] > 0

    # MüzeKart: exact 7 mandatory DÖSİMM + 9 optional full + 8 explicit verified exclusions
    mandatory = {i for i, r in MUZEKART_CARD.coverage.items() if r.mode == "mandatory"}
    optional_full = {i for i, r in MUZEKART_CARD.coverage.items() if r.mode == "full"}
    excluded = {i for i, r in MUZEKART_CARD.coverage.items() if r.mode == "excluded"}
    assert mandatory == {
        GALATA_TOWER,
        ARCHAEOLOGY,
        TIEM,
        RUMELI_FORTRESS,
        GALATA_MEVLEVI,
        ISLAMIC_SCIENCE,
        MAIDENS_TOWER,
    }
    assert optional_full == {
        BASILICA_CISTERN,
        PAINTING_MUSEUM,
        SARAY_KOLEKSIYON,
        BEYLERBEYI,
        YILDIZ_PALACE,
        IHLAMUR_KASRI,
        KUCUKSU_KASRI,
        MASLAK_KASRI,
        YILDIZ_PORCELAIN,
    }
    assert {
        i: r.latest_entry_minute
        for i, r in MUZEKART_CARD.coverage.items()
        if r.latest_entry_minute is not None
    } == {GALATA_TOWER: 1094}
    # Other Milli Saraylar venues must never emit Painting Museum's page as coverage provenance
    for other_ms in (
        SARAY_KOLEKSIYON,
        BEYLERBEYI,
        YILDIZ_PALACE,
        IHLAMUR_KASRI,
        KUCUKSU_KASRI,
        MASLAK_KASRI,
    ):
        src = MUZEKART_CARD.coverage[other_ms].source
        assert src is not None
        assert src.source_url == "https://muze.gov.tr/urun-detay?CatalogNo=KRT-MBL01-08-008"
    ayasofya_exp_src = MUZEKART_CARD.coverage[AYASOFYA_EXPERIENCE].source
    assert ayasofya_exp_src is not None
    assert (
        ayasofya_exp_src.source_url == "https://muze.gov.tr/muze-detay?DistId=MRK&SectionId=YSM01"
    )
    assert excluded == {
        TOPKAPI,
        HAGIA_IRENE,
        DOLMABAHCE,
        BEYKOZ_GLASS,
        AIRPORT_MUSEUM,
        AYASOFYA_EXPERIENCE,
        TOMBS_MUSEUM,
        HAFIZA_15_TEMMUZ,
    }
    for identity, rule in MUZEKART_CARD.coverage.items():
        assert rule.source is not None
        assert rule.source.source_url.startswith("https://")
        assert "google." not in rule.source.source_url.lower()
        assert rule.source.checked_at == date(2026, 12, 22)
        assert cleaned[identity]["is_active"] is True
        if rule.mode == "excluded":
            assert rule.confirmed is False
        elif rule.mode == "full":
            fees = {f["visitor_type"]: f for f in cleaned[identity]["fees"]}
            assert fees["citizen"]["is_synthetic"] is False
            assert fees["citizen"]["amount"] > 0

    # Additional charges: Kız Kulesi 110 TRY boat transfer (verified citizen, unverified foreign)
    for vtype, expected_included, expected_status, expected_verified in (
        ("citizen", True, "verified", True),
        ("foreign", False, "unverified", False),
    ):
        charges = PRODUCTION_CATALOG.additional_charges[vtype][MAIDENS_TOWER]
        assert len(charges) == 1
        assert charges[0].code == "boat_transfer"
        assert charges[0].quote.amount_try == D("110.00")
        assert charges[0].quote.visitor_type == "standard"
        assert charges[0].quote.status == expected_status
        assert charges[0].quote.verified is expected_verified
        assert charges[0].included_in_original_fee is expected_included


def test_foreign_museumpass_wins_and_excludes_maidens_tower_boat_from_savings() -> None:
    """Topkapı (2,750) + Galata (1,200) + Kız Kulesi (1,080 + 110 boat) -> saves 830 TRY."""
    checked = _run_production_pricing(
        [[(TOPKAPI, 600), (GALATA_TOWER, 780), (MAIDENS_TOWER, 900)]],
        visitor_type="foreign",
    )
    snap = checked.route.admission_pricing
    assert snap is not None
    assert snap.selected_option == "card"
    assert snap.purchase is not None
    assert snap.purchase.quote.code == "museum_pass_istanbul"
    assert snap.purchase.quote.price_try == D("4200.00")
    assert snap.comparison is not None
    assert snap.comparison.verified_single_tickets_try == D("5030.00")
    assert snap.comparison.verified_card_option_try == D("4200.00")
    assert snap.comparison.verified_saving_try == D("830.00")
    # Route total includes 4,200 TRY card + 110 TRY boat transfer (paid once, never waived)
    assert checked.total_try == D("4310.00")
    assert checked.complete is True
    assert snap.explanation is not None
    assert snap.explanation.code == "card_cheaper"
    maidens = snap.visits[2]
    assert maidens.effective_admission_try == D("0.00")
    assert maidens.additional_charges[0].quote.amount_try == D("110.00")


def test_foreign_museumpass_single_tickets_win_and_boat_is_paid_once() -> None:
    """Galata (1,200) + Kız Kulesi (1,080 + 110 boat) = 2,280 admission < 4,200 card."""
    checked = _run_production_pricing(
        [[(GALATA_TOWER, 600), (MAIDENS_TOWER, 780)]],
        visitor_type="foreign",
    )
    snap = checked.route.admission_pricing
    assert snap is not None
    assert snap.selected_option == "single_tickets"
    assert snap.purchase is None
    assert snap.comparison is not None
    assert snap.comparison.verified_single_tickets_try == D("2280.00")
    assert snap.comparison.verified_saving_try is None
    assert checked.total_try == D("2390.00")
    assert snap.explanation is not None
    assert snap.explanation.code == "single_tickets"


def test_foreign_topkapi_hagia_irene_same_day_never_double_counts_shared_ticket() -> None:
    """#167 runs first: same-day Hagia Irene adds 0 TRY; next-day Hagia Irene adds 1,050 TRY."""
    same_day = _run_production_pricing(
        [[(TOPKAPI, 600), (HAGIA_IRENE, 780), (GALATA_TOWER, 960)]],
        visitor_type="foreign",
    )
    same_snap = same_day.route.admission_pricing
    assert same_snap is not None
    # Topkapı (2,750) + Hagia Irene (0 shared) + Galata (1,200) = 3,950 < 4,200 -> single tickets
    assert same_snap.selected_option == "single_tickets"
    assert same_snap.comparison is not None
    assert same_snap.comparison.verified_single_tickets_try == D("3950.00")
    assert same_day.total_try == D("3950.00")
    assert same_snap.visits[1].admission == "shared_ticket"

    split_days = _run_production_pricing(
        [[(TOPKAPI, 600)], [(HAGIA_IRENE, 600), (GALATA_TOWER, 780)]],
        visitor_type="foreign",
    )
    split_snap = split_days.route.admission_pricing
    assert split_snap is not None
    # Different day: 2,750 + 1,050 + 1,200 = 5,000 > 4,200 -> MuseumPass saves 800 TRY
    assert split_snap.selected_option == "card"
    assert split_snap.comparison is not None
    assert split_snap.comparison.verified_single_tickets_try == D("5000.00")
    assert split_snap.comparison.verified_saving_try == D("800.00")
    assert split_days.total_try == D("4200.00")


@pytest.mark.parametrize(
    ("venue", "in_time_min", "late_min"),
    [
        (GALATA_TOWER, 1094, 1095),  # 18:14 vs 18:15
        (ARCHAEOLOGY, 1125, 1126),  # 18:45 vs 18:46
        (TIEM, 1125, 1126),  # 18:45 vs 18:46
        (RUMELI_FORTRESS, 1139, 1140),  # 18:59 vs 19:00 Night Museology
    ],
)
def test_foreign_museumpass_enforces_verified_entry_cutoffs(
    venue: OsmIdentity, in_time_min: int, late_min: int
) -> None:
    """Arrival at cutoff is covered; one minute later keeps single ticket and adds no saving."""
    # Pair with Topkapı (2,750) + Galata/Archaeology so total exceeds 4,200 when venue is covered
    anchor = ARCHAEOLOGY if venue == GALATA_TOWER else GALATA_TOWER
    third = TIEM if venue != TIEM else ARCHAEOLOGY
    on_time = _run_production_pricing(
        [[(TOPKAPI, 600), (anchor, 720), (third, 840), (venue, in_time_min)]],
        visitor_type="foreign",
    )
    past = _run_production_pricing(
        [[(TOPKAPI, 600), (anchor, 720), (third, 840), (venue, late_min)]],
        visitor_type="foreign",
    )
    assert on_time.route.admission_pricing is not None
    assert past.route.admission_pricing is not None
    on_snap = on_time.route.admission_pricing
    past_snap = past.route.admission_pricing
    assert on_snap.visits[-1].admission == "card"
    assert past_snap.visits[-1].admission == "single_ticket"
    assert on_snap.comparison is not None
    assert on_snap.comparison.verified_saving_try is not None
    assert past.total_try > on_time.total_try
    if past_snap.comparison is not None and past_snap.comparison.verified_saving_try is not None:
        assert past_snap.comparison.verified_saving_try < on_snap.comparison.verified_saving_try
    else:
        assert past_snap.selected_option == "single_tickets"


def test_foreign_museumpass_six_day_trip_picks_optimal_start_day() -> None:
    """Option B (#233): cheap Rumeli on Day 1 stays single ticket; card starts on Day 6."""
    days = [
        [(RUMELI_FORTRESS, 600)],
        [(BASILICA_CISTERN, 600)],
        [(DOLMABAHCE, 600)],
        [(BEYLERBEYI, 600)],
        [(YILDIZ_PALACE, 600)],
        [(TOPKAPI, 600), (GALATA_TOWER, 780), (ARCHAEOLOGY, 900)],
    ]
    checked = _run_production_pricing(days, visitor_type="foreign")
    snap = checked.route.admission_pricing
    assert snap is not None
    assert snap.selected_option == "card"
    assert snap.purchase is not None
    assert snap.purchase.charge_day == 6
    assert snap.visits[0].admission == "single_ticket"  # Day 1 Rumeli 240 TRY stays single
    assert snap.comparison is not None
    assert snap.comparison.verified_saving_try == D("350.00")


def test_citizen_mandatory_muzekart_single_visit_and_galata_cutoff() -> None:
    """Single mandatory DÖSİMM visit adds 300 TRY MüzeKart with no saving; 18:15 is unknown."""
    daytime = _run_production_pricing([[(GALATA_TOWER, 1094)]], visitor_type="citizen")
    snap = daytime.route.admission_pricing
    assert snap is not None
    assert snap.selected_option == "card"
    assert snap.mandatory is True
    assert snap.comparison is None
    assert snap.purchase is not None
    assert snap.purchase.quote.code == "muze_kart"
    assert snap.purchase.quote.price_try == D("300.00")
    assert snap.explanation is not None
    assert snap.explanation.code == "mandatory_card"
    assert daytime.total_try == D("300.00")
    assert daytime.complete is True
    assert all(w.code != FEE_SYNTHETIC for w in daytime.warnings)

    late = _run_production_pricing([[(GALATA_TOWER, 1095)]], visitor_type="citizen")
    late_snap = late.route.admission_pricing
    assert late_snap is not None
    assert late_snap.selected_option == "single_tickets"
    assert late_snap.mandatory is True
    assert late_snap.purchase is None
    assert late.complete is False
    assert late_snap.visits[0].admission == "unknown"
    assert late_snap.explanation is not None
    assert late_snap.explanation.code == "mandatory_card_unpriced"


def test_citizen_maidens_tower_mandatory_muzekart_charges_boat_transfer_once() -> None:
    """Kız Kulesi citizen visit: 300 TRY MüzeKart + 110 TRY boat transfer = 410 TRY total."""
    checked = _run_production_pricing([[(MAIDENS_TOWER, 660)]], visitor_type="citizen")
    snap = checked.route.admission_pricing
    assert snap is not None
    assert snap.selected_option == "card"
    assert snap.mandatory is True
    assert snap.comparison is None
    assert checked.total_try == D("410.00")
    assert checked.complete is True
    visit = snap.visits[0]
    assert visit.original_fee.amount_try == D("110.00")
    assert visit.effective_admission_try == D("0.00")
    assert visit.admission == "card"
    assert len(visit.additional_charges) == 1
    assert visit.additional_charges[0].code == "boat_transfer"
    assert visit.additional_charges[0].quote.amount_try == D("110.00")
    assert visit.additional_charges[0].included_in_original_fee is True


def test_citizen_mandatory_muzekart_covers_other_eligible_visits_without_saving_claim() -> None:
    """Once a mandatory DÖSİMM museum buys MüzeKart, Basilica Cistern & Beylerbeyi enter at 0 TL."""
    checked = _run_production_pricing(
        [[(ARCHAEOLOGY, 600), (BASILICA_CISTERN, 780), (BEYLERBEYI, 900)]],
        visitor_type="citizen",
    )
    snap = checked.route.admission_pricing
    assert snap is not None
    assert snap.selected_option == "card"
    assert snap.mandatory is True
    assert snap.comparison is None
    assert checked.total_try == D("300.00")
    assert [v.effective_admission_try for v in snap.visits] == [D("0.00"), D("0.00"), D("0.00")]


def test_citizen_basilica_cistern_uses_ordinary_comparison_not_mandatory() -> None:
    """CR-07: the Cistern is not card-only, but the MüzeKart is cheaper, also for it alone (PO,
    22 Dec); with Beylerbeyi it saves 2,150."""
    alone = _run_production_pricing([[(BASILICA_CISTERN, 600)]], visitor_type="citizen")
    alone_snap = alone.route.admission_pricing
    assert alone_snap is not None
    assert alone_snap.mandatory is False
    assert alone_snap.selected_option == "card"
    assert alone_snap.comparison is not None
    assert alone_snap.comparison.verified_saving_try == D("1950.00")
    assert alone_snap.explanation is not None
    assert alone_snap.explanation.code == "card_cheaper"
    assert alone.total_try == D("300.00")

    paired = _run_production_pricing(
        [[(BASILICA_CISTERN, 600), (BEYLERBEYI, 780)]],
        visitor_type="citizen",
    )
    paired_snap = paired.route.admission_pricing
    assert paired_snap is not None
    assert paired_snap.mandatory is False
    assert paired_snap.selected_option == "card"
    assert paired_snap.comparison is not None
    assert paired_snap.comparison.verified_single_tickets_try == D("2450.00")
    assert paired_snap.comparison.verified_saving_try == D("2150.00")
    assert paired.total_try == D("300.00")


def test_citizen_card_for_the_cistern_as_the_only_covered_visit() -> None:
    """The PO's example of 22 Dec (#176): 500 + 250 + 300 for the card, not 3,000."""
    checked = _run_production_pricing(
        [[(TOPKAPI, 600), (BASILICA_CISTERN, 780), (DOLMABAHCE, 900)]], visitor_type="citizen"
    )
    snap = checked.route.admission_pricing
    assert snap is not None
    assert snap.purchase is not None
    assert snap.purchase.covered_place_ids == (2,)
    assert checked.total_try == D("1050.00")


def test_citizen_single_covered_visit_below_the_card_price_shows_no_comparison() -> None:
    checked = _run_production_pricing([[(BEYLERBEYI, 600)]], visitor_type="citizen")
    snap = checked.route.admission_pricing
    assert snap is not None
    assert (snap.selected_option, snap.comparison, snap.explanation) == (
        "single_tickets",
        None,
        None,
    )
    assert checked.total_try == D("200.00")


def test_citizen_cheap_milli_saraylar_venues_stay_on_single_tickets() -> None:
    """Maslak (80) + Saray Koleksiyonları (80) + Yıldız Çini (100) = 260 TRY < 300 TRY card."""
    checked = _run_production_pricing(
        [[(MASLAK_KASRI, 600), (SARAY_KOLEKSIYON, 720), (YILDIZ_PORCELAIN, 840)]],
        visitor_type="citizen",
    )
    snap = checked.route.admission_pricing
    assert snap is not None
    assert snap.selected_option == "single_tickets"
    assert snap.comparison is not None
    assert snap.comparison.verified_single_tickets_try == D("260.00")
    assert snap.comparison.verified_saving_try is None
    assert checked.total_try == D("260.00")


def test_citizen_dolmabahce_shared_ticket_waives_painting_museum_before_muzekart() -> None:
    """Paid Dolmabahçe (250) waives Painting Museum (0 shared); Beylerbeyi+Yıldız save 75 TRY."""
    checked = _run_production_pricing(
        [[(DOLMABAHCE, 600), (PAINTING_MUSEUM, 780)], [(BEYLERBEYI, 600), (YILDIZ_PALACE, 780)]],
        visitor_type="citizen",
    )
    snap = checked.route.admission_pricing
    assert snap is not None
    assert snap.selected_option == "card"
    assert snap.visits[0].admission == "single_ticket"  # Dolmabahçe excluded from MüzeKart
    assert snap.visits[1].admission == "shared_ticket"  # Waived by Dolmabahçe first (#167)
    assert snap.comparison is not None
    # Beylerbeyi (200) + Yıldız Sarayı (175) = 375 vs 300 MüzeKart -> saves 75 TRY
    assert snap.comparison.verified_single_tickets_try == D("375.00")
    assert snap.comparison.verified_saving_try == D("75.00")
    assert checked.total_try == D("550.00")


def test_citizen_excluded_and_free_venues_never_trigger_muzekart_or_savings() -> None:
    """Topkapı, Dolmabahçe, Hagia Irene, Beykoz Glass, Airport, Ayasofya Exp & free sites stay."""
    checked = _run_production_pricing(
        [
            [(TOPKAPI, 600), (HAGIA_IRENE, 780), (DOLMABAHCE, 900)],
            [
                (BEYKOZ_GLASS, 600),
                (AIRPORT_MUSEUM, 720),
                (AYASOFYA_EXPERIENCE, 840),
                (TOMBS_MUSEUM, 960),
                (HAFIZA_15_TEMMUZ, 1020),
            ],
        ],
        visitor_type="citizen",
    )
    snap = checked.route.admission_pricing
    assert snap is not None
    assert snap.selected_option == "single_tickets"
    assert snap.mandatory is False
    assert snap.purchase is None
    assert snap.comparison is None
    # 500 (Topkapı) + 0 (shared Hagia Irene) + 250 (Dolmabahçe) + 250 (Beykoz)
    # + 520 (13 EUR Airport) + 500 (12.50 EUR Ayasofya Exp) + 0 + 0 = 2,020 TRY
    assert checked.total_try == D("2020.00")


def test_citizen_maidens_tower_night_arrival_leaves_admission_unknown_with_boat_charge() -> None:
    """Citizen arrival at 19:00 Night Museology keeps 110 TRY boat known and admission unknown."""
    checked = _run_production_pricing([[(MAIDENS_TOWER, 1140)]], visitor_type="citizen")
    snap = checked.route.admission_pricing
    assert snap is not None
    assert snap.mandatory is True
    assert snap.selected_option == "single_tickets"
    assert snap.purchase is None
    assert checked.total_try == D("110.00")
    assert checked.complete is False
    visit = snap.visits[0]
    assert visit.admission == "unknown"
    assert visit.effective_admission_try is None
    assert visit.requires_card is True
    assert visit.additional_charges[0].quote.amount_try == D("110.00")
    assert snap.explanation is not None
    assert snap.explanation.code == "mandatory_card_unpriced"


def test_maidens_tower_legacy_route_withholds_card_without_mutating_stored_fee() -> None:
    """Legacy Maiden's Tower keeps stored fee and withholds card coverage even when a card wins."""
    # Citizen: single legacy visit withholds mandatory MüzeKart without mutating 110 TRY fee
    citizen_route = _route_for_days([[(1, 660)]])
    citizen_places = {
        1: PlaceFees(
            rows=(),
            default_fee_try=None,
            fee_status="verified",
            identity=MAIDENS_TOWER,
            retained_quote=FeeQuote(
                amount_try=D("110.00"),
                status="unverified",
                visitor_type="citizen",
            ),
            retained_additional=(),
            legacy_fee=True,
        )
    }
    citizen_checked = check_costs(
        citizen_route,
        places=citizen_places,
        visitor_type="citizen",
        budget_try=D("50000.00"),
        plan=DayPlanCosts(D("0.00"), D("0.00"), D("0.00")),
        eur_try_rate=RATE,
        start_date=TRIP_START,
        catalog=PRODUCTION_CATALOG,
    )
    citizen_checked.route.check_admission_pricing("citizen")
    citizen_snap = citizen_checked.route.admission_pricing
    assert citizen_snap is not None
    assert citizen_snap.selected_option == "single_tickets"
    assert citizen_snap.purchase is None
    assert citizen_snap.mandatory is False
    assert citizen_checked.total_try == D("110.00")
    assert citizen_snap.visits[0].admission == "single_ticket"
    assert citizen_snap.visits[0].effective_admission_try == D("110.00")
    assert citizen_snap.visits[0].additional_charges == ()

    # Foreign: Topkapı (2,750) + Galata (1,200) + Archaeology (600) = 4,550 > 4,200 buys
    # MuseumPass İstanbul, yet legacy Maiden's Tower (1,080) is withheld rather than waived.
    dataset = _load_cleaned_by_identity()
    foreign_places = _place_fees_from_dataset(
        {1: TOPKAPI, 2: GALATA_TOWER, 3: ARCHAEOLOGY},
        dataset,
    )
    foreign_places[4] = PlaceFees(
        rows=(),
        default_fee_try=None,
        fee_status="verified",
        identity=MAIDENS_TOWER,
        retained_quote=FeeQuote(
            amount_try=D("1080.00"),
            status="unverified",
            visitor_type="foreign",
        ),
        retained_additional=(),
        legacy_fee=True,
    )
    foreign_route = _route_for_days([[(1, 600), (2, 720), (3, 840), (4, 960)]])
    foreign_checked = check_costs(
        foreign_route,
        places=foreign_places,
        visitor_type="foreign",
        budget_try=D("50000.00"),
        plan=DayPlanCosts(D("0.00"), D("0.00"), D("0.00")),
        eur_try_rate=RATE,
        start_date=TRIP_START,
        catalog=PRODUCTION_CATALOG,
    )
    foreign_checked.route.check_admission_pricing("foreign")
    foreign_snap = foreign_checked.route.admission_pricing
    assert foreign_snap is not None
    assert foreign_snap.selected_option == "card"
    assert foreign_snap.purchase is not None
    assert foreign_snap.purchase.quote.code == "museum_pass_istanbul"
    assert foreign_snap.comparison is not None
    assert foreign_snap.comparison.verified_single_tickets_try == D("4550.00")
    assert foreign_snap.comparison.verified_saving_try == D("350.00")
    assert [v.admission for v in foreign_snap.visits[:3]] == ["card", "card", "card"]
    maidens = foreign_snap.visits[3]
    assert maidens.admission == "single_ticket"
    assert maidens.effective_admission_try == D("1080.00")
    assert maidens.additional_charges == ()
    assert maidens.legacy_fee is True
    assert foreign_checked.total_try == D("5280.00")


def test_citizen_painting_museum_waiver_leaves_one_ticket_cheaper_than_the_card() -> None:
    """Dolmabahçe's ticket includes the Painting Museum, so the card would replace only 200 TL."""
    checked = _run_production_pricing(
        [[(DOLMABAHCE, 600), (PAINTING_MUSEUM, 780), (BEYLERBEYI, 960)]],
        visitor_type="citizen",
    )
    snap = checked.route.admission_pricing
    assert snap is not None
    assert snap.selected_option == "single_tickets"
    assert snap.mandatory is False
    assert snap.purchase is None
    assert snap.comparison is None
    assert snap.visits[0].admission == "single_ticket"  # Dolmabahçe (250)
    assert snap.visits[1].admission == "shared_ticket"  # Painting Museum (0 via #167)
    assert snap.visits[2].admission == "single_ticket"  # Beylerbeyi (200)
    assert checked.total_try == D("450.00")
