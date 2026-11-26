"""Place data: categories, places and their hours, fees and extra categories.

Implements DatabaseSchema.md §3.1 (WBS-2.1). Deniz's pipeline fills these tables; the app
reads them.
"""

from datetime import date, datetime
from decimal import Decimal

from geoalchemy2 import Geography, WKBElement
from sqlalchemy import (
    REAL,
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    FetchedValue,
    ForeignKey,
    Identity,
    Index,
    Numeric,
    SmallInteger,
    Text,
    UniqueConstraint,
    func,
    literal_column,
    text,
)
from sqlalchemy.dialects.postgresql import ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.rules import http_link, inside_istanbul, max_length

POINT = Geography(geometry_type="POINT", srid=4326, spatial_index=False)


class Category(Base):
    __tablename__ = "categories"

    code: Mapped[str] = mapped_column(Text, primary_key=True)
    name_en: Mapped[str] = mapped_column(Text)
    name_tr: Mapped[str] = mapped_column(Text)
    default_visit_minutes: Mapped[int] = mapped_column(SmallInteger)
    default_fee_try: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    default_opening_hours: Mapped[str | None] = mapped_column(Text)
    sort_order: Mapped[int] = mapped_column(SmallInteger)

    __table_args__ = (
        CheckConstraint("code ~ '^[a-z_]+$'", name="code_format"),
        CheckConstraint("default_visit_minutes > 0", name="visit_positive"),
        CheckConstraint("default_fee_try >= 0", name="fee_not_negative"),
    )


class Place(Base):
    __tablename__ = "places"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    osm_type: Mapped[str] = mapped_column(Text)
    osm_id: Mapped[int] = mapped_column(BigInteger)
    wikidata_id: Mapped[str | None] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    name_en: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    category_code: Mapped[str] = mapped_column(ForeignKey("categories.code"))
    location: Mapped[WKBElement] = mapped_column(POINT)
    address: Mapped[str | None] = mapped_column(Text)
    website: Mapped[str | None] = mapped_column(Text)
    wikidata_sitelinks: Mapped[int | None]
    popularity_score: Mapped[float] = mapped_column(REAL, server_default=text("0"))
    visit_minutes: Mapped[int | None] = mapped_column(SmallInteger)
    opening_hours_raw: Mapped[str | None] = mapped_column(Text)
    hours_status: Mapped[str] = mapped_column(Text, server_default=text("'unknown'"))
    hours_source_url: Mapped[str | None] = mapped_column(Text)
    hours_checked_at: Mapped[date | None] = mapped_column(Date)
    fee_status: Mapped[str] = mapped_column(Text, server_default=text("'unknown'"))
    is_active: Mapped[bool] = mapped_column(server_default=text("true"))
    # Set when an administrator deactivates the place: a data load keeps it inactive until an
    # administrator reactivates it (FR-65, Q-34). No reference to the administrator.
    deactivated_by_admin_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), server_onupdate=FetchedValue()
    )

    __table_args__ = (
        UniqueConstraint("osm_type", "osm_id", name="uq_places_osm"),  # immediate: loader upserts
        CheckConstraint("osm_type IN ('node', 'way', 'relation')", name="osm_type"),
        CheckConstraint("osm_id > 0", name="osm_id_positive"),
        CheckConstraint("wikidata_id ~ '^Q[0-9]+$'", name="wikidata_format"),
        CheckConstraint("char_length(name) BETWEEN 1 AND 200", name="name_length"),
        CheckConstraint("char_length(name_en) BETWEEN 1 AND 200", name="name_en_length"),
        CheckConstraint(max_length("description", 1000), name="description_length"),
        CheckConstraint(inside_istanbul("location"), name="location_in_istanbul"),
        CheckConstraint(max_length("address", 200), name="address_length"),
        CheckConstraint(http_link("website"), name="website_http"),
        CheckConstraint("wikidata_sitelinks >= 0", name="sitelinks_not_negative"),
        CheckConstraint("popularity_score BETWEEN 0 AND 1", name="popularity_range"),
        CheckConstraint("visit_minutes > 0", name="visit_positive"),
        CheckConstraint(
            "hours_status IN ('verified', 'osm', 'default', 'unknown')", name="hours_status"
        ),
        CheckConstraint(http_link("hours_source_url"), name="hours_source_http"),
        CheckConstraint(
            "fee_status IN ('verified', 'osm', 'default', 'synthetic', 'unknown')",
            name="fee_status",
        ),
        CheckConstraint(
            "hours_status <> 'verified'"
            " OR (hours_source_url IS NOT NULL AND hours_checked_at IS NOT NULL)",
            name="verified_hours_have_source",
        ),
        CheckConstraint(
            "deactivated_by_admin_at IS NULL OR NOT is_active", name="admin_deactivated_inactive"
        ),
        Index(
            "uq_places_wikidata_active",
            "wikidata_id",
            unique=True,
            postgresql_where=text("is_active"),
        ),
        Index("ix_places_location", "location", postgresql_using="gist"),
    )


