"""Routes: one trip, the interests the traveler chose and the ordered stops of every day.

Implements DatabaseSchema.md §3.3 (WBS-2.1). The shapes of `constraints` and `warnings` are defined
by Pydantic models in app.schemas; the database only checks that they are an object and a list.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from geoalchemy2 import Geography, WKBElement
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    FetchedValue,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.rules import inside_istanbul, max_length
from app.schemas.admission_pricing import AdmissionPricingV1


class Route(Base):
    __tablename__ = "routes"

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(Text, server_default=text("'draft'"))
    title: Mapped[str | None] = mapped_column(Text)
    start_date: Mapped[date] = mapped_column(Date)
    day_count: Mapped[int] = mapped_column(SmallInteger)
    budget_try: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    budget_level: Mapped[str] = mapped_column(Text)
    pace: Mapped[str] = mapped_column(Text)
    visitor_type: Mapped[str] = mapped_column(Text, server_default=text("'foreign'"))
    accommodation_name: Mapped[str | None] = mapped_column(Text)
    accommodation_location: Mapped[WKBElement | None] = mapped_column(
        Geography(geometry_type="POINT", srid=4326, spatial_index=False)
    )
    constraints: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    total_cost_try: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    admission_pricing: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    total_travel_minutes: Mapped[int | None] = mapped_column(Integer)
    warnings: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, server_default=text("'[]'::jsonb")
    )
    # The plan of before the last assistant edit (`app.text_edits.undo`, CR-16); null = no undo.
    undo_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    version: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), server_onupdate=FetchedValue()
    )

    def pricing_snapshot(self) -> AdmissionPricingV1 | None:
        """Read the exact stored FR-43/FR-54 admission plan, including its version."""
        if self.admission_pricing is None:
            return None
        return AdmissionPricingV1.model_validate(self.admission_pricing)

    # Every change increases `version`; an edit sent with an old version fails (409 in the API).
    __mapper_args__ = {"version_id_col": version}  # noqa: RUF012

    __table_args__ = (
        CheckConstraint("status IN ('draft', 'saved')", name="status"),
        CheckConstraint("char_length(title) BETWEEN 1 AND 200", name="title_length"),
        CheckConstraint("day_count BETWEEN 1 AND 7", name="day_count"),
        CheckConstraint("budget_try > 0", name="budget_positive"),
        CheckConstraint("budget_level IN ('economy', 'mid_range', 'high')", name="budget_level"),
        CheckConstraint("pace IN ('relaxed', 'normal', 'intensive')", name="pace"),
        CheckConstraint("visitor_type IN ('foreign', 'citizen')", name="visitor_type"),
        CheckConstraint(
            "char_length(accommodation_name) BETWEEN 1 AND 200", name="accommodation_name_length"
        ),
        CheckConstraint(
            inside_istanbul("accommodation_location"), name="accommodation_in_istanbul"
        ),
        CheckConstraint("jsonb_typeof(constraints) = 'object'", name="constraints_object"),
        CheckConstraint("total_cost_try >= 0", name="total_cost_not_negative"),
        CheckConstraint("total_travel_minutes >= 0", name="total_travel_not_negative"),
        CheckConstraint("jsonb_typeof(warnings) = 'array'", name="warnings_array"),
        CheckConstraint(
            "jsonb_typeof(admission_pricing) = 'object'", name="admission_pricing_object"
        ),
        CheckConstraint("jsonb_typeof(undo_snapshot) = 'object'", name="undo_snapshot_object"),
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint("status <> 'saved' OR title IS NOT NULL", name="saved_has_title"),
        CheckConstraint(
            "accommodation_name IS NULL OR accommodation_location IS NOT NULL",
            name="accommodation_name_needs_location",
        ),
        Index("ix_routes_user_updated", "user_id", text("updated_at DESC")),
        Index("ix_routes_draft_updated", "updated_at", postgresql_where=text("status = 'draft'")),
    )


class RouteInterest(Base):
    __tablename__ = "route_interests"

    route_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("routes.id", ondelete="CASCADE"), primary_key=True
    )
    category_code: Mapped[str] = mapped_column(ForeignKey("categories.code"), primary_key=True)


class RouteStop(Base):
    __tablename__ = "route_stops"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    route_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("routes.id", ondelete="CASCADE"))
    day_number: Mapped[int] = mapped_column(SmallInteger)
    position: Mapped[int] = mapped_column(SmallInteger)
    kind: Mapped[str] = mapped_column(Text)
    place_id: Mapped[int | None] = mapped_column(ForeignKey("places.id", ondelete="RESTRICT"))
    label: Mapped[str | None] = mapped_column(Text)
    arrival_minute: Mapped[int | None] = mapped_column(SmallInteger)
    departure_minute: Mapped[int | None] = mapped_column(SmallInteger)
    travel_minutes_from_previous: Mapped[int | None] = mapped_column(SmallInteger)
    travel_mode: Mapped[str | None] = mapped_column(Text)
    cost_try: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))  # null = unknown, 0 = free
    explanation: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint("day_number BETWEEN 1 AND 7", name="day_number"),
        CheckConstraint("position >= 1", name="position"),
        CheckConstraint("kind IN ('visit', 'meal', 'accommodation')", name="kind"),
        CheckConstraint("char_length(label) BETWEEN 1 AND 200", name="label_length"),
        CheckConstraint("arrival_minute BETWEEN 0 AND 2880", name="arrival_range"),
        CheckConstraint("departure_minute BETWEEN 0 AND 2880", name="departure_range"),
        CheckConstraint("travel_minutes_from_previous >= 0", name="travel_not_negative"),
        CheckConstraint("travel_mode IN ('walking', 'driving')", name="travel_mode"),
        CheckConstraint("cost_try >= 0", name="cost_not_negative"),
        CheckConstraint(max_length("explanation", 1000), name="explanation_length"),
        CheckConstraint("(kind = 'visit') = (place_id IS NOT NULL)", name="visit_has_place"),
        CheckConstraint("arrival_minute <= departure_minute", name="arrival_before_departure"),
        CheckConstraint(
            "(arrival_minute IS NULL) = (departure_minute IS NULL)", name="times_together"
        ),
        CheckConstraint(
            "(travel_minutes_from_previous IS NULL) = (travel_mode IS NULL)",
            name="travel_together",
        ),
        # Checked at commit, so one edit can swap two stops (positions or places).
        UniqueConstraint(
            "route_id",
            "day_number",
            "position",
            name="uq_route_stops_order",
            deferrable=True,
            initially="DEFERRED",
        ),
        UniqueConstraint(
            "route_id",
            "place_id",
            name="uq_route_stops_place",
            deferrable=True,
            initially="DEFERRED",
        ),
        Index("ix_route_stops_place", "place_id"),
    )


class VisitedPlace(Base):
    """A visit of a route that the traveler marked as visited (CR-21).

    Not a column of `route_stops`: an edit writes the stops again, and a mark is no change of the
    route, so `routes.version` and `updated_at` stay.
    """

    __tablename__ = "visited_places"

    route_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("routes.id", ondelete="CASCADE"), primary_key=True
    )
    place_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("places.id", ondelete="CASCADE"), primary_key=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (Index("ix_visited_places_place", "place_id"),)


class ExplanationTranslation(Base):
    """An explanation of a route in the other language (CR-26, FR-24).

    Not a column of `route_stops`: a translation is no change of the route, so `routes.version` and
    `updated_at` stay, and an edit that writes the stops again keeps it. The key is the original
    text, not the place: a new explanation of the same place never gets the old one's translation,
    and an explanation that an undo brings back still has its own.
    """

    __tablename__ = "explanation_translations"

    route_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("routes.id", ondelete="CASCADE"), primary_key=True
    )
    language: Mapped[str] = mapped_column(Text, primary_key=True)  # of `text`
    source_hash: Mapped[str] = mapped_column(Text, primary_key=True)  # SHA-256 of the original
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        CheckConstraint("language IN ('en', 'tr')", name="language"),
        CheckConstraint("char_length(source_hash) = 64", name="source_hash_length"),
        CheckConstraint("char_length(text) BETWEEN 1 AND 1000", name="text_length"),
    )
