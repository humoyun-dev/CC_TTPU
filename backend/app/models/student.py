from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    CheckConstraint,
    Enum,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.config import settings
from app.models.base import Base, CreatedAtMixin, TimestampMixin, UUIDMixin
from app.models.enums import CEFRLevel, DepartmentType

if TYPE_CHECKING:
    from app.models.application import Application
    from app.models.document import StudentDocument
    from app.models.user import User

_DEPT_ENUM = Enum(
    DepartmentType, name="department_type", create_type=False,
    values_callable=lambda e: [m.value for m in e],
)
_CEFR_ENUM = Enum(
    CEFRLevel, name="cefr_level", create_type=False,
    values_callable=lambda e: [m.value for m in e],
)


class Student(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "students"

    user_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"),
        unique=True, nullable=False,
    )
    student_id_number: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)

    # PII — universitet ichida qoladi, tashqi modelga UZATILMAYDI
    first_name: Mapped[str] = mapped_column(String(100), nullable=False)
    last_name: Mapped[str] = mapped_column(String(100), nullable=False)
    phone_number: Mapped[str | None] = mapped_column(String(20))

    department: Mapped[DepartmentType] = mapped_column(_DEPT_ENUM, nullable=False)
    current_gpa: Mapped[float] = mapped_column(Numeric(4, 2), nullable=False)
    graduation_year: Mapped[int] = mapped_column(Integer, nullable=False)
    # Yagona til darajasi — sertifikat verifikatsiyasidan keyin to'ldiriladi
    language_level: Mapped[CEFRLevel | None] = mapped_column(_CEFR_ENUM)
    bio: Mapped[str | None] = mapped_column(Text)

    # Semantik qidiruv uchun profil embeddingi (o'lcham = settings.EMBEDDING_DIM)
    profile_embedding: Mapped[list[float] | None] = mapped_column(Vector(settings.EMBEDDING_DIM))

    user: Mapped["User"] = relationship(back_populates="student")
    skills: Mapped[list["StudentSkill"]] = relationship(
        back_populates="student", cascade="all, delete-orphan"
    )
    documents: Mapped[list["StudentDocument"]] = relationship(
        back_populates="student", cascade="all, delete-orphan"
    )
    applications: Mapped[list["Application"]] = relationship(
        back_populates="student", cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint("current_gpa >= 0.00", name="ck_students_gpa_non_negative"),
    )


class StudentSkill(UUIDMixin, CreatedAtMixin, Base):
    __tablename__ = "student_skills"

    student_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("students.id", ondelete="CASCADE"), nullable=False
    )
    skill_name: Mapped[str] = mapped_column(String(100), nullable=False)
    proficiency_level: Mapped[str] = mapped_column(String(50), nullable=False)
    is_verified: Mapped[bool] = mapped_column(nullable=False, server_default="false")

    student: Mapped["Student"] = relationship(back_populates="skills")

    __table_args__ = (
        UniqueConstraint("student_id", "skill_name", name="uq_student_skill"),
    )
