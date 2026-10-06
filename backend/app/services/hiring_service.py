"""Korxona bilan ishga olish jarayoni: korxona fikri va suhbatlar (reja 4-bosqich).

Qabul mezoni: "korxona fikri koordinatorga qaytadi; nomzodning suhbatdan
yakuniy natijagacha tarixi saqlanadi".

MAS'UL XODIM — vakansiya egasi (`jobs.owner_id`, bo'lmasa yaratgan xodim).
Fikr xabari, suhbat eslatmasi va ish joyidagi bloklar bir xil qoidaga
tayanadi: aks holda fikr bir xodimga, eslatma boshqasiga ketardi.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core import audit
from app.core.i18n import t
from app.models.application import Application, EmployerFeedback, Interview
from app.models.enums import CandidacyStatus as CS
from app.models.enums import NotificationChannel
from app.models.job import Job
from app.models.user import User
from app.schemas.hiring import FeedbackIn, InterviewIn, InterviewUpdate
from app.services import candidacy_service, candidate_list_service, outbox_service

_TZ = ZoneInfo("Asia/Tashkent")
# Suhbat faqat korxonaga TAQDIM ETILGAN nomzod bilan bo'ladi.
_INTERVIEW_STAGES = frozenset({CS.SHARED, CS.INTERVIEW, CS.OFFERED})
# Eslatma shuncha oldin ketadi.
REMINDER_AHEAD = timedelta(hours=24)


def local_time(dt: datetime) -> str:
    """Xabardagi vaqt — markaz vaqti bo'yicha (server UTC'da)."""
    return dt.astimezone(_TZ).strftime("%d.%m.%Y %H:%M")


def responsible_id(job: Job) -> uuid.UUID | None:
    return job.owner_id or job.created_by


async def _notify_staff(db: AsyncSession, user_id, *, template_key, dedup_key, payload) -> None:
    user = await db.get(User, user_id) if user_id else None
    if user is None:
        return
    await outbox_service.enqueue(
        db,
        channel=NotificationChannel.TELEGRAM if user.telegram_id else NotificationChannel.EMAIL,
        recipient_user_id=user.id,
        template_key=template_key,
        dedup_key=dedup_key,
        payload=payload,
        language=user.language,
    )


# ── Korxona fikri ──────────────────────────────────────────────────────────

async def add_feedback(
    db: AsyncSession, link, member, payload: FeedbackIn
) -> EmployerFeedback:
    """Korxona fikri. Nomzodlik HOLATI O'ZGARMAYDI — koordinatorga ish bo'lib qaytadi."""
    candidacy = member.candidacy
    fb = EmployerFeedback(
        application_id=candidacy.id,
        access_link_id=link.id,
        decision=payload.decision,
        reason_code=payload.reason_code,
        comment=(payload.comment or "").strip() or None,
        proposed_times=(payload.proposed_times or "").strip() or None,
    )
    db.add(fb)
    await db.flush()
    job = await db.get(Job, candidacy.job_id)
    if job is not None:
        await _notify_staff(
            db, responsible_id(job),
            template_key="notify.employer_feedback",
            dedup_key=f"feedback:{fb.id}",
            payload={
                "company": link.candidate_list.company.name,
                "decision": f"@feedback.decision.{fb.decision}",
            },
        )
    return fb


async def handle_feedback(db: AsyncSession, officer: User, feedback_id) -> EmployerFeedback:
    """Koordinator fikrni ko'rib chiqdi (ish joyidan tushadi). Takror — zararsiz."""
    fb = await db.get(EmployerFeedback, feedback_id)
    if fb is None:
        raise HTTPException(status_code=404, detail="Fikr topilmadi")
    if fb.handled_at is None:
        fb.handled_at = datetime.now(UTC)
        fb.handled_by = officer.id
        audit.record(
            db, action="employer_feedback.handle", actor=officer,
            target_type="application", target_id=fb.application_id,
            meta={"feedback_id": str(fb.id)},
        )
        await db.flush()
    return fb


async def latest_feedback(db: AsyncSession, app_ids: list[uuid.UUID]) -> dict:
    """{application_id: [fikrlar, eng yangisi birinchi]}."""
    out: dict[uuid.UUID, list[EmployerFeedback]] = {}
    if not app_ids:
        return out
    for fb in (
        await db.execute(
            select(EmployerFeedback)
            .where(EmployerFeedback.application_id.in_(app_ids))
            .order_by(EmployerFeedback.created_at.desc())
        )
    ).scalars():
        out.setdefault(fb.application_id, []).append(fb)
    return out


# ── Suhbatlar ──────────────────────────────────────────────────────────────

async def _candidacy(db: AsyncSession, application_id) -> Application:
    app = (
        await db.execute(
            select(Application)
            .options(selectinload(Application.job), selectinload(Application.student))
            .where(Application.id == application_id)
        )
    ).scalar_one_or_none()
    if app is None:
        raise HTTPException(status_code=404, detail="Nomzodlik topilmadi")
    return app


