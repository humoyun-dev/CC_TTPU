"""Korxona havolasi sxemalari (reja §10)."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.models.enums import AccessAction
from app.schemas.common import ORMModel


class LinkIssueIn(BaseModel):
    ttl_days: int | None = Field(default=None, ge=1, le=90)


class LinkOut(ORMModel):
    """XODIM ko'rinishi. Xom token BU YERDA YO'Q — u faqat yaratish javobida."""

    id: uuid.UUID
    candidate_list_id: uuid.UUID
    token_prefix: str
    expires_at: datetime
    revoked_at: datetime | None = None
    rotated_from_id: uuid.UUID | None = None
    created_at: datetime


class LinkIssuedOut(BaseModel):
    """Yaratish javobi — XOM TOKEN FAQAT SHU YERDA, bir marta.

    Token boshqa hech qayerda (bazada, auditda, jurnalda) xom ko'rinishda
    saqlanmaydi (reja §10), ya'ni yo'qolsa qayta ko'rsatib bo'lmaydi —
    rotatsiya qilinadi.
    """

    link: LinkOut
    token: str
    url_path: str = Field(description="korxonaga yuboriladigan yo'l")
    # TO'LIQ havola — korxonaga AYNAN shu yuboriladi.
    #
    # Nega SERVER quradi: admin paneli API bilan BOSHQA originda ishlaydi
    # (dev'da 5174 va 8000, prodda esa gateway ortida), ya'ni frontend
    # `window.location.origin` bilan taxmin qilsa XATO manzil chiqadi.
    # Brauzer sinovida xodimga nisbiy yo'l (`/api/v1/employer/...`)
    # ko'rindi va u hostni o'zi qo'shishi kerak edi — bir martalik token
    # uchun xato qilish juda oson.
    url: str = Field(description="korxonaga yuboriladigan TO'LIQ havola")


class AccessLogOut(ORMModel):
    id: uuid.UUID
    action: AccessAction
    target_type: str | None = None
    target_id: str | None = None
    ip: str | None = None
    user_agent: str | None = None
    # `ok` yoki rad etish sababi — bloklangan urinishlar ham yoziladi.
    outcome: str | None = None
    created_at: datetime


class EmployerViewOut(BaseModel):
    """Korxona ko'radigan sahifa.

    `disclaimer` MAJBURIY maydon: reja §10 "link tokeni mavjudligi korxonani
    autentifikatsiya qilgan degani emas" va "jurnal aniq HR shaxsining
    ko'rganini tasdiqlamaydi" deb ogohlantiradi. Buni javobda saqlash —
    hisobot yozadigan odam noto'g'ri talqin qilmasligi uchun.
    """

    company_name: str
    list_title: str
    job_title: str | None = None
    shared_at: datetime | None = None
    expires_at: datetime
    candidates: list[dict[str, Any]]
    disclaimer: str


class InterestIn(BaseModel):
    note: str | None = Field(default=None, max_length=1000)


class InterestOut(BaseModel):
    recorded: bool
    message: str
