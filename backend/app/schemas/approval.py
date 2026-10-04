"""Rahbar tasdig'i sxemalari (migratsiya 0025)."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class PendingApprovalOut(ORMModel):
    """Ariza/ro'yxat qatoridagi qisqa belgi: amal rahbar tasdig'ini kutmoqda."""

    id: uuid.UUID
    kind: str
    status: str
    created_at: datetime


class ApprovalTargetOut(BaseModel):
    """Qaror uchun kontekst — rahbar boshqa sahifani ochmasdan hal qiladi.

    Yassi va ixtiyoriy maydonlar: ariza (`student_*`, `request_*`) yoki
    ro'yxat (`title`, `company_name`, ...) to'ldiriladi.
    """

    student_name: str | None = None
    student_id_number: str | None = None
    request_type: str | None = None
    request_status: str | None = None
    title: str | None = None
    company_name: str | None = None
    job_title: str | None = None
    list_status: str | None = None
    member_count: int | None = None
    consented_count: int | None = None


class ApprovalOut(BaseModel):
    id: uuid.UUID
    kind: str
    status: str
    target_type: str
    target_id: uuid.UUID
    # Muzlatilgan amal (yopish sababi, talabaga javob, a'zolar) va
    # tasdiqdan keyin `result` — bajarilgan amal natijasi.
    payload: dict[str, Any]
    requested_by: uuid.UUID
    requester_name: str | None = None
    decided_by: uuid.UUID | None = None
    decider_name: str | None = None
    decision_note: str | None = None
    decided_at: datetime | None = None
    created_at: datetime
    # Nishon yo'q bo'lsa (o'chirilgan ariza/ro'yxat) — `None`.
    target: ApprovalTargetOut | None = None


class ApproveIn(BaseModel):
    note: str | None = Field(default=None, max_length=2000)


class RejectIn(BaseModel):
    # Bo'sh joydan iborat izohni servis rad etadi (422).
    note: str = Field(min_length=1, max_length=2000)


class ApprovalSummary(BaseModel):
    pending: int
