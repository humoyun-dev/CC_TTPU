"""Ilova ichidagi bildirishnomalar (reja §9).

Bu OUTBOX USTIDAGI KO'RINISH, alohida saqlash emas (0011 izohiga qarang).
Foydalanuvchiga tegishli har qator — kanalidan va yetkazish holatidan
QAT'I NAZAR — shu ro'yxatda ko'rinadi.

Nega holatdan qat'i nazar: eng muhim qatorlar aynan YETKAZILMAGANLAR.
Telegram bog'lanmagan (`SKIPPED`), pochta rad etgan (`FAILED`) yoki
navbatda turgan (`PENDING`) xabar — foydalanuvchi ularni boshqa hech
qayerdan ko'rmaydi. Faqat `SENT` ni ko'rsatsak, ro'yxat aynan kerak
bo'lgan paytda BO'SH bo'lardi.

`read_at` YETKAZISHDAN MUSTAQIL: Telegramga yuborilgan xabar ilovada
o'qilmagan bo'lishi mumkin va aksincha. "Yuborildi" va "o'qildi" boshqa
narsalar (reja §9) — bu yerda ham shu qoida saqlanadi: `read_at`
foydalanuvchi ILOVADA ko'rganini bildiradi, xabarni umuman o'qiganini
EMAS.
"""
from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.i18n import t
from app.models.event import NotificationOutbox
from app.models.user import User
from app.services import outbox_service

logger = logging.getLogger("ttpu.notifications")


async def list_for(
    db: AsyncSession,
    user: User,
    *,
    limit: int = 50,
    offset: int = 0,
    unread_only: bool = False,
) -> list[dict]:
    """Foydalanuvchining bildirishnomalari — yangisi birinchi."""
    q = select(NotificationOutbox).where(
        NotificationOutbox.recipient_user_id == user.id
    )
    if unread_only:
        q = q.where(NotificationOutbox.read_at.is_(None))
    rows = (
        await db.execute(
            q.order_by(NotificationOutbox.created_at.desc()).limit(limit).offset(offset)
        )
    ).scalars().all()

    out = []
    for row in rows:
        # Matn FOYDALANUVCHI tilida, qatordagi til bilan EMAS: u profil tilini
        # o'zgartirgan bo'lishi mumkin, ro'yxat esa hozir o'qilmoqda.
        text = outbox_service.render(row.template_key, user.language, row.payload)
        if text is None:
            # Kalit yo'q: xabarni JIMGINA tashlab yubormaymiz (foydalanuvchi
            # nimadir bo'lganini bilishi kerak), lekin `notify.foo_bar` degan
            # xom kalitni ham ko'rsatmaymiz.
            logger.warning("tarjima kaliti topilmadi: %s", row.template_key)
            text = t("notify.render_failed", user.language)
        out.append(
            {
                "id": row.id,
                "created_at": row.created_at,
                "text": text,
                "channel": row.channel,
                # Yetkazish holati KO'RSATILADI: "Telegramga yuborilmadi"
                # foydalanuvchi uchun ma'noli ma'lumot (u botni bog'lashi
                # kerakligini tushunadi).
                "delivery_status": row.status,
                "read": row.read_at is not None,
            }
        )
    return out


async def unread_count(db: AsyncSession, user: User) -> int:
    return (
        await db.execute(
            select(func.count())
            .select_from(NotificationOutbox)
            .where(
                NotificationOutbox.recipient_user_id == user.id,
                NotificationOutbox.read_at.is_(None),
            )
        )
    ).scalar_one()


async def mark_read(
    db: AsyncSession, user: User, *, ids: list[uuid.UUID] | None = None
) -> int:
    """O'qilgan deb belgilaydi. `ids` bo'sh bo'lsa — HAMMASI.

    `recipient_user_id` sharti MAJBURIY: aks holda boshqa odamning
    bildirishnomasini ID bilan o'qilgan qilib qo'yish mumkin bo'lardi
    (IDOR). Qator topilmasa hech narsa o'zgarmaydi va xato ham
    QAYTARILMAYDI — "mavjud emas" va "boshqa odamning" farqi bilinmasin.
    """
    q = (
        update(NotificationOutbox)
        .where(
            NotificationOutbox.recipient_user_id == user.id,
            NotificationOutbox.read_at.is_(None),
        )
        .values(read_at=datetime.now(UTC))
    )
    if ids:
        q = q.where(NotificationOutbox.id.in_(ids))
    return (await db.execute(q)).rowcount
