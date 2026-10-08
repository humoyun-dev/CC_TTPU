"""Xodim talaba ma'lumotlarini tahrirlaydi (qaror LG).

Har o'zgarish: jurnal (eski → yangi), vektor eskiradi, shaxs maydonlarida
reestr qoidasi, talabaga BITTA umumiy kechiktirilgan xabar — joyida
tahrirlashda har maydon alohida so'rov, alohida xabar bo'lsa talaba
o'nlab xabar olardi.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import NotificationChannel, OutboxStatus
from app.models.event import NotificationOutbox
from app.models.student import Student
from app.services import outbox_service

DIGEST_DELAY = timedelta(minutes=10)
_TEMPLATE = "notify.profile_edited"


async def notify_profile_edited(db: AsyncSession, student: Student, fields: list[str]) -> None:
    """Yuborilmagan xabar bo'lsa unga maydon qo'shadi va yuborishni suradi; bo'lmasa yangisi.

    Qiymatlar YOZILMAYDI — faqat maydon nomlari (talaba tilida, `field.*`).
    """
    user = student.user
    keys = [f"@field.{f}" for f in fields]
    when = datetime.now(UTC) + DIGEST_DELAY
    row = (await db.execute(
        select(NotificationOutbox).where(
            NotificationOutbox.recipient_user_id == user.id,
            NotificationOutbox.template_key == _TEMPLATE,
            NotificationOutbox.status == OutboxStatus.PENDING,
            NotificationOutbox.attempts == 0,
        ).with_for_update().limit(1)
    )).scalar_one_or_none()
    if row is not None:
        row.payload = {**row.payload,
                       "fields": list(dict.fromkeys([*row.payload.get("fields", []), *keys]))}
        row.next_attempt_at = when
        return
    dedup = f"profile_edit:{student.id}:{uuid.uuid4().hex}"
    await outbox_service.enqueue(
        db,
        channel=NotificationChannel.TELEGRAM if user.telegram_id else NotificationChannel.EMAIL,
        recipient_user_id=user.id, template_key=_TEMPLATE, dedup_key=dedup,
        payload={"fields": keys}, language=user.language,
    )
    await db.execute(update(NotificationOutbox)
                     .where(NotificationOutbox.dedup_key == dedup).values(next_attempt_at=when))
