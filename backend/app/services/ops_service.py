"""Operatsion ko'rinish (reja §13) — nima ishlamayapti?

Reja §13: "Backup/restore, monitoring, muvaffaqiyatsiz xabarlar va kechikkan
vazifalar ko'rinishini tayyorla."

MUAMMO shu edi: `notification_outbox` da `FAILED` va `SKIPPED` qatorlar
to'planardi, lekin ularni KO'RSATADIGAN hech narsa yo'q edi — na endpoint,
na ekran. Faqat worker logida `logger.warning`. Ya'ni:

  Xodim ro'yxatda "Rozilik so'raldi: 10 ta" deb ko'radi. Telegram tokeni
  muddati o'tgan. 10 qator 6 marta qayta urinib `FAILED` bo'ladi (~1 soat).
  Hech kim ko'rmaydi. Xodim bir hafta kutadi, rozilik kelmaydi va u
  "talabalar javob bermayapti" deb korxonaga aytadi.

Bu modul AGREGAT holat beradi: nechta qator qanday holatda, oxirgi xatolar,
kechikkan kuzatuv vazifalari va navbatda "tiqilib qolgan" qatorlar.

PII YO'Q: `payload` ichida korxona nomi bo'lishi mumkin, shuning uchun
xatolar ro'yxati faqat `template_key`, `channel`, `last_error` va vaqtni
qaytaradi — qabul qiluvchining o'zini emas.
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.enums import OutboxStatus
from app.models.event import NotificationOutbox
from app.models.job import Job
from app.models.knowledge import KnowledgeChunk
from app.models.placement import FollowUpTask
from app.models.student import Student

logger = logging.getLogger("ttpu.ops")

# Qator qancha vaqt `PENDING` turgan bo'lsa "tiqilib qolgan" deb hisoblanadi.
# Drenaj har `OUTBOX_DRAIN_SECONDS` da ishlaydi va eng uzun backoff ~16
# daqiqa, shuning uchun bir soat — aniq anomaliya.
STUCK_AFTER = timedelta(hours=1)


# Embedding navbati shuncha vaqt turib qolsa — e'tibor talab qiladi.
# Worker har `EMBEDDING_TICK_SECONDS` (standart 60 s) da 50 qator oladi,
# ya'ni 15 daqiqa = taxminan 750 qator. Undan ko'pi AI xizmati javob
# bermayotganini bildiradi.
EMBEDDING_STUCK_AFTER = timedelta(minutes=15)


async def embedding_health(db: AsyncSession) -> dict:
    """Embedding navbati holati.

    NEGA PANELDA: vektor endi SO'ROVDAN TASHQARIDA hisoblanadi
    (migratsiya 0013), ya'ni AI xizmati o'lsa FOYDALANUVCHI buni
    KO'RMAYDI — bu yaxshi. Lekin kimdir ko'rishi kerak: aks holda
    saralash jimgina eskirgan vektorlar bilan ishlayverardi.
    """
    now = datetime.now(UTC)
    out = {}
    stuck = 0
    for name, model in (("students", Student), ("jobs", Job), ("knowledge", KnowledgeChunk)):
        pending = (
            await db.execute(
                select(func.count())
                .select_from(model)
                .where(model.embedding_stale_at.is_not(None))
            )
        ).scalar_one()
        old = (
            await db.execute(
                select(func.count())
                .select_from(model)
                .where(
                    model.embedding_stale_at.is_not(None),
                    model.embedding_stale_at < now - EMBEDDING_STUCK_AFTER,
                )
            )
        ).scalar_one()
        out[name] = {"pending": pending, "stuck": old}
        stuck += old
    out["stuck_after_minutes"] = int(EMBEDDING_STUCK_AFTER.total_seconds() // 60)
    out["needs_attention"] = stuck
    return out


async def outbox_health(db: AsyncSession, *, error_limit: int = 20) -> dict:
    """Xabar navbati holati (reja §13).

    `SENT` "provayder qabul qildi" degani, "talaba o'qidi" EMAS — bu
    javobda ham aniq yozilgan, chunki monitoring paneli aynan shu yerda
    noto'g'ri talqin qilinadi.
    """
    now = datetime.now(UTC)
    by_status = dict(
        (
            await db.execute(
                select(NotificationOutbox.status, func.count()).group_by(
                    NotificationOutbox.status
                )
            )
        ).all()
    )

    stuck = (
        await db.execute(
            select(func.count())
            .select_from(NotificationOutbox)
            .where(
                NotificationOutbox.status == OutboxStatus.PENDING,
                NotificationOutbox.created_at < now - STUCK_AFTER,
            )
        )
    ).scalar_one()

    # NOANIQ yetkazishlar: timeout/uzilish — dublikat bo'lishi MUMKIN
    # (reja §9). Operator ularni alohida ko'rishi kerak.
    ambiguous = (
        await db.execute(
            select(func.count())
            .select_from(NotificationOutbox)
            .where(NotificationOutbox.last_error.like("NOANIQ%"))
        )
    ).scalar_one()

    errors = [
        {
            "channel": r.channel.value,
            "template_key": r.template_key,
            "status": r.status.value,
            "attempts": r.attempts,
            "last_error": r.last_error,
            "created_at": r.created_at,
        }
        for r in (
            await db.execute(
                select(NotificationOutbox)
                .where(
                    # `last_error IS NOT NULL` — holatga qaramay.
                    #
                    # Ilgari shart `status IN (FAILED, SKIPPED)` edi va
                    # XATO BERGAN, LEKIN QAYTA URINAYOTGAN (`PENDING`)
                    # qatorlar KO'RINMASDI. Brauzer sinovida shu holat
                    # chiqdi: SMTP sozlanmagan, 3 xabar har urinishda
                    # yiqilib turadi, panel esa "Hammasi joyida" deydi —
                    # chunki ular `FAILED` ham emas (urinishlar tugamagan),
                    # `stuck` ham emas (bir soat o'tmagan).
                    #
                    # Shart SODDALASHDI ham: `FAILED` va `SKIPPED` da
                    # `last_error` HAR DOIM yoziladi, ya'ni bu ularni
                    # ham qamrab oladi.
                    NotificationOutbox.last_error.is_not(None)
                )
                .order_by(NotificationOutbox.updated_at.desc())
                .limit(error_limit)
            )
        ).scalars()
    ]

    return {
        "meaning": "SENT = provayder QABUL QILDI. Talaba o'qidi degani EMAS "
                   "(Telegram'da read receipt yo'q).",
        "drain_every_seconds": settings.OUTBOX_DRAIN_SECONDS,
        "by_status": {s.value: n for s, n in by_status.items()},
        "pending_total": by_status.get(OutboxStatus.PENDING, 0),
        # Bir soatdan ko'p `PENDING` — drenaj ishlamayapti yoki beat o'chgan.
        "stuck_pending": stuck,
        "ambiguous_deliveries": ambiguous,
        "recent_errors": errors,
        # Eng muhim bitta son: xodim panelda ko'radigan ogohlantirish.
        "needs_attention": by_status.get(OutboxStatus.FAILED, 0) + stuck,
    }


async def followup_health(db: AsyncSession) -> dict:
    """Kuzatuv navbati holati (reja §13: kechikkan vazifalar ko'rinishi)."""
    now = datetime.now(UTC)
    active = (
        await db.execute(
            select(func.count())
            .select_from(FollowUpTask)
            .where(FollowUpTask.stopped_at.is_(None))
        )
    ).scalar_one()
    flagged = (
        await db.execute(
            select(func.count())
            .select_from(FollowUpTask)
            .where(
                FollowUpTask.flagged_for_staff.is_(True),
                FollowUpTask.stopped_at.is_(None),
            )
        )
    ).scalar_one()
    overdue = (
        await db.execute(
            select(func.count())
            .select_from(FollowUpTask)
            .where(
                FollowUpTask.flagged_for_staff.is_(True),
                FollowUpTask.stopped_at.is_(None),
                FollowUpTask.due_at.is_not(None),
                FollowUpTask.due_at < now,
            )
        )
    ).scalar_one()
    unassigned = (
        await db.execute(
            select(func.count())
            .select_from(FollowUpTask)
            .where(
                FollowUpTask.flagged_for_staff.is_(True),
                FollowUpTask.stopped_at.is_(None),
                FollowUpTask.assigned_to.is_(None),
            )
        )
    ).scalar_one()
    # Muddati kelgan, lekin hali yuborilmagan: beat o'chgan bo'lsa shu son
    # o'sib boradi va bu YAGONA ko'rinadigan belgi.
    due_not_sent = (
        await db.execute(
            select(func.count())
            .select_from(FollowUpTask)
            .where(
                FollowUpTask.stopped_at.is_(None),
                FollowUpTask.flagged_for_staff.is_(False),
                FollowUpTask.next_send_at.is_not(None),
                FollowUpTask.next_send_at < now - STUCK_AFTER,
            )
        )
    ).scalar_one()

    # Muddati o'tgan, lekin ESKALATSIYA XABARI ketmagan (0012). `STUCK_AFTER`
    # bilan: bir tik oynasi ichidagi normal kechikish shovqin bo'lmasin.
    # Bu son o'sib borsa beat o'chgan yoki tik xato bilan tushayotgan —
    # ya'ni xodimlar eslatma OLMAYAPTI va buni boshqa hech narsa aytmaydi.
    escalation_stuck = (
        await db.execute(
            select(func.count())
            .select_from(FollowUpTask)
            .where(
                FollowUpTask.flagged_for_staff.is_(True),
                FollowUpTask.stopped_at.is_(None),
                FollowUpTask.escalated_at.is_(None),
                FollowUpTask.due_at.is_not(None),
                FollowUpTask.due_at < now - STUCK_AFTER,
            )
        )
    ).scalar_one()

    return {
        "tick_every_seconds": settings.FOLLOWUP_TICK_SECONDS,
        "intervals_days": settings.followup_intervals,
        "active": active,
        "flagged_for_staff": flagged,
        "overdue": overdue,
        # Egasiz vazifa jimgina yo'qolmasligi kerak: uni hech kim ko'rmaydi.
        "unassigned": unassigned,
        "due_but_not_sent": due_not_sent,
        "escalation_stuck": escalation_stuck,
        "needs_attention": overdue + unassigned + due_not_sent + escalation_stuck,
    }
