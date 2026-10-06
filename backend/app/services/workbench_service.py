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

Har element uchun `qadam` maydoni bor — reja qabul mezoni "har nomzod va
vakansiyaning keyingi qadami aniq" deb talab qiladi. `qadam` — KOD
(`CLAIM`, `ASK_EMPLOYER`, ...), matnni admin ilovasi uch tilda chizadi:
ilgari bu yerda o'zbekcha jumla edi va rus/ingliz tilidagi xodim ham
o'zbekcha buyruqni ko'rardi. Korxona qadamlarida esa `keyingi_qadam` —
xodimning o'zi yozgan erkin matn, u tarjima qilinmaydi.
Ro'yxatlar QISQA (eng kechikkan N ta): bu ish joyi, arxiv emas.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import Select, exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.application import Application
from app.models.company import Company, CompanyInteraction
from app.models.document import StudentDocument
from app.models.enums import (
    CandidacyStatus,
    RequestStatus,
)
from app.models.event import StatusEvent
from app.models.job import Job
from app.models.placement import CandidateListMember, EmploymentRequest, FollowUpTask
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


async def count_all(db: AsyncSession, q: Select) -> int:
    """Ro'yxat so'rovining TO'LIQ soni — `LIMIT` siz.

    Ilgari bir necha blokda `jami = len(rows)` edi: ro'yxat `_LIMIT` bilan
    kesilgani uchun son ham 10 da to'xtardi va 45 ta ish "10 ta" bo'lib
    ko'rinardi. Son va ro'yxat endi BITTA shartdan olinadi, lekin son kesilmaydi.
    """
    return (
        await db.execute(select(func.count()).select_from(q.order_by(None).subquery()))
    ).scalar_one()


def _name(student: Student | None) -> str | None:
    return f"{student.first_name} {student.last_name}" if student else None


_OPEN_REQUEST = EmploymentRequest.status.notin_([RequestStatus.CLOSED, RequestStatus.DRAFT])


def _request_item(r: EmploymentRequest, now: datetime, step: str) -> dict:
    return {
        "id": str(r.id),
        "talaba_id": str(r.student_id),
        "talaba": _name(r.student),
        "tur": r.type.value,
        "holat": r.status.value,
        "muddat": r.due_at.isoformat() if r.due_at else None,
        "kechikkan": bool(r.due_at and r.due_at < now),
        "qadam": step,
    }


async def _my_requests(db: AsyncSession, officer_id: uuid.UUID, now: datetime) -> dict:
    """Menga biriktirilgan OCHIQ arizalar — eng kechikkanlari birinchi."""
    base: Select = select(EmploymentRequest).where(
        EmploymentRequest.assigned_to == officer_id, _OPEN_REQUEST
    )
    rows = list(
        (
            await db.execute(
                base.options(selectinload(EmploymentRequest.student))
                # Muddati borlar OLDIN, eng erta muddat tepada. Muddatsizlari
                # oxirida — ular ham ko'rinadi, lekin shoshilinch emas.
                .order_by(EmploymentRequest.due_at.asc().nulls_last())
                .limit(_LIMIT)
            )
        ).scalars()
    )
    overdue = (EmploymentRequest.due_at.is_not(None)) & (EmploymentRequest.due_at < now)
    return {
        "jami": await count_all(db, base),
        # Kechikkanlar BUTUN to'plamdan sanaladi, ko'rsatilgan 10 tadan emas.
        "kechikkan": await count_all(db, base.where(overdue)),
        "elementlar": [
            _request_item(
                r,
                now,
                # Holat -> xodim nima qilishi kerak (talabaga emas,
                # KOORDINATORGA yo'naltirilgan qadam).
                {
                    RequestStatus.SUBMITTED: "START_REVIEW",
                    RequestStatus.IN_REVIEW: "REPLY_OR_POOL",
                    RequestStatus.NEEDS_INFO: "AWAIT_STUDENT",
                    RequestStatus.ELIGIBLE_POOL: "FIND_VACANCY",
                }.get(r.status, "REVIEW"),
            )
            for r in rows
        ],
    }


