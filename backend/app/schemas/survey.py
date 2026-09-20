"""Bandlik so'rovnomasi sxemalari.

So'rovnoma — MUAYYAN SANADAGI bandlik holati, ariza EMAS (reja §3). Yangi javob
eski tarixni o'chirmaydi, shuning uchun `update` sxemasi YO'Q: faqat yangi qator
qo'shiladi.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, model_validator

from app.models.enums import EmploymentStatus, SurveySource
from app.schemas.common import ORMModel

# Bandlik holati "ishlayapti" degan javoblar — kompaniya nomi majburiy bo'ladi.
_EMPLOYED_STATUSES = frozenset({EmploymentStatus.EMPLOYED, EmploymentStatus.SELF_EMPLOYED})


class SurveyIn(BaseModel):
    """Talaba (yoki uning nomidan bot) yuboradigan javob."""

    status: EmploymentStatus
    company_name: str | None = Field(default=None, max_length=255)
    position: str | None = Field(default=None, max_length=255)
    seeking_goal: str | None = None
    # Kelgusi savollar uchun: yangi savol = yangi kalit, migratsiya emas.
    answers: dict[str, Any] = Field(default_factory=dict)
    # Takroriy submit YANGI QATOR YARATMASIN (reja §6). Mijoz bir marta generatsiya
    # qiladi va qayta yuborishlarda O'ZGARTIRMAYDI.
    idempotency_key: str | None = Field(default=None, min_length=8, max_length=64)

    @model_validator(mode="after")
    def _employed_needs_company(self) -> SurveyIn:
        """Ishlayapti deb belgilangan bo'lsa kompaniya nomi kerak.

        Aks holda hisobotda "band" deb sanaladigan, lekin qayerda ishlayotgani
        ma'lum bo'lmagan qatorlar to'planardi (reja §12 bandlikni manba bo'yicha
        ajratishni talab qiladi).
        """
        if self.status in _EMPLOYED_STATUSES and not (self.company_name or "").strip():
            raise ValueError("Ishlayotgan bo'lsangiz kompaniya nomini kiriting")
        return self


class SurveyOut(ORMModel):
    """Javob — talabaga ham, xodimga ham bir xil ko'rinadi (ichki maydon yo'q)."""

    id: uuid.UUID
    student_id: uuid.UUID
    status: EmploymentStatus
    company_name: str | None = None
    position: str | None = None
    seeking_goal: str | None = None
    source: SurveySource
    answers: dict[str, Any] = {}
    # NULL = talaba o'zi javob berdi; to'la = xodim qayd etdi (reja §12 uchun muhim).
    recorded_by: uuid.UUID | None = None
    created_at: datetime
