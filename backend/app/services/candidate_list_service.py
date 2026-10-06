"""Nomzodlar ro'yxati — yig'ish, rozilik so'rash, korxonaga taqdim etish (reja §8).

BOSQICHLAR: INTERNAL -> INVITED -> CONSENTED/DECLINED -> SHARED -> ...

Uch qoida bu modulning butun mantiqini belgilaydi:

1. **A'zolik huquq bermaydi.** Ro'yxatga qo'shilish talabaning ma'lumotini
   korxonaga ochmaydi — buni faqat `ConsentRecord` ochadi (reja §8). Shuning
   uchun `share()` rozilikni QAYTA tekshiradi, "qo'shilganda tekshirgandim"
   deb ishonmaydi.
2. **INTERNAL jim.** Ichki tayyorlash talabaga hech qanday xabar chiqarmaydi
   (reja §3 qabul mezoni). Birinchi xabar rozilik SO'RALGANDA ketadi.
3. **Bir vakansiya + bir talaba = bir nomzodlik.** Talaba bir vakansiya
   bo'yicha bir nechta ro'yxatga tushsa ham yangi nomzodlik yaratilmaydi
   (`uq_application_job_student`) — reja §8 qabul mezoni.
"""
from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core import audit
from app.core.i18n import t
from app.models.application import Application
from app.models.company import Company
from app.models.document import StudentDocument
from app.models.enums import (
    CandidacyStatus,
    DocStatus,
    DocType,
    ListStatus,
    NotificationChannel,
)
from app.models.job import Job
from app.models.placement import CandidateList, CandidateListMember
from app.models.student import Student
from app.models.user import User
from app.services import (
    consent_service,
    followup_service,
    outbox_service,
    registry_service,
)

logger = logging.getLogger("ttpu.candidate_list")

_LOADS = (
    selectinload(CandidateList.company),
    selectinload(CandidateList.job),
    selectinload(CandidateList.members).selectinload(CandidateListMember.student),
    selectinload(CandidateList.members).selectinload(CandidateListMember.candidacy),
)

# Taqdim etishga TAYYOR a'zo: talaba rozilik bergan.
_SHAREABLE = (CandidacyStatus.CONSENTED,)


