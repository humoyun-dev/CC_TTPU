"""Majburiy amaliyot (migratsiya 0029, qaror LO).

Talaba o'zi topgan kompaniyada belgilangan soatni o'taydi. Soatni tizim
yozadi (live location → sessiya → hisoblangan daqiqa), xodim faqat normani
belgilaydi va kuzatadi — soatni qo'lda o'zgartirish yo'li ATAYLAB yo'q.

Sxema va CHECK'lar migratsiyada; bu yerda faqat o'qish/yozish uchun xarita.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, time
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Time,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, CreatedAtMixin, TimestampMixin, UUIDMixin

# Holatlar — oddiy satr (migratsiyadagi CHECK bilan bir xil).
NEEDS_LOCATION, ACTIVE, COMPLETED, FAILED = "needs_location", "active", "completed", "failed"
SOURCE_REGISTRY, SOURCE_STUDENT = "registry", "student"
CO_ACTIVE = "active"


class PracticeCompany(UUIDMixin, TimestampMixin, Base):
    """STIR bo'yicha kompaniya. Reestrdan olingani yagona; talaba kiritgani har arizaga alohida."""

    __tablename__ = "practice_companies"

    # Yagonalik faqat `source='registry'` uchun (migratsiyadagi qisman indeks).
    stir: Mapped[str] = mapped_column(String(9), nullable=False)
    name: Mapped[str] = mapped_column(String(500), nullable=False)
    legal_address: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    legal_lat: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    legal_lng: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    geocoded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # urinish vaqti
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=CO_ACTIVE)
    director: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    oked: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    phone: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    registered_on: Mapped[date | None] = mapped_column(Date)
    source: Mapped[str] = mapped_column(String(10), nullable=False)
    raw: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PracticeLookupLog(UUIDMixin, CreatedAtMixin, Base):
    """Har bir STIR qidiruvi (kesh ham). Append-only."""

    __tablename__ = "practice_lookup_logs"

    student_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("students.id", ondelete="SET NULL")
    )
    stir: Mapped[str] = mapped_column(String(9), nullable=False)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    result: Mapped[str] = mapped_column(String(16), nullable=False)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    cost: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))


class PracticeRequirement(UUIDMixin, TimestampMixin, Base):
    """Norma: qaysi kurs (va yo'nalish), nechta soat, qaysi davrda."""

    __tablename__ = "practice_requirements"

    title: Mapped[str] = mapped_column(String(255), nullable=False)
    course_year: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    # NULL = hamma yo'nalish.
    program_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("catalog_items.id", ondelete="RESTRICT")
    )
    required_hours: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    credits: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=10)  # 0030
    min_session_minutes: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=60)
    max_daily_hours: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=4)  # 0.5 shtat
    # Ish vaqti oynasi (Asia/Tashkent); ikkalasi NULL = cheklovsiz.
    window_start: Mapped[time | None] = mapped_column(Time)
    window_end: Mapped[time | None] = mapped_column(Time)
    starts_on: Mapped[date] = mapped_column(Date, nullable=False)
    ends_on: Mapped[date] = mapped_column(Date, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class StudentPractice(UUIDMixin, TimestampMixin, Base):
    """Talabaning arizasi = "shu kompaniyada o'tyapman". Xodim tasdig'i yo'q."""

    __tablename__ = "student_practices"

    student_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("students.id", ondelete="CASCADE"), nullable=False
    )
    requirement_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("practice_requirements.id", ondelete="RESTRICT"),
        nullable=False,
    )
    company_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("practice_companies.id", ondelete="RESTRICT"),
        nullable=False,
    )
    # Radius markazi — talaba yuborgan ofis nuqtasi (yuridik manzil emas).
    site_lat: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    site_lng: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    site_radius_m: Mapped[int] = mapped_column(Integer, nullable=False, default=150)
    site_changes: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    geo_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    counted_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_ping_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=NEEDS_LOCATION)
    flags: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    location_consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    requirement: Mapped[PracticeRequirement] = relationship(lazy="joined", innerjoin=True)
    company: Mapped[PracticeCompany] = relationship(lazy="joined", innerjoin=True)


class PracticeSession(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "practice_sessions"

    practice_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("student_practices.id", ondelete="CASCADE"),
        nullable=False,
    )
    local_date: Mapped[date] = mapped_column(Date, nullable=False)  # Asia/Tashkent bo'yicha kun
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_inside_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    outside_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # grace
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # NULL = ochiq
    end_reason: Mapped[str | None] = mapped_column(String(16))
    raw_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    credited_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    flags: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)  # anti-spoof


class PracticePing(Base):
    """Append-only xom ping. `ts` — Telegram server vaqti, qurilma vaqti emas."""

    __tablename__ = "practice_pings"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    practice_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("student_practices.id", ondelete="CASCADE"),
        nullable=False,
    )
    session_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("practice_sessions.id", ondelete="SET NULL")
    )
    message_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    latitude: Mapped[Decimal] = mapped_column(Numeric(9, 6), nullable=False)
    longitude: Mapped[Decimal] = mapped_column(Numeric(9, 6), nullable=False)
    accuracy_m: Mapped[float | None] = mapped_column(Float)
    distance_m: Mapped[float] = mapped_column(Float, nullable=False)
    inside: Mapped[bool | None] = mapped_column(Boolean)  # NULL = aniqlik past
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
