from __future__ import annotations

import uuid

from pydantic import BaseModel, Field

from app.models.enums import AppStatus, CEFRLevel, DepartmentType, JobStatus
from app.schemas.common import ORMModel, TimestampedOut


class ShortlistResult(BaseModel):
    job_id: uuid.UUID
    scored: int
    shortlisted: int
    skipped_no_ai: int


class JobCreate(BaseModel):
    company_name: str = Field(max_length=255)
    title: str = Field(max_length=255)
    target_department: DepartmentType
    min_gpa: float = Field(default=0.0, ge=0)
    min_language_level: CEFRLevel | None = None
    required_skills: list[str] = []
    description: str


class JobUpdate(BaseModel):
    title: str | None = None
    min_gpa: float | None = Field(default=None, ge=0)
    min_language_level: CEFRLevel | None = None
    required_skills: list[str] | None = None
    description: str | None = None
    status: JobStatus | None = None


class JobOut(TimestampedOut):
    created_by: uuid.UUID
    company_name: str
    title: str
    target_department: DepartmentType
    min_gpa: float
    min_language_level: CEFRLevel | None = None
    required_skills: list[str] = []
    description: str
    status: JobStatus


class ApplicationOut(TimestampedOut):
    job_id: uuid.UUID
    student_id: uuid.UUID
    match_score: float | None = None
    ai_reasoning: str | None = None
    status: AppStatus


class MyApplicationOut(ApplicationOut):
    """Talabaning "arizalarim" ko'rinishi — qaysi vakansiya ekani ko'rinsin."""

    job_title: str
    company_name: str


class ShortlistRow(ORMModel):
    student_id: uuid.UUID
    anon_token: str
    match_score: float
    ai_reasoning: str
    matched_skills: list[str] = []
    missing_skills: list[str] = []


class CandidateRow(BaseModel):
    """Mas'ul xodim ko'radigan nomzod qatori (de-anonimlashtirilgan)."""

    application_id: uuid.UUID
    student_id: uuid.UUID
    student_name: str
    student_id_number: str
    department: DepartmentType
    current_gpa: float
    graduation_year: int
    language_level: CEFRLevel | None = None
    verified_skills: list[str] = []
    match_score: float | None = None
    ai_reasoning: str | None = None
    status: AppStatus


class PipelineJob(BaseModel):
    """Kanban ustuni — bitta vakansiya bo'yicha ariza holatlari soni."""

    job_id: uuid.UUID
    title: str
    company_name: str
    status: JobStatus
    counts: dict[str, int]  # AppStatus.value -> soni
    total: int
