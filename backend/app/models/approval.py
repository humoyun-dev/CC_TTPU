"""Rahbar tasdig'i (migratsiya 0025) — koordinatorning yuqori ta'sirli amali.

Amal (ariza yopish, ro'yxatni korxonaga taqdim etish) darhol bajarilmaydi:
`PENDING` so'rov bo'lib turadi, bo'lim rahbari tasdiqlasa — o'sha paytda
bajariladi (`approval_service.decide`), rad etsa — bajarilmaydi.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDMixin
from app.models.user import User


class Approval(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "approvals"

    # `ApprovalKind` qiymati (VARCHAR + CHECK, PG enum emas).
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    target_type: Mapped[str] = mapped_column(String(40), nullable=False)
    target_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    # Amalni bajarish uchun kerakli ma'lumot (masalan yopish sababi) — so'rov
    # paytida muzlatiladi: rahbar AYNAN koordinator so'ragan amalni tasdiqlaydi.
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    # `ApprovalStatus` qiymati.
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="PENDING")
    requested_by: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    decided_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id")
    )
    decision_note: Mapped[str | None] = mapped_column(Text)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    requester: Mapped[User] = relationship(foreign_keys=[requested_by], lazy="raise")
    decider: Mapped[User | None] = relationship(foreign_keys=[decided_by], lazy="raise")
