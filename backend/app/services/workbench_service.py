"""Koordinator ish joyi — "bugungi ish" BITTA ekranda (reja 2-bosqich).

MUAMMO: koordinator o'z ishini TO'RT-BESH sahifadan yig'ib olardi —
arizalar navbati, kuzatuv vazifalari, hujjat tekshiruvi, nomzodlar
ro'yxati. Har biri o'z filtri bilan, va "bugun nima qilishim kerak?"
degan savolga hech biri javob bermasdi.

Bu yerdagi har blok bitta savolga javob beradi:

    1. Menga biriktirilgan ish bormi va qaysi biri KECHIKKAN?
    2. Egasiz navbatda nechta ariza kutmoqda?
    3. Qaysi kuzatuv vazifalari xodimga o'tgan?
    4. Nechta hujjat tekshiruv kutmoqda?
    5. Qaysi nomzoddan KORXONA javobi kelmayapti?
    6. Korxonalar bilan kelishilgan qaysi qadamning muddati keldi?
    7. Korxonadan qaysi nomzod bo'yicha FIKR keldi (4-bosqich)?
    8. Yaqin kunlarda qaysi suhbatlar bor, qaysi birining natijasi yozilmagan?

Har element uchun `keyingi_qadam` maydoni bor — reja qabul mezoni
"har nomzod va vakansiyaning keyingi qadami aniq" deb talab qiladi.
Ro'yxatlar QISQA (eng kechikkan N ta): bu ish joyi, arxiv emas.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import Select, String, exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.application import Application
from app.models.company import Company, CompanyInteraction, EmployerAccessLog
from app.models.document import StudentDocument
from app.models.enums import (
    AccessAction,
    CandidacyStatus,
    DocStatus,
    RequestStatus,
)
from app.models.event import StatusEvent
from app.models.job import Job
from app.models.placement import EmploymentRequest, FollowUpTask
from app.models.student import Student
from app.models.user import User

# Ro'yxatda nechta element ko'rsatiladi. Ish joyi — "bugun nima qilay"
# degan savolga javob, to'liq arxiv emas: uzun ro'yxat qarorni
# osonlashtirmaydi, qiyinlashtiradi.
_LIMIT = 10

# Korxonaga taqdim etilgandan keyin shuncha kun javob bo'lmasa —
# koordinator ARALASHISHI kerak. Reja maqsadi: yuborilgan nomzodlarning
# kamida 80% ida korxona fikri qayd etilgan bo'lsin.
_EMPLOYER_SILENCE_DAYS = 7


# Keyingi qadam muddati SANA (vaqtsiz) — "bugun" markaz vaqti bo'yicha.
# UTC bo'yicha olinsa, Toshkentda 00:00–05:00 orasida kechagi sana chiqardi.
_TZ = ZoneInfo("Asia/Tashkent")


def _overdue(now: datetime):
    return (EmploymentRequest.due_at.is_not(None)) & (EmploymentRequest.due_at < now)


async def _my_requests(db: AsyncSession, officer_id: uuid.UUID, now: datetime) -> dict:
    """Menga biriktirilgan OCHIQ arizalar — eng kechikkanlari birinchi."""
    q: Select = (
        select(EmploymentRequest)
        .options(selectinload(EmploymentRequest.student).selectinload(Student.program))
        .where(
            EmploymentRequest.assigned_to == officer_id,
            EmploymentRequest.status.notin_(
                [RequestStatus.CLOSED, RequestStatus.DRAFT]
            ),
        )
        # Muddati borlar OLDIN, eng erta muddat tepada. Muddatsizlari
        # oxirida — ular ham ko'rinadi, lekin shoshilinch emas.
        .order_by(EmploymentRequest.due_at.asc().nulls_last())
        .limit(_LIMIT)
    )
    rows = list((await db.execute(q)).scalars())
    total = (
        await db.execute(
            select(func.count())
            .select_from(EmploymentRequest)
            .where(
                EmploymentRequest.assigned_to == officer_id,
                EmploymentRequest.status.notin_(
                    [RequestStatus.CLOSED, RequestStatus.DRAFT]
                ),
            )
        )
    ).scalar_one()
    return {
        "jami": total,
        "kechikkan": sum(1 for r in rows if r.due_at is not None and r.due_at < now),
        "elementlar": [
            {
                "id": str(r.id),
                "talaba": (
                    f"{r.student.first_name} {r.student.last_name}" if r.student else None
                ),
                "tur": r.type.value,
                "holat": r.status.value,
                "muddat": r.due_at.isoformat() if r.due_at else None,
                "kechikkan": bool(r.due_at and r.due_at < now),
                # Holat -> xodim nima qilishi kerak. Talabaga emas,
                # KOORDINATORGA yo'naltirilgan matn.
                "keyingi_qadam": {
                    RequestStatus.SUBMITTED: "ko'rib chiqishni boshlang",
                    RequestStatus.IN_REVIEW: "javob yozing yoki navbatga oling",
                    RequestStatus.NEEDS_INFO: "talaba javobini kuting",
                    RequestStatus.ELIGIBLE_POOL: "mos vakansiya toping",
                }.get(r.status, "ko'rib chiqing"),
            }
            for r in rows
        ],
    }


async def _unassigned(db: AsyncSession) -> dict:
    """Egasiz navbat — hech kim olmagan arizalar."""
    n = (
        await db.execute(
            select(func.count())
            .select_from(EmploymentRequest)
            .where(
                EmploymentRequest.assigned_to.is_(None),
                EmploymentRequest.status.notin_(
                    [RequestStatus.CLOSED, RequestStatus.DRAFT]
                ),
            )
        )
    ).scalar_one()
    return {
        "jami": n,
        "keyingi_qadam": "o'zingizga oling" if n else "navbat bo'sh",
    }


async def _followups(db: AsyncSession, officer_id: uuid.UUID) -> dict:
    """Xodimga O'TGAN kuzatuv vazifalari (urinishlar tugagan)."""
    base = select(FollowUpTask).where(
        FollowUpTask.flagged_for_staff.is_(True),
        FollowUpTask.stopped_at.is_(None),
    )
    mine = base.where(FollowUpTask.assigned_to == officer_id)
    rows = list(
        (await db.execute(mine.order_by(FollowUpTask.due_at.asc()).limit(_LIMIT))).scalars()
    )
    total = (
        await db.execute(
            select(func.count()).select_from(
                base.with_only_columns(FollowUpTask.id).subquery()
            )
        )
    ).scalar_one()
    return {
        "jami": total,
        "menikilar": len(rows),
        "elementlar": [
            {
                "id": str(t.id),
                "bosqich": t.stage.value,
                "muddat": t.due_at.isoformat() if t.due_at else None,
                "keyingi_qadam": "talaba bilan bog'laning va natijani qayd eting",
            }
            for t in rows
        ],
    }


