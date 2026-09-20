from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy import CheckConstraint, Enum, ForeignKey, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDMixin
from app.models.enums import DocStatus, DocType

if TYPE_CHECKING:
    from app.models.student import Student
    from app.models.user import User


class StudentDocument(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "student_documents"

    student_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("students.id", ondelete="CASCADE"), nullable=False
    )
    doc_type: Mapped[DocType] = mapped_column(
        Enum(DocType, name="doc_type_enum", create_type=False,
             values_callable=lambda e: [m.value for m in e]),
        nullable=False,
    )
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)  # MinIO yo'li
    file_hash: Mapped[str] = mapped_column(String(64), nullable=False)   # SHA-256 hex
    content_type: Mapped[str | None] = mapped_column(String(100))        # yuklashда aniqlangan MIME

    # AI audit jurnali
    ai_confidence_score: Mapped[float | None] = mapped_column(Numeric(5, 2))
    ai_extracted_data: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default="{}"
    )
    ai_anomaly_detected: Mapped[bool] = mapped_column(server_default="false")

    status: Mapped[DocStatus] = mapped_column(
        Enum(DocStatus, name="doc_status_enum", create_type=False,
             values_callable=lambda e: [m.value for m in e]),
        nullable=False,
        server_default=DocStatus.PENDING.value,
    )
    review_notes: Mapped[str | None] = mapped_column(Text)
    verified_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )

    @property
    def criteria(self) -> dict[str, Any]:
        """Uchta mezon ALOHIDA (reja §13): ATS sifati, shaxsga tegishlilik,
        haqiqiylik.

        `ai_extracted_data["_criteria"]` dan o'qiladi — alohida ustunlar
        qo'shilmadi, chunki mezonlar ro'yxati kelajakda o'sishi mumkin va
        har safar migratsiya yozish qimmat. Tekshiruvchi ularni
        `DocumentOut.criteria` da ko'radi.
        """
        return (self.ai_extracted_data or {}).get("_criteria") or {}

    @property
    def is_shareable(self) -> bool:
        """Korxonaga ULASHISHGA yaroqlimi (rozilik paytida tanlash uchun).

        `employer_link_service._allowed_documents` dagi shart bilan BIR XIL
        bo'lishi SHART: `AI_VERIFIED` + xodim tasdig'i (qaror I). Ikki joyda
        ikki xil shart bo'lsa, talaba tanlay oladigan, lekin korxona
        ocha olmaydigan hujjat paydo bo'lardi.
        """
        return self.status is DocStatus.AI_VERIFIED and self.verified_by is not None

    student: Mapped["Student"] = relationship(back_populates="documents")
    reviewer: Mapped["User | None"] = relationship()

    __table_args__ = (
        CheckConstraint(
            "ai_confidence_score IS NULL OR (ai_confidence_score >= 0 AND ai_confidence_score <= 100)",
            name="ck_docs_confidence_range",
        ),
    )
