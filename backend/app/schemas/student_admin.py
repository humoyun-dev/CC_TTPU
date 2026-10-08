"""Admin paneli — talaba profili (xodim ko'rinishi, PII bilan)."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel

from app.schemas.catalog import CatalogRef
from app.schemas.survey import SurveyOut


class RegistryInfo(BaseModel):
    verified: bool
    verified_at: datetime | None = None
    # Qo'lda tasdiqlagan xodim (login); None + verified = reestr avtomatik tasdiqladi.
    verified_by: str | None = None
    # Anketadagi tekshiruv natijasi: ok | not_found | name_mismatch | birth_date_mismatch | ...
    check: str | None = None
    # Shu ID bo'yicha reestr qatorlari — xodim ism va sanani solishtiradi.
    entries: list[dict[str, Any]] = []


class StaffStudentProfile(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    first_name: str
    last_name: str
    student_id_number: str
    birth_date: date | None = None
    gender: str | None = None
    phone_number: str | None = None
    email: str | None = None
    telegram_linked: bool
    login: str | None = None
    language: str
    program: CatalogRef | None = None
    region: CatalogRef | None = None
    course_year: int | None = None      # hisoblangan: 1..4, 5 = bitirgan
    cohort_year: int | None = None      # 1-kursni boshlagan o'quv yili (0023)
    graduation_year: int | None = None
    current_gpa: float | None = None
    language_level: str | None = None
    data_source: str
    share_with_employers: bool | None = None
    created_at: datetime
    # Tahrirlash (qaror LG): `updated_at` — boshqa xodim o'zgartirganini aniqlash uchun.
    updated_at: datetime
    version: str                        # eskirganlik tekshiruvi uchun (`expected_version`)
    bio: str | None = None
    work_mode: str | None = None
    available_from: date | None = None
    portfolio_url: str | None = None
    projects: list[dict[str, Any]] = []
    registry: RegistryInfo
    registration: dict[str, Any] | None = None
    surveys: list[SurveyOut] = []
    requests: list[dict[str, Any]] = []
    documents: list[dict[str, Any]] = []
    applications: list[dict[str, Any]] = []
    skills: list[dict[str, Any]] = []
    languages: list[dict[str, Any]] = []
    # Yordamchi xulosasi (qaror LF) — faqat xodimga; talaba endpointlarida YO'Q.
    assistant_memory: dict[str, Any] | None = None