async def _documents(db: AsyncSession) -> dict:
    """Qo'lda tekshiruv kutayotgan hujjatlar."""
    n = (
        await db.execute(
            select(func.count())
            .select_from(StudentDocument)
            .where(StudentDocument.status == DocStatus.NEEDS_REVIEW)
        )
    ).scalar_one()
    return {
        "jami": n,
        "keyingi_qadam": "hujjatni ko'rib chiqing" if n else "navbat bo'sh",
    }


async def _awaiting_employer(db: AsyncSession, now: datetime) -> dict:
    """Korxonaga taqdim etilgan, lekin JAVOB KELMAGAN nomzodlar.

    "Javob" — bosqich o'zgarishi yoki korxonaning "qiziqish" bosishi;
    `pilot_report` dagi bilan BIR XIL ta'rif, aks holda ish joyidagi
    son hisobotdagi son bilan mos kelmasdi.
    """
    cutoff = now - timedelta(days=_EMPLOYER_SILENCE_DAYS)
    moved = exists(
        select(StatusEvent.id).where(
            StatusEvent.entity_type == "application",
            StatusEvent.entity_id == Application.id,
            StatusEvent.new_status.in_(
                [
                    CandidacyStatus.INTERVIEW.value,
                    CandidacyStatus.OFFERED.value,
                    CandidacyStatus.STARTED.value,
                    CandidacyStatus.REJECTED.value,
                    CandidacyStatus.WITHDRAWN.value,
                ]
            ),
        )
    )
    interest = exists(
        select(EmployerAccessLog.id).where(
            EmployerAccessLog.action == AccessAction.INTEREST,
            EmployerAccessLog.target_id == func.cast(Application.student_id, String),
        )
    )
    # Korxonaning tuzilgan fikri (4-bosqich) ham javob — pilot hisobotidagi
    # ta'rif bilan BIR XIL (`report_service._employer_feedback`).
    from app.models.application import EmployerFeedback

    feedback = exists(
        select(EmployerFeedback.id).where(EmployerFeedback.application_id == Application.id)
    )
    q = (
        select(Application)
        .options(
            selectinload(Application.student),
            selectinload(Application.job).selectinload(Job.company),
        )
        .where(
            Application.candidacy_status == CandidacyStatus.SHARED,
            Application.shared_at.is_not(None),
            Application.shared_at < cutoff,
            ~moved,
            ~interest,
            ~feedback,
        )
        .order_by(Application.shared_at.asc())
        .limit(_LIMIT)
    )
    rows = list((await db.execute(q)).scalars())
    return {
        "kunlar": _EMPLOYER_SILENCE_DAYS,
        "jami": len(rows),
        "elementlar": [
            {
                "id": str(a.id),
                "talaba": (
                    f"{a.student.first_name} {a.student.last_name}" if a.student else None
                ),
                "vakansiya": a.job.title if a.job else None,
                "korxona": a.job.company_name if a.job else None,
                "taqdim_etilgan": a.shared_at.isoformat() if a.shared_at else None,
                "keyingi_qadam": "korxonadan fikr so'rang",
            }
            for a in rows
        ],
    }


