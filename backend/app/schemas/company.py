"""Korxona sxemalari.

`internal_notes` — ICHKI izoh. U talabaga ham, korxonaga ham HECH QACHON
ko'rsatilmaydi, shuning uchun ariza sxemalaridagi bilan bir xil yondashuv:
ikki alohida chiqish sxemasi va `FORBIDDEN_OUTSIDE_STAFF` qo'riqchisi.

Nega bu kerak: korxona kartochkasi kelajakda korxonaning O'ZIGA maxsus havola
orqali ko'rsatiladi (Bosqich 6). Agar bitta sxema bo'lsa, `Company` ga qo'shilgan
har qanday ichki maydon o'sha yerga ham chiqib ketardi.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models.enums import InteractionKind, PartnershipStatus
from app.schemas.catalog import CatalogRef
from app.schemas.common import ORMModel

# Xodimdan tashqari hech kimga ko'rsatilmaydigan maydonlar.
FORBIDDEN_OUTSIDE_STAFF = frozenset({"internal_notes", "owner_id", "created_by"})


class CompanyContactIn(BaseModel):
    full_name: str = Field(min_length=1, max_length=255)
    position: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=32)
    email: str | None = Field(default=None, max_length=255)
    is_primary: bool = False
    notes: str | None = None


class CompanyContactOut(ORMModel):
    id: uuid.UUID
    full_name: str
    position: str | None = None
    phone: str | None = None
    email: str | None = None
    is_primary: bool
    notes: str | None = None


class CompanyInteractionIn(BaseModel):
    """Korxona bilan aloqa qaydi (migratsiya 0018)."""

    kind: InteractionKind
    summary: str = Field(min_length=1, max_length=4000)
    occurred_at: datetime | None = None          # bo'sh = hozir
    contact_id: uuid.UUID | None = None
    next_step: str | None = Field(default=None, max_length=1000)
    next_step_due: date | None = None

    @model_validator(mode="after")
    def _due_needs_step(self) -> CompanyInteractionIn:
        # DB'da ham CHECK bor; bu yerda 500 o'rniga tushunarli 422 uchun.
        if self.next_step_due is not None and not (self.next_step or "").strip():
            raise ValueError("Muddat faqat keyingi qadam bilan qo'yiladi")
        return self


class CompanyInteractionOut(BaseModel):
    id: uuid.UUID
    kind: InteractionKind
    occurred_at: datetime
    summary: str
    contact_id: uuid.UUID | None = None
    contact_name: str | None = None
    next_step: str | None = None
    next_step_due: date | None = None
    next_step_done_at: datetime | None = None
    author: str | None = None
    created_at: datetime



def _clean_stir(value: str | None) -> str | None:
    """STIR — 9 ta raqam. Bo'sh qator = yo'q (formada maydon bo'sh qoldirilgan)."""
    if value is None:
        return None
    digits = value.strip().replace(" ", "")
    if not digits:
        return None
    if not (digits.isascii() and digits.isdigit() and len(digits) == 9):
        raise ValueError("STIR 9 ta raqamdan iborat bo'lishi kerak")
    return digits


class CompanyIn(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    legal_name: str | None = Field(default=None, max_length=255)
    industry_id: uuid.UUID | None = None
    region_id: uuid.UUID | None = None
    website: str | None = Field(default=None, max_length=255)
    address: str | None = Field(default=None, max_length=500)
    description: str | None = None
    partnership_status: PartnershipStatus = PartnershipStatus.PROSPECT
    mou_signed_on: date | None = None
    internal_notes: str | None = None
    owner_id: uuid.UUID | None = None
    stir: str | None = None
    # Dekan varag'i: kompaniyaga amaliyot va ish uchun kvota qo'shish mumkin.
    practice_quota: int = Field(default=0, ge=0, le=10000)
    job_quota: int = Field(default=0, ge=0, le=10000)

    _stir = field_validator("stir")(_clean_stir)


class CompanyUpdate(BaseModel):
    """Barcha maydon ixtiyoriy. `name` o'zgartirilishi mumkin, lekin u UNIQUE
    (faol qatorlar bo'yicha) — servis 409 qaytaradi."""

    name: str | None = Field(default=None, min_length=1, max_length=255)
    legal_name: str | None = Field(default=None, max_length=255)
    industry_id: uuid.UUID | None = None
    region_id: uuid.UUID | None = None
    website: str | None = Field(default=None, max_length=255)
    address: str | None = Field(default=None, max_length=500)
    description: str | None = None
    partnership_status: PartnershipStatus | None = None
    mou_signed_on: date | None = None
    internal_notes: str | None = None
    owner_id: uuid.UUID | None = None
    stir: str | None = None
    practice_quota: int | None = Field(default=None, ge=0, le=10000)
    job_quota: int | None = Field(default=None, ge=0, le=10000)

    _stir = field_validator("stir")(_clean_stir)


class CompanyOut(ORMModel):
    """XODIM ko'rinishi — ichki izoh bilan."""

    id: uuid.UUID
    name: str
    legal_name: str | None = None
    industry: CatalogRef | None = None
    region: CatalogRef | None = None
    website: str | None = None
    address: str | None = None
    description: str | None = None
    partnership_status: PartnershipStatus
    mou_signed_on: date | None = None
    internal_notes: str | None = None
    owner_id: uuid.UUID | None = None
    stir: str | None = None
    practice_quota: int = 0
    job_quota: int = 0
    archived_at: datetime | None = None
    contacts: list[CompanyContactOut] = []
    created_at: datetime
    updated_at: datetime


class CompanyPublicOut(ORMModel):
    """Xodimdan TASHQARIDAGI ko'rinish (Bosqich 6 dagi korxona havolasi uchun).

    `CompanyOut` dan meros OLMAYDI — aks holda modelga qo'shilgan yangi ichki
    maydon bu yerga ham chiqib ketardi va buni hech narsa to'xtatmasdi.
    """

    id: uuid.UUID
    name: str
    industry: CatalogRef | None = None
    region: CatalogRef | None = None
    website: str | None = None
    description: str | None = None
