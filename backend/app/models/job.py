from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from pgvector.sqlalchemy import Vector
from sqlalchemy import ARRAY, Enum, ForeignKey, Numeric, String, Text
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.config import settings
from app.models.base import Base, TimestampMixin, UUIDMixin
from app.models.enums import CEFRLevel, DepartmentType, JobStatus

if TYPE_CHECKING:
    from app.models.application import Application


class Job(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "jobs"

    created_by: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    company_name: Mapped[str] = mapped_column(String(255), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    target_department: Mapped[DepartmentType] = mapped_column(
        Enum(DepartmentType, name="department_type", create_type=False,
             values_callable=lambda e: [m.value for m in e]),
        nullable=False,
    )
    min_gpa: Mapped[float] = mapped_column(Numeric(4, 2), server_default="0.00")
    min_language_level: Mapped[CEFRLevel | None] = mapped_column(
        Enum(CEFRLevel, name="cefr_level", create_type=False,
             values_callable=lambda e: [m.value for m in e]),
    )
    required_skills: Mapped[list[str]] = mapped_column(
        ARRAY(String), nullable=False, server_default="{}"
    )
    description: Mapped[str] = mapped_column(Text, nullable=False)
    job_embedding: Mapped[list[float] | None] = mapped_column(Vector(settings.EMBEDDING_DIM))
    status: Mapped[JobStatus] = mapped_column(
        Enum(JobStatus, name="job_status_enum", create_type=False,
             values_callable=lambda e: [m.value for m in e]),
        nullable=False,
        server_default=JobStatus.ACTIVE.value,
    )

    applications: Mapped[list["Application"]] = relationship(
        back_populates="job", cascade="all, delete-orphan"
    )
