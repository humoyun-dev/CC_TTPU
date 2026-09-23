"""Ro'yxatdan o'tish anketasi (0022) — bot va admin uchun."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class AnswerIn(BaseModel):
    step: str = Field(max_length=40)
    # Qadamga qarab: matn, sana, UUID, bool yoki `null` (o'tkazib yuborish).
    # Tekshiruv servisda — qadam turiga bog'liq.
    value: Any = None


class RegistrationState(BaseModel):
    step: str | None
    completed: bool
    answers: dict[str, Any]
    verified: bool
    # `ok` | `not_found` | `ambiguous` | `name_mismatch` | `birth_date_mismatch` | `empty`
    registry: str | None = None


class OpenRegistrationRow(BaseModel):
    """Chala qolgan anketa — xodim qo'ng'iroq qilib to'ldirishi uchun."""

    user_id: uuid.UUID
    telegram_id: int | None
    language: str
    step: str | None
    answers: dict[str, Any]
    created_at: datetime
    updated_at: datetime
