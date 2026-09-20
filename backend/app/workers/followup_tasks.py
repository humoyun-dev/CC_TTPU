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
from app.models.enums import NotificationChannel, UserRole
from app.models.placement import FollowUpTask
from app.models.user import User
from app.services import followup_service, outbox_service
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

    escalated = await _escalate_overdue(moment)
    return {"sent": sent, "flagged": flagged, "skipped": skipped, **escalated}


@celery_app.task(name="app.workers.followup_tasks.tick_followups")
def tick_followups() -> dict:
    return run_async(_tick_once())


async def _escalate_overdue(now: datetime) -> dict:
    """Muddati o'tgan xodim vazifasi uchun ESLATMA yuboradi (reja §13 qarzi).

    Ilgari kechikkan vazifa faqat navbatda va `ops/health` da KO'RINARDI —
    ya'ni kimdir o'zi qarab ko'rmaguncha hech narsa bo'lmasdi. Kuzatuv
    oqimining butun maqsadi "talaba javob bermadi, xodim qo'lga oladi"
    bo'lgani uchun bu oxirgi bo'g'in yetishmayotgan edi.

    EGASIZ vazifa ham eskalatsiya qiladi — RAHBARLARGA. `flag_for_staff`
    egasini vakansiyadan oladi va topilmasa `None` qoldiradi; aynan shu
    vazifalar eng ko'p e'tibor talab qiladi, chunki ularni kutayotgan
    aniq odam YO'Q.

    `dedup_key` da vazifa + oluvchi bor, ya'ni har vazifa uchun har
    xodimga BITTA eslatma ketadi. Kunlik takroriy eslatma ATAYLAB yo'q:
    "har tikda yana bir xabar" holatida xodim ularni o'qishni to'xtatadi.
    """
    with_owner = ownerless = 0
    async with AsyncSessionLocal() as db:
        tasks = (
            await db.execute(
                select(FollowUpTask).where(
                    FollowUpTask.flagged_for_staff.is_(True),
                    FollowUpTask.stopped_at.is_(None),
                    FollowUpTask.due_at.is_not(None),
                    FollowUpTask.due_at < now,
                )
            )
        ).scalars().all()
        if not tasks:
            return {"escalated": 0, "escalated_ownerless": 0}

        # Rahbarlar FAQAT egasiz vazifa bo'lsa va FAQAT BIR MARTA olinadi.
        heads: list[User] = []
        if any(t.assigned_to is None for t in tasks):
            heads = list(
                (
                    await db.execute(
                        select(User).where(
                            User.role == UserRole.DEPARTMENT_HEAD,
                            User.is_active.is_(True),
                        )
                    )
                ).scalars().all()
            )

        for task in tasks:
            if task.assigned_to is not None:
                owner = await db.get(User, task.assigned_to)
                targets = [owner] if owner is not None else []
                with_owner += 1 if targets else 0
            else:
                targets = heads
                ownerless += 1 if targets else 0
            for user in targets:
                await outbox_service.enqueue(
                    db,
                    channel=(
                        NotificationChannel.TELEGRAM
                        if user.telegram_id
                        else NotificationChannel.EMAIL
                    ),
                    recipient_user_id=user.id,
                    template_key="notify.followup_overdue",
                    dedup_key=f"followup_overdue:{task.id}:{user.id}",
                    payload={
                        "stage": task.stage.value,
                        "reason": task.flag_reason or "—",
                    },
                    language=user.language,
                )
        await db.commit()
    return {"escalated": with_owner, "escalated_ownerless": ownerless}
