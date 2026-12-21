"""Stored and public admission pricing contract (FR-35, FR-43, FR-54, #167, #176)."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Money = Annotated[Decimal, Field(ge=0, max_digits=10, decimal_places=2)]
VisitorType = Literal["foreign", "citizen"]
Currency = Literal["TRY", "EUR"]
FeeStatus = Literal["verified", "synthetic", "unverified", "assumed_free", "unknown"]


class PricingModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SourceEvidence(PricingModel):
    source_url: str = Field(min_length=1)
    checked_at: date | None = None


class FeeQuote(PricingModel):
    """The original BR-01 fee, including the actual row selected for this visitor."""

    amount_try: Money | None
    status: FeeStatus
    visitor_type: Literal["standard", "foreign", "citizen"] | None = None
    amount: Money | None = None
    currency: Currency | None = None
    eur_try_rate: Decimal | None = None
    source: SourceEvidence | None = None

    @property
    def verified(self) -> bool:
        return self.amount_try is not None and self.status == "verified" and self.source is not None


class AdditionalCharge(PricingModel):
    """A payable extra such as a ferry. Its quote is independent of the admission ticket."""

    code: str
    quote: FeeQuote
    included_in_original_fee: bool = False


class VisitAdmissionPricing(PricingModel):
    place_id: int
    day_number: int
    position: int
    original_fee: FeeQuote
    admission: Literal["single_ticket", "shared_ticket", "card", "partial_card", "unknown"]
    effective_admission_try: Money | None
    shared_ticket_parent_place_id: int | None = None
    coverage_source: SourceEvidence | None = None
    remaining_admission_quote: FeeQuote | None = None
    additional_charges: tuple[AdditionalCharge, ...] = ()
    legacy_fee: bool = False
    requires_card: bool = False


class CardQuote(PricingModel):
    code: str
    visitor_type: VisitorType
    amount: Money
    currency: Currency
    price_try: Money
    eur_try_rate: Decimal
    source: SourceEvidence


class CardWindow(PricingModel):
    valid_from: datetime
    valid_until: datetime
    inclusive_end: bool
    charge_day: int
    covered_place_ids: tuple[int, ...]


class CardPurchase(CardWindow):
    quote: CardQuote


class CardComparison(PricingModel):
    card_quote: CardQuote
    window: CardWindow
    verified_single_tickets_try: Money
    verified_card_option_try: Money
    verified_saving_try: Money | None = None


class PricingTotal(PricingModel):
    known_try: Money
    complete: bool


class DayAdmissionPricing(PricingModel):
    day_number: int
    transport_try: Money
    meal_try: Money
    card_charge_try: Money
    total: PricingTotal


class PricingExplanation(PricingModel):
    code: Literal["card_cheaper", "single_tickets", "mandatory_card", "mandatory_card_unpriced"]
    card_code: str
    card_price_try: Money | None = None
    verified_single_tickets_try: Money | None = None
    verified_card_option_try: Money | None = None
    verified_saving_try: Money | None = None


class AdmissionPricingV1(PricingModel):
    """The complete financial snapshot for a route with admission pricing enabled."""

    version: Literal[1] = 1
    visitor_type: VisitorType
    selected_option: Literal["single_tickets", "card"]
    mandatory: bool
    visits: tuple[VisitAdmissionPricing, ...]
    comparison: CardComparison | None
    purchase: CardPurchase | None
    days: tuple[DayAdmissionPricing, ...]
    total: PricingTotal
    explanation: PricingExplanation | None
