"""Talaba xotirasi (migratsiya 0028, qaror LF) — suhbatning ixcham xulosasi."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Integer, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class StudentMemory(TimestampMixin, Base):
    __tablename__ = "student_memories"

    student_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("students.id", ondelete="CASCADE"), primary_key=True
    )
    # Kalitlar: goals, interests, concerns, advice_given, next_steps — har biri list[str].
    summary: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    pending_turns: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    # Xulosaga HALI kirmagan xabarlar (≤16, tozalangan) — muvaffaqiyatli yangilanishda bo'shatiladi.
    pending_messages: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    summarized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
