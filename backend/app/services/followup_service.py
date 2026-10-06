"""Avtomatik kuzatuv (reja §11) — taqdim etilgandan keyin nima bo'ldi?

Kuzatuv `SHARED` hodisasidan boshlanadi va to'rt savolni yuritadi:
aloqa → suhbat → ish taklifi → ish boshlash.

BESH QOIDA butun mantiqni belgilaydi:

1. **`last_answer is None` — "javob yo'q", `False` — "yo'q" javobi.**
   Ikkisi BOSHQA holat va alohida rejalashtiriladi (reja §11). Uchinchi
   holat `None` ni `False` deb talqin qilish bo'lardi — "talaba javob
   bermadi" ni "korxona aloqaga chiqmadi" deb yozib qo'yish.

2. **Bir martalik token.** Har savol yangi `question_token` bilan ketadi.
   Eski tugma bosilsa token mos kelmaydi va bosqich O'ZGARMAYDI (reja §11).

3. **Talabaning "ha" javobi nomzodlik holatini AVTOMATIK `STARTED` qilmaydi.**
   `STARTED` uchun korxona, lavozim va sana SHART (0007 CHECK, qaror AG) —
   talaba tugmasi ularni bera olmaydi. Shuning uchun "ishni boshladim"
   javobi XODIMGA VAZIFA yaratadi, holatni o'zgartirmaydi.
   Suhbat va taklif uchun esa holat `outcome_source="STUDENT"` bilan
   yoziladi — maydon aynan shu uchun bor.

4. **Terminal holatdan keyin savol YUBORILMAYDI.** Nomzodlik yopilsa
   (rad etildi / chiqib ketdi / bekor qilindi / ish boshlandi) qolgan
   vazifalar to'xtatiladi. Aks holda rad etilgan nomzoddan "ishni
   boshladingizmi?" deb so'rab turardi.

5. **Har xabarda korxona va lavozim.** Bir talabada bir necha jarayon
   bo'lishi mumkin va ular ARALASHMASLIGI kerak (reja §11) — token aynan
   bitta vazifani ko'rsatadi, matn esa qaysi korxona haqida ekanini aytadi.
"""
from __future__ import annotations

import logging
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core import audit
from app.core.config import settings
from app.core.permissions import Perm, has_perm
from app.models.application import Application
from app.models.enums import (
    CandidacyStatus,
    FollowUpStage,
    NotificationChannel,
)
from app.models.job import Job
from app.models.placement import FollowUpTask
from app.models.student import Student
from app.models.user import User
from app.services import outbox_service

logger = logging.getLogger("ttpu.followup")

# Savollar ketma-ketligi (reja §11).
ORDER: tuple[FollowUpStage, ...] = (
    FollowUpStage.CONTACT,
    FollowUpStage.INTERVIEW,
    FollowUpStage.OFFER,
    FollowUpStage.START,
)

# Kuzatuv bosqichi -> nomzodlik holati.
#
# ANIQ XARITALASH SHART: `FollowUpStage` va `CandidacyStatus` bir xil
# bosqichni IKKI XIL nom bilan ataydi (`OFFER` vs `OFFERED`, `START` vs
# `STARTED`), ya'ni `CandidacyStatus(task.stage.value)` `ValueError` beradi.
# `CONTACT` uchun juftlik UMUMAN yo'q — aloqa biznes bosqichi emas, tekshiruv.
STAGE_TO_STATUS: dict[FollowUpStage, CandidacyStatus | None] = {
    FollowUpStage.CONTACT: None,
    FollowUpStage.INTERVIEW: CandidacyStatus.INTERVIEW,
    FollowUpStage.OFFER: CandidacyStatus.OFFERED,
    # `START` ATAYLAB `None`: `STARTED` uchun korxona/lavozim/sana shart va
    # ularni talaba tugmasi bera olmaydi (qoida 3).
    FollowUpStage.START: None,
}

