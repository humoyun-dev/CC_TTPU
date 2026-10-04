"""Xodimlar — ro'yxat, ish yuklamasi, hisob boshqaruvi (`/admin/staff`, 0025)."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.models.enums import UserRole

# Talaba bu yerda yaratilmaydi va boshqarilmaydi — uning hisobi bot orqali
# tug'iladi (0017). Ro'yxatda yo'q qiymat — 422.
StaffRole = Literal["PLACEMENT_OFFICER", "DEPARTMENT_HEAD", "SUPER_ADMIN"]


def _strip(v: object) -> object:
    # `mode="before"`: bo'sh joydan iborat ism uzunlik tekshiruvidan o'tib ketmasin.
    return v.strip() if isinstance(v, str) else v


class Workload(BaseModel):
    """Qoidalar `staff_service.workload` da."""

    open_assigned: int = 0
    overdue: int = 0
    closed_30d: int = 0
    documents_reviewed_30d: int = 0
    outcomes_30d: int = 0


class StaffOut(BaseModel):
    id: uuid.UUID
    username: str | None
    full_name: str | None
    corporate_email: str | None
    role: UserRole
    is_active: bool
    totp_enabled: bool
    last_login_at: datetime | None
    created_at: datetime
    workload: Workload = Field(default_factory=Workload)


class StaffCreateIn(BaseModel):
    username: str = Field(min_length=2, max_length=50)
    full_name: str = Field(min_length=1, max_length=150)
    corporate_email: str | None = Field(default=None, max_length=255)
    role: StaffRole

    _s = field_validator("username", "full_name", "corporate_email", mode="before")(_strip)


class StaffUpdateIn(BaseModel):
    """Faqat yuborilgan maydonlar o'zgaradi. `corporate_email: null` — o'chiradi."""

    full_name: str | None = Field(default=None, min_length=1, max_length=150)
    corporate_email: str | None = Field(default=None, max_length=255)
    role: StaffRole | None = None
    is_active: bool | None = None

    _s = field_validator("full_name", "corporate_email", mode="before")(_strip)


class SetupLinkOut(BaseModel):
    """Bir martalik parol o'rnatish havolasi — FAQAT shu javobda ko'rinadi."""

    setup_link: str
    expires_at: datetime


class StaffCreateOut(SetupLinkOut):
    user: StaffOut


class ReassignIn(BaseModel):
    to_user_id: uuid.UUID


class ReassignOut(BaseModel):
    moved: int