async def _notify_student_about(db: AsyncSession, app: Application, iv: Interview, key: str) -> None:
    await candidate_list_service._notify_student(
        db, app.student_id,
        template_key=key,
        # Vaqt DEDUP kalitida: vaqt o'zgarsa yangi xabar ketadi, bir xil vaqt
        # ikki marta saqlansa — ketmaydi.
        dedup_key=f"{key}:{iv.id}:{iv.scheduled_at.isoformat()}",
        payload={
            "company": app.job.company_name,
            "when": local_time(iv.scheduled_at),
            "where": iv.location or f"@interview.format.{iv.format}",
        },
    )


async def schedule(
    db: AsyncSession, officer: User, application_id, payload: InterviewIn, *, ip: str | None
) -> Interview:
    app = await _candidacy(db, application_id)
    if app.candidacy_status not in _INTERVIEW_STAGES:
        raise HTTPException(
            status_code=409,
            detail="Suhbat faqat korxonaga taqdim etilgan nomzod bilan rejalashtiriladi",
        )
    iv = Interview(
        application_id=app.id, scheduled_at=payload.scheduled_at, format=payload.format,
        location=(payload.location or "").strip() or None,
        notes=(payload.notes or "").strip() or None, created_by=officer.id,
    )
    db.add(iv)
    await db.flush()
    await _notify_student_about(db, app, iv, "notify.interview_scheduled")
    audit.record(
        db, action="interview.schedule", actor=officer, target_type="application",
        target_id=app.id, meta={"interview_id": str(iv.id), "at": iv.scheduled_at.isoformat()},
        ip=ip,
    )
    await db.flush()
    await db.refresh(iv, ["created_at", "updated_at"])
    return iv


async def update(
    db: AsyncSession, officer: User, interview_id, payload: InterviewUpdate, *, ip: str | None
) -> Interview:
    """Vaqtni o'zgartirish, bekor qilish yoki natija (bo'ldi / kelmadi).

    "Bo'ldi" deb belgilansa va nomzodlik hali `SHARED` bo'lsa — u `INTERVIEW`
    ga o'tadi (odatdagi keyingi bosqich, `candidacy_service` qoidalari bilan).
    Bu avtomatik, chunki "suhbat bo'ldi" aynan shu holatning ta'rifi — ikki
    joyda alohida qayd etish ularni ajralib ketishiga olib kelardi.
    """
    iv = await db.get(Interview, interview_id)
    if iv is None:
        raise HTTPException(status_code=404, detail="Suhbat topilmadi")
    if iv.status != "SCHEDULED":
        raise HTTPException(status_code=409, detail="Suhbat yakunlangan — o'zgartirilmaydi")
    app = await _candidacy(db, iv.application_id)
    data = payload.model_dump(exclude_unset=True)
    moved = "scheduled_at" in data and data["scheduled_at"] != iv.scheduled_at
    for field in ("scheduled_at", "format", "location", "notes", "result_note"):
        if field in data:
            setattr(iv, field, data[field])
    new_status = data.get("status")
    # Natija bilan BIRGA ko'chirish — haqiqiy vaqtni yozish, yangi uchrashuv
    # emas: talabaga "suhbat belgilandi" xabari (o'tgan vaqt haqida) ketmaydi.
    if moved and not new_status:
        iv.reminded_at = None    # yangi vaqt — yangi eslatma
        await _notify_student_about(db, app, iv, "notify.interview_scheduled")
    # "Bo'ldi" / "Kelmadi" — FAKT, u faqat o'tgan vaqt haqida bo'ladi. Ilgari
    # ertangi suhbatni bugun "bo'ldi" deb belgilash mumkin edi va nomzodlik
    # "Suhbat bo'ldi" bosqichiga o'tib, voronkani buzardi (E2E, 2026-09-30).
    # Suhbat erta o'tgan bo'lsa — avval haqiqiy vaqtga ko'chiriladi (xuddi shu
    # so'rovda ham mumkin), shunda tarixdagi vaqt ham to'g'ri qoladi.
    if new_status in ("DONE", "NO_SHOW") and iv.scheduled_at > datetime.now(UTC):
        raise HTTPException(status_code=422, detail=t("interview.not_happened_yet"))
    if new_status:
        iv.status = new_status
        if new_status == "CANCELLED":
            await _notify_student_about(db, app, iv, "notify.interview_cancelled")
        if new_status == "DONE" and app.candidacy_status is CS.SHARED:
            await candidacy_service.record_outcome(
                db, officer, app, new_status=CS.INTERVIEW, ip=ip,
                reason=None, outcome_source="STAFF",
            )
    audit.record(
        db, action="interview.update", actor=officer, target_type="application",
        target_id=app.id, meta={"interview_id": str(iv.id), "fields": sorted(data)}, ip=ip,
    )
    await db.flush()
    await db.refresh(iv, ["updated_at"])
    return iv


async def interviews_for(db: AsyncSession, app_ids: list[uuid.UUID]) -> dict:
    out: dict[uuid.UUID, list[Interview]] = {}
    if not app_ids:
        return out
    for iv in (
        await db.execute(
            select(Interview)
            .where(Interview.application_id.in_(app_ids))
            .order_by(Interview.scheduled_at.asc())
        )
    ).scalars():
        out.setdefault(iv.application_id, []).append(iv)
    return out


