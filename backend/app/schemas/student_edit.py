"""Xodim tahriri (qaror LG) — kiruvchi ma'lumotlar."""
from __future__ import annotations

import uuid
from datetime import date

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.models.enums import CEFRLevel, EmploymentStatus, Gender, WorkMode
from app.schemas.student import ProjectIn, http_url, not_blank
from app.schemas.survey import _EMPLOYED_STATUSES


class StaffStudentPatch(BaseModel):
    """Faqat yuborilgan maydonlar o'zgaradi; `null` — maydonni bo'shatish."""

    model_config = ConfigDict(extra="forbid")

    # Profildagi `version` (tahrirlanadigan maydonlar barmoq izi) — boshqa xodim
    # yoki talaba o'zgartirgan bo'lsa 412.
    expected_version: str | None = Field(default=None, max_length=64)
    first_name: str | None = Field(default=None, max_length=100)
    last_name: str | None = Field(default=None, max_length=100)
    student_id_number: str | None = Field(default=None, max_length=50)
    birth_date: date | None = None
    gender: Gender | None = None
    phone_number: str | None = Field(default=None, max_length=20)
    email: EmailStr | None = None
    program_id: uuid.UUID | None = None
    region_id: uuid.UUID | None = None
    course: int | None = Field(default=None, ge=1, le=5)   # 5 = bitirgan
    graduation_year: int | None = Field(default=None, ge=2000, le=2100)
    current_gpa: float | None = Field(default=None, ge=0, le=5.0)
    language_level: CEFRLevel | None = None
    bio: str | None = Field(default=None, max_length=4000)
    work_mode: WorkMode | None = None
    available_from: date | None = None
    portfolio_url: str | None = Field(default=None, max_length=500)
    share_with_employers: bool | None = None

    check_portfolio = field_validator("portfolio_url")(http_url)

    @field_validator("student_id_number")
    @classmethod
    def _id_shape(cls, v: str | None) -> str | None:
        from app.services.registry_service import is_valid_student_id

        if v is not None and not is_valid_student_id(v.strip()):
            raise ValueError("Talaba ID noto'g'ri: bo'shliqsiz, harf va raqamlar (masalan BA16008)")
        return v.strip() if v is not None else v


class StaffSkillIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    verified: bool = False

    check_name = field_validator("name")(not_blank)


class StaffSkillPatch(BaseModel):
    verified: bool


class StaffLanguageIn(BaseModel):
    code: str = Field(min_length=2, max_length=8)
    level: CEFRLevel
    verified: bool = False

    @field_validator("code")
    @classmethod
    def _code(cls, v: str) -> str:
        v = v.strip().lower()
        if not (2 <= len(v) <= 8 and v.isascii() and v.isalpha()):
            raise ValueError("Til kodi — 2–8 lotin harfi (masalan en, ru, de)")
        return v


class StaffLanguagePatch(BaseModel):
    level: CEFRLevel | None = None
    verified: bool | None = None


class StaffProjectPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=4000)
    url: str | None = Field(default=None, max_length=500)
    skills: list[str] | None = Field(default=None, max_length=30)

    check_url = field_validator("url")(http_url)

    @field_validator("title", "skills")
    @classmethod
    def _not_null(cls, v):
        # Yuborilmagan maydon tekshirilmaydi; `null` esa NOT NULL ustunga tushib 500 berardi.
        if v is None:
            raise ValueError("Bo'sh bo'lmasligi kerak")
        return not_blank(v) if isinstance(v, str) else v


class StaffEmploymentIn(BaseModel):
    status: EmploymentStatus
    company_name: str | None = Field(default=None, max_length=255)
    position: str | None = Field(default=None, max_length=255)

    @model_validator(mode="after")
    def _employed_needs_company(self) -> StaffEmploymentIn:
        # `SurveyIn` dagi qoida — bu yerda bo'lmasa xizmat ichida ValidationError (500) edi.
        if self.status in _EMPLOYED_STATUSES and not (self.company_name or "").strip():
            raise ValueError("Ishlayotgan deb belgilash uchun korxona nomini kiriting")
        return self


__all__ = [
    "StaffStudentPatch", "StaffSkillIn", "StaffSkillPatch", "StaffLanguageIn",
    "StaffLanguagePatch", "ProjectIn", "StaffProjectPatch", "StaffEmploymentIn",
]
