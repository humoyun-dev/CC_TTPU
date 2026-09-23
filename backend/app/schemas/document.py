from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.models.enums import DocStatus, DocType
from app.schemas.common import ORMModel, TimestampedOut


class DocumentOut(TimestampedOut):
    student_id: uuid.UUID
    doc_type: DocType
    file_path: str
    file_hash: str
    ai_confidence_score: float | None = None
    ai_extracted_data: dict[str, Any] = {}
    ai_anomaly_detected: bool = False
    # Uchta mezon ALOHIDA (reja §13). Ism mos kelmagan hujjatda ham
    # tekshiruvchi ATS ballini KO'RADI — ilgari bitta sabab matniga
    # yig'ilib, qolgan ikkisi ko'rinmasdi.
    criteria: dict[str, Any] = {}
    status: DocStatus
    review_notes: str | None = None
    # Korxonaga ULASHISHGA yaroqlimi (rozilik paytida tanlash uchun).
    #
    # `status == AI_VERIFIED` O'ZI YETARLI EMAS: AI avtomatik tasdiqlagan
    # hujjatda `verified_by` bo'sh qoladi, korxona yo'li esa xodim
    # tasdig'ini talab qiladi (qaror I). Bu maydonsiz mijoz tanlov
    # ro'yxatida ulashib bo'lmaydigan hujjatni ko'rsatardi va talaba
    # "tanladim, lekin korxona ko'rmayapti" degan holatga tushardi.
    is_shareable: bool = False
    # To'rt holat ALOHIDA (3-bosqich): o'qildi / shubhali / xodim ko'rdi /
    # manbadan tasdiqlandi. `status` ularni bitta qiymatga yig'ardi.
    checks: dict[str, bool] = {}
    source_verified_at: datetime | None = None
    source_reference: str | None = None


class SourceVerifyIn(BaseModel):
    """Sertifikat RASMIY MANBADA tekshirildi (IELTS TRF portali, beruvchi
    tashkilot javobi). `reference` — qayerda va qanday: keyin qayta tekshirish
    mumkin bo'lishi kerak."""

    reference: str = Field(min_length=3, max_length=500)


class DocumentReviewIn(BaseModel):
    """Mas'ul xodim qo'lda ko'rib chiqishi (Human-in-the-Loop)."""

    status: DocStatus  # AI_VERIFIED | NEEDS_REVIEW | REJECTED
    review_notes: str | None = None


class ReviewQueueRow(ORMModel):
    """Split-screen audit oynasi uchun — hujjat + talaba + AI tahlili + rasm havolasi."""

    id: uuid.UUID
    student_id: uuid.UUID
    student_name: str
    student_id_number: str
    doc_type: DocType
    status: DocStatus
    ai_confidence_score: float | None = None
    ai_extracted_data: dict[str, Any] = {}
    ai_anomaly_detected: bool = False
    review_notes: str | None = None
    checks: dict[str, bool] = {}
    download_url: str
    created_at: datetime
