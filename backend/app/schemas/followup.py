"""Kuzatuv sxemalari (reja §11)."""
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import FollowUpStage
from app.schemas.common import ORMModel


class PendingQuestionOut(BaseModel):
    """Talaba javob berishi kerak bo'lgan savol.

    `token` — BIR MARTALIK identifikator (reja §11). U javob bilan birga
    qaytariladi; ishlatilgach o'chiriladi va eski token bilan javob berib
    bo'lmaydi.
    """

    token: str
    stage: FollowUpStage
    company: str
    position: str
    asked_at: datetime | None = None
    attempt: int


class AnswerIn(BaseModel):
    yes: bool


class FollowUpOut(ORMModel):
    id: uuid.UUID
    candidacy_id: uuid.UUID
    stage: FollowUpStage
    attempt: int
    # `None` — hali javob yo'q; bu "yo'q" DEGANI EMAS (reja §11).
    last_answer: bool | None = None
    last_answered_at: datetime | None = None
    next_send_at: datetime | None = None
    flagged_for_staff: bool
    assigned_to: uuid.UUID | None = None
    due_at: datetime | None = None
    flag_reason: str | None = None
    stopped_at: datetime | None = None
    stop_reason: str | None = None


class StaffTaskOut(FollowUpOut):
    """Xodim navbati qatori — nomzod va korxona konteksti bilan."""

    student_name: str
    student_id_number: str
    company: str
    position: str
    candidacy_status: str
    overdue: bool


class ResolveIn(BaseModel):
    note: str = Field(min_length=1, max_length=2000, description="izoh — MAJBURIY")
