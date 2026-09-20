"""Bandlik konveyeri — so'rovnoma, ariza, nomzodlar ro'yxati, rozilik, kuzatuv.

Uchta tushuncha ATAYLAB ajratilgan (reja §3):
- `EmploymentSurvey` — muayyan sanadagi bandlik holati. Ariza EMAS.
- `EmploymentRequest` — yordam so'rovi. Vakansiyaga nomzodlik EMAS.
- nomzodlik — `Application` (mavjud model kengaytirildi, parallel jadval
  yaratilmadi).

Ichki ro'yxatga qo'shish, talabaga taklif yuborish va korxonaga ma'lumot taqdim
etish — UCHTA ALOHIDA hodisa. `CandidateListMember` qatori mavjudligi talabaga
"ma'lumotlaringiz yuborildi" degani EMAS va hujjat ulashish huquqini bermaydi.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, CreatedAtMixin, TimestampMixin, UUIDMixin, pg_enum
from app.models.enums import (
    EmploymentStatus,
    FollowUpStage,
    ListStatus,
    RequestStatus,
    RequestType,
    SurveySource,
    WorkMode,
)

if TYPE_CHECKING:
    from app.models.application import Application
    from app.models.company import Company, EmployerAccessLink
    from app.models.job import Job
    from app.models.student import Student
    from app.models.user import User


class EmploymentSurvey(UUIDMixin, CreatedAtMixin, Base):
    """Bandlik so'rovnomasi javobi — APPEND-ONLY.

    Yangi javob eski tarixni O'CHIRMAYDI (reja §3), shuning uchun `updated_at` yo'q
    va jadvalda UPDATE qilinmaydi. "Hozirgi holat" = eng oxirgi qator.
    """

    __tablename__ = "employment_surveys"

    student_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("students.id", ondelete="RESTRICT"), nullable=False
    )
    status: Mapped[EmploymentStatus] = mapped_column(
        pg_enum(EmploymentStatus, "employment_status_enum"), nullable=False
    )
    # Talaba aytgan kompaniya nomi — `companies` jadvalidagi qator bo'lishi SHART EMAS.
    # Markaz orqali tasdiqlangan joylashish `source=PLACEMENT` bilan keladi.
    company_name: Mapped[str | None] = mapped_column(String(255))
    position: Mapped[str | None] = mapped_column(String(255))
    seeking_goal: Mapped[str | None] = mapped_column(Text)

    source: Mapped[SurveySource] = mapped_column(
        pg_enum(SurveySource, "survey_source_enum"),
        nullable=False,
        server_default=SurveySource.SURVEY.value,
    )
    # Kelgusi savollar uchun: yangi savol = yangi kalit, migratsiya emas.
    answers: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default="{}"
    )
    # Takroriy submit yangi qator yaratmasin (reja §6).
    idempotency_key: Mapped[str | None] = mapped_column(String(64), unique=True)
    # NULL = talaba o'zi javob berdi; to'la = xodim qayd etdi.
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )

    student: Mapped["Student"] = relationship(back_populates="surveys")

    __table_args__ = (
        Index("idx_surveys_student_time", "student_id", "created_at"),
        Index("idx_surveys_status", "status"),
        Index("idx_surveys_source", "source"),
    )


class EmploymentRequest(UUIDMixin, TimestampMixin, Base):
    """Bandlik arizasi — ish/amaliyot/stajirovka topishda yordam so'rovi (reja §6).

    Holatlari nomzodlik statuslaridan MUSTAQIL:
      DRAFT → SUBMITTED → IN_REVIEW → NEEDS_INFO ⇄ IN_REVIEW
                                    → ELIGIBLE_POOL
                                    → CLOSED (closure_reason majburiy)
    """

    __tablename__ = "employment_requests"

    student_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("students.id", ondelete="RESTRICT"), nullable=False
    )
    type: Mapped[RequestType] = mapped_column(
        pg_enum(RequestType, "request_type_enum"), nullable=False
    )
    status: Mapped[RequestStatus] = mapped_column(
        pg_enum(RequestStatus, "request_status_enum"),
        nullable=False,
        server_default=RequestStatus.DRAFT.value,
    )

    interests: Mapped[str | None] = mapped_column(Text)
    preferred_region_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("catalog_items.id", ondelete="RESTRICT")
    )
    work_mode: Mapped[WorkMode | None] = mapped_column(pg_enum(WorkMode, "work_mode_enum"))
    available_from: Mapped[date | None] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(Text)
    # Bot qoralamasi: bot restart bo'lsa yo'qolmasin (reja §6). Yarim to'ldirilgan
    # javoblar shu yerda turadi, `status=DRAFT` bilan.
    draft_data: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default="{}"
    )

    # Mas'ul xodim va yaratgan — ALOHIDA (reja §5). `created_by` talaba ham bo'lishi mumkin.
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )

    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Muddat o'tgani haqida xodimga eslatma YUBORILDIMI (migratsiya 0014).
    # Muddat o'zgartirilsa NULL ga qaytadi — yangi muddat yangi eslatmaga
    # haqli. Takroriy eslatma ataylab yo'q.
    reminded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closure_reason: Mapped[str | None] = mapped_column(Text)

    # Talabaga KO'RINADI.
    staff_reply: Mapped[str | None] = mapped_column(Text)
    # Talabaga KO'RINMAYDI — API javobiga chiqmasligi kerak (reja §6).
    internal_notes: Mapped[str | None] = mapped_column(Text)

    idempotency_key: Mapped[str | None] = mapped_column(String(64), unique=True)

    student: Mapped["Student"] = relationship(back_populates="requests")
    assignee: Mapped["User | None"] = relationship(foreign_keys=[assigned_to])

    # Qismli unikallik migratsiyada: bitta talabada har tur bo'yicha bir vaqtda
    # faqat BITTA yopilmagan ariza (`WHERE status <> 'CLOSED'`).
    __table_args__ = (
        Index("idx_requests_status_assignee", "status", "assigned_to"),
        Index("idx_requests_student", "student_id"),
        Index("idx_requests_due", "due_at"),
    )


class CandidateList(UUIDMixin, TimestampMixin, Base):
    """Bitta korxona so'rovi uchun tayyorlangan talabalar guruhi (reja §8)."""

    __tablename__ = "candidate_lists"

    company_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False
    )
    # Vakansiya ixtiyoriy: bo'sh ro'yxatdan ham boshlanishi mumkin.
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("jobs.id", ondelete="SET NULL")
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[ListStatus] = mapped_column(
        pg_enum(ListStatus, "list_status_enum"),
        nullable=False,
        server_default=ListStatus.DRAFT.value,
    )

    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )

    # Korxonaga TAQDIM ETILGAN payt. Shundan keyin kuzatuv boshlanadi va talabaga
    # "yuborildi" xabari ketadi — bir soniya oldin emas (reja §3).
    shared_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closure_reason: Mapped[str | None] = mapped_column(Text)
    internal_notes: Mapped[str | None] = mapped_column(Text)

    company: Mapped["Company"] = relationship()
    job: Mapped["Job | None"] = relationship()
    members: Mapped[list["CandidateListMember"]] = relationship(back_populates="candidate_list")
    access_links: Mapped[list["EmployerAccessLink"]] = relationship(
        back_populates="candidate_list"
    )

    __table_args__ = (
        Index("idx_lists_company_status", "company_id", "status"),
        Index("idx_lists_owner", "owner_id"),
    )


