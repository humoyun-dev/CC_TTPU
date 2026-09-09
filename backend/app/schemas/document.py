from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel

from app.models.enums import DocStatus, DocType
from app.schemas.common import TimestampedOut


class DocumentOut(TimestampedOut):
    student_id: uuid.UUID
    doc_type: DocType
    file_path: str
    file_hash: str
    ai_confidence_score: float | None = None
    ai_extracted_data: dict[str, Any] = {}
    ai_anomaly_detected: bool = False
    status: DocStatus
    review_notes: str | None = None


class DocumentReviewIn(BaseModel):
    """Mas'ul xodim qo'lda ko'rib chiqishi (Human-in-the-Loop)."""

    status: DocStatus  # AI_VERIFIED | NEEDS_REVIEW | REJECTED
    review_notes: str | None = None
