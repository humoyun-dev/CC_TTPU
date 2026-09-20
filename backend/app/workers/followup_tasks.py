"""Kuzatuv worker'i (reja §11) — muddati kelgan savollarni yuboradi.

Beat `FOLLOWUP_TICK_SECONDS` da bir marta chaqiradi. Task har vazifani
ALOHIDA tranzaksiyada commit qiladi — `notification_tasks` dagi bilan bir
xil sabab: bitta xato yoki taskning o'ldirilishi boshqalarning natijasini
bekor qilmasligi kerak, aks holda `attempt` saqlanmasdan qolib savol har
tikda qayta yuborilardi.

`FOR UPDATE SKIP LOCKED` — ikki worker parallel ishlasa XUDDI SHU savol
ikkinchi marta yuborilmaydi (reja §11 qabul mezoni).
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime
from time import monotonic

from sqlalchemy import select

from app.core.database import AsyncSessionLocal
from app.models.placement import FollowUpTask
from app.services import followup_service
from app.workers.celery_app import celery_app, run_async

logger = logging.getLogger("ttpu.followup.worker")

_BATCH = 100
# Celery `task_soft_time_limit` = 240s. Har savol DB yozuvi (tarmoq yo'q —
# yetkazish outbox worker'ida), shuning uchun budjet keng, lekin cheksiz emas.
_TIME_BUDGET_SECONDS = 180


async def _tick_once(now: datetime | None = None) -> dict:
    moment = now or datetime.now(UTC)
    sent = flagged = skipped = 0
    processed = 0
    deadline = monotonic() + _TIME_BUDGET_SECONDS

    while processed < _BATCH:
        if monotonic() > deadline:
            logger.info("followup: vaqt budjeti tugadi, %s vazifa ishlandi", processed)
            break

        async with AsyncSessionLocal() as db:
            rows = await followup_service.due_tasks(db, now=moment, limit=1)
            if not rows:
                break
            task = rows[0]
            processed += 1
            try:
                if task.attempt >= followup_service.max_attempts():
                    # Urinishlar tugadi: vazifa XODIMGA o'tadi (reja §11).
                    await followup_service.flag_for_staff(
                        db,
                        task,
                        reason=f"{task.stage.value}: {task.attempt} marta so'raldi, "
                               "javob kelmadi",
                        now=moment,
                    )
                    flagged += 1
                elif await followup_service.send_question(db, task, now=moment):
                    sent += 1
                else:
                    skipped += 1
            except Exception:  # noqa: BLE001
                # Bitta vazifa butun tikni buzmasin. Xato vazifaga yozilmaydi
                # (ustun yo'q), lekin `next_send_at` surib qo'yiladi — aks
                # holda zaharli vazifa har tikda birinchi bo'lib olinib
                # navbatni bloklardi.
                logger.exception("followup %s: kutilmagan xato", task.id)
                task.next_send_at = moment + followup_service._delay(task.attempt)
                skipped += 1
            await db.commit()

    return {"sent": sent, "flagged": flagged, "skipped": skipped}


@celery_app.task(name="app.workers.followup_tasks.tick_followups")
def tick_followups() -> dict:
    return run_async(_tick_once())


async def _overdue_count() -> int:
    async with AsyncSessionLocal() as db:
        rows = (
            await db.execute(
                select(FollowUpTask.id).where(
                    FollowUpTask.flagged_for_staff.is_(True),
                    FollowUpTask.stopped_at.is_(None),
                    FollowUpTask.due_at.is_not(None),
                    FollowUpTask.due_at < datetime.now(UTC),
                )
            )
        ).all()
    return len(rows)