async def _company_steps(db: AsyncSession, officer_id: uuid.UUID, now: datetime) -> dict:
    """Korxona bilan kelishilgan, muddati BUGUN yoki O'TGAN ochiq qadamlar.

    Egasi — korxonaning mas'ul xodimi; mas'ul belgilanmagan bo'lsa qaydni
    yozgan xodim. Busiz mas'ulsiz korxonadagi qadam hech kimning ish
    joyida chiqmasdi.
    """
    today = now.astimezone(_TZ).date()
    responsible = func.coalesce(Company.owner_id, CompanyInteraction.created_by)
    rows = (
        await db.execute(
            select(CompanyInteraction, Company.name)
            .join(Company, Company.id == CompanyInteraction.company_id)
            .where(
                CompanyInteraction.next_step_due.is_not(None),
                CompanyInteraction.next_step_done_at.is_(None),
                CompanyInteraction.next_step_due <= today,
                responsible == officer_id,
            )
            .order_by(CompanyInteraction.next_step_due.asc())
            .limit(_LIMIT)
        )
    ).all()
    return {
        "jami": len(rows),
        "kechikkan": sum(1 for i, _ in rows if i.next_step_due < today),
        "elementlar": [
            {
                "id": str(i.id),
                "korxona_id": str(i.company_id),
                "korxona": name,
                "muddat": i.next_step_due.isoformat(),
                "kechikkan": i.next_step_due < today,
                "keyingi_qadam": i.next_step,
            }
            for i, name in rows
        ],
    }


async def workbench(db: AsyncSession, officer_id: uuid.UUID) -> dict:
    """Koordinatorning bugungi ishi — bitta javobda."""
    now = datetime.now(UTC)
    my_requests = await _my_requests(db, officer_id, now)
    unassigned = await _unassigned(db)
    followups = await _followups(db, officer_id)
    documents = await _documents(db)
    awaiting = await _awaiting_employer(db, now)
    company_steps = await _company_steps(db, officer_id, now)
    # Lokal import: `hiring_service` nomzodlik servisiga tayanadi.
    from app.services import hiring_service

    feedback = await hiring_service.workbench_feedback(db, officer_id, _LIMIT)
    interviews = await hiring_service.workbench_interviews(db, officer_id, now, _LIMIT)
    return {
        "vaqt": now.isoformat(),
        "arizalarim": my_requests,
        "egasiz_navbat": unassigned,
        "kuzatuv": followups,
        "hujjatlar": documents,
        "korxona_javobi_kutilmoqda": awaiting,
        "korxona_qadamlari": company_steps,
        "korxona_fikri": feedback,
        "suhbatlar": interviews,
        # Panelning YAGONA soni: nol bo'lmasa bugun ish bor.
        "e_tibor": (
            my_requests["kechikkan"]
            + unassigned["jami"]
            + followups["menikilar"]
            + documents["jami"]
            + awaiting["jami"]
            + company_steps["jami"]
            + feedback["jami"]
            # Kelgusi suhbat — ma'lumot; natijasi yozilmagan O'TGAN suhbat — ish.
            + sum(1 for e in interviews["elementlar"] if e["kechikkan"])
        ),
    }


