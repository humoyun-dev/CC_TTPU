"""Ishga olish jarayoni sxemalari: korxona fikri va suhbatlar (reja 4-bosqich)."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.common import ORMModel

_TZ = ZoneInfo("Asia/Tashkent")

FeedbackDecision = Literal["INTERESTED", "INTERVIEW", "NOT_NOW", "REJECTED"]
InterviewFormat = Literal["ONSITE", "ONLINE", "PHONE"]


def _reason_code_ok(v: str | None) -> str | None:
    # Lokal import: `candidacy_service` sxemalarni import qiladi — aylanma bo'lmasin.
    from app.services.candidacy_service import REASON_CODES

    if v is not None and v not in REASON_CODES:
        raise ValueError(f"reason_code: {', '.join(sorted(REASON_CODES))}")
    return v


def _as_aware(v: datetime) -> datetime:
    """Vaqt zonasisiz qiymat — MARKAZ vaqti (brauzerning `datetime-local` maydoni
    zonasiz yuboradi, koordinator esa Toshkent vaqtida o'ylaydi)."""
    return v.replace(tzinfo=_TZ) if v.tzinfo is None else v


class FeedbackIn(BaseModel):
    """Korxonaning nomzod haqidagi fikri (havola sahifasidan)."""

    decision: FeedbackDecision
    reason_code: str | None = Field(default=None, max_length=32)
    comment: str | None = Field(default=None, max_length=1000)
    # Korxona taklif qilgan suhbat vaqtlari — erkin matn ("Du 10:00 yoki Se 14:00").
    proposed_times: str | None = Field(default=None, max_length=500)

    @field_validator("reason_code")
    @classmethod
    def _code(cls, v: str | None) -> str | None:
        return _reason_code_ok(v)

    @model_validator(mode="after")
    def _reject_needs_reason(self) -> FeedbackIn:
        if self.decision == "REJECTED" and self.reason_code is None:
            raise ValueError("Rad etish sababini tanlang")
        return self


class FeedbackOut(ORMModel):
    id: uuid.UUID
    decision: str
    reason_code: str | None = None
    comment: str | None = None
    proposed_times: str | None = None
    handled_at: datetime | None = None
    created_at: datetime


class FeedbackRecorded(BaseModel):
    recorded: bool
    message: str


class InterviewIn(BaseModel):
    scheduled_at: datetime
    format: InterviewFormat
    location: str | None = Field(default=None, max_length=500)   # manzil yoki havola
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("scheduled_at")
    @classmethod
    def _aware(cls, v: datetime) -> datetime:
        return _as_aware(v)


class InterviewUpdate(BaseModel):
    """Vaqtni ko'chirish yoki natija. `status` — faqat yakunlovchi qiymatlar."""

    scheduled_at: datetime | None = None
    format: InterviewFormat | None = None
    location: str | None = Field(default=None, max_length=500)
    notes: str | None = Field(default=None, max_length=2000)
    status: Literal["DONE", "CANCELLED", "NO_SHOW"] | None = None
    result_note: str | None = Field(default=None, max_length=2000)

    @field_validator("scheduled_at")
    @classmethod
    def _aware(cls, v: datetime | None) -> datetime | None:
        return None if v is None else _as_aware(v)


class InterviewOut(ORMModel):
    id: uuid.UUID
    application_id: uuid.UUID
    scheduled_at: datetime
    format: str
    location: str | None = None
    notes: str | None = None
    status: str
    result_note: str | None = None
    created_at: datetime