# Kuzatuv TO'XTAYDIGAN holatlar. `STARTED` ham shu yerda: maqsadga yetildi.
TERMINAL = frozenset(
    {
        CandidacyStatus.DECLINED,
        CandidacyStatus.REJECTED,
        CandidacyStatus.WITHDRAWN,
        CandidacyStatus.CANCELLED,
        CandidacyStatus.STARTED,
    }
)

_QUESTION_KEY = {
    FollowUpStage.CONTACT: "followup.ask_contact",
    FollowUpStage.INTERVIEW: "followup.ask_interview",
    FollowUpStage.OFFER: "followup.ask_offer",
    FollowUpStage.START: "followup.ask_start",
}


def _delay(attempt: int) -> timedelta:
    """`attempt`-urinish uchun kechikish. Oxirgisidan keyin ro'yxat tugaydi."""
    days = settings.followup_intervals
    idx = min(max(attempt, 0), len(days) - 1)
    return timedelta(days=days[idx])


def max_attempts() -> int:
    return len(settings.followup_intervals)


# ── Boshlash ──────────────────────────────────────────────────────────────

async def start_for_candidacy(
    db: AsyncSession, candidacy: Application, *, now: datetime | None = None
) -> FollowUpTask | None:
    """`SHARED` dan keyin birinchi vazifani yaratadi (reja §11).

    IDEMPOTENT: `uq_followup_candidacy_stage` tufayli bitta nomzodlik +
    bitta bosqich uchun bitta qator. Takroriy chaqiruv mavjudini qaytaradi —
    taqdim etish ikki marta chaqirilsa ikkita savol ketmaydi.
    """
    moment = now or datetime.now(UTC)
    existing = (
        await db.execute(
            select(FollowUpTask).where(
                FollowUpTask.candidacy_id == candidacy.id,
                FollowUpTask.stage == FollowUpStage.CONTACT,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing

    task = FollowUpTask(
        candidacy_id=candidacy.id,
        stage=FollowUpStage.CONTACT,
        next_send_at=moment + _delay(0),
    )
    db.add(task)
    await db.flush()
    await db.refresh(task, ["created_at", "updated_at", "attempt"])
    return task


async def stop_for_candidacy(
    db: AsyncSession, candidacy_id: uuid.UUID, *, reason: str
) -> int:
    """Nomzodlik yopilganda qolgan vazifalarni to'xtatadi (reja §11).

    Aks holda rad etilgan yoki chiqib ketgan nomzoddan "ishni
    boshladingizmi?" deb so'rab turardi.
    """
    rows = list(
        (
            await db.execute(
                select(FollowUpTask).where(
                    FollowUpTask.candidacy_id == candidacy_id,
                    FollowUpTask.stopped_at.is_(None),
                )
            )
        ).scalars()
    )
    now = datetime.now(UTC)
    for task in rows:
        task.stopped_at = now
        task.stop_reason = reason
        # Token ham o'chiriladi: to'xtatilgandan keyin eski tugma bosilsa
        # hech narsa topilmaydi.
        task.question_token = None
    if rows:
        await db.flush()
    return len(rows)


# ── Savol yuborish (worker) ───────────────────────────────────────────────

async def _context(db: AsyncSession, task: FollowUpTask) -> dict | None:
    """Xabar uchun kontekst: korxona, lavozim, qabul qiluvchi.

    Reja §11: "Har xabarda korxona va lavozim ko'rsatilsin; bir talabada bir
    nechta jarayon aralashmasin."
    """
    candidacy = await db.get(Application, task.candidacy_id)
    if candidacy is None:
        return None
    job = await db.get(Job, candidacy.job_id)
    student = await db.get(Student, candidacy.student_id)
    if job is None or student is None:
        return None
    user = await db.get(User, student.user_id)
    if user is None or not user.is_active:
        return None
    return {
        "candidacy": candidacy,
        "user": user,
        "company": job.company_name,
        "position": job.title,
    }


async def send_question(
    db: AsyncSession, task: FollowUpTask, *, now: datetime | None = None
) -> bool:
    """Bitta savolni navbatga qo'yadi. `False` — yuborilmadi (sabab logda)."""
    moment = now or datetime.now(UTC)
    ctx = await _context(db, task)
    if ctx is None:
        task.stopped_at = moment
        task.stop_reason = "kontekst topilmadi (nomzodlik/talaba/vakansiya)"
        await db.flush()
        return False

    candidacy: Application = ctx["candidacy"]
    if candidacy.candidacy_status in TERMINAL:
        # Qoida 4: terminal holatdan keyin savol YUBORILMAYDI.
        await stop_for_candidacy(
            db, candidacy.id,
            reason=f"nomzodlik yakunlangan: {candidacy.candidacy_status.value}",
        )
        return False

    # Yangi bir martalik token — eski tugma shu paytdan boshlab ISHLAMAYDI.
    task.question_token = secrets.token_urlsafe(24)
    task.question_sent_at = moment
    task.attempt += 1

    user: User = ctx["user"]
    channel = (
        NotificationChannel.TELEGRAM if user.telegram_id else NotificationChannel.EMAIL
    )
    await outbox_service.enqueue(
        db,
        channel=channel,
        recipient_user_id=user.id,
        template_key=_QUESTION_KEY[task.stage],
        # Har URINISH alohida xabar: `dedup_key` ga urinish raqami kiradi.
        # Aks holda ikkinchi urinish `ON CONFLICT DO NOTHING` bilan jimgina
        # tashlanardi va talaba eslatma olmasdi.
        dedup_key=f"followup:{task.id}:{task.attempt}",
        payload={"company": ctx["company"], "position": ctx["position"]},
        # Tugmalar FAQAT Telegramda ishlaydi; pochtada e'tiborsiz qoladi va
        # talaba javobni web'da beradi.
        buttons=[
            {"text_key": "followup.yes", "callback_data": f"fu:y:{task.question_token}"},
            {"text_key": "followup.no", "callback_data": f"fu:n:{task.question_token}"},
        ],
        language=user.language,
    )
    # Keyingi urinish vaqti — javob kelmasa shu paytda qayta so'raladi.
    task.next_send_at = moment + _delay(task.attempt)
    await db.flush()
    return True


async def due_tasks(
    db: AsyncSession, *, now: datetime | None = None, limit: int = 100
) -> list[FollowUpTask]:
    """Muddati kelgan vazifalar — `FOR UPDATE SKIP LOCKED` bilan.

    Ikki worker parallel ishlasa, ikkinchisi birinchi qulflagan vazifani
    O'TKAZIB YUBORADI va XUDDI SHU savolni ikkinchi marta yubormaydi
    (reja §11 qabul mezoni: parallel worker).
    """
    moment = now or datetime.now(UTC)
    return list(
        (
            await db.execute(
                select(FollowUpTask)
                .where(
                    FollowUpTask.stopped_at.is_(None),
                    FollowUpTask.flagged_for_staff.is_(False),
                    FollowUpTask.next_send_at.is_not(None),
                    FollowUpTask.next_send_at <= moment,
                )
                .order_by(FollowUpTask.next_send_at)
                .limit(limit)
                .with_for_update(skip_locked=True)
            )
        ).scalars()
    )


async def flag_for_staff(
    db: AsyncSession, task: FollowUpTask, *, reason: str, now: datetime | None = None
) -> None:
    """Limitdan keyin xodimga vazifa: mas'ul + `due_at` + SABAB (reja §11).

    Mas'ul — ro'yxat egasi bo'lmagani uchun vakansiya egasidan olinadi;
    topilmasa `None` qoladi va navbatda "egasiz" bo'lib KO'RINADI (jimgina
    yo'qolib ketmaydi).
    """
    moment = now or datetime.now(UTC)
    candidacy = await db.get(Application, task.candidacy_id)
    owner_id = None
    if candidacy is not None:
        job = await db.get(Job, candidacy.job_id)
        if job is not None:
            owner_id = job.owner_id or job.created_by
    if owner_id is not None:
        # Hisobi o'chgan yoki navbatni ko'ra olmaydigan egaga vazifa berilmaydi:
        # u hech kimga ko'rinmasdi. Egasiz bo'lsa rahbarlarga eskalatsiya qiladi.
        owner = await db.get(User, owner_id)
        if owner is None or not owner.is_active or not has_perm(owner.role, Perm.REQUEST_REVIEW):
            owner_id = None

    task.flagged_for_staff = True
    task.assigned_to = owner_id
    task.due_at = moment + timedelta(days=settings.FOLLOWUP_STAFF_DUE_DAYS)
    task.flag_reason = reason
    # Vazifa QAYTA belgilansa (yangi bosqich, yangi sabab) yangi
    # eskalatsiya kerak — aks holda bir marta xabar ketgan vazifa
    # keyin hech qachon eslatma bermasdi.
    task.escalated_at = None
    # Token bekor qilinadi: xodim qo'lga olgandan keyin eski tugma
    # bosqichni o'zgartirmasligi kerak.
    task.question_token = None
    task.next_send_at = None
    await db.flush()


# ── Javob ─────────────────────────────────────────────────────────────────

async def answer(
    db: AsyncSession,
    *,
    token: str,
    yes: bool,
    student: Student,
    user: User,
    channel: str,
    now: datetime | None = None,
) -> FollowUpTask:
    """Talabaning javobi. Uch tekshiruv (reja §11):

      1. token MAVJUD (bir martalik — ishlatilgach o'chiriladi);
      2. vazifa SHU talabaga tegishli (egalik);
      3. vazifa to'xtatilmagan va xodimga o'tkazilmagan (joriy savol).

    Eski tugma bosilsa token topilmaydi -> 404 va bosqich O'ZGARMAYDI.
    """
    moment = now or datetime.now(UTC)
    task = (
        await db.execute(
            select(FollowUpTask)
            .options(selectinload(FollowUpTask.candidacy))
            .where(FollowUpTask.question_token == token)
        )
    ).scalar_one_or_none()
    # Eski/ishlatilgan token va mavjud bo'lmagan token — BIR XIL javob.
    if task is None or task.stopped_at is not None or task.flagged_for_staff:
        raise HTTPException(status_code=404, detail="Savol topilmadi yoki eskirgan")
    if task.candidacy is None or task.candidacy.student_id != student.id:
        raise HTTPException(status_code=404, detail="Savol topilmadi yoki eskirgan")

    task.last_answer = yes
    task.last_answered_at = moment
    # Bir martalik: token ISHLATILDI, qayta bosilsa topilmaydi.
    task.question_token = None

    if yes:
        await _on_yes(db, task, actor=user, channel=channel, now=moment)
    else:
        # "Yo'q" — bu javob, javobsizlik EMAS. Keyingi urinish
        # rejalashtiriladi; urinishlar tugagach xodimga o'tadi.
        if task.attempt >= max_attempts():
            await flag_for_staff(
                db, task,
                reason=f"{task.stage.value}: talaba {task.attempt} marta "
                       "«yo'q» javob berdi — qo'lda tekshirish kerak",
                now=moment,
            )
        else:
            task.next_send_at = moment + _delay(task.attempt)
    await db.flush()
    return task


async def _on_yes(
    db: AsyncSession, task: FollowUpTask, *, actor: User, channel: str, now: datetime
) -> None:
    """«Ha» javobi: nomzodlik holatini yozadi va keyingi savolga o'tadi.

    AKTOR — TALABANING O'ZI, tizim emas: javobni u bergan. Shuning uchun
    `outcome_recorded_by` talabaning `user_id` si bo'ladi va
    `outcome_source="STUDENT"` manbani aniq ko'rsatadi — ikkisi birga
    "xodim tasdiqlamadi, talaba aytdi" degan ma'noni beradi.
    """
    from app.services import candidacy_service

    candidacy = task.candidacy
    target = STAGE_TO_STATUS[task.stage]

    # Faqat OLDINGA: OFFERED nomzodlik INTERVIEW savoliga "ha" desa holat
    # orqaga qaytmaydi (ilgari avtomatik sabab bilan INTERVIEW ga yozilardi).
    if target is not None and candidacy_service.is_forward(candidacy.candidacy_status, target):
        # Manba — TALABA: u o'zi aytdi, xodim tasdiqlamadi (reja §9).
        # Bosqich o'tkazib yuborilgan bo'lsa sabab MAJBURIY — avtomatik
        # beriladi, aks holda `record_outcome` 422 qaytarardi.
        skipped = candidacy_service.is_skip(candidacy.candidacy_status, target)
        await candidacy_service.record_outcome(
            db,
            actor,
            candidacy,
            new_status=target,
            reason=(
                f"Talaba kuzatuv savolida tasdiqladi ({task.stage.value})"
                if skipped
                else None
            ),
            outcome_source="STUDENT",
        )

    if task.stage is FollowUpStage.START:
        # Qoida 3: «ishni boshladim» holatni O'ZGARTIRMAYDI — `STARTED` uchun
        # korxona, lavozim va sana shart (0007 CHECK). Xodim qayd etadi.
        await flag_for_staff(
            db, task,
            reason="Talaba ishni boshlaganini aytdi — korxona, lavozim va "
                   "sanani qayd etish kerak (STARTED)",
            now=now,
        )
        return

    # Keyingi bosqich
    idx = ORDER.index(task.stage)
    if idx + 1 >= len(ORDER):
        task.next_send_at = None
        return
    nxt = ORDER[idx + 1]
    existing = (
        await db.execute(
            select(FollowUpTask).where(
                FollowUpTask.candidacy_id == task.candidacy_id,
                FollowUpTask.stage == nxt,
            )
        )
    ).scalar_one_or_none()
    if existing is None:
        db.add(
            FollowUpTask(
                candidacy_id=task.candidacy_id,
                stage=nxt,
                next_send_at=now + _delay(0),
            )
        )
    task.next_send_at = None


# ── Xodim navbati ─────────────────────────────────────────────────────────

async def staff_queue(
    db: AsyncSession,
    *,
    assigned_to: uuid.UUID | None = None,
    overdue_only: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> list[FollowUpTask]:
    q = (
        select(FollowUpTask)
        .options(selectinload(FollowUpTask.candidacy))
        .where(
            FollowUpTask.flagged_for_staff.is_(True),
            FollowUpTask.stopped_at.is_(None),
        )
    )
    if assigned_to is not None:
        q = q.where(FollowUpTask.assigned_to == assigned_to)
    if overdue_only:
        q = q.where(FollowUpTask.due_at.is_not(None), FollowUpTask.due_at < datetime.now(UTC))
    q = q.order_by(FollowUpTask.due_at.nulls_last()).limit(limit).offset(offset)
    return list((await db.execute(q)).scalars())


async def resolve_staff_task(
    db: AsyncSession, task: FollowUpTask, officer: User, *, note: str, ip: str | None = None
) -> FollowUpTask:
    """Xodim vazifani yopadi. Sabab MAJBURIY."""
    if not note.strip():
        raise HTTPException(status_code=422, detail="Izoh majburiy")
    task.stopped_at = datetime.now(UTC)
    task.stop_reason = f"xodim yopdi: {note.strip()}"
    await db.flush()
    audit.record(
        db, action="followup.resolve", actor=officer, target_type="followup_task",
        target_id=task.id, meta={"stage": task.stage.value}, ip=ip,
    )
    return task
