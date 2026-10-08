"""Bilim bazasi (migratsiya 0027, qaror LE) — hujjatlar va ularning bo'laklari."""
from __future__ import annotations

import uuid
from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import Computed, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.config import settings
from app.models.base import Base, TimestampMixin, UUIDMixin

# VARCHAR + CHECK qiymatlari (migratsiya bilan bir xil).
STUDENT, STAFF = "STUDENT", "STAFF"      # STUDENT — talaba ham, xodim ham ko'radi
UPLOAD, GUIDE = "UPLOAD", "GUIDE"        # GUIDE — repodagi qo'llanma, UI'da faqat o'qiladi
PENDING, READY, FAILED = "PENDING", "READY", "FAILED"


class KnowledgeDocument(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "knowledge_documents"

    title: Mapped[str] = mapped_column(String(200), nullable=False)
    audience: Mapped[str] = mapped_column(String(8), nullable=False)
    source: Mapped[str] = mapped_column(String(8), nullable=False)
    guide_path: Mapped[str | None] = mapped_column(String(200), unique=True)
    file_key: Mapped[str | None] = mapped_column(String(300))
    mime_type: Mapped[str | None] = mapped_column(String(100))
    # Ajratilgan matnning sha256 — o'zgarmagan qo'llanma qayta indekslanmaydi.
    content_hash: Mapped[str | None] = mapped_column(String(64))
    # Har almashtirishda +1: indekslash eskirgan versiya natijasini YOZMAYDI.
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    status: Mapped[str] = mapped_column(String(8), nullable=False, default=PENDING,
                                        server_default=PENDING)
    # Sabab KODI (`unsupported`, `unreadable`, `empty`, `too_large`) — UI tarjima qiladi.
    error: Mapped[str | None] = mapped_column(String(40))
    chunk_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    indexed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class KnowledgeChunk(UUIDMixin, Base):
    __tablename__ = "knowledge_chunks"

    document_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("knowledge_documents.id", ondelete="CASCADE"),
        nullable=False,
    )
    ord: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    text_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    # Bazada hisoblanadi (GENERATED) — ORM uni hech qachon yozmaydi.
    tsv = mapped_column(TSVECTOR, Computed("to_tsvector('simple', text)", persisted=True))
    embedding: Mapped[list[float] | None] = mapped_column(Vector(settings.EMBEDDING_DIM))
    embedding_hash: Mapped[str | None] = mapped_column(String(64))
    embedding_stale_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
