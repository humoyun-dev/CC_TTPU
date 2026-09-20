"""Chiquvchi xabarlar navbati (outbox) — ishonchli yetkazish (reja §9).

ASOSIY QOIDA: qator biznes o'zgarishi BILAN BIR XIL TRANZAKSIYADA yoziladi va
xabar faqat COMMITDAN KEYIN yetkaziladi. Shu sababli:
  - tranzaksiya rollback bo'lsa xabar HAM ketmaydi ("bo'lmagan ish" haqida
    xabar bermaymiz);
  - xabar ketgan bo'lsa, biznes o'zgarishi ham albatta saqlangan.

Shuning uchun `enqueue()` COMMIT QILMAYDI — chaqiruvchining sessiyasiga
qo'shiladi, xuddi `audit.record` kabi.

EXACTLY-ONCE YO'Q va bunday da'vo qilinmaydi (reja §9). Tashqi xizmatga
yuborishda timeout noaniq bo'lishi mumkin (ketdimi-yo'qmi bilinmaydi) — bunda
qator `PENDING` qolib qayta urinishga tushadi, ya'ni TAKRORIY yetkazish mumkin.
`dedup_key` ICHKI takroriy hodisani to'xtatadi, provayder tomonini emas.
"""
from __future__ import annotations

import logging
import uuid
from typing import Any

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.i18n import t
from app.models.enums import NotificationChannel, UserLanguage
from app.models.event import NotificationOutbox

logger = logging.getLogger("ttpu.outbox")

# Bu bosqichda YUBORILADIGAN kanallar (qaror S). `PLATFORM` uchun jadval ham,
# endpoint ham, o'quvchi ham yo'q — navbatga qo'yilsa qator abadiy `PENDING`
# turib, har tikda qayta urinib `FAILED` ga aylanardi va buni hech kim
# ko'rmasdi.
SENDABLE = (NotificationChannel.TELEGRAM, NotificationChannel.EMAIL)


def render(template_key: str, language: UserLanguage, payload: dict | None) -> str | None:
    """Qator matnini renderlaydi. Kalit topilmasa `None`.

    BITTA JOYDA: worker (yetkazish) va ilova ichidagi ro'yxat AYNI shu
    funksiyani chaqiradi. Ikki joyda alohida yozilsa vaqt o'tib ajralib
    ketardi — masalan `t()` ning kalit qaytarish xatti-harakati faqat
    bittasida qo'riqlanib, ikkinchisida foydalanuvchiga `notify.foo`
    degan matn ko'rinardi.

    `t()` KALIT TOPILMASA KALITNING O'ZINI qaytaradi (va formatlaydi ham,
    chunki kalitda `{}` yo'q). Shuning uchun tekshiruv shu yerda: qiymat
    kalitga teng bo'lsa render MUVAFFAQIYATSIZ.
    """
    text = t(template_key, language, **(payload or {}))
    return None if text == template_key else text

async def enqueue(
    db: AsyncSession,
    *,
    channel: NotificationChannel,
    recipient_user_id: uuid.UUID,
    template_key: str,
    dedup_key: str,
    payload: dict[str, Any] | None = None,
    # Inline tugmalar (reja §11) — FAQAT Telegramda ishlaydi, pochtada
    # e'tiborsiz qoladi. `[{"text_key": ..., "callback_data": ...}]`.
    buttons: list[dict[str, Any]] | None = None,
    language: UserLanguage = UserLanguage.UZ,
) -> None:
    """Navbatga qo'yadi. Takroriy `dedup_key` — JIMGINA o'tkazib yuboriladi.

    `ON CONFLICT DO NOTHING` ATAYLAB: oddiy `INSERT` `IntegrityError` berib
    CHAQIRUVCHINING BUTUN TRANZAKSIYASINI bekor qilardi — ya'ni takroriy
    bildirishnoma talabaning arizasini ham yo'q qilib yuborardi. Xabar
    ikkinchi marta kerak emas, lekin ariza kerak.
    """
    stmt = (
        pg_insert(NotificationOutbox)
        .values(
            channel=channel,
            recipient_user_id=recipient_user_id,
            template_key=template_key,
            payload=payload or {},
            buttons=buttons or [],
            language=language,
            dedup_key=dedup_key,
        )
        .on_conflict_do_nothing(index_elements=["dedup_key"])
    )
    await db.execute(stmt)
