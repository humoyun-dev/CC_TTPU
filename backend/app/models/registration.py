"""Ro'yxatdan o'tish anketasi qoralamasi (migratsiya 0022).

Har javob DARHOL shu yerga yoziladi: talaba qaytsa qolgan joyidan davom etadi,
xodim esa chala qolganlarni ko'rib, qo'ng'iroq qilib to'ldiradi. Qadam tartibi
va tekshiruvlar `services/registration_service.py` da — bot ham, admin ham
o'sha yerdan o'tadi.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class RegistrationDraft(Base):
    __tablename__ = "registration_drafts"

    user_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    # Kalit BOR = savol javoblangan (qiymat `None` = o'tkazib yuborilgan).
    answers: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    # Keyingi so'raladigan qadam — `next_step(answers)` natijasining nusxasi,
    # xodim ro'yxatini SQL'da filtrlash uchun. `None` = tugagan.
    step: Mapped[str | None] = mapped_column(String(40))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
