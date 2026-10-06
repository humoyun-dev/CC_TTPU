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
# Bir tikda nechta vazifa eskalatsiya qilinadi. Cheklov `escalated_at`
# (0012) bilan XAVFSIZ: belgilangan qator keyingi so'rovga TUSHMAYDI,
# ya'ni qolganlari keyingi tikda olinadi va starvation yo'q.
_ESCALATE_BATCH = 200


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
            # Xatodan keyin rollback obyektni "eskirgan" qiladi va uning
            # maydonini o'qish async sessiyada yiqiladi — id oldindan olinadi.
            task_id = task.id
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
                logger.exception("followup %s: kutilmagan xato", task_id)
                # DB xatosidan keyin sessiya "rollback kutmoqda" holatida:
                # rollbacksiz `commit()` `PendingRollbackError` bilan BUTUN
                # tikni o'ldirardi. Chala o'zgarishlar ham shu bilan bekor.
                await db.rollback()
                task = await db.get(FollowUpTask, task_id)
                if task is not None:
                    task.next_send_at = moment + followup_service._delay(task.attempt)
                skipped += 1
            await db.commit()

    escalated = await _escalate_overdue(moment)
    # Ariza muddati eslatmasi SHU TIKDA: alohida beat yozuvi qo'shish
    # o'rniga mavjud tikga ulanadi — ikkalasi ham "muddati o'tgan ish"
    # haqida va bir xil davriylik yetarli.
    reminders = await _remind_overdue_requests(moment)
    # Suhbat eslatmasi (4-bosqich) — o'sha tikda, alohida beat yozuvisiz.
    async with AsyncSessionLocal() as db:
        from app.services import hiring_service

        interview_reminders = await hiring_service.remind_upcoming(db, moment)
        await db.commit()
    return {
        "sent": sent, "flagged": flagged, "skipped": skipped,
        **escalated, **reminders, "interview_reminders": interview_reminders,
    }