# ── Ommaviy amallar (reja 2-bosqich) ────────────────────────────────────
#
# NEGA OMMAVIY: koordinatorning ishi partiyalar bilan keladi — kunning
# boshida navbatda o'nlab ariza turadi va ularning ko'pi bir xil amalni
# talab qiladi ("hammasini o'zimga olaman", "shu haftaga muddat qo'yaman").
# Har birini alohida ochish ishning O'ZIDAN ko'proq vaqt olardi.
#
# HAR ELEMENT ALOHIDA: bitta yopilgan ariza butun partiyani bekor
# qilmaydi. Koordinator QAYSI biri o'tmaganini va NEGA o'tmaganini
# ko'radi — "20 tadan 19 tasi bajarildi" degan javob "xato" dan ancha
# foydali.

# Ommaviy amalda nechta element. Cheklov TASODIFAN butun jadvalga amal
# qo'llashdan himoya qiladi (mijoz xatosi yoki noto'g'ri filtr).
BULK_LIMIT = 100


async def bulk_requests(
    db: AsyncSession,
    *,
    officer: User,
    ids: list[uuid.UUID],
    action: str,
    assigned_to: uuid.UUID | None = None,
    due_at: datetime | None = None,
) -> dict:
    """Bir necha arizaga bitta amal. Natija HAR ELEMENT bo'yicha.

    Amallar:
      `claim`  — o'ziga olish (`REQUEST_REVIEW`);
      `assign` — boshqa xodimga biriktirish (`STAFF_TASK_ASSIGN` — qaror R);
      `due`    — muddat qo'yish yoki olib tashlash.

    Yopilgan va qoralama arizalar RAD ETILADI: yopilgan ishga muddat
    qo'yish yoki uni biriktirish ma'nosiz va hisobotni chalkashtiradi.
    """
    ok: list[str] = []
    failed: list[dict] = []

    target: User | None = None
    if action == "assign":
        if assigned_to is None:
            raise ValueError("assign uchun assigned_to majburiy")
        target = await db.get(User, assigned_to)

    for rid in ids[:BULK_LIMIT]:
        req = await db.get(EmploymentRequest, rid)
        if req is None:
            failed.append({"id": str(rid), "sabab": "topilmadi"})
            continue
        if req.status in (RequestStatus.CLOSED, RequestStatus.DRAFT):
            failed.append(
                {"id": str(rid), "sabab": f"holat {req.status.value} — amal qo'llanmaydi"}
            )
            continue

        if action == "claim":
            req.assigned_to = officer.id
        elif action == "assign":
            if target is None or not target.is_active:
                failed.append({"id": str(rid), "sabab": "xodim topilmadi"})
                continue
            req.assigned_to = target.id
        elif action == "due":
            req.due_at = due_at
            # Muddat O'ZGARDI -> eslatma huquqi TIKLANADI. Busiz muddatni
            # keyinga surgan ariza bo'yicha hech qachon yangi eslatma
            # kelmasdi (eski `reminded_at` joyida qolardi).
            req.reminded_at = None
        else:
            raise ValueError(f"noma'lum amal: {action}")
        ok.append(str(rid))

    await db.flush()
    return {
        "bajarildi": ok,
        "bajarilmadi": failed,
        "jami": len(ids),
        # Chegaradan oshgani AYTILADI — jimgina kesib tashlash
        # koordinatorni "hammasi bajarildi" deb o'ylatardi.
        "chegaradan_oshdi": max(0, len(ids) - BULK_LIMIT),
    }
