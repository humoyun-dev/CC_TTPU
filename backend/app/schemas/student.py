from __future__ import annotations

import uuid

from pydantic import BaseModel, Field

from app.models.enums import DepartmentType
from app.schemas.common import ORMModel, TimestampedOut


class SkillIn(BaseModel):
    skill_name: str = Field(max_length=100)
    proficiency_level: str = Field(max_length=50)


class SkillOut(TimestampedOut):
    skill_name: str
    proficiency_level: str
    is_verified: bool


class StudentProfileUpdate(BaseModel):
    first_name: str | None = Field(default=None, max_length=100)
    last_name: str | None = Field(default=None, max_length=100)
    phone_number: str | None = Field(default=None, max_length=20)
    bio: str | None = None


class StudentOut(TimestampedOut):
    user_id: uuid.UUID
    student_id_number: str
    first_name: str
    last_name: str
    department: DepartmentType
    current_gpa: float
    graduation_year: int
    bio: str | None = None
    skills: list[SkillOut] = []


class StudentPublicCard(ORMModel):
    """Korxona dosyesi uchun — PII minimal."""

    anon_token: str
    department: DepartmentType
    current_gpa: float
    graduation_year: int
    verified_skills: list[str] = []