async def _remind_overdue_requests(now: datetime) -> dict:
    """Muddati o'tgan ARIZA bo'yicha mas'ul xodimga eslatma (reja 2-bosqich).

    MUAMMO: arizaga muddat qo'yish mumkin edi, lekin muddat o'tganda
    HECH NARSA bo'lmasdi — kechikkan ariza faqat navbatda ko'rinardi va
    koordinator o'zi qarab ko'rmaguncha bilmasdi. Muddat qo'yishning
    butun ma'nosi esa "vaqtida eslatilsin" edi.

    `reminded_at` (0014) — "xabar ketdi" holatining YAGONA manbasi;
    sabablari `_escalate_overdue` dagi bilan bir xil (outbox — navbat,
    arxiv emas).

    EGASIZ ariza bu yerda eslatma OLMAYDI: uni kutayotgan aniq odam yo'q
    va rahbarlarga yuborish har kuni bir xil ro'yxatni takrorlardi.
    Bunday arizalar ish joyidagi "egasiz navbat" blokida turadi —
    ko'rinadi, lekin shovqin qilmaydi.
    """
    from app.models.placement import EmploymentRequest, RequestStatus

    sent = 0
    for _ in range(_ESCALATE_BATCH):
        async with AsyncSessionLocal() as db:
            req = (
                await db.execute(
                    select(EmploymentRequest)
                    .where(
                        EmploymentRequest.due_at.is_not(None),
                        EmploymentRequest.due_at < now,
                        EmploymentRequest.reminded_at.is_(None),
                        EmploymentRequest.assigned_to.is_not(None),
                        EmploymentRequest.status.notin_(
                            [RequestStatus.CLOSED, RequestStatus.DRAFT]
                        ),
                    )
                    .order_by(EmploymentRequest.due_at)
                    .limit(1)
                    .with_for_update(skip_locked=True)
                )
            ).scalar_one_or_none()
            if req is None:
                break

            owner = await db.get(User, req.assigned_to)
            if owner is not None:
                await outbox_service.enqueue(
                    db,
                    channel=(
                        NotificationChannel.TELEGRAM
                        if owner.telegram_id
                        else NotificationChannel.EMAIL
                    ),
                    recipient_user_id=owner.id,
                    template_key="notify.request_overdue",
                    dedup_key=f"request_overdue:{req.id}:{owner.id}",
                    payload={"type": f"@request.type.{req.type.value}"},
                    language=owner.language,
                )
                sent += 1
            else:
                logger.warning("kechikkan ariza %s: mas'ul xodim topilmadi", req.id)
            # Oluvchi topilmasa ham belgilanadi — aks holda shu qator har
            # tikda birinchi bo'lib olinib navbatni bloklardi.
            req.reminded_at = now
            await db.commit()
    return {"request_reminders": sent}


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

    `escalated_at` (0012) — "xabar ketdi" holatining YAGONA manbasi.
    Uni outbox `dedup_key` ida saqlash mumkin emas: outbox navbat, arxiv
    emas, va tozalash kunida barcha eski vazifa qayta eskalatsiya qilardi.

    Kunlik takroriy eslatma ATAYLAB yo'q: "har tikda yana bir xabar"
    holatida xodim ularni o'qishni to'xtatadi va keyingi HAQIQIY eslatma
    ham e'tiborsiz qolardi.
    """
    with_owner = ownerless = 0

    # Rahbarlar BIR MARTA olinadi va faqat kerak bo'lganda — har vazifa
    # uchun qayta so'rash N+1 bo'lardi.
    heads: list[User] | None = None

    for _ in range(_ESCALATE_BATCH):
        # Qator-ba-qator tranzaksiya: `notification_tasks` dagi bilan bir
        # xil sabab — bitta xato yoki taskning o'ldirilishi boshqalarning
        # natijasini bekor qilmasligi kerak. Bu yerda bu AYNIQSA muhim:
        # `escalated_at` yozilmasa xabar qayta ketadi.
        async with AsyncSessionLocal() as db:
            task = (
                await db.execute(
                    select(FollowUpTask)
                    .where(
                        FollowUpTask.flagged_for_staff.is_(True),
                        FollowUpTask.stopped_at.is_(None),
                        FollowUpTask.escalated_at.is_(None),
                        FollowUpTask.due_at.is_not(None),
                        FollowUpTask.due_at < now,
                    )
                    .order_by(FollowUpTask.due_at)
                    .limit(1)
                    .with_for_update(skip_locked=True)
                )
            ).scalar_one_or_none()
            if task is None:
                break

            # Hisobi o'chgan ega — EGASIZ bilan bir xil: xabar uni kutayotgan
            # odamga emas, hech kim o'qimaydigan hisobga ketardi.
            owner = await db.get(User, task.assigned_to) if task.assigned_to else None
            has_owner = owner is not None and owner.is_active
            if has_owner:
                targets = [owner]
            else:
                if heads is None:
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
                targets = heads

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
                        "stage": f"@followup.stage.{task.stage.value}",
                        "reason": task.flag_reason or "—",
                    },
                    language=user.language,
                )

            # Oluvchi TOPILMASA ham belgilanadi: aks holda shu vazifa har
            # tikda birinchi bo'lib olinib navbatni BLOKLARDI.
            #
            # Bunday vazifa jimgina yo'qolmaydi: u `ops/health` dagi
            # `unassigned` sonida turadi (egasiz vazifa alohida
            # hisoblanadi) va bu yerda ogohlantirish logga tushadi.
            task.escalated_at = now
            if targets:
                if has_owner:
                    with_owner += 1
                else:
                    ownerless += 1
            else:
                logger.warning(
                    "kechikkan vazifa %s: oluvchi topilmadi (egasi yo'q, rahbar ham yo'q)",
                    task.id,
                )
            await db.commit()

    return {"escalated": with_owner, "escalated_ownerless": ownerless}
