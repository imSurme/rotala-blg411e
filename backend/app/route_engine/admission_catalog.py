"""Admission rules keyed by dataset identity (CR-07, FR-70, #167, #176)."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Literal

from app.core.config import Settings
from app.schemas.admission_pricing import (
    AdditionalCharge,
    Currency,
    FeeQuote,
    SourceEvidence,
    VisitorType,
)

OsmIdentity = tuple[str, int]


@dataclass(frozen=True)
class SharedTicket:
    parent: OsmIdentity
    dependent: OsmIdentity
    same_day: bool


# #167 / Q-54. These are the paid combined tickets in the dataset, for both visitor types.
SHARED_TICKETS = (
    SharedTicket(("way", 335415778), ("relation", 4742554), same_day=True),
    SharedTicket(("way", 24826707), ("way", 175523076), same_day=False),
)


@dataclass(frozen=True)
class ValidityPolicy:
    """An explicit local-calendar or elapsed-time validity rule, with a defined end boundary."""

    unit: Literal["calendar_days", "elapsed_minutes"]
    length: int
    inclusive_end: bool = False

    def __post_init__(self) -> None:
        if self.length <= 0 or (self.unit == "calendar_days" and self.inclusive_end):
            raise ValueError("validity needs a positive length; calendar end is exclusive")

    def end(self, start: datetime) -> datetime:
        if self.unit == "elapsed_minutes":
            return start + timedelta(minutes=self.length)
        return datetime.combine(start.date() + timedelta(days=self.length), time(), start.tzinfo)


MUSEUMPASS_VALIDITY = ValidityPolicy("calendar_days", 5)
MUZEKART_VALIDITY = ValidityPolicy("calendar_days", 365)


@dataclass(frozen=True)
class Coverage:
    mode: Literal["full", "mandatory", "partial", "excluded", "unresolved"] = "full"
    latest_entry_minute: int | None = None  # inclusive, Istanbul local clock
    remaining_admission: FeeQuote | None = None
    source: SourceEvidence | None = None

    @property
    def verified(self) -> bool:
        return self.source is not None and self.source.checked_at is not None

    @property
    def confirmed(self) -> bool:
        """Verified card admission; an excluded or unresolved place keeps its own fee (#176)."""
        return self.verified and self.mode not in {"excluded", "unresolved"}


@dataclass(frozen=True)
class CardPolicy:
    code: str
    amount: Decimal | None
    currency: Currency
    source: SourceEvidence | None
    validity: ValidityPolicy
    coverage: Mapping[OsmIdentity, Coverage]
    latest_entry_minute: int | None = None

    def __post_init__(self) -> None:
        if self.code == "museum_pass_istanbul" and self.validity != MUSEUMPASS_VALIDITY:
            raise ValueError("MuseumPass İstanbul requires five Istanbul calendar days")


@dataclass(frozen=True)
class AdmissionCatalog:
    shared_tickets: tuple[SharedTicket, ...] = ()
    cards: Mapping[VisitorType, CardPolicy] = field(default_factory=dict)
    additional_charges: Mapping[VisitorType, Mapping[OsmIdentity, tuple[AdditionalCharge, ...]]] = (
        field(default_factory=dict)
    )


# Live-verified official museum-card sources (CR-07, Q-96, #176, checked 2026-12-22).
_CATALOG_CHECKED_AT = date(2026, 12, 22)
_MUSEUMPASS_SOURCE = SourceEvidence(
    source_url="https://muze.gov.tr/urun-detay?CatalogNo=WEB-MSP01-05-009",
    checked_at=_CATALOG_CHECKED_AT,
)
_MUZEKART_SOURCE = SourceEvidence(
    source_url="https://muze.gov.tr/urun-detay?CatalogNo=KRT-MBL01-08-008",
    checked_at=_CATALOG_CHECKED_AT,
)
_MUZEKART_TARIFF_SOURCE = SourceEvidence(
    source_url="https://dosim.ktb.gov.tr/Eklenti/155635,mfiyat-cetvelipdf.pdf?0",
    checked_at=_CATALOG_CHECKED_AT,
)
_DOSIM_TARIFF_SOURCE = SourceEvidence(
    source_url="https://dosim.ktb.gov.tr/TR-218202/muze-ve-oren-yeri-ucretleri.html",
    checked_at=_CATALOG_CHECKED_AT,
)
_GALATA_SOURCE = SourceEvidence(
    source_url="https://muze.gov.tr/muze-detay?SectionId=GLT04&DistId=MRK",
    checked_at=_CATALOG_CHECKED_AT,
)
_KIZ_KULESI_SOURCE = SourceEvidence(
    source_url="https://muze.gov.tr/muze-detay?distId=MRK&sectionId=KZK02",
    checked_at=_CATALOG_CHECKED_AT,
)
_BASILICA_CISTERN_SOURCE = SourceEvidence(
    source_url="https://yerebatansarnici.gov.tr/tr/bilet-satin-al/",
    checked_at=_CATALOG_CHECKED_AT,
)
_TOPKAPI_SOURCE = SourceEvidence(
    source_url="https://www.millisaraylar.gov.tr/Lokasyon/2/Topkapi-Sarayi",
    checked_at=_CATALOG_CHECKED_AT,
)
_DOLMABAHCE_SOURCE = SourceEvidence(
    source_url="https://www.millisaraylar.gov.tr/Lokasyon/3/Dolmabahce-Sarayi",
    checked_at=_CATALOG_CHECKED_AT,
)
_PAINTING_MUSEUM_SOURCE = SourceEvidence(
    source_url="https://www.millisaraylar.gov.tr/Lokasyon/11/Resim-Muzesi",
    checked_at=_CATALOG_CHECKED_AT,
)
_YILDIZ_PORCELAIN_SOURCE = SourceEvidence(
    source_url="https://www.millisaraylar.gov.tr/Lokasyon/18/Yildiz-Cini-ve-Porselen-Fabrikasi",
    checked_at=_CATALOG_CHECKED_AT,
)
_AYASOFYA_EXPERIENCE_SOURCE = SourceEvidence(
    source_url="https://muze.gov.tr/muze-detay?DistId=MRK&SectionId=YSM01",
    checked_at=_CATALOG_CHECKED_AT,
)

# MuseumPass İstanbul E-Card (foreign visitors, 105 EUR, 5 Istanbul calendar days, CR-07).
# Official valid-museums map (WEB-MSP01-05-009) lists 13 museums/sections: 9 active DB matches
# below, plus 4 inactive/sub-unit entries (Great Palace Mosaics way/1153966162 inactive, Adam
# Mickiewicz node/3254468506 inactive, Topkapı Harem included in Topkapı combined ticket,
# Topkapı Darphane absent from DB). Cutoffs are stated verbatim on WEB-MSP01-05-009.
MUSEUMPASS_ISTANBUL_CARD = CardPolicy(
    code="museum_pass_istanbul",
    amount=Decimal("105.00"),
    currency="EUR",
    source=_MUSEUMPASS_SOURCE,
    validity=MUSEUMPASS_VALIDITY,
    coverage={
        # İstanbul Arkeoloji Müzeleri (18:45 cutoff)
        ("way", 335374188): Coverage("full", latest_entry_minute=1125, source=_MUSEUMPASS_SOURCE),
        # Galata Mevlevihanesi Müzesi
        ("way", 165718178): Coverage("full", source=_MUSEUMPASS_SOURCE),
        # Galata Kulesi (18:14 cutoff)
        ("way", 23236783): Coverage("full", latest_entry_minute=1094, source=_MUSEUMPASS_SOURCE),
        # Rumeli Hisarı
        ("relation", 7318154): Coverage("full", source=_MUSEUMPASS_SOURCE),
        # İslam Bilim ve Teknoloji Tarihi Müzesi
        ("node", 5113620695): Coverage("full", source=_MUSEUMPASS_SOURCE),
        # Kız Kulesi (boat transfer charged separately in ADDITIONAL_CHARGES)
        ("relation", 4429796): Coverage("full", source=_MUSEUMPASS_SOURCE),
        # Türk ve İslam Eserleri Müzesi (18:45 cutoff)
        ("node", 5113500256): Coverage("full", latest_entry_minute=1125, source=_MUSEUMPASS_SOURCE),
        # Topkapı Sarayı: official map includes Palace + Harem + Hagia Irene + Darphane,
        # covering the full 2,750 TRY combined ticket stored in Rotala.
        ("way", 335415778): Coverage("full", source=_MUSEUMPASS_SOURCE),
        # Aya İrini Kilisesi (#167 waives it on Topkapı's day before card comparison)
        ("relation", 4742554): Coverage("full", source=_MUSEUMPASS_SOURCE),
    },
)

# Mobile MüzeKart (Turkish citizens, 300 TRY per DÖSİMM EK-2 table IV price list, 1 year).
# Card price uses DÖSİMM EK-2 table IV; covered-place entries cite KRT-MBL01-08-008 or venue pages.
MUZEKART_CARD = CardPolicy(
    code="muze_kart",
    amount=Decimal("300.00"),
    currency="TRY",
    source=_MUZEKART_TARIFF_SOURCE,
    validity=MUZEKART_VALIDITY,
    coverage={
        # Mandatory MüzeKart-only DÖSİMM venues (7 active DB rows: "Müzekart ile Girilebilir.")
        # Galata Kulesi: GLT04 box office closes 18:14; Night Museology 18:30-22:00 (+200 TL)
        ("way", 23236783): Coverage("mandatory", latest_entry_minute=1094, source=_GALATA_SOURCE),
        ("way", 335374188): Coverage("mandatory", source=_DOSIM_TARIFF_SOURCE),
        ("node", 5113500256): Coverage("mandatory", source=_DOSIM_TARIFF_SOURCE),
        ("relation", 7318154): Coverage("mandatory", source=_DOSIM_TARIFF_SOURCE),
        ("way", 165718178): Coverage("mandatory", source=_DOSIM_TARIFF_SOURCE),
        ("node", 5113620695): Coverage("mandatory", source=_DOSIM_TARIFF_SOURCE),
        # Kız Kulesi: mandatory MüzeKart admission + 110 TRY boat transfer in ADDITIONAL_CHARGES
        ("relation", 4429796): Coverage("mandatory", source=_KIZ_KULESI_SOURCE),
        # Optional full MüzeKart venues (9 active DB rows with verified citizen tickets)
        # Yerebatan Sarnıcı: CR-07 keeps it in ordinary comparison (full 2,250 TRY ticket exists)
        ("way", 1184924695): Coverage("full", source=_BASILICA_CISTERN_SOURCE),
        # Milli Saraylar venues covered under the general Milli Saraylar MüzeKart rule
        # Resim Müzesi (#167 paid Dolmabahçe waives it first when both are in the route)
        ("way", 175523076): Coverage("full", source=_PAINTING_MUSEUM_SOURCE),
        ("node", 6180706492): Coverage("full", source=_MUZEKART_SOURCE),  # Saray Koleks.
        ("way", 61736367): Coverage("full", source=_MUZEKART_SOURCE),  # Beylerbeyi Sarayı
        ("node", 4477143891): Coverage("full", source=_MUZEKART_SOURCE),  # Yıldız Sarayı
        ("way", 312484207): Coverage("full", source=_MUZEKART_SOURCE),  # Ihlamur Kasrı
        ("way", 230687140): Coverage("full", source=_MUZEKART_SOURCE),  # Küçüksu Kasrı
        ("way", 48733129): Coverage("full", source=_MUZEKART_SOURCE),  # Maslak Kasrı
        ("node", 3254396169): Coverage("full", source=_YILDIZ_PORCELAIN_SOURCE),  # Yıldız Çini
        # Explicitly verified exclusions (confirmed=False; retain stored tickets, zero card savings)
        # Topkapı Sarayı: stored 500 TRY ticket bundles excluded Harem & Aya İrini (PO 17 Dec)
        ("way", 335415778): Coverage("excluded", source=_TOPKAPI_SOURCE),
        # Aya İrini: explicitly excluded on KRT-MBL01-08-008 & millisaraylar.gov.tr
        ("relation", 4742554): Coverage("excluded", source=_MUZEKART_SOURCE),
        # Dolmabahçe Sarayı: Selamlık explicitly excluded on millisaraylar.gov.tr
        ("way", 24826707): Coverage("excluded", source=_DOLMABAHCE_SOURCE),
        # Beykoz Cam ve Billur Müzesi: explicitly excluded on KRT-MBL01-08-008 & millisaraylar
        ("way", 1112685777): Coverage("excluded", source=_MUZEKART_SOURCE),
        # İstanbul Havalimanı Müzesi: DÖSİMM charges 13 EUR to citizens & foreigners (no MüzeKart)
        ("node", 8071687535): Coverage("excluded", source=_DOSIM_TARIFF_SOURCE),
        # Ayasofya Tarih ve Deneyim Müzesi: YSM01 excludes MüzeKart (citizens pay 12.50 EUR)
        ("node", 11867279469): Coverage("excluded", source=_AYASOFYA_EXPERIENCE_SOURCE),
        # Free (0 TRY) DÖSİMM museums excluded from paid card comparison
        ("node", 8205092817): Coverage("excluded", source=_DOSIM_TARIFF_SOURCE),  # Türbeler Müzesi
        ("way", 1114859805): Coverage("excluded", source=_DOSIM_TARIFF_SOURCE),  # Hafıza 15 Temmuz
    },
)

# Payable extras not covered by museum cards (CR-07, Q-96, #176).
# On muze.gov.tr KZK02 (TR), "Taşıma Ücreti 110 TL" is published next to the citizen MüzeKart
# line (`status="verified"`, `included_in_original_fee=True` against the 110 TRY citizen fee).
# For foreign visitors, DÖSİMM lists 27 EUR admission while EN KZK02 shows 35 EUR with no
# separate boat price, so 110 TRY is unconfirmed for foreigners (`status="unverified"`,
# `included_in_original_fee=False`).
ADDITIONAL_CHARGES: Mapping[VisitorType, Mapping[OsmIdentity, tuple[AdditionalCharge, ...]]] = {
    "citizen": {
        ("relation", 4429796): (
            AdditionalCharge(
                code="boat_transfer",
                quote=FeeQuote(
                    amount_try=Decimal("110.00"),
                    status="verified",
                    visitor_type="standard",
                    amount=Decimal("110.00"),
                    currency="TRY",
                    source=_KIZ_KULESI_SOURCE,
                ),
                included_in_original_fee=True,
            ),
        ),
    },
    "foreign": {
        ("relation", 4429796): (
            AdditionalCharge(
                code="boat_transfer",
                quote=FeeQuote(
                    amount_try=Decimal("110.00"),
                    status="unverified",
                    visitor_type="standard",
                    amount=Decimal("110.00"),
                    currency="TRY",
                    source=_KIZ_KULESI_SOURCE,
                ),
                included_in_original_fee=False,
            ),
        ),
    },
}

PRODUCTION_CATALOG = AdmissionCatalog(
    shared_tickets=SHARED_TICKETS,
    cards={
        "foreign": MUSEUMPASS_ISTANBUL_CARD,
        "citizen": MUZEKART_CARD,
    },
    additional_charges=ADDITIONAL_CHARGES,
)


def admission_catalog(settings: Settings, *, has_snapshot: bool = False) -> AdmissionCatalog | None:
    """Gate new snapshot writes during a rolling release; existing pricing stays enabled."""
    return PRODUCTION_CATALOG if settings.admission_pricing_enabled or has_snapshot else None
