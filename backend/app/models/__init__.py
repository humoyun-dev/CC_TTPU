"""Barcha ORM modellari — Base.metadata to'liq bo'lishi uchun shu yerdan import qilinadi."""
from app.models.application import Application
from app.models.audit import AuditLog
from app.models.base import Base
from app.models.document import StudentDocument
from app.models.job import Job
from app.models.student import Student, StudentSkill
from app.models.user import User

__all__ = [
    "Base",
    "User",
    "Student",
    "StudentSkill",
    "StudentDocument",
    "Job",
    "Application",
    "AuditLog",
]