async def remind_upcoming(db: AsyncSession, now: datetime, *, limit: int = 20) -> int:
    """Kelgusi 24 soatdagi suhbatlar uchun eslatma — talabaga va mas'ul xodimga.

    `reminded_at` — yagona manba: outbox navbat, arxiv emas (0014 dagi kabi).
    O'tib ketgan suhbat eslatilmaydi (masalan worker o'chiq bo'lgan bo'lsa).
    """
    rows = list(
        (
            await db.execute(
                select(Interview)
                .where(
                    Interview.status == "SCHEDULED",
                    Interview.reminded_at.is_(None),
                    Interview.scheduled_at > now,
                    Interview.scheduled_at <= now + REMINDER_AHEAD,
                )
                .order_by(Interview.scheduled_at)
                .limit(limit)
                .with_for_update(skip_locked=True)
            )
        ).scalars()
    )
    for iv in rows:
        app = await _candidacy(db, iv.application_id)
        await _notify_student_about(db, app, iv, "notify.interview_reminder")
        await _notify_staff(
            db, responsible_id(app.job),
            template_key="notify.interview_reminder_staff",
            dedup_key=f"interview_staff:{iv.id}:{iv.scheduled_at.isoformat()}",
            payload={
                "student": f"{app.student.first_name} {app.student.last_name}",
                "company": app.job.company_name,
                "when": local_time(iv.scheduled_at),
            },
        )
        iv.reminded_at = now
    return len(rows)


# ── Ish joyi bloklari ──────────────────────────────────────────────────────

async def workbench_feedback(db: AsyncSession, officer_id, limit: int) -> dict:
    """Ko'rilmagan korxona fikrlari — mas'ul xodimniki."""
    from app.services.workbench_service import count_all

    responsible = func.coalesce(Job.owner_id, Job.created_by)
    base = (
        select(EmployerFeedback, Application, Job)
        .join(Application, Application.id == EmployerFeedback.application_id)
        .join(Job, Job.id == Application.job_id)
        .where(EmployerFeedback.handled_at.is_(None), responsible == officer_id)
    )
    rows = (
        await db.execute(
            base.options(selectinload(Application.student))
            .order_by(EmployerFeedback.created_at.asc())
            .limit(limit)
        )
    ).all()
    return {
        # To'liq son — ro'yxat `limit` bilan kesiladi, son esa kesilmaydi.
        "jami": await count_all(db, base.with_only_columns(EmployerFeedback.id)),
        "elementlar": [
            {
                "id": str(fb.id),
                "nomzodlik_id": str(app.id),
                "talaba_id": str(app.student_id),
                "talaba": f"{app.student.first_name} {app.student.last_name}",
                "vakansiya": job.title,
                "korxona": job.company_name,
                "qaror": fb.decision,
                "izoh": fb.comment,
                "qadam": "HANDLE_FEEDBACK",
            }
            for fb, app, job in rows
        ],
    }


async def workbench_interviews(db: AsyncSession, officer_id, now: datetime, limit: int) -> dict:
    """Kelgusi 7 kundagi va natijasi yozilmagan O'TGAN suhbatlar — mas'ul xodimniki.

    Pastki chegara YO'Q: ilgari `now - 12 soat` edi va natijasi yozilmagan
    suhbat 12 soatdan keyin ish joyidan ham, kechikkanlar sonidan ham jimgina
    yo'qolardi. `SCHEDULED` qolgan o'tgan suhbat — yopilmagan ish.
    """
    from app.services.workbench_service import count_all

    responsible = func.coalesce(Job.owner_id, Job.created_by)
    base = (
        select(Interview, Application, Job)
        .join(Application, Application.id == Interview.application_id)
        .join(Job, Job.id == Application.job_id)
        .where(
            Interview.status == "SCHEDULED",
            Interview.scheduled_at <= now + timedelta(days=7),
            responsible == officer_id,
        )
    )
    rows = (
        await db.execute(
            base.options(selectinload(Application.student))
            .order_by(Interview.scheduled_at.asc())
            .limit(limit)
        )
    ).all()
    ids = base.with_only_columns(Interview.id)
    return {
        "jami": await count_all(db, ids),
        # Natijasi yozilmagan O'TGAN suhbatlar — ish joyi sonida ular "ish".
        "kechikkan": await count_all(db, ids.where(Interview.scheduled_at < now)),
        "elementlar": [
            {
                "id": str(iv.id),
                "nomzodlik_id": str(app.id),
                "talaba_id": str(app.student_id),
                "talaba": f"{app.student.first_name} {app.student.last_name}",
                "vakansiya": job.title,
                "korxona": job.company_name,
                "muddat": iv.scheduled_at.isoformat(),
                # O'tib ketgan, lekin natijasi yozilmagan suhbat — koordinator
                # uni "bo'ldi" yoki "kelmadi" deb yopishi kerak.
                "kechikkan": iv.scheduled_at < now,
                "qadam": "RECORD_INTERVIEW" if iv.scheduled_at < now else "PREPARE_INTERVIEW",
            }
            for iv, app, job in rows
        ],
    }
