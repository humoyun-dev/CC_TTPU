from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import Enum, ForeignKey, Numeric, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDMixin
from app.models.enums import AppStatus

if TYPE_CHECKING:
    from app.models.job import Job
    from app.models.student import Student


class Application(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "applications"

    job_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False
    )
    student_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("students.id", ondelete="CASCADE"), nullable=False
    )
    match_score: Mapped[float | None] = mapped_column(Numeric(5, 2))  # gibrid ball 0..100
    ai_reasoning: Mapped[str | None] = mapped_column(Text)
    status: Mapped[AppStatus] = mapped_column(
        Enum(AppStatus, name="app_status_enum", create_type=False,
             values_callable=lambda e: [m.value for m in e]),
        nullable=False,
        default=AppStatus.APPLIED,
        server_default=AppStatus.APPLIED.value,
    )

    job: Mapped["Job"] = relationship(back_populates="applications")
    student: Mapped["Student"] = relationship(back_populates="applications")

    __table_args__ = (
        UniqueConstraint("job_id", "student_id", name="uq_application_job_student"),
    )
