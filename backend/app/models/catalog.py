"""Katalog — yo'nalish, viloyat va soha ro'yxatlari bitta jadvalda.

Nega enum emas: qaror H bo'yicha talaba haqidagi barcha ma'lumot yig'iladi, ya'ni
yo'nalish/viloyat/soha ro'yxatlari o'sib boradi. Har yangi qiymat uchun ENUM
migratsiyasi yozish qimmat — admin katalogga qator qo'shadi (2026-09-18 qarori).

0005 da `students.program_id` enumdan backfill qilindi, lekin `students.department`
va `jobs.target_department` ENUM ustunlari hamon ishlatilardi. 0006 ular o'rnini
katalogga topshiradi.

ANIQLIK UCHUN: saralash SQL'ida PG enum TARTIBIGA tayanadigan yagona joy —
`cefr_level` (`language_level >= min_language_level`, `shortlisting_tasks.py:89`).
`department_type` esa faqat TENGLIK bilan solishtiriladi
(`Student.department == job.target_department`), shuning uchun uni katalog FK'siga
almashtirish tartibga ta'sir qilmaydi.
"""
from __future__ import annotations

import uuid

from sqlalchemy import ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDMixin, pg_enum
from app.models.enums import CatalogItemType


class CatalogItem(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "catalog_items"

    type: Mapped[CatalogItemType] = mapped_column(
        pg_enum(CatalogItemType, "catalog_item_type"), nullable=False
    )
    # Barqaror mashina kaliti — UI va importlar shunga tayanadi, nom o'zgarsa ham.
    code: Mapped[str] = mapped_column(String(64), nullable=False)

    # 3 til majburiy emas: UZ to'ldiriladi, qolganlari bo'sh bo'lsa UZ ga qaytiladi
    # (loyihaning 3-til cheklovi — tarjima kalitlari bilan bir xil mantiq).
    name_uz: Mapped[str] = mapped_column(String(255), nullable=False)
    name_ru: Mapped[str | None] = mapped_column(String(255))
    name_en: Mapped[str | None] = mapped_column(String(255))

    # Ierarxiya: yo'nalish -> fakultet, tuman -> viloyat. Bir darajali bo'lsa NULL.
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("catalog_items.id", ondelete="RESTRICT")
    )
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    # O'chirish EMAS — nofaol qilish. Eski qatorlar unga havola qilib turadi.
    is_active: Mapped[bool] = mapped_column(nullable=False, server_default="true")
    # Sinonimlar (migratsiya 0019) — hozircha faqat `SKILL` uchun: "python3",
    # "py" -> Python. Kichik harfda solishtiriladi.
    aliases: Mapped[list[str]] = mapped_column(ARRAY(String), nullable=False, server_default="{}")

    parent: Mapped["CatalogItem | None"] = relationship(remote_side="CatalogItem.id")

    __table_args__ = (
        UniqueConstraint("type", "code", name="uq_catalog_type_code"),
        Index("idx_catalog_type_active", "type", "is_active"),
    )

    def label(self, lang: str = "UZ") -> str:
        """Tilga mos nom; tarjima yo'q bo'lsa UZ ga qaytadi."""
        return {"RU": self.name_ru, "EN": self.name_en}.get(lang.upper()) or self.name_uz
