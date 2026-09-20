"""Ilova ichidagi bildirishnomalar (reja §9).

Reja §9: "Platforma xabarnomasi bo'lsin; Telegram bog'lanmagan bo'lsa bu
kanalni alohida qayd et." Ikkinchi qism worker'da (`_unavailable_channel`),
birinchi qism shu yerda.

RUXSAT TEKSHIRUVI YO'Q va bu ataylab: har kim FAQAT O'ZINING
bildirishnomasini ko'radi (`recipient_user_id = user.id`). Ruxsat matritsasi
ROLLARGA tegishli, bu esa egalikка — shuning uchun `Perm` qo'shilmadi.
Talaba ham, xodim ham bir xil yo'ldan foydalanadi.
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.pagination import Paginate
from app.core.security import ActingUser
from app.schemas.notification import (
    MarkReadIn,
    MarkReadOut,
    NotificationOut,
    UnreadOut,
)
from app.services import notification_service

router = APIRouter()

DB = Annotated[AsyncSession, Depends(get_db)]


@router.get("", response_model=list[NotificationOut])
async def list_notifications(
    user: ActingUser,
    db: DB,
    pg: Paginate,
    unread_only: Annotated[bool, Query()] = False,
) -> list[NotificationOut]:
    """Bildirishnomalar — yangisi birinchi.

    Yetkazilmagan qatorlar HAM ko'rinadi: aynan ular foydalanuvchiga boshqa
    hech qayerdan yetib bormagan (servis docstringiga qarang).
    """
    rows = await notification_service.list_for(
        db, user, limit=pg.limit, offset=pg.offset, unread_only=unread_only
    )
    return [NotificationOut(**r) for r in rows]


@router.get("/unread-count", response_model=UnreadOut)
async def unread(user: ActingUser, db: DB) -> UnreadOut:
    """Nishondagi son. Har sahifa yuklanishida so'raladi — qismli indeks bor."""
    return UnreadOut(unread=await notification_service.unread_count(db, user))


@router.post("/read", response_model=MarkReadOut)
async def mark_read(payload: MarkReadIn, user: ActingUser, db: DB) -> MarkReadOut:
    """O'qilgan deb belgilaydi. `ids` bo'sh bo'lsa — HAMMASI.

    Boshqa odamning ID'si berilsa hech narsa o'zgarmaydi va xato ham
    QAYTARILMAYDI: "mavjud emas" va "boshqa odamning" farqi bilinmasin.
    """
    n = await notification_service.mark_read(db, user, ids=payload.ids)
    await db.commit()
    return MarkReadOut(marked=n)
