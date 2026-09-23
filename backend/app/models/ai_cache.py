"""AI baholarining KESHI — biznes ma'nosiga ega emas.

Bu jadvalni istalgan paytda bo'shatish mumkin: natija faqat qayta
hisoblanadi (va pul sarflanadi). Shuning uchun:

  - `ON DELETE CASCADE` — vakansiya yoki talaba o'chsa kesh ham ketadi
    (boshqa jadvallarda `RESTRICT`, chunki u yerda TARIX);
  - `scripts/prune.py` uni tozalaydi;
  - hisobotlar bu yerdan HECH NARSA o'qimaydi.

NEGA `applications` DA EMAS: `applications` qatori — NOMZODLIK, biznes
hodisasi. Saralanmagan talabaga nomzodlik yaratish hisobotlarni buzardi.
Baholarni faqat top-N nomzodlikka yozish esa qolgan nomzodlarni har
safar qayta hisoblashga majburlardi (o'lchov: 30 chaqiruvdan faqat 10
tasi tejalardi).
"""
from __future__ import annotations

import uuid

from sqlalchemy import Float, ForeignKey, Index, String, Text
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDMixin


class AIScoreCache(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "ai_score_cache"

    job_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False
    )
    student_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("students.id", ondelete="CASCADE"),
        nullable=False,
    )
    # Baho olingan paytdagi (vakansiya + nomzod) kontekstining izi.
    context_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    semantic_score: Mapped[float | None] = mapped_column(Float)
    reasoning: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (Index("idx_ai_score_cache_time", "updated_at"),)