class PlaceExtraCategory(Base):
    """Types a place has besides its main category (Q-13); used only to match interests."""

    __tablename__ = "place_extra_categories"

    place_id: Mapped[int] = mapped_column(
        ForeignKey("places.id", ondelete="CASCADE"), primary_key=True
    )
    category_code: Mapped[str] = mapped_column(ForeignKey("categories.code"), primary_key=True)


class PlaceOpeningHours(Base):
    """One opening interval; minutes after midnight, Istanbul time; weekday 0 = Monday."""

    __tablename__ = "place_opening_hours"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    place_id: Mapped[int] = mapped_column(ForeignKey("places.id", ondelete="CASCADE"))
    weekday: Mapped[int] = mapped_column(SmallInteger)
    opens_minute: Mapped[int] = mapped_column(SmallInteger)
    closes_minute: Mapped[int] = mapped_column(SmallInteger)
    last_entry_minute: Mapped[int | None] = mapped_column(SmallInteger)  # Q-14b
    valid_from: Mapped[date | None] = mapped_column(Date)  # Q-14a, both days included
    valid_to: Mapped[date | None] = mapped_column(Date)

    __table_args__ = (
        CheckConstraint("weekday BETWEEN 0 AND 6", name="weekday"),
        CheckConstraint("opens_minute >= 0 AND opens_minute < 1440", name="opens_range"),
        CheckConstraint("closes_minute <= 2880", name="closes_max"),
        CheckConstraint("opens_minute < closes_minute", name="order"),
        CheckConstraint(
            "last_entry_minute IS NULL"
            " OR (last_entry_minute >= opens_minute AND last_entry_minute < closes_minute)",
            name="last_entry",
        ),
        CheckConstraint(
            "valid_from IS NULL OR valid_to IS NULL OR valid_from <= valid_to", name="valid_range"
        ),
        # No two intervals of a place overlap on the same weekday while both are valid.
        ExcludeConstraint(
            (literal_column("place_id"), "="),
            (literal_column("weekday"), "="),
            (literal_column("daterange(valid_from, valid_to, '[]')"), "&&"),
            (literal_column("int4range(opens_minute, closes_minute)"), "&&"),
            name="ex_place_opening_hours_overlap",
            using="gist",
        ),
    )


class PlaceFee(Base):
    __tablename__ = "place_fees"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    place_id: Mapped[int] = mapped_column(ForeignKey("places.id", ondelete="CASCADE"))
    visitor_type: Mapped[str] = mapped_column(Text, server_default=text("'standard'"))
    amount: Mapped[Decimal] = mapped_column(Numeric(10, 2))  # as published (Q-15)
    currency: Mapped[str] = mapped_column(Text, server_default=text("'TRY'"))
    is_synthetic: Mapped[bool] = mapped_column(server_default=text("false"))
    source_url: Mapped[str | None] = mapped_column(Text)
    checked_at: Mapped[date | None] = mapped_column(Date)

    __table_args__ = (
        UniqueConstraint("place_id", "visitor_type", name="uq_place_fees_place_visitor"),
        CheckConstraint("visitor_type IN ('standard', 'foreign', 'citizen')", name="visitor_type"),
        CheckConstraint("amount >= 0", name="amount_not_negative"),
        CheckConstraint("currency IN ('TRY', 'EUR')", name="currency"),
        CheckConstraint(http_link("source_url"), name="source_http"),
    )
