from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import CEFRLevel, DepartmentType
from app.schemas.common import ORMModel, TimestampedOut


class SkillIn(BaseModel):
    skill_name: str = Field(max_length=100)
    proficiency_level: str = Field(max_length=50)


class SkillOut(ORMModel):
    id: uuid.UUID
    skill_name: str
    proficiency_level: str
    is_verified: bool
    created_at: datetime


class StudentOnboarding(BaseModel):
    """Birinchi kirishdan keyin to'ldiriladigan anketa (self-registration)."""

    student_id_number: str = Field(max_length=50)
    first_name: str = Field(max_length=100)
    last_name: str = Field(max_length=100)
    department: DepartmentType
    current_gpa: float = Field(ge=0, le=5.0)  # 4.0 va 5.0 shkala; shortlist norm: GPA_SCALE_MAX
    graduation_year: int = Field(ge=2000, le=2100)
    phone_number: str | None = Field(default=None, max_length=20)
    bio: str | None = None


class StudentProfileUpdate(BaseModel):
    """Talaba o'zgartira oladigan maydonlar (identity — student_id/department — o'zgarmas)."""

    first_name: str | None = Field(default=None, max_length=100)
    last_name: str | None = Field(default=None, max_length=100)
    phone_number: str | None = Field(default=None, max_length=20)
    current_gpa: float | None = Field(default=None, ge=0, le=5.0)
    graduation_year: int | None = Field(default=None, ge=2000, le=2100)
    bio: str | None = None


class StudentOut(TimestampedOut):
    user_id: uuid.UUID
    student_id_number: str
    first_name: str
    last_name: str
    phone_number: str | None = None
    department: DepartmentType
    current_gpa: float
    graduation_year: int
    language_level: CEFRLevel | None = None
    bio: str | None = None
    skills: list[SkillOut] = []


class StudentPublicCard(ORMModel):
    """Korxona dosyesi uchun — PII minimal."""

    anon_token: str
    department: DepartmentType
    current_gpa: float
    graduation_year: int
    verified_skills: list[str] = []