class CandidateListMember(UUIDMixin, TimestampMixin, Base):
    """Ro'yxat a'zoligi. Olib tashlash — DELETE emas, `removed_at` (tarix saqlanadi).

    A'zolik o'z-o'zidan hujjat ulashish huquqini BERMAYDI — buni `ConsentRecord`
    hal qiladi (reja §8).
    """

    __tablename__ = "candidate_list_members"

    candidate_list_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("candidate_lists.id", ondelete="CASCADE"),
        nullable=False,
    )
    student_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("students.id", ondelete="RESTRICT"), nullable=False
    )
    # Bu a'zolik keltirib chiqargan nomzodlik. Bir talaba bir vakansiya bo'yicha
    # bir NECHTA ro'yxatga tushsa ham nomzodlik BITTA bo'lib qoladi
    # (`uq_application_job_student`) — reja §8 qabul mezoni.
    candidacy_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("applications.id", ondelete="SET NULL")
    )

    added_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    removed_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    removal_reason: Mapped[str | None] = mapped_column(Text)

    candidate_list: Mapped["CandidateList"] = relationship(back_populates="members")
    student: Mapped["Student"] = relationship()
    candidacy: Mapped["Application | None"] = relationship()

    # Qismli unikallik migratsiyada: `WHERE removed_at IS NULL` — olib tashlangandan
    # keyin qayta qo'shish mumkin, lekin bir vaqtda ikki marta turolmaydi.
    __table_args__ = (Index("idx_list_members_student", "student_id"),)


