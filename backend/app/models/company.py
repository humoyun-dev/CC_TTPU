"""Korxona tomoni — korxona, kontaktlar va korxonaga beriladigan maxsus havola.

Havola haqida (reja §10):
- DB'da faqat token XESHI turadi. Xom token hech qachon saqlanmaydi va loglanmaydi;
  baza nusxasi qo'lga tushsa ham ishlaydigan havola chiqmaydi.
- `token_prefix` — UI'da havolani tanib olish uchun (masalan "3f9c…"), sir emas.
- Havola tokeni mavjudligi korxonani AUTENTIFIKATSIYA qilgan degani emas.
  `EmployerAccessLog` faqat kirish hodisasini yozadi — aniq HR shaxsining ko'rganini
  tasdiqlamaydi.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    Date,
    DateTime,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, CreatedAtMixin, TimestampMixin, UUIDMixin, pg_enum
from app.models.enums import AccessAction, InteractionKind, PartnershipStatus

if TYPE_CHECKING:
    from app.models.catalog import CatalogItem
    from app.models.placement import CandidateList
    from app.models.user import User


class Company(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "companies"

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    legal_name: Mapped[str | None] = mapped_column(String(255))
    industry_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("catalog_items.id", ondelete="RESTRICT")
    )
    region_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("catalog_items.id", ondelete="RESTRICT")
    )
    website: Mapped[str | None] = mapped_column(String(255))
    address: Mapped[str | None] = mapped_column(String(500))
    description: Mapped[str | None] = mapped_column(Text)
    # Soliq to'lovchi raqami (9 ta raqam) va kvotalar (migratsiya 0030).
    stir: Mapped[str | None] = mapped_column(String(9))
    practice_quota: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    job_quota: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")

    partnership_status: Mapped[PartnershipStatus] = mapped_column(
        pg_enum(PartnershipStatus, "partnership_status_enum"),
        nullable=False,
        server_default=PartnershipStatus.PROSPECT.value,
    )
    mou_signed_on: Mapped[date | None] = mapped_column(Date)

    # ICHKI izoh — talabaga ham, korxonaga ham HECH QACHON ko'rsatilmaydi.
    # Sxemalar bu maydonni javobga chiqarmasligi kerak (reja §6, §12).
    internal_notes: Mapped[str | None] = mapped_column(Text)

    # Mas'ul xodim va yaratgan xodim — ALOHIDA maydonlar (reja §5).
    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )

    # O'chirish EMAS — arxivlash. Tarixiy nomzodliklar korxonaga havola qilib
    # turadi; kaskad bilan o'chirsak audit yo'qoladi (reja §5).
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    industry: Mapped["CatalogItem | None"] = relationship(foreign_keys=[industry_id])
    region: Mapped["CatalogItem | None"] = relationship(foreign_keys=[region_id])
    owner: Mapped["User | None"] = relationship(foreign_keys=[owner_id])
    contacts: Mapped[list["CompanyContact"]] = relationship(
        back_populates="company", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("idx_companies_partnership", "partnership_status"),
        Index("idx_companies_owner", "owner_id"),
    )


class CompanyContact(UUIDMixin, TimestampMixin, Base):
    """Korxona vakili. Kontakt mustaqil tarixga ega emas — korxona bilan o'chadi."""

    __tablename__ = "company_contacts"

    company_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    position: Mapped[str | None] = mapped_column(String(255))
    phone: Mapped[str | None] = mapped_column(String(32))
    email: Mapped[str | None] = mapped_column(String(255))
    is_primary: Mapped[bool] = mapped_column(nullable=False, server_default="false")
    notes: Mapped[str | None] = mapped_column(Text)

    company: Mapped["Company"] = relationship(back_populates="contacts")

    __table_args__ = (Index("idx_company_contacts_company", "company_id"),)


class CompanyInteraction(UUIDMixin, TimestampMixin, Base):
    """Korxona bilan bitta aloqa — qo'ng'iroq, uchrashuv, xat (migratsiya 0018).

    Tarix TAHRIRLANMAYDI: xulosa o'zgarmaydi, qator o'chmaydi. Yagona
    o'zgaruvchan joy — keyingi qadamning bajarilgani (`next_step_done_at`).
    """

    __tablename__ = "company_interactions"

    company_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    contact_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("company_contacts.id", ondelete="SET NULL")
    )
    kind: Mapped[InteractionKind] = mapped_column(
        pg_enum(InteractionKind, "interaction_kind_enum"), nullable=False
    )
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    next_step: Mapped[str | None] = mapped_column(Text)
    next_step_due: Mapped[date | None] = mapped_column(Date)
    next_step_done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )

    company: Mapped["Company"] = relationship()
    contact: Mapped["CompanyContact | None"] = relationship()
    author: Mapped["User | None"] = relationship(foreign_keys=[created_by])


class EmployerAccessLink(UUIDMixin, TimestampMixin, Base):
    """Korxona uchun muddatli, bekor qilinadigan havola (reja §10).

    Korxona uchun to'liq akkaunt tizimi birinchi bosqichga kirmaydi — shu havola
    yetarli (reja §3).
    """

    __tablename__ = "employer_access_links"

    candidate_list_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("candidate_lists.id", ondelete="RESTRICT"),
        nullable=False,
    )
    # SHA-256 hex. Xom token FAQAT yaratilgan paytda, bir marta qaytariladi.
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    # Sir emas — UI'da havolani ajratib ko'rsatish uchun.
    token_prefix: Mapped[str] = mapped_column(String(12), nullable=False)

    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    # Rotatsiya: yangi havola eskisini almashtirsa, zanjir shu yerda ko'rinadi.
    rotated_from_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("employer_access_links.id", ondelete="SET NULL")
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )

    candidate_list: Mapped["CandidateList"] = relationship(back_populates="access_links")
    logs: Mapped[list["EmployerAccessLog"]] = relationship(back_populates="access_link")

    __table_args__ = (Index("idx_access_links_list", "candidate_list_id"),)


class EmployerAccessLog(UUIDMixin, CreatedAtMixin, Base):
    """Havola orqali qilingan har bir amal. Append-only.

    `RESTRICT` ataylab: jurnal havola bilan birga o'chib ketmasligi kerak
    (reja §5 — auditni kaskad bilan yo'qotma).
    """

    __tablename__ = "employer_access_logs"

    access_link_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("employer_access_links.id", ondelete="RESTRICT"),
        nullable=False,
    )
    action: Mapped[AccessAction] = mapped_column(
        pg_enum(AccessAction, "access_action_enum"), nullable=False
    )
    # Nimaga murojaat qilindi (hujjat/talaba) — FK YO'Q, obyekt o'chsa ham jurnal qoladi.
    target_type: Mapped[str | None] = mapped_column(String(50))
    target_id: Mapped[str | None] = mapped_column(String(64))
    ip: Mapped[str | None] = mapped_column(Text)
    user_agent: Mapped[str | None] = mapped_column(String(512))
    # HTTP status yoki rad etish sababi — bloklangan urinishlar ham yoziladi.
    outcome: Mapped[str | None] = mapped_column(String(64))

    access_link: Mapped["EmployerAccessLink"] = relationship(back_populates="logs")

    __table_args__ = (Index("idx_access_logs_link_time", "access_link_id", "created_at"),)
