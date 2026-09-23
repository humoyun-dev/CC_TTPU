from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import TYPE_CHECKING

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    ARRAY,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Numeric,
    SmallInteger,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.config import settings
from app.models.base import Base, TimestampMixin, UUIDMixin, pg_enum
from app.models.enums import CEFRLevel, DepartmentType, JobStatus, Visibility, WorkMode

if TYPE_CHECKING:
    from app.models.application import Application
    from app.models.catalog import CatalogItem
    from app.models.company import Company


class Job(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "jobs"

    # Yaratgan xodim. Mas'ul xodim — `owner_id`, ALOHIDA maydon (reja §5).
    created_by: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    # Mas'ul xodim — javob muddatini kuzatadi, ro'yxat tuzadi.
    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    # ESKI ustun. 0005 da `company_id` ga backfill qilindi va shu yerda snapshot
    # sifatida qoldi (korxona keyin qayta nomlansa, tarixda nima yozilgani ko'rinadi).
    company_name: Mapped[str] = mapped_column(String(255), nullable=False)
    company_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("companies.id", ondelete="RESTRICT")
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    # MUZLATILGAN SNAPSHOT (0006) — yozilmaydi, filtrlarda ishlatilmaydi.
    # Haqiqiy manba: `target_program_id`. 0007 o'chiradi.
    target_department: Mapped[DepartmentType | None] = mapped_column(
        pg_enum(DepartmentType, "department_type")
    )
    # Vakansiya qaysi yo'nalish talabalariga mo'ljallangani — KATALOGDAN.
    target_program_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("catalog_items.id", ondelete="RESTRICT"),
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
    # AFZAL (migratsiya 0019): yo'qligi nomzodni pasaytirmaydi, bori ko'taradi.
    # `required_skills` — MAJBURIY.
    preferred_skills: Mapped[list[str]] = mapped_column(
        ARRAY(String), nullable=False, server_default="{}"
    )
    description: Mapped[str] = mapped_column(Text, nullable=False)
    job_embedding: Mapped[list[float] | None] = mapped_column(Vector(settings.EMBEDDING_DIM))
    # `students.embedding_stale_at` bilan bir xil maqsad (migratsiya 0013).
    embedding_stale_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Vektor qurilgan MATNNING barmoq izi (migratsiya 0015). Worker matnni
    # quradi va iz mos kelsa AI'ga UMUMAN chiqmaydi — bulutli xizmatda
    # har chaqiruv pul turadi.
    embedding_hash: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[JobStatus] = mapped_column(
        Enum(JobStatus, name="job_status_enum", create_type=False,
             values_callable=lambda e: [m.value for m in e]),
        nullable=False,
        server_default=JobStatus.ACTIVE.value,
    )
    # HAYOT TSIKLIDAN (`status`) ALOHIDA. PRIVATE vakansiya ommaviy ro'yxat,
    # qidiruv, bot kanal posti va eksportlarda CHIQMAYDI (reja §7).
    # Mavjud qatorlar PUBLIC bo'ladi — ular allaqachon ochiq edi.
    visibility: Mapped[Visibility] = mapped_column(
        pg_enum(Visibility, "visibility_enum"),
        nullable=False,
        server_default=Visibility.PUBLIC.value,
    )
    # O'rinlar soni va javob muddati (reja §7).
    headcount: Mapped[int | None] = mapped_column(SmallInteger)
    deadline: Mapped[date | None] = mapped_column(Date)
    region_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("catalog_items.id", ondelete="RESTRICT")
    )
    work_mode: Mapped[WorkMode | None] = mapped_column(pg_enum(WorkMode, "work_mode_enum"))
    # Telegram kanaliga joylangan post (0010). Bo'sh = hali joylanmagan.
    # PRIVATE vakansiyada BAZA DARAJASIDA ham bo'sh qolishi shart
    # (`ck_jobs_private_not_posted`) — reja §7 qabul mezoni.
    channel_message_id: Mapped[str | None] = mapped_column(String(64))
    channel_posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    company: Mapped["Company | None"] = relationship()
    # Lazy load async sessiyada MissingGreenlet beradi — `selectinload` bilan olinadi.
    target_program: Mapped["CatalogItem"] = relationship(foreign_keys=[target_program_id])
    # KASKAD OLIB TASHLANDI — nomzodlik tarixi vakansiya bilan o'chib ketmasin
    # (reja §5). Vakansiya ARCHIVED qilinadi, o'chirilmaydi.
    applications: Mapped[list["Application"]] = relationship(back_populates="job")

    __table_args__ = (
        Index("idx_jobs_visibility_status", "visibility", "status"),
        Index("idx_jobs_company", "company_id"),
        # 0006 da `idx_jobs_status_dept` o'rnini oldi (0001 dagisi ORM'da e'lon
        # qilinmagan edi -> autogenerate drift).
        Index("idx_jobs_status_program", "status", "target_program_id"),
        CheckConstraint(
            "headcount IS NULL OR headcount > 0", name="ck_jobs_headcount_positive"
        ),
        CheckConstraint(
            "visibility <> 'PRIVATE' OR channel_message_id IS NULL",
            name="ck_jobs_private_not_posted",
        ),
        CheckConstraint(
            "(channel_message_id IS NULL) = (channel_posted_at IS NULL)",
            name="ck_jobs_channel_post_complete",
        ),
    )