class ConsentRecord(UUIDMixin, TimestampMixin, Base):
    """Talabaning ma'lumotini korxonaga ulashishga roziligi (reja §8).

    Doira: `company_id` YOKI `job_id` to'lgan bo'lishi SHART — umumiy "hammaga
    roziman" roziligi yo'q (migratsiyadagi CHECK buni majburlaydi).

    Rozilik bekor qilinsa keyingi kirish to'xtaydi. AVVAL YUKLAB OLINGAN nusxalarni
    qaytarib olish KAFOLATLANMAYDI — buni UI'da ham shunday yozish kerak (reja §8).
    """

    __tablename__ = "consent_records"

    student_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("students.id", ondelete="RESTRICT"), nullable=False
    )
    company_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("companies.id", ondelete="RESTRICT")
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("jobs.id", ondelete="RESTRICT")
    )

    # Ruxsat etilgan profil maydonlari, masalan ["first_name","phone_number"].
    allowed_fields: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default="[]"
    )
    # Ruxsat etilgan hujjat ID'lari. O'qish paytida QAYTA tekshiriladi: hujjat shu
    # talabaga tegishlimi, `status` tasdiqlanganmi, rozilik hali kuchdami.
    # ponytail: JSONB massiv (junction jadval emas) — FK yo'q, shuning uchun
    # o'qish paytidagi tekshiruv MAJBURIY, birlamchi himoya shu.
    allowed_document_ids: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default="[]"
    )

    # Talaba aynan QAYSI matnga rozi bo'lgani. Matn o'zgarsa versiya o'zgaradi va
    # eski rozilik yangi matnni qoplamaydi.
    text_version: Mapped[str] = mapped_column(String(32), nullable=False)
    granted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    # Rozilik qaysi kanalda berilgani — nizo chiqsa dalil.
    channel: Mapped[str | None] = mapped_column(String(16))
    ip: Mapped[str | None] = mapped_column(Text)

    student: Mapped["Student"] = relationship(back_populates="consents")

    __table_args__ = (
        Index("idx_consents_student", "student_id"),
        Index("idx_consents_company", "company_id"),
        Index("idx_consents_job", "job_id"),
    )

    def is_active(self, now: datetime) -> bool:
        """Rozilik hozir kuchdami. Muddat yo'q — bekor qilinmaguncha kuchda."""
        return self.revoked_at is None and self.granted_at <= now


class FollowUpTask(UUIDMixin, TimestampMixin, Base):
    """Nomzod korxonaga taqdim etilgandan keyingi kuzatuv (reja §11).

    `SHARED` hodisasidan boshlanadi — ichki tayyorlashda emas.
    Har savol yangi `question_token` bilan yuboriladi; eski tugma bosilsa token
    mos kelmaydi va bosqich O'ZGARMAYDI.
    """

    __tablename__ = "followup_tasks"

    candidacy_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("applications.id", ondelete="RESTRICT"), nullable=False
    )
    stage: Mapped[FollowUpStage] = mapped_column(
        pg_enum(FollowUpStage, "followup_stage_enum"),
        nullable=False,
        server_default=FollowUpStage.CONTACT.value,
    )
    attempt: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    next_send_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Oxirgi javob: NULL = hali javob yo'q (bu "yo'q" DEGANI EMAS).
    last_answer: Mapped[bool | None] = mapped_column(Boolean)
    last_answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # Bir martalik callback identifikatori (reja §11).
    question_token: Mapped[str | None] = mapped_column(String(64), unique=True)
    question_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # Limitdan keyin xodimga vazifa: mas'ul + muddat + sabab (reja §11).
    flagged_for_staff: Mapped[bool] = mapped_column(nullable=False, server_default="false")
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    flag_reason: Mapped[str | None] = mapped_column(Text)

    # Eskalatsiya xabari yuborilgan vaqt (0012). `NULL` = hali yuborilmagan.
    #
    # NEGA USTUN, outbox `dedup_key` EMAS: outbox — navbat, arxiv emas.
    # Tozalash (retention) kunida barcha eski vazifa qayta eskalatsiya
    # qilardi. Qo'shimcha foyda: so'rovni cheklash mumkin bo'ldi.
    escalated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # Nomzodlik yopilsa qolgan vazifalar to'xtatiladi (reja §11).
    stopped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    stop_reason: Mapped[str | None] = mapped_column(Text)

    candidacy: Mapped["Application"] = relationship(back_populates="followups")

    __table_args__ = (
        # Worker navbati uchun QISMLI indeks (`WHERE stopped_at IS NULL`) migratsiyada
        # aniq SQL bilan yaratiladi — ORM e'loni faqat ustunni belgilaydi.
        Index("idx_followups_candidacy", "candidacy_id"),
        Index("idx_followups_staff", "flagged_for_staff", "assigned_to"),
        UniqueConstraint("candidacy_id", "stage", name="uq_followup_candidacy_stage"),
    )
