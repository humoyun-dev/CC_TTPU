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

from pydantic import BaseModel, Field

from app.models.enums import PartnershipStatus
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
