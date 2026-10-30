"""Majburiy amaliyot tiki (qaror LO) — beat `PRACTICE_SWEEP_SECONDS` da chaqiradi.

- ping kelmay qolgan ochiq sessiyalarni yopadi (signal uzildi, grace tugadi,
  kun/oyna/davr tugadi) va talabaga outbox orqali xabar qo'yadi;
- davri tugagan, bajarilmagan amaliyotlarni FAILED qiladi;
- yuridik manzillarni geokodlaydi (faqat "ofis uzoqda" belgisi uchun);
- eski xom ping'larni o'chiradi (sessiyalar qoladi).

Har amaliyot ALOHIDA tranzaksiyada: bittasining xatosi boshqalarini bekor
qilmasin. Xabar o'sha tranzaksiyada navbatga qo'yiladi (outbox) — sessiya
yopilmasa xabar ham ketmaydi.
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.models.practice import (
    ACTIVE,
    NEEDS_LOCATION,
    PracticePing,
    PracticeRequirement,
    PracticeSession,
    StudentPractice,
)
from app.services import practice_engine as engine
from app.services import practice_service
from app.workers.celery_app import celery_app, run_async

logger = logging.getLogger("ttpu.practice.worker")


async def _sweep_once(now: datetime | None = None) -> dict:
    now = now or datetime.now(UTC)
    closed = failed = 0

    async with AsyncSessionLocal() as db:
        open_ids = (await db.scalars(
            select(PracticeSession.practice_id).where(PracticeSession.ended_at.is_(None)).distinct()
        )).all()
        overdue_ids = (await db.scalars(
            select(StudentPractice.id)
            .join(PracticeRequirement, PracticeRequirement.id == StudentPractice.requirement_id)
            .where(StudentPractice.status.in_((ACTIVE, NEEDS_LOCATION)),
                   PracticeRequirement.ends_on < engine.local_date(now))
        )).all()

    for pid in open_ids:
        try:
            async with AsyncSessionLocal() as db:
                practice, events = await engine.close_stale(db, pid, now)
                if events:
                    await practice_service.notify(db, practice, events)
                    closed += 1
                await db.commit()
        except Exception:  # noqa: BLE001 — bitta amaliyot butun tikni buzmasin
            logger.exception("practice %s: sessiyani yopishda xato", pid)

    for pid in overdue_ids:
        try:
            async with AsyncSessionLocal() as db:
                practice = await engine.fail_if_overdue(db, pid, now)
                if practice is not None:
                    await practice_service.notify(db, practice, [{"type": "failed"}])
                    failed += 1
                await db.commit()
        except Exception:  # noqa: BLE001
            logger.exception("practice %s: FAILED qilishda xato", pid)

    async with AsyncSessionLocal() as db:
        geocoded = await practice_service.geocode_pending(db)
        checked = await practice_service.check_sites(db)
        cutoff = now - timedelta(days=settings.PRACTICE_PING_RETENTION_DAYS)
        purged = (await db.execute(delete(PracticePing).where(PracticePing.ts < cutoff))).rowcount
        await db.commit()

    out = {"closed": closed, "failed": failed, "geocoded": geocoded, "checked": checked, "purged": purged}
    if any(out.values()):
        logger.info("practice sweep: %s", out)
    return out


@celery_app.task(name="app.workers.practice_tasks.sweep")
def sweep() -> dict:
    return run_async(_sweep_once())
