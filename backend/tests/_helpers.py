"""Testlar uchun umumiy yordamchilar.

`conftest.py` emas, oddiy modul: bu yerda fixture yo'q, faqat funksiya — har bir
test fayli o'z muhit sozlamasini yuqorida o'zi qiladi (mavjud uslub), shuning
uchun avtomatik fixture kiritish kerak emas.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.catalog import CatalogItem
from app.models.enums import CatalogItemType

# 0005 migratsiyasi katalogga ko'chirgan yo'nalish kodlari. Bu ro'yxat TTPU'ning
# haqiqiy ro'yxati EMAS — u keyinchalik to'ldiriladi va har yili o'zgarishi
# mumkin. Testlar shu kodlarga tayanadi, chunki ularni migratsiya yaratadi.
PROGRAM_AUTOMOTIVE = "AUTOMOTIVE_ENGINEERING"
PROGRAM_MECHANICAL = "MECHANICAL_ENGINEERING"
PROGRAM_CIVIL = "CIVIL_ENGINEERING"
PROGRAM_COMPUTER = "COMPUTER_ENGINEERING"


async def program_id(db: AsyncSession, code: str = PROGRAM_COMPUTER) -> uuid.UUID:
    """Katalogdagi yo'nalish ID'si. Topilmasa test darhol yiqiladi."""
    pid = (
        await db.execute(
            select(CatalogItem.id).where(
                CatalogItem.type == CatalogItemType.PROGRAM, CatalogItem.code == code
            )
        )
    ).scalar_one_or_none()
    assert pid is not None, (
        f"katalogda '{code}' kodli PROGRAM yo'q — `alembic upgrade head` "
        "bajarilganini tekshiring"
    )
    return pid


# ── Bot dispetcheri ─────────────────────────────────────────────────────────

_DISPATCHER = None


def dispatcher():
    """Bot dispetcheri — JARAYONDA BIR MARTA quriladi.

    Routerlar modul darajasidagi obyektlar, va aiogram bitta routerni ikkinchi
    dispetcherga ulashga ruxsat bermaydi (`RuntimeError: Router is already
    attached`). Shuning uchun testlar yagona nusxani baham ko'radi — bu haqiqiy
    ishga tushirishga ham mos: bir jarayonda bitta dispetcher bo'ladi.
    """
    global _DISPATCHER
    if _DISPATCHER is None:
        from app.bot.bot_instance import build_dispatcher

        _DISPATCHER = build_dispatcher()
    return _DISPATCHER


# ── Reestr tasdig'i (0017) ─────────────────────────────────────────────────

async def verified(db: AsyncSession, student):
    """Sinov talabasini reestrda TASDIQLANGAN deb belgilaydi.

    NEGA KERAK: tasdiqlanmagan talaba ariza bera olmaydi va nomzodlar
    ro'yxatiga tushmaydi (`registry_service.require_verified`). Sinov
    talabalarining ID'lari o'ylab topilgan, ya'ni haqiqiy reestrda yo'q.

    NEGA ANIQ CHAQIRILADI, avtomatik emas: tekshiruv faqat reestr
    TO'LDIRILGAN bo'lsa ishlaydi, ya'ni jim qoldirsak testlar bazadagi
    reestr holatiga qarab goh o'tib, goh yiqilardi — eng yomon turdagi
    beqarorlik. Aniq chaqiruv esa har ikki holatda bir xil ishlaydi.
    """
    student.registry_matched_at = datetime.now(UTC)
    await db.flush()
    return student