async def get_or_404(db: AsyncSession, list_id: uuid.UUID) -> CandidateList:
    """Ro'yxatni a'zolari bilan o'qiydi.

    `populate_existing=True` SHART: SQLAlchemy identity map'da turgan obyektni
    qaytarib, allaqachon YUKLANGAN to'plamni qayta yozmaydi. Ya'ni bitta
    sessiyada "o'qi -> a'zo qo'sh -> qayta o'qi" ketma-ketligida `members`
    ESKI (bo'sh) holida qolardi va javob a'zosiz ro'yxat ko'rsatardi — xatosiz,
    logsiz.
    """
    row = (
        await db.execute(
            select(CandidateList)
            .options(*_LOADS)
            .where(CandidateList.id == list_id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Ro'yxat topilmadi")
    return row


def active_members(clist: CandidateList) -> list[CandidateListMember]:
    """Olib tashlanmagan a'zolar. Olib tashlash DELETE emas — tarix saqlanadi."""
    return [m for m in clist.members if m.removed_at is None]


async def create(
    db: AsyncSession,
    officer: User,
    *,
    company_id: uuid.UUID,
    title: str,
    job_id: uuid.UUID | None = None,
    internal_notes: str | None = None,
) -> CandidateList:
    """Yangi ro'yxat (DRAFT).

    Vakansiya IXTIYORIY: korxona "bizga 5 ta backend kerak" deb so'rasa,
    vakansiya hali rasmiylashtirilmagan bo'lishi mumkin. Lekin bu rozilik
    DOIRASIGA ta'sir qiladi: vakansiyasiz ro'yxatda rozilik KORXONA doirasida
    so'raladi (`job_id IS NULL`), ya'ni kengroq — UI buni talabaga aytishi kerak.
    """
    company = await db.get(Company, company_id)
    if company is None:
        raise HTTPException(status_code=422, detail="Korxona topilmadi")
    if company.archived_at is not None:
        raise HTTPException(
            status_code=409, detail="Arxivlangan korxona uchun ro'yxat tuzilmaydi"
        )
    if job_id is not None:
        job = await db.get(Job, job_id)
        if job is None:
            raise HTTPException(status_code=422, detail="Vakansiya topilmadi")
        # Vakansiya BOSHQA korxonaning bo'lsa rozilik doirasi buzilardi:
        # talaba A korxonaga rozi bo'lib, B korxonaning vakansiyasi bo'yicha
        # taqdim etilardi.
        if job.company_id is not None and job.company_id != company_id:
            raise HTTPException(
                status_code=422,
                detail="Vakansiya boshqa korxonaga tegishli — doira mos kelmaydi",
            )
    clist = CandidateList(
        company_id=company_id,
        job_id=job_id,
        title=title.strip(),
        owner_id=officer.id,
        created_by=officer.id,
        internal_notes=internal_notes,
    )
    db.add(clist)
    await db.flush()
    await db.refresh(clist, ["created_at", "updated_at", "status"])
    return await get_or_404(db, clist.id)


async def list_lists(
    db: AsyncSession,
    *,
    company_id: uuid.UUID | None = None,
    status: ListStatus | None = None,
    owner_id: uuid.UUID | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[CandidateList]:
    q = select(CandidateList).options(*_LOADS)
    if company_id is not None:
        q = q.where(CandidateList.company_id == company_id)
    if status is not None:
        q = q.where(CandidateList.status == status)
    if owner_id is not None:
        q = q.where(CandidateList.owner_id == owner_id)
    q = q.order_by(CandidateList.created_at.desc()).limit(limit).offset(offset)
    return list((await db.execute(q)).scalars())


async def _candidacy_for(
    db: AsyncSession, *, job_id: uuid.UUID, student_id: uuid.UUID
) -> Application:
    """Nomzodlikni OLADI yoki yaratadi — hech qachon ikkinchisini yaratmaydi.

    `uq_application_job_student` bor, lekin unga tayanib `INSERT` qilib
    `IntegrityError` ni tutish yetmaydi: bu funksiya bir tranzaksiyada bir
    necha marta chaqirilishi mumkin va rollback butun ro'yxat qo'shishni
    buzardi. Shuning uchun avval SELECT.
    """
    existing = (
        await db.execute(
            select(Application).where(
                Application.job_id == job_id, Application.student_id == student_id
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing
    candidacy = Application(
        job_id=job_id, student_id=student_id, candidacy_status=CandidacyStatus.INTERNAL
    )
    db.add(candidacy)
    try:
        await db.flush()
    except IntegrityError as exc:  # poyga: boshqa so'rov ayni paytda yaratdi
        await db.rollback()
        raise HTTPException(
            status_code=409, detail="Nomzodlik ayni paytda yaratildi — qaytadan urinib ko'ring"
        ) from exc
    return candidacy


async def add_member(
    db: AsyncSession, officer: User, clist: CandidateList, student_id: uuid.UUID, *, ip: str | None = None
) -> CandidateListMember:
    """Talabani ro'yxatga qo'shadi. HECH QANDAY xabar ketmaydi (qoida 2)."""
    if clist.status in (ListStatus.SHARED, ListStatus.CLOSED):
        # Taqdim etilgan ro'yxatga a'zo qo'shish korxonada "ro'yxat o'zgardi"
        # degan noaniqlik yaratardi — yangi ro'yxat tuzilishi kerak.
        raise HTTPException(
            status_code=409,
            detail="Taqdim etilgan yoki yopilgan ro'yxatga a'zo qo'shilmaydi",
        )
    student = await db.get(Student, student_id)
    if student is None:
        raise HTTPException(status_code=422, detail="Talaba topilmadi")
    # Ro'yxat KORXONAGA taqdim etiladi, ya'ni bu tizimning tashqariga
    # qaraydigan chekkasi. Tasdiqlanmagan talaba bu yerdan o'tmaydi (0017) —
    # xodim uni avval tasdiqlashi kerak.
    await registry_service.require_verified(db, student, detail_key="registry.readonly_staff")
    if student.share_with_employers is False:
        # Ro'yxatdan o'tishda "korxonaga ulashmang" degan (0022). Markaz unga
        # maslahat bilan yordam beradi, lekin korxonaga taqdim etmaydi.
        raise HTTPException(status_code=409, detail=t("regflow.no_share_staff"))

    for existing in clist.members:
        if existing.student_id == student_id and existing.removed_at is None:
            raise HTTPException(status_code=409, detail="Talaba ro'yxatda allaqachon bor")

    candidacy = None
    if clist.job_id is not None:
        candidacy = await _candidacy_for(db, job_id=clist.job_id, student_id=student_id)

    member = CandidateListMember(
        candidate_list_id=clist.id,
        student_id=student_id,
        candidacy_id=candidacy.id if candidacy else None,
        added_by=officer.id,
    )
    db.add(member)
    await db.flush()
    await db.refresh(member, ["created_at", "updated_at"])
    audit.record(
        db, action="list.member_add", actor=officer, target_type="candidate_list",
        target_id=clist.id, meta={"student_id": str(student_id)}, ip=ip,
    )
    return member


async def remove_member(
    db: AsyncSession,
    officer: User,
    clist: CandidateList,
    member_id: uuid.UUID,
    *,
    reason: str,
    ip: str | None = None,
) -> CandidateListMember:
    """A'zoni olib tashlaydi — DELETE EMAS, `removed_at` (reja §8: tarixni saqla).

    SABAB majburiy: "nega chiqarildi" savoliga keyinroq javob kerak bo'ladi va
    sababsiz olib tashlash auditda izsiz qolardi.
    """
    if not reason.strip():
        raise HTTPException(status_code=422, detail="Olib tashlash sababi majburiy")
    member = next((m for m in clist.members if m.id == member_id), None)
    if member is None:
        raise HTTPException(status_code=404, detail="A'zo topilmadi")
    if member.removed_at is not None:
        return member
    member.removed_at = datetime.now(UTC)
    member.removed_by = officer.id
    member.removal_reason = reason.strip()
    await db.flush()
    audit.record(
        db, action="list.member_remove", actor=officer, target_type="candidate_list",
        target_id=clist.id,
        meta={"student_id": str(member.student_id), "reason": reason.strip()}, ip=ip,
    )
    return member


async def _notify_student(
    db: AsyncSession,
    student_id: uuid.UUID,
    *,
    template_key: str,
    dedup_key: str,
    payload: dict | None = None,
) -> None:
    """Bildirishnomani NAVBATGA qo'yadi (yubormaydi) — commitdan keyin ketadi.

    `db.get` ishlatiladi, munosabat atributi emas: yuklanmagan munosabatni
    o'qish async sessiyada `MissingGreenlet` beradi.
    """
    student = await db.get(Student, student_id)
    if student is None:
        return
    user = await db.get(User, student.user_id)
    if user is None:
        return
    channel = (
        NotificationChannel.TELEGRAM if user.telegram_id else NotificationChannel.EMAIL
    )
    await outbox_service.enqueue(
        db,
        channel=channel,
        recipient_user_id=user.id,
        template_key=template_key,
        dedup_key=dedup_key,
        payload=payload or {},
        language=user.language,
    )


async def request_consent(
    db: AsyncSession, officer: User, clist: CandidateList, *, ip: str | None = None
) -> dict:
    """Ro'yxatdagi a'zolardan rozilik SO'RAYDI: INTERNAL -> INVITED.

    Bu talabaga ketadigan BIRINCHI xabar (qoida 2). Shu paytdan talaba
    nomzodlik haqida biladi va "arizalarim"da ko'radi.

    Allaqachon INVITED/CONSENTED/DECLINED bo'lganlar QAYTA so'ralmaydi —
    takroriy amal yangi hodisa yaratmaydi (reja §9).
    """
    if clist.status is ListStatus.CLOSED:
        raise HTTPException(status_code=409, detail="Yopilgan ro'yxat")
    if clist.job_id is None:
        # Vakansiyasiz ro'yxatda nomzodlik ham yo'q, ya'ni talabaning javob
        # beradigan joyi yo'q: u xabarni oladi-yu, "roziman" tugmasi
        # "arizalarim"da paydo bo'lmaydi. Javob berilmaydigan xabar
        # yubormaymiz — ro'yxat rejalashtirish uchun vakansiyasiz turishi
        # mumkin, lekin rozilik so'rashdan oldin vakansiya belgilanadi.
        raise HTTPException(
            status_code=409,
            detail="Rozilik so'rash uchun ro'yxatga vakansiya biriktirilishi kerak",
        )
    members = active_members(clist)
    if not members:
        raise HTTPException(status_code=409, detail="Ro'yxat bo'sh")

    invited = skipped = 0
    for member in members:
        candidacy = member.candidacy
        if candidacy is None:
            # `job_id` bor, lekin a'zo vakansiya biriktirilishidan OLDIN
            # qo'shilgan — nomzodlik hozir yaratiladi.
            candidacy = await _candidacy_for(
                db, job_id=clist.job_id, student_id=member.student_id
            )
            member.candidacy_id = candidacy.id
        if candidacy.candidacy_status is not CandidacyStatus.INTERNAL:
            skipped += 1
            continue
        old = candidacy.candidacy_status.value
        candidacy.candidacy_status = CandidacyStatus.INVITED
        candidacy.invited_at = datetime.now(UTC)
        audit.status_event(
            db, entity_type="application", entity_id=candidacy.id,
            old_status=old, new_status=CandidacyStatus.INVITED.value,
            source="web", actor=officer,
            meta={"candidate_list_id": str(clist.id)},
        )
        await _notify_student(
            db, member.student_id,
            template_key="notify.consent_requested",
            dedup_key=f"list:{clist.id}:consent:{member.student_id}",
            payload={
                "company": clist.company.name,
                "job": clist.job.title if clist.job else None,
                "scope": "job",
            },
        )
        invited += 1

    if clist.status is ListStatus.DRAFT:
        clist.status = ListStatus.READY
    await db.flush()
    audit.record(
        db, action="list.request_consent", actor=officer, target_type="candidate_list",
        target_id=clist.id, meta={"invited": invited, "skipped": skipped}, ip=ip,
    )
    return {"invited": invited, "skipped": skipped}


def check_shareable(clist: CandidateList) -> list[CandidateListMember]:
    """Taqdim etish mumkinmi (yopilmagan, bo'sh emas) — faol a'zolarni qaytaradi.

    `share` va rahbar tasdig'i so'rovi (`approval_service.request_share`)
    BITTA tekshiruvni ishlatadi: bajarib bo'lmaydigan so'rov rahbarga ketmasin.
    """
    if clist.status is ListStatus.CLOSED:
        raise HTTPException(status_code=409, detail="Yopilgan ro'yxat")
    members = active_members(clist)
    if not members:
        raise HTTPException(status_code=409, detail="Ro'yxat bo'sh")
    return members


async def share(
    db: AsyncSession, officer: User, clist: CandidateList, *, ip: str | None = None
) -> dict:
    """Ro'yxatni korxonaga TAQDIM ETADI — rozilikni SERVERDA tekshiradi.

    Reja §8 qabul mezoni: "korxonaga yuborish amali rozilikni serverda
    tekshiradi; xodim tasdiqlamasdan AI avtomatik yubormaydi". Shu funksiyani
    faqat `LIST_SHARE` ruxsati bor xodim chaqiradi — avtomatik chaqiruv yo'q.

    Rozilik BU YERDA qayta o'qiladi, a'zolik holatiga ishonilmaydi: talaba
    rozilik berib, keyin bekor qilgan bo'lishi mumkin va nomzodlik `CONSENTED`
    da qolib ketardi.
    """
    members = check_shareable(clist)

    student_ids = [m.student_id for m in members]
    consents = await consent_service.active_for_many(
        db, student_ids, company_id=clist.company_id, job_id=clist.job_id
    )

    shared = 0
    blocked: list[str] = []
    # Bitta "hozir" butun amal uchun: ro'yxat va shu chaqiruvda ulashilgan
    # nomzodliklar bir xil vaqtni oladi.
    now = datetime.now(UTC)
    for member in members:
        consent = consents.get(member.student_id)
        if consent is None:
            blocked.append(str(member.student_id))
            continue
        candidacy = member.candidacy
        if candidacy is not None:
            if candidacy.candidacy_status not in _SHAREABLE:
                # Rozilik bor, lekin holat CONSENTED emas — masalan talaba
                # rad etib keyin roziligini qaytargan. Holatni jimgina
                # o'zgartirmaymiz: bu xodim ko'rishi kerak bo'lgan nomuvofiqlik.
                blocked.append(str(member.student_id))
                continue
            old = candidacy.candidacy_status.value
            candidacy.candidacy_status = CandidacyStatus.SHARED
            # `applications.shared_at` — SHU YERDA yozilishi kerak.
            #
            # Ilgari faqat `CandidateList.shared_at` to'ldirilardi, nomzodlik
            # ustuni esa NULL qolardi. Holat to'g'ri, vaqt yo'q — jim xato:
            # `idx_applications_shared` indeksi shu ustunga qurilgan, 0005
            # migratsiyasi eski qatorlarga backfill qilgan, va reja §11
            # kuzatuvi aynan shundan boshlanadi. Ya'ni "taqdim etilgan
            # nomzodlar" hisoboti YANGI qatorlarni umuman ko'rmasdi —
            # faqat migratsiyadan kelgan eskilarini.
            #
            # Vaqt — SHU chaqiruvniki, ro'yxatniki EMAS: qayta ulashishda
            # qo'shilgan a'zo birinchi ulashish vaqtini olardi (u payt hali
            # rozilik ham bermagan edi) va boshqa voronka kogortasiga tushardi.
            candidacy.shared_at = now
            audit.status_event(
                db, entity_type="application", entity_id=candidacy.id,
                old_status=old, new_status=CandidacyStatus.SHARED.value,
                source="web", actor=officer,
                meta={"candidate_list_id": str(clist.id), "consent_id": str(consent.id)},
            )
        # KUZATUV shu yerdan boshlanadi (reja §11): "Kuzatuv SHARED
        # hodisasidan boshlansin". Ichki tayyorlashda emas — talaba hali
        # hech narsa bilmagan paytda "korxona aloqaga chiqdimi?" deb
        # so'rash ma'nosiz bo'lardi.
        if candidacy is not None:
            await followup_service.start_for_candidacy(db, candidacy)

        # Talabaga "ma'lumotlaringiz yuborildi" — AYNAN SHU PAYT, bir soniya
        # oldin emas (reja §3: `shared_at` dan oldin xabar ketmaydi).
        await _notify_student(
            db, member.student_id,
            template_key="notify.shared_with_employer",
            dedup_key=f"list:{clist.id}:shared:{member.student_id}",
            payload={"company": clist.company.name},
        )
        shared += 1

    if not shared:
        raise HTTPException(
            status_code=409,
            detail=f"Hech bir a'zoda kuchda rozilik yo'q ({len(members)} a'zo "
                   "tekshirildi) — avval rozilik so'rang",
        )

    # Ro'yxat BIRINCHI marta ulashilgan payt saqlanadi; qayta ulashish holat
    # o'zgarishi emas — SHARED -> SHARED hodisasi yozilmaydi (amal
    # `list.share` auditida baribir qoladi).
    if clist.status is not ListStatus.SHARED:
        audit.status_event(
            db, entity_type="candidate_list", entity_id=clist.id,
            old_status=clist.status.value, new_status=ListStatus.SHARED.value,
            source="web", actor=officer, meta={"shared": shared, "blocked": len(blocked)},
        )
    clist.status = ListStatus.SHARED
    clist.shared_at = clist.shared_at or now
    await db.flush()
    audit.record(
        db, action="list.share", actor=officer, target_type="candidate_list",
        target_id=clist.id, meta={"shared": shared, "blocked": len(blocked)}, ip=ip,
    )
    return {"shared": shared, "blocked": blocked}


async def close(
    db: AsyncSession,
    officer: User,
    clist: CandidateList,
    *,
    reason: str,
    ip: str | None = None,
) -> CandidateList:
    """Ro'yxatni yopadi. SABAB majburiy (terminal holat — `audit.status_event`)."""
    if clist.status is ListStatus.CLOSED:
        return clist
    old = clist.status.value
    clist.status = ListStatus.CLOSED
    clist.closed_at = datetime.now(UTC)
    clist.closure_reason = reason.strip() or None
    # Sababsiz terminal o'tish `ValueError` beradi — jimgina o'tmaydi.
    audit.status_event(
        db, entity_type="candidate_list", entity_id=clist.id,
        old_status=old, new_status=ListStatus.CLOSED.value,
        source="web", actor=officer, reason=reason,
    )
    await db.flush()
    audit.record(
        db, action="list.close", actor=officer, target_type="candidate_list",
        target_id=clist.id, meta={"reason": reason.strip()}, ip=ip,
    )
    return clist


async def other_active_processes(
    db: AsyncSession, student_id: uuid.UUID, *, exclude_list_id: uuid.UUID | None = None
) -> list[dict]:
    """Talabaning BOSHQA korxonalardagi faol jarayonlari (reja §8).

    Xodim buni ko'rishi kerak: bir talabani besh korxonaga bir vaqtda taqdim
    etish uni ham, markazni ham noqulay holatga solardi.
    """
    q = (
        select(CandidateList.id, CandidateList.title, Company.name, CandidateList.status)
        .join(CandidateListMember, CandidateListMember.candidate_list_id == CandidateList.id)
        .join(Company, Company.id == CandidateList.company_id)
        .where(
            CandidateListMember.student_id == student_id,
            CandidateListMember.removed_at.is_(None),
            CandidateList.status.in_((ListStatus.READY, ListStatus.SHARED)),
        )
    )
    if exclude_list_id is not None:
        q = q.where(CandidateList.id != exclude_list_id)
    return [
        {"list_id": str(r[0]), "title": r[1], "company": r[2], "status": r[3].value}
        for r in (await db.execute(q)).all()
    ]


async def member_count(db: AsyncSession, list_id: uuid.UUID) -> int:
    return (
        await db.execute(
            select(func.count())
            .select_from(CandidateListMember)
            .where(
                CandidateListMember.candidate_list_id == list_id,
                CandidateListMember.removed_at.is_(None),
            )
        )
    ).scalar_one()


# ── Talaba tomoni ──────────────────────────────────────────────────────────

async def _shareable_ids(
    db: AsyncSession, student_id: uuid.UUID, wanted: list[uuid.UUID] | None
) -> list[str]:
    """Tanlangan hujjatlarni TEKSHIRADI va ro'yxat sifatida qaytaradi.

    Uch shart: hujjat SHU talabaniki, XODIM tasdiqlagan va mavjud. Bittasi
    ham bajarilmasa 422 — JIMGINA TASHLAB KETILMAYDI: talaba "tanladim"
    deb o'ylab, korxona esa hech narsa ko'rmasdi va bu rozilik dalilida
    ham noto'g'ri yozilib qolardi.

    Xato matnida QAYSI hujjat ekani ko'rsatilmaydi: begona ID kiritib
    "bu hujjat bor" degan javobni olish mumkin bo'lmasin.
    """
    if not wanted:
        return []
    rows = (
        await db.execute(
            select(StudentDocument).where(
                StudentDocument.id.in_(list(wanted)),
                StudentDocument.student_id == student_id,
                # Shart `employer_link_service._allowed_documents` bilan
                # BIR XIL (qaror I) — aks holda tanlanadigan, lekin
                # ochilmaydigan hujjat paydo bo'lardi.
                StudentDocument.status == DocStatus.AI_VERIFIED,
                StudentDocument.verified_by.is_not(None),
                StudentDocument.doc_type != DocType.EMPLOYMENT_PROOF,
            )
        )
    ).scalars().all()
    if len(rows) != len(set(wanted)):
        raise HTTPException(
            status_code=422,
            detail=(
                "Tanlangan hujjatlardan biri ulashishga yaroqli emas "
                "(faqat xodim tasdiqlagan hujjatlar ulashiladi)"
            ),
        )
    return [str(d.id) for d in rows]


async def student_respond(
    db: AsyncSession,
    student: Student,
    candidacy_id: uuid.UUID,
    *,
    accept: bool,
    channel: str,
    ip: str | None = None,
    note: str | None = None,
    document_ids: list[uuid.UUID] | None = None,
) -> Application:
    """Talaba taklifga javob beradi: INVITED -> CONSENTED yoki DECLINED.

    Rozilik AYNAN SHU YERDA yoziladi — ya'ni "roziman" tugmasi `ConsentRecord`
    yaratadi. Xodim rozilikni talaba nomidan yozolmaydi va bu ataylab: rozilik
    dalili talabaning o'z amali bo'lishi kerak (kanal va IP ham saqlanadi).

    Doira: SHU VAKANSIYA (`job_id`). Korxonaning boshqa vakansiyalarini
    qoplamaydi (qaror U).

    `document_ids` — talaba O'ZI tanlagan hujjatlar. Bo'sh bo'lsa korxona
    faqat maydonlarni ko'radi, FAYLNI EMAS (reja §10). Ilgari bu ro'yxatni
    HECH KIM to'ldirmasdi, ya'ni hujjat ulashish yo'li butunlay o'lik edi:
    korxona ko'rinishida "hujjatlar" bo'limi bor, lekin u hamisha bo'sh
    chiqardi.
    """
    candidacy = (
        await db.execute(
            select(Application)
            .options(selectinload(Application.job))
            .where(Application.id == candidacy_id)
        )
    ).scalar_one_or_none()
    # Boshqa talabaning nomzodligi — mavjud bo'lmagani bilan BIR XIL javob
    # (aks holda ID ustidan yurib nomzodliklar borligini bilib olardi).
    if candidacy is None or candidacy.student_id != student.id:
        raise HTTPException(status_code=404, detail="Nomzodlik topilmadi")
    if candidacy.candidacy_status is not CandidacyStatus.INVITED:
        raise HTTPException(
            status_code=409,
            detail="Bu nomzodlik bo'yicha javob kutilmayapti",
        )

    old = candidacy.candidacy_status.value
    if accept:
        await consent_service.grant(
            db,
            student.id,
            company_id=candidacy.job.company_id,
            job_id=candidacy.job_id,
            channel=channel,
            ip=ip,
            allowed_document_ids=await _shareable_ids(db, student.id, document_ids),
        )
        candidacy.candidacy_status = CandidacyStatus.CONSENTED
        # Oldingi sabab (agar bo'lsa) tozalanadi: u boshqa holatga tegishli edi.
        candidacy.status_reason = None
        audit.status_event(
            db, entity_type="application", entity_id=candidacy.id,
            old_status=old, new_status=CandidacyStatus.CONSENTED.value,
            source=channel,
        )
    else:
        candidacy.candidacy_status = CandidacyStatus.DECLINED
        # DECLINED — terminal holat, sabab MAJBURIY. Talaba izoh yozmasa ham
        # sabab bo'sh qolmaydi: "kim rad etdi" savoliga javob kerak.
        #
        # Sabab IKKI joyga yoziladi: `status_events.reason` (tarix) va
        # `applications.status_reason` (joriy holat). Ikkinchisi ustun sifatida
        # aynan shu maqsad uchun yaratilgan, lekin hech qachon to'ldirilmasdi —
        # nomzod kartochkasi uni o'qisa har doim bo'sh chiqardi.
        candidacy.status_reason = (note or "").strip() or "Talaba taklifni rad etdi"
        # Rad etilgan nomzoddan kuzatuv savoli so'ralmasligi kerak (reja §11).
        await followup_service.stop_for_candidacy(
            db, candidacy.id, reason="talaba taklifni rad etdi"
        )
        audit.status_event(
            db, entity_type="application", entity_id=candidacy.id,
            old_status=old, new_status=CandidacyStatus.DECLINED.value,
            source=channel,
            reason=(note or "").strip() or "Talaba taklifni rad etdi",
        )
    await db.flush()
    # `updated_at` — `onupdate=func.now()` ustuni: flushdan keyin EXPIRE
    # bo'ladi va uni javob sxemasi o'qiyotganda lazy load chaqiriladi, async
    # kontekstda esa bu `MissingGreenlet`. Aniq refresh shuni oldini oladi.
    await db.refresh(candidacy, ["created_at", "updated_at"])
    return candidacy