async def _unassigned(db: AsyncSession, now: datetime) -> dict:
    """Egasiz navbat — hech kim olmagan arizalar, eng eskisi birinchi.

    Ilgari faqat SON qaytardi: ish joyida "23" turardi-yu, ostida "navbatda
    ish yo'q" chiqardi va olish uchun bitta ham qator yo'q edi. Endi
    navbat boshidagi arizalar qaytadi — koordinator ularni shu yerdan oladi.
    """
    base: Select = select(EmploymentRequest).where(
        EmploymentRequest.assigned_to.is_(None), _OPEN_REQUEST
    )
    rows = list(
        (
            await db.execute(
                base.options(selectinload(EmploymentRequest.student))
                .order_by(
                    EmploymentRequest.due_at.asc().nulls_last(),
                    EmploymentRequest.created_at.asc(),
                )
                .limit(_LIMIT)
            )
        ).scalars()
    )
    return {
        "jami": await count_all(db, base),
        "elementlar": [_request_item(r, now, "CLAIM") for r in rows],
    }


async def _followups(db: AsyncSession, officer_id: uuid.UUID) -> dict:
    """Xodimga O'TGAN kuzatuv vazifalari (urinishlar tugagan).

    `jami` — butun bo'lim bo'yicha, `menikilar` — shu xodimniki. Ish joyi
    sonini `menikilar` dan oladi: ro'yxat ham faqat meniki, aks holda son
    va ro'yxat bir-biriga zid bo'lardi.
    """
    base: Select = select(FollowUpTask).where(
        FollowUpTask.flagged_for_staff.is_(True),
        FollowUpTask.stopped_at.is_(None),
    )
    mine = base.where(FollowUpTask.assigned_to == officer_id)
    rows = (
        await db.execute(
            mine.add_columns(Student)
            .join(Application, Application.id == FollowUpTask.candidacy_id)
            .join(Student, Student.id == Application.student_id)
            .order_by(FollowUpTask.due_at.asc())
            .limit(_LIMIT)
        )
    ).all()
    return {
        "jami": await count_all(db, base),
        "menikilar": await count_all(db, mine),
        "elementlar": [
            {
                "id": str(t.id),
                "talaba_id": str(st.id),
                "talaba": _name(st),
                "bosqich": t.stage.value,
                "muddat": t.due_at.isoformat() if t.due_at else None,
                "qadam": "CONTACT_STUDENT",
            }
            for t, st in rows
        ],
    }


async def _documents(db: AsyncSession) -> dict:
    """Xodim tekshiruvini kutayotgan hujjatlar — Hujjat auditi navbati bilan BIR shart."""
    from app.services.document_service import AWAITING_STAFF

    base: Select = select(StudentDocument).where(AWAITING_STAFF)
    rows = list(
        (
            await db.execute(
                base.options(selectinload(StudentDocument.student))
                .order_by(StudentDocument.created_at.asc())
                .limit(_LIMIT)
            )
        ).scalars()
    )
    return {
        "jami": await count_all(db, base),
        "elementlar": [
            {
                "id": str(d.id),
                "talaba_id": str(d.student_id),
                "talaba": _name(d.student),
                "hujjat_turi": d.doc_type.value,
                "qadam": "REVIEW_DOCUMENT",
            }
            for d in rows
        ],
    }


def awaiting_employer_where(now: datetime) -> list:
    """"Korxona javobi kutilmoqda" sharti — ish joyi soni va ro'yxat sahifasidagi
    a'zo belgisi BIR ta'rifdan (`_awaiting_employer` hujjatiga qarang)."""
    from app.models.application import EmployerFeedback
    from app.services.employer_link_service import interest_shown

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
    # Korxonaning tuzilgan fikri (4-bosqich) ham javob — pilot hisobotidagi
    # ta'rif bilan BIR XIL (`report_service._employer_feedback`).
    feedback = exists(
        select(EmployerFeedback.id).where(EmployerFeedback.application_id == Application.id)
    )
    # Ro'yxat a'zosi: yuborish faqat ro'yxat orqali — belgi sahifada shu a'zoda
    # ko'rinadi. A'zoliksiz nomzodlik son bo'lib, sahifada ko'rinmay qolardi.
    in_list = exists(
        select(CandidateListMember.id).where(
            CandidateListMember.candidacy_id == Application.id,
            CandidateListMember.removed_at.is_(None),
        )
    )
    return [
        Application.candidacy_status == CandidacyStatus.SHARED,
        Application.shared_at.is_not(None),
        Application.shared_at < cutoff,
        in_list,
        ~moved,
        ~interest_shown(Application.id),
        ~feedback,
    ]


async def awaiting_employer_ids(db: AsyncSession, candidacy_ids: list) -> set:
    """Berilgan nomzodliklardan qaysilari korxona javobini 7+ kun kutmoqda."""
    if not candidacy_ids:
        return set()
    now = datetime.now(UTC)
    rows = await db.execute(
        select(Application.id).where(Application.id.in_(candidacy_ids), *awaiting_employer_where(now))
    )
    return set(rows.scalars())


