"""PostgreSQL ENUM turlari — nomlari 0001 migratsiyadagi bilan bir xil.

Har bir a'zoning `.name` == `.value` (SQLAlchemy DB'ga qiymatni yozadi).
"""
from __future__ import annotations

import enum


class UserRole(str, enum.Enum):
    STUDENT = "STUDENT"
    PLACEMENT_OFFICER = "PLACEMENT_OFFICER"
    SUPER_ADMIN = "SUPER_ADMIN"


class DepartmentType(str, enum.Enum):
    AUTOMOTIVE_ENGINEERING = "AUTOMOTIVE_ENGINEERING"
    MECHANICAL_ENGINEERING = "MECHANICAL_ENGINEERING"
    CIVIL_ENGINEERING = "CIVIL_ENGINEERING"
    COMPUTER_ENGINEERING = "COMPUTER_ENGINEERING"


class DocType(str, enum.Enum):
    LANGUAGE_CERTIFICATE = "LANGUAGE_CERTIFICATE"
    ENGINEERING_CERTIFICATE = "ENGINEERING_CERTIFICATE"
    RESUME_CV = "RESUME_CV"


class DocStatus(str, enum.Enum):
    PENDING = "PENDING"
    AI_VERIFIED = "AI_VERIFIED"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    REJECTED = "REJECTED"


class JobStatus(str, enum.Enum):
    DRAFT = "DRAFT"
    ACTIVE = "ACTIVE"
    ARCHIVED = "ARCHIVED"


class AppStatus(str, enum.Enum):
    APPLIED = "APPLIED"
    SHORTLISTED = "SHORTLISTED"
    RECOMMENDED = "RECOMMENDED"
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"


# PG turi nomi -> Python enum (migratsiya va modellar shu jadval bo'yicha mos)
PG_ENUM_NAMES: dict[str, type[enum.Enum]] = {
    "user_role": UserRole,
    "department_type": DepartmentType,
    "doc_type_enum": DocType,
    "doc_status_enum": DocStatus,
    "job_status_enum": JobStatus,
    "app_status_enum": AppStatus,
}
