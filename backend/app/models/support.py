"""Supporting tables: the travel-time cache and the LLM usage log (DatabaseSchema.md §3.4)."""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class TravelTime(Base):
    """OpenRouteService results between two places; `straight_line` rows are temporary (Q-09b)."""

    __tablename__ = "travel_times"

    origin_place_id: Mapped[int] = mapped_column(
        ForeignKey("places.id", ondelete="CASCADE"), primary_key=True
    )
    destination_place_id: Mapped[int] = mapped_column(
        ForeignKey("places.id", ondelete="CASCADE"), primary_key=True
    )
    mode: Mapped[str] = mapped_column(Text, primary_key=True)
    duration_seconds: Mapped[int] = mapped_column(Integer)
    distance_meters: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(Text)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        CheckConstraint("mode IN ('walking', 'driving')", name="mode"),
        CheckConstraint("duration_seconds >= 0", name="duration_not_negative"),
        CheckConstraint("distance_meters >= 0", name="distance_not_negative"),
        CheckConstraint("source IN ('ors', 'straight_line')", name="source"),
        CheckConstraint("origin_place_id <> destination_place_id", name="different_places"),
        Index("ix_travel_times_destination", "destination_place_id"),
    )


class LlmCall(Base):
    """One LLM request: numbers only, never the prompt or the answer (privacy, size)."""

    __tablename__ = "llm_calls"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    route_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("routes.id", ondelete="SET NULL"))
    purpose: Mapped[str] = mapped_column(Text)
    provider: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)
    prompt_tokens: Mapped[int | None] = mapped_column(Integer)  # null if no usage was returned
    completion_tokens: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    outcome: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        CheckConstraint(
            "purpose IN ('generate', 'repair', 'edit_parse', 'translate')", name="purpose"
        ),
        CheckConstraint("prompt_tokens >= 0", name="prompt_tokens"),
        CheckConstraint("completion_tokens >= 0", name="completion_tokens"),
        CheckConstraint("latency_ms >= 0", name="latency"),
        CheckConstraint(
            "outcome IN ('ok', 'invalid_output', 'timeout', 'rate_limited', 'error')",
            name="outcome",
        ),
        Index("ix_llm_calls_route", "route_id"),
    )
