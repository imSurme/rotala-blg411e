"""Users: only what login needs (DatabaseSchema.md §3.2, WBS-2.1; KVKK data minimization)."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, FetchedValue, Text, func, text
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
    )
