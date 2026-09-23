"""Nomzodlik — bitta talabaning bitta vakansiya bo'yicha jarayoni va natijasi.

Reja §3: "Mavjud applications modelini tekshir; u nomzodlikka mos bo'lsa kengaytir,
parallel va ziddiyatli ikkinchi nomzodlik jadvali yaratma." — shu yo'l tanlandi.

BIZNES HOLATI va AI BAHOSI ajratilgan (reja §5):
- biznes:  `candidacy_status` — faqat xodim amali yoki talaba roziligi o'zgartiradi
- AI:      `match_score`, `ai_reasoning`, `ai_shortlisted_at`

Eski `status` (`app_status_enum`) ustuni 0005 da olib tashlandi: u ikkisini
aralashtirib yuborardi (SHORTLISTED/RECOMMENDED — AI natijasi, ACCEPTED/REJECTED —
biznes natijasi). Xaritalash docs/employment-crm-spec.md §9 da.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDMixin, pg_enum
from app.models.enums import CandidacyStatus

if TYPE_CHECKING:
    from app.models.job import Job
    from app.models.placement import FollowUpTask
    from app.models.student import Student
    from app.models.user import User


class Application(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "applications"

    # RESTRICT: vakansiya/talaba o'chirilsa nomzodlik tarixi yo'qolmasin (reja §5).
    job_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("jobs.id", ondelete="RESTRICT"), nullable=False
    )
    student_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("students.id", ondelete="RESTRICT"), nullable=False
    )

    # ── AI bahosi ── nomzodning biznes holatini O'ZGARTIRMAYDI.
    match_score: Mapped[float | None] = mapped_column(Numeric(5, 2))  # gibrid ball 0..100
    ai_reasoning: Mapped[str | None] = mapped_column(Text)
    # AI saralashga tushgan payt. Eski SHORTLISTED/RECOMMENDED statuslari shu
    # maydonga ko'chirildi — ular biznes holati emas edi.
    ai_shortlisted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # ── Biznes holati ──
    candidacy_status: Mapped[CandidacyStatus] = mapped_column(
        pg_enum(CandidacyStatus, "candidacy_status_enum"),
        nullable=False,
        server_default=CandidacyStatus.INTERNAL.value,
    )
    # Terminal holat yoki bosqich o'tkazib yuborilganda MAJBURIY (reja §8).
    status_reason: Mapped[str | None] = mapped_column(Text)

    # Talabaga taklif yuborilgan payt. NULL bo'lsa talaba hech narsa bilmaydi —
    # INTERNAL bosqichda "yuborildi" xabari CHIQMAYDI (reja §8 qabul mezoni).
    invited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Korxonaga TAQDIM ETILGAN payt. Kuzatuv shundan boshlanadi (reja §11).
    shared_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # ── Natija (xodim QO'LDA qayd etadi, reja §9) ──
    # `STARTED` uchun: korxona, lavozim, boshlash sanasi, manba va qayd etgan xodim.
    started_on: Mapped[date | None] = mapped_column(Date)
    started_company_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("companies.id", ondelete="RESTRICT")
    )
    started_position: Mapped[str | None] = mapped_column(String(255))
    # Natija manbai: `STAFF` | `STUDENT` | `EMPLOYER` (reja §9).
    #
    # Qiymatlar KATTA harfda — kodning qolgan enumlari bilan bir xil bo'lsin.
    # Ilgari bu izoh kichik harf bilan yozilgan edi, ya'ni "staff" va "STAFF"
    # ikki xil qiymat bo'lib, reja §12 dagi "o'zi bildirgan / markaz
    # tasdiqlagan" ajratmasi buzilardi.
    #
    # Tekshiruv `candidacy_service.OUTCOME_SOURCES` va Pydantic `Literal` da:
    # ustun `VARCHAR(20)`, DB'da CHECK YO'Q. Chegara — xom SQL bilan yozilgan
    # qator tekshirilmaydi.
    outcome_source: Mapped[str | None] = mapped_column(String(20))
    outcome_recorded_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    outcome_recorded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Rad/voz kechish sababi KODI (migratsiya 0020, `candidacy_service.REASON_CODES`)
    # — tahlil uchun; erkin matn `status_reason` da qoladi.
    outcome_reason_code: Mapped[str | None] = mapped_column(String(32))
    # Ish taklifi tafsiloti: {"position", "salary", "start_date"} — OFFERED da.
    offer_details: Mapped[dict[str, Any] | None] = mapped_column(JSONB)

    job: Mapped["Job"] = relationship(back_populates="applications")
    student: Mapped["Student"] = relationship(back_populates="applications")
    recorder: Mapped["User | None"] = relationship(foreign_keys=[outcome_recorded_by])
    followups: Mapped[list["FollowUpTask"]] = relationship(back_populates="candidacy")

    __table_args__ = (
        # Bir talaba bir vakansiya bo'yicha BITTA nomzodlik. Bir nechta ro'yxatga
        # tushsa ham yangi nomzodlik va yangi joylashish hisobi yaratilmaydi
        # (reja §8 qabul mezoni).
        UniqueConstraint("job_id", "student_id", name="uq_application_job_student"),
        Index("idx_applications_candidacy_status", "candidacy_status"),
        Index("idx_applications_shared", "shared_at"),
        # 0007 dagi cheklovlar SHU YERDA ham e'lon qilinadi. Aks holda
        # `alembic revision --autogenerate` ularni "ortiqcha" deb o'chirishni
        # taklif qilardi — 0006 da indekslar bilan aynan shu bo'lgan.
        #
        # Taqdim etilgan nomzodlikda VAQT bo'lishi shart: holat `SHARED`,
        # `shared_at` esa NULL bo'lib qolgani jimgina o'tib ketgan edi va
        # kuzatuv navbati (reja §11) yangi qatorlarni ko'rmasdi.
        CheckConstraint(
            "candidacy_status NOT IN ('SHARED', 'INTERVIEW', 'OFFERED', 'STARTED')"
            " OR shared_at IS NOT NULL",
            name="ck_applications_shared_needs_time",
        ),
        # `STARTED` yarim to'ldirilgan bo'lmasin (reja §9): "ish boshladi,
        # lekin qayerda va qachon noma'lum" qatori hisobotda son bo'lib
        # turadi-yu, korxona kesimida ko'rsatilmaydi.
        CheckConstraint(
            "candidacy_status <> 'STARTED'"
            " OR (started_on IS NOT NULL"
            " AND started_company_id IS NOT NULL"
            " AND btrim(coalesce(started_position, '')) <> ''"
            " AND outcome_source IS NOT NULL"
            " AND outcome_recorded_by IS NOT NULL)",
            name="ck_applications_started_needs_details",
        ),
        CheckConstraint(
            "outcome_source IS NULL"
            " OR outcome_source IN ('STAFF', 'STUDENT', 'EMPLOYER')",
            name="ck_applications_outcome_source",
        ),
    )


class AssessmentOverride(UUIDMixin, Base):
    """Xodimning AI/qoida xulosasini tuzatishi — qaror TARIXI (migratsiya 0019).

    `key`: `rule:<nom>` (masalan `rule:language`), `skill:<kanonik nom>` yoki
    `verdict`. Oxirgi qator amalda; oldingilari tarix — o'chirilmaydi.
    Sabab MAJBURIY: "nega o'zgartirildi" javobsiz qolsa tuzatish ham
    tekshirib bo'lmaydigan yangi AI xulosasiga aylanadi.
    """

    __tablename__ = "assessment_overrides"

    application_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("applications.id", ondelete="CASCADE"), nullable=False
    )
    key: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    author: Mapped["User | None"] = relationship(foreign_keys=[created_by])


class EmployerFeedback(UUIDMixin, Base):
    """Korxonaning nomzod haqidagi fikri — havola orqali (migratsiya 0020).

    Nomzodlik HOLATINI O'ZGARTIRMAYDI: bosqichni faqat xodim qayd etadi
    (reja §9). Fikr koordinatorga ISH bo'lib qaytadi — `handled_at` bo'sh
    bo'lsa ish joyida turadi.
    """

    __tablename__ = "employer_feedback"

    application_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("applications.id", ondelete="CASCADE"), nullable=False
    )
    access_link_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employer_access_links.id", ondelete="SET NULL")
    )
    decision: Mapped[str] = mapped_column(String(16), nullable=False)
    reason_code: Mapped[str | None] = mapped_column(String(32))
    comment: Mapped[str | None] = mapped_column(Text)
    proposed_times: Mapped[str | None] = mapped_column(Text)
    handled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    handled_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    application: Mapped["Application"] = relationship()


class Interview(UUIDMixin, TimestampMixin, Base):
    """Suhbat — vaqt, format, joy va natija (migratsiya 0020)."""

    __tablename__ = "interviews"

    application_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("applications.id", ondelete="CASCADE"), nullable=False
    )
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    format: Mapped[str] = mapped_column(String(8), nullable=False)
    location: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(12), nullable=False, server_default="SCHEDULED")
    result_note: Mapped[str | None] = mapped_column(Text)
    # "Eslatma ketdi" — yagona manba (0014 dagi `reminded_at` kabi). Vaqt
    # o'zgarsa NULL ga qaytadi: yangi vaqt yangi eslatmaga haqli.
    reminded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )

    application: Mapped["Application"] = relationship()