async def _awaiting_employer(db: AsyncSession, now: datetime) -> dict:
    """Korxonaga taqdim etilgan, lekin JAVOB KELMAGAN nomzodlar.

    "Javob" — bosqich o'zgarishi, korxonaning SHU nomzodlik ro'yxatidagi
    muvaffaqiyatli "qiziqish" bosishi yoki tuzilgan fikri; `pilot_report`
    dagi bilan BIR XIL ta'rif, aks holda ish joyidagi son hisobotdagi son
    bilan mos kelmasdi. Faqat joriy `SHARED` holat: javobsiz bekor qilingan
    nomzodlikni pilot ham "fikr yo'q" dan chiqarib alohida sanaydi.
    """
    base: Select = select(Application).where(*awaiting_employer_where(now))
    rows = list(
        (
            await db.execute(
                base.options(
                    selectinload(Application.student),
                    selectinload(Application.job).selectinload(Job.company),
                )
                .order_by(Application.shared_at.asc())
                .limit(_LIMIT)
            )
        ).scalars()
    )
    return {
        "kunlar": _EMPLOYER_SILENCE_DAYS,
        "jami": await count_all(db, base),
        "elementlar": [
            {
                "id": str(a.id),
                "talaba_id": str(a.student_id),
                "talaba": _name(a.student),
                "vakansiya": a.job.title if a.job else None,
                "korxona": a.job.company_name if a.job else None,
                "taqdim_etilgan": a.shared_at.isoformat() if a.shared_at else None,
                "qadam": "ASK_EMPLOYER",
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
    base: Select = (
        select(CompanyInteraction.id)
        .join(Company, Company.id == CompanyInteraction.company_id)
        .where(
            CompanyInteraction.next_step_due.is_not(None),
            CompanyInteraction.next_step_done_at.is_(None),
            CompanyInteraction.next_step_due <= today,
            responsible == officer_id,
            # Arxivlangan korxona "Korxonalar" sahifasida ko'rinmaydi — uning
            # eski qadami ham nishonni abadiy to'q sariq qilib turmasin.
            Company.archived_at.is_(None),
        )
    )
    rows = (
        await db.execute(
            base.with_only_columns(CompanyInteraction, Company.name)
            .order_by(CompanyInteraction.next_step_due.asc())
            .limit(_LIMIT)
        )
    ).all()
    return {
        "jami": await count_all(db, base),
        "kechikkan": await count_all(db, base.where(CompanyInteraction.next_step_due < today)),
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
    unassigned = await _unassigned(db, now)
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
        # MENING muddati o'tgan ishlarim. Ilgari bu yerda `e_tibor` edi —
        # egasiz navbat, hujjatlar va korxona sukuti (butun bo'lim) bilan
        # mening ishlarim yig'indisi: har koordinator bir xil sonni
        # "meniki" deb ko'rardi. Navbatlar soni o'z bo'limida turadi.
        "kechikkan": (
            my_requests["kechikkan"]
            + company_steps["kechikkan"]
            # Kelgusi suhbat — ma'lumot; natijasi yozilmagan O'TGAN suhbat — ish.
            + interviews["kechikkan"]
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
    due_at: datetime | None = None,
) -> dict:
    """Bir necha arizaga bitta amal. Natija HAR ELEMENT bo'yicha.

    Amallar:
      `claim`  — o'ziga olish (`REQUEST_REVIEW`);
      `due`    — muddat qo'yish yoki olib tashlash.

    Boshqa xodimga biriktirish bu yerda YO'Q — u rahbar vakolati va
    `/admin/requests/{id}/assign` da (qaror R).

    Yopilgan va qoralama arizalar RAD ETILADI: yopilgan ishga muddat
    qo'yish yoki uni biriktirish ma'nosiz va hisobotni chalkashtiradi.
    """
    ok: list[str] = []
    failed: list[dict] = []

    for rid in ids[:BULK_LIMIT]:
        req = await db.get(EmploymentRequest, rid)
        if req is None:
            failed.append({"id": str(rid), "sabab": "NOT_FOUND"})
            continue
        if req.status in (RequestStatus.CLOSED, RequestStatus.DRAFT):
            # Sabab — KOD, matnni admin ilovasi uch tilda chizadi.
            failed.append({"id": str(rid), "sabab": "NOT_OPEN"})
            continue

        if action == "claim":
            req.assigned_to = officer.id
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
