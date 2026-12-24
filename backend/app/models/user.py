"""Users: only what login and the daily limit need (DatabaseSchema.md §3.2, WBS-2.1; KVKK)."""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import CheckConstraint, Date, DateTime, FetchedValue, Integer, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    email: Mapped[str] = mapped_column(Text, unique=True)  # stored in lower case
    password_hash: Mapped[str] = mapped_column(Text)  # Argon2id; the password is never stored
    role: Mapped[str] = mapped_column(Text, server_default=text("'traveler'"))
    is_active: Mapped[bool] = mapped_column(server_default=text("true"))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # FR-29 (#92): the traveler's route generations, text edits and translated routes (CR-26) on
    # the Istanbul day `usage_day` (null before the first). Route generation (WBS-4.4), the first
    # parser call of a text edit (WBS-6.2) and a translation each reset the counts when the day
    # has changed, check their limit and add one, in one UPDATE.
    usage_day: Mapped[date | None] = mapped_column(Date)
    generations: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    text_edits: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    translations: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    # Raised by a password change, so every token issued before it is rejected (CR-19).
    token_version: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    # The usual choices for a new trip (`app.schemas.account.Preferences`, CR-19); null before the
    # first time they are saved.
    preferences: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), server_onupdate=FetchedValue()
    )

    __table_args__ = (
        CheckConstraint("email = lower(email)", name="email_lower"),
        CheckConstraint(
            "email ~ '^[^@\\s]+@[^@\\s]+$' AND char_length(email) <= 254", name="email_format"
        ),
        CheckConstraint("role IN ('traveler', 'admin')", name="role"),
        CheckConstraint("generations >= 0", name="generations_not_negative"),
        CheckConstraint("text_edits >= 0", name="text_edits_not_negative"),
        CheckConstraint("translations >= 0", name="translations_not_negative"),
        CheckConstraint("jsonb_typeof(preferences) = 'object'", name="preferences_object"),
        CheckConstraint("token_version >= 0", name="token_version_not_negative"),
        CheckConstraint(
            "usage_day IS NOT NULL OR (generations = 0 AND text_edits = 0)", name="counts_need_day"
        ),
        CheckConstraint("usage_day IS NOT NULL OR translations = 0", name="translations_need_day"),
    )
