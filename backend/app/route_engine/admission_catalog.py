"""Admission rules keyed by dataset identity. The card catalog awaits verified decisions."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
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


PRODUCTION_CATALOG = AdmissionCatalog(shared_tickets=SHARED_TICKETS)


def admission_catalog(settings: Settings, *, has_snapshot: bool = False) -> AdmissionCatalog | None:
    """Gate new snapshot writes during a rolling release; existing pricing stays enabled."""
    return PRODUCTION_CATALOG if settings.admission_pricing_enabled or has_snapshot else None
