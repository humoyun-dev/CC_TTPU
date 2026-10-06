"""Vakansiya biznes mantiq qatlami — CRUD (+ job_embedding), talaba lentasi,
Quick Apply, "arizalarim".
"""
from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.ai_pipeline.factory import get_ai_provider
from app.ai_pipeline.pii_masker import mask_job_context
from app.core import audit
from app.core.academic import TZ
from app.core.i18n import t
from app.core.permissions import Perm, has_perm
from app.models.application import Application
from app.models.catalog import CatalogItem
from app.models.company import Company
from app.models.enums import (
    CandidacyStatus,
    CatalogItemType,
    JobStatus,
    Visibility,
)
from app.models.job import Job
from app.models.student import Student
from app.models.user import User
from app.services import registry_service, skill_catalog
from app.schemas.job import (
    CandidateRow,
    JobCreate,
    JobUpdate,
    MyApplicationOut,
)

# Xodim ko'radigan nomzodlar: AI saralagan (`ai_shortlisted_at`) YOKI jarayonda
# ilgarilaganlar. Eski `(SHORTLISTED, RECOMMENDED, ACCEPTED)` shuni anglatardi.
_ADVANCED_STATUSES = (
    CandidacyStatus.INVITED,
    CandidacyStatus.CONSENTED,
    CandidacyStatus.SHARED,
    CandidacyStatus.INTERVIEW,
    CandidacyStatus.OFFERED,
    CandidacyStatus.STARTED,
)

logger = logging.getLogger("ttpu.job")


async def _program_name(db: AsyncSession, program_id) -> str:
    """Yo'nalish nomi — aniq so'rov bilan (student_service._program_name bilan
    bir xil sabab: `db.add()` dan kelgan obyektda munosabat yuklanmagan)."""
    return (
        await db.execute(select(CatalogItem.name_uz).where(CatalogItem.id == program_id))
    ).scalar_one()


def _job_text(job: Job, program_name: str) -> str:
    """Vakansiya matni — embedding uchun. Yo'nalish katalog nomidan
    (`_profile_text` bilan bir xil shakl, aks holda ikki tomon taqqoslanmaydi).

    Korxona nomi bu matnda ATAYLAB yo'q (reja §9 siyosati): `_profile_text` ham
    talabani identifikatsiya qilmaydi, siyosat ikki tomonda bir xil bo'lishi
    kerak. Neytral belgi ham QO'YILMAYDI — har bir vakansiyaga bir xil
    qo'shiladigan satr semantik signal bermaydi, faqat shovqin.

    Ko'rinish bo'yicha shart yo'q: yopiq va ochiq vakansiya BIR XIL retsept
    bilan quriladi, aks holda bitta pgvector indeksida taqqoslanmaydigan ikki
    vektor to'plami paydo bo'lardi.
    """
    skills = ", ".join(job.required_skills) or "—"
    preferred = ", ".join(job.preferred_skills) or "—"
    lang = job.min_language_level.value if job.min_language_level else "—"
    ctx = mask_job_context(
        {"title": job.title, "company": job.company_name, "description": job.description}
    )
    return (
        f"{ctx['title']}. "
        f"Yo'nalish: {program_name}. "
        f"Talab qilinadigan ko'nikmalar: {skills}. "
        f"Afzal ko'nikmalar: {preferred}. "
        f"Min GPA: {job.min_gpa}. Min til: {lang}. "
        f"{ctx['description']}".strip()
    )


async def _safe_embed(text: str) -> list[float] | None:
    try:
        return await get_ai_provider().embed_text(text)
    except Exception as exc:  # noqa: BLE001 — embedding ixtiyoriy
        logger.warning("job_embedding qurilmadi: %s", exc)
        return None


async def embedding_text(db: AsyncSession, job: Job) -> str:
    """Vektor quriladigan MATN — worker uni izlash uchun ham ishlatadi."""
    return _job_text(job, await _program_name(db, job.target_program_id))


async def build_embedding(db: AsyncSession, job: Job) -> list[float] | None:
    """Vektorni HISOBLAYDI — faqat WORKER chaqiradi (`embedding_tasks`)."""
    return await _safe_embed(await embedding_text(db, job))


def _refresh_embedding(job: Job) -> None:
    """Vektorni ESKIRGAN deb belgilaydi. AI chaqiruvi YO'Q.

    Sabablari `student_service._refresh_embedding` da batafsil: AI
    chaqiruvi yozish yo'lida qolsa tezlikni, sig'imni va ishonchlilikni
    birdan buzadi. Eski vektor o'chirilmaydi — yangisi hisoblanguncha
    vakansiya pgvector saralashida qoladi.
    """
    job.embedding_stale_at = datetime.now(UTC)


# Vakansiya topilmaganda VA yopiq vakansiyaga ruxsat bo'lmaganda BIR XIL matn.
#
# 404 va 403 farqi (yoki boshqacha matn) o'z-o'zidan orakul bo'lardi: hujumchi
# ID'lar ustidan yurib tizimda qancha vakansiya borligini bilib olardi. Reja §7
# aynan shuni taqiqlaydi: "to'g'ridan-to'g'ri ID bilan so'rovda ham".
_NOT_FOUND = "Vakansiya topilmadi"


def visible_jobs(viewer: User, student: Student | None = None):
    """Ko'ruvchi O'QISHI MUMKIN bo'lgan vakansiyalar uchun `SELECT`.

    Barcha vakansiya so'rovlari SHU funksiyadan boshlanishi kerak. Nega yagona
    joyda va nega marshrut darajasida emas:

    - `jobs` jadvaliga oltita so'rov bor va ular TO'RT modulda
      (`job_service`, `export`, `shortlisting_tasks`, `company_service`).
      Har biriga alohida `WHERE` yozish — beshinchi so'rov qo'shilganda
      unutiladigan naqsh. `export.py:70` allaqachon `get_or_404` ni chetlab
      o'tib o'z `select(Job)` ini yozgan.
    - FastAPI bog'liqligi (`Depends`) ham yaramaydi: so'rovlarning uchtasi
      HTTP kontekstida EMAS (`shortlisting_tasks` Celery taski o'z sessiyasini
      ochadi).

    QAROR: `PRIVATE` vakansiyani ko'rish uchun `JOB_READ_PRIVATE` ruxsati YOKI
    xodim TOMONIDAN yuborilgan taklif kerak (reja §7: "taklif qilingan talaba
    faqat o'ziga ochilgan vakansiya ma'lumotini ko'rsin").
    """
    q = select(Job)
    if has_perm(viewer.role, Perm.JOB_READ_PRIVATE):
        return q
    allowed = [Job.visibility == Visibility.PUBLIC]
    if student is not None:
        # Taklif qilingan talaba O'ZIGA ochilgan yopiq vakansiyani ko'radi.
        # `invited_at` ni FAQAT XODIM yozadi — `apply` endi yopiq vakansiyaga
        # o'tmaydi, ya'ni talaba o'ziga o'zi taklif "yasab" ola olmaydi.
        allowed.append(
            Job.id.in_(
                select(Application.job_id).where(
                    Application.student_id == student.id,
                    Application.invited_at.is_not(None),
                )
            )
        )
    return q.where(or_(*allowed))


async def get_or_404(
    db: AsyncSession, job_id, *, viewer: User, student: Student | None = None
) -> Job:
    """Vakansiyani KO'RUVCHI huquqi bilan yuklaydi.

    `viewer` — kalit so'zli va STANDART QIYMATSIZ: uni tushirib qoldirgan kod
    `TypeError` bilan darhol yiqiladi, jimgina himoyasiz qolmaydi.
    """
    job = (
        await db.execute(
            visible_jobs(viewer, student)
            .options(selectinload(Job.target_program))
            .where(Job.id == job_id)
        )
    ).scalar_one_or_none()
    if job is None:
        raise HTTPException(status_code=404, detail=_NOT_FOUND)
    return job


async def _validate_refs(db: AsyncSession, data: dict) -> None:
    """Korxona va viloyat havolalarini tekshiradi.

    FK o'zi TURNI tekshirmaydi (yo'nalish ID'si viloyat maydoniga sig'ib
    ketardi) va ARXIVLANGAN korxonani ham to'xtatmaydi — arxivlangan korxonaga
    yangi vakansiya biriktirish holatni ziddiyatli qilardi.
    """
    if data.get("company_id") is not None:
        ok = (
            await db.execute(
                select(Company.id).where(
                    Company.id == data["company_id"], Company.archived_at.is_(None)
                )
            )
        ).scalar_one_or_none()
        if ok is None:
            raise HTTPException(
                status_code=422, detail="Bunday faol korxona reestrda yo'q"
            )
    if data.get("region_id") is not None:
        ok = (
            await db.execute(
                select(CatalogItem.id).where(
                    CatalogItem.id == data["region_id"],
                    CatalogItem.type == CatalogItemType.REGION,
                    CatalogItem.is_active.is_(True),
                )
            )
        ).scalar_one_or_none()
        if ok is None:
            raise HTTPException(status_code=422, detail="Bunday faol viloyat katalogda yo'q")


async def _normalize_skills(db: AsyncSession, data: dict) -> None:
    """Ko'nikmalar katalog orqali kanonik nomga (3-bosqich). Afzal ro'yxatdan
    majburiyda bor nom olib tashlanadi — bitta ko'nikma ikki marta sanalmasin."""
    keys = [k for k in ("required_skills", "preferred_skills") if data.get(k) is not None]
    if not keys:
        return
    amap = await skill_catalog.alias_map(db)
    for k in keys:
        data[k] = skill_catalog.normalize_list(data[k], amap)
    if data.get("preferred_skills") is not None and data.get("required_skills") is not None:
        req = {skill_catalog.key(n) for n in data["required_skills"]}
        data["preferred_skills"] = [
            n for n in data["preferred_skills"] if skill_catalog.key(n) not in req
        ]


async def create(db: AsyncSession, officer: User, payload: JobCreate) -> Job:
    data = payload.model_dump()
    await _validate_refs(db, data)
    await _normalize_skills(db, data)
    job = Job(created_by=officer.id, **data)
    db.add(job)
    await db.flush()
    _refresh_embedding(job)
    await db.flush()
    # `target_program` ni ham yuklaymiz: JobOut uni ichki joylashgan holda
    # kutadi va yuklanmagan munosabatga murojaat MissingGreenlet berardi.
    await db.refresh(job, ["created_at", "updated_at", "target_program"])
    return job


async def _guard_company_change(db: AsyncSession, job: Job, data: dict) -> None:
    """Vakansiyaning KORXONASINI almashtirishni rozilik bo'lsa RAD etadi.

    Talaba roziligini AYNAN shu korxona uchun beradi (qaror U). Vakansiya
    boshqa korxonaga o'tkazilsa, o'sha rozilik boshqa tashkilotga tegishli
    bo'lib qolardi — talaba hech qachon rozi bo'lmagan tashkilotga.

    `consent_service._scope_filter` bu holatni ALLAQACHON yopadi (korxona
    mos kelmasa rozilik topilmaydi). Bu yer IKKINCHI qatlam va u ANIQ
    XABAR beradi: aks holda xodim korxonani almashtirib, roziliklar
    sababsiz "yo'qolgani"ni ko'rardi.

    Yechim yo'li: yangi korxona uchun YANGI vakansiya ochiladi.
    """
    new_company = data.get("company_id")
    if "company_id" not in data or new_company == job.company_id:
        return

    from app.models.placement import ConsentRecord

    n = (
        await db.execute(
            select(func.count())
            .select_from(ConsentRecord)
            .where(
                ConsentRecord.job_id == job.id,
                ConsentRecord.revoked_at.is_(None),
            )
        )
    ).scalar_one()
    if n:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Bu vakansiyada {n} ta kuchdagi rozilik bor — korxonani "
                "almashtirib bo'lmaydi. Yangi korxona uchun yangi vakansiya "
                "oching."
            ),
        )


async def update(db: AsyncSession, viewer: User, job_id, payload: JobUpdate) -> Job:
    job = await get_or_404(db, job_id, viewer=viewer)
    data = payload.model_dump(exclude_unset=True)
    await _validate_refs(db, data)
    await _normalize_skills(db, data)
    await _guard_company_change(db, job, data)
    for field, value in data.items():
        setattr(job, field, value)
    await db.flush()
    # `target_program_id` ham embedding matniga kiradi — o'zgarsa qayta quriladi.
    if {
        "title", "description", "required_skills", "preferred_skills", "min_gpa",
        "min_language_level", "target_program_id",
    } & data.keys():
        _refresh_embedding(job)
        await db.flush()
    await db.refresh(job, ["updated_at", "target_program"])
    return job


async def applied_job_ids(
    db: AsyncSession, student: Student | None, job_ids: list[uuid.UUID]
) -> set[uuid.UUID]:
    """Shu talaba ariza bergan vakansiyalar to'plami.

    BITTA so'rov (N+1 emas) va faqat ko'rsatilayotgan sahifa uchun.
    `student` bo'lmasa bo'sh to'plam — xodim lentani ko'rsa "ariza
    berilgan" belgisi ma'nosiz.
    """
    if student is None or not job_ids:
        return set()
    rows = (
        await db.execute(
            select(Application.job_id).where(
                Application.student_id == student.id,
                Application.job_id.in_(job_ids),
            )
        )
    ).scalars()
    return set(rows)


async def list_active(db: AsyncSession, *, limit: int = 50, offset: int = 0) -> list[Job]:
    """Talabaga ko'rinadigan vakansiyalar — FAQAT ommaviy va faol.

    `visibility` filtri majburiy: PRIVATE vakansiya ommaviy ro'yxatda chiqmasligi
    kerak (reja §7). Batafsil (detail/search/export/publish) yo'llari Bosqich 3 da.
    """
    return list(
        (
            await db.execute(
                # `visible_jobs` ATAYLAB ishlatilmaydi: talaba lentasi FAQAT
                # ommaviy vakansiyalarni ko'rsatadi. Taklif qilingan yopiq
                # vakansiya lentaga chiqmasligi kerak — u talabaga alohida
                # ko'rsatiladi (reja §7).
                select(Job)
                .options(selectinload(Job.target_program))
                .where(Job.status == JobStatus.ACTIVE, Job.visibility == Visibility.PUBLIC)
                .order_by(Job.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
        ).scalars()
    )


async def staff_list(
    db: AsyncSession,
    viewer: User,
    *,
    status: JobStatus | None = None,
    visibility: Visibility | None = None,
    company_id: uuid.UUID | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[Job]:
    """Xodim ro'yxati — BARCHA holat va ko'rinish (ruxsati bo'lsa).

    Nega alohida funksiya kerak: admin panel ilgari TALABA lentasini
    (`list_active`) o'qirdi, ya'ni faqat `ACTIVE` + `PUBLIC` vakansiyalarni
    ko'rsatardi. Ko'rinish yoqilgandan keyin xodim O'ZI YARATGAN yopiq
    vakansiyani ham ko'rmasdan qolardi — funksional regressiya.

    Filtr `visible_jobs` orqali: `JOB_READ_PRIVATE` ruxsati bo'lmagan rol
    (masalan texnik admin) bu yerda ham yopiq vakansiyani ko'rmaydi.
    """
    q = visible_jobs(viewer).options(
        selectinload(Job.target_program), selectinload(Job.company)
    )
    if status is not None:
        q = q.where(Job.status == status)
    if visibility is not None:
        q = q.where(Job.visibility == visibility)
    if company_id is not None:
        q = q.where(Job.company_id == company_id)
    q = q.order_by(Job.created_at.desc()).limit(limit).offset(offset)
    jobs = list((await db.execute(q)).scalars())
    # Bosqich sonlari — bitta guruhlangan so'rov, faqat shu sahifa vakansiyalari.
    counts: dict = {}
    if jobs:
        rows = await db.execute(
            select(Application.job_id, Application.candidacy_status, func.count())
            .where(Application.job_id.in_([j.id for j in jobs]))
            .group_by(Application.job_id, Application.candidacy_status)
        )
        for job_id, st, n in rows:
            counts.setdefault(job_id, {})[st.value] = n
    signals = await _signals(db, Application.job_id.in_([j.id for j in jobs])) if jobs else {}
    for j in jobs:
        j.stage_counts = counts.get(j.id, {})
        j.feedback_new, j.interviews_overdue = signals.get(j.id, (0, 0))
    return jobs


# Xodimdan amal kutayotgan nomzodlik bosqichlari: rozilik berganni korxonaga
# yuborish, suhbat bo'lganning natijasini yozish.
ACTION_STAGES = (CandidacyStatus.CONSENTED, CandidacyStatus.INTERVIEW)


async def _signals(db: AsyncSession, scope) -> dict:
    """Vakansiya -> (ko'rilmagan korxona fikri, natijasi yozilmagan O'TGAN suhbat)."""
    from app.models.application import EmployerFeedback, Interview

    now = datetime.now(UTC)
    out: dict = {}
    feedback = await db.execute(
        select(Application.job_id, func.count())
        .join(EmployerFeedback, EmployerFeedback.application_id == Application.id)
        .where(EmployerFeedback.handled_at.is_(None), scope)
        .group_by(Application.job_id)
    )
    for job_id, n in feedback:
        out[job_id] = (n, 0)
    overdue = await db.execute(
        select(Application.job_id, func.count())
        .join(Interview, Interview.application_id == Application.id)
        .where(Interview.status == "SCHEDULED", Interview.scheduled_at < now, scope)
        .group_by(Application.job_id)
    )
    for job_id, n in overdue:
        out[job_id] = (out.get(job_id, (0, 0))[0], n)
    return out


async def attention(db: AsyncSession, viewer: User) -> dict:
    """Yon ustundagi "Vakansiyalar" soni — sahifa signal bilan belgilaydigan
    ishning AYNAN yig'indisi (faol vakansiyalar, butun bo'lim).

    Ilgari belgi xodimning O'Z korxona fikrlari + 7 kunlik suhbatlarini
    sanardi, sahifa esa boshqa narsani belgilardi: "4" der, ish ko'rinmasdi.
    """
    active = visible_jobs(viewer).where(Job.status == JobStatus.ACTIVE).with_only_columns(Job.id)
    scope = Application.job_id.in_(active)
    stages = await db.scalar(
        select(func.count()).select_from(Application)
        .where(scope, Application.candidacy_status.in_(ACTION_STAGES))
    )
    signals = await _signals(db, scope)
    feedback = sum(f for f, _ in signals.values())
    overdue = sum(o for _, o in signals.values())
    return {"jami": stages + feedback + overdue, "kechikkan": overdue}


async def apply(db: AsyncSession, viewer: User, student: Student, job_id) -> Application:
    """Talabaning o'z arizasi (Quick Apply) — FAQAT ommaviy vakansiyaga.

    YOPIQ vakansiya taklif orqali to'ldiriladi, o'z-o'ziga ariza orqali emas.
    Bu shunchaki qoida emas, balki ZARURAT: `invited_at` ustuni "talaba xabardor"
    invariantini ushlab turadi va yopiq vakansiyani ko'rish huquqi ham shunga
    tayanadi. Agar talaba yopiq vakansiyaga ariza topshirib o'ziga `invited_at`
    yozib olsa, u O'ZIGA KO'RISH HUQUQINI YARATIB olardi.

    `visible_jobs` `student` ni OLMAYDI: ariza topshirish yo'lida taklif
    istisnosi qo'llanilmaydi — aks holda halqa hosil bo'lardi.
    """
    # Reestrda tasdiqlanmagan talaba ariza BERMAYDI (0017): pochta so'ralmay
    # qolgach, ID ni bilgan har kim hisob ocha oladi — tekshiruvsiz odam
    # korxonaga TTPU talabasi sifatida ketib qolardi.
    await registry_service.require_verified(db, student, detail_key="registry.readonly_student")
    job = await get_or_404(db, job_id, viewer=viewer)
    if job.visibility is not Visibility.PUBLIC:
        # Mavjud bo'lmagan vakansiya bilan BIR XIL javob — orakul bo'lmasin.
        raise HTTPException(status_code=404, detail=_NOT_FOUND)
    if job.status != JobStatus.ACTIVE:
        raise HTTPException(status_code=409, detail="Vakansiya faol emas")
    if job.deadline is not None and job.deadline < datetime.now(TZ).date():
        # Muddat — Toshkent kuni (qaror IN). Ilgari faqat kanal e'loni
        # muddatga qarardi, ariza esa muddatdan keyin ham qabul qilinardi.
        raise HTTPException(status_code=409, detail=t("job.deadline_passed"))
    existing = (
        await db.execute(
            select(Application).where(
                Application.job_id == job.id, Application.student_id == student.id
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        if (
            existing.candidacy_status is CandidacyStatus.INTERNAL
            and existing.invited_at is None
        ):
            # ICHKI nomzodlikni TALABANING O'Z arizasi bilan BIRLASHTIRAMIZ.
            #
            # QABUL SINOVIDA TOPILGAN: AI saralashi talabani tanlagan bo'lsa,
            # uning o'zi shu vakansiyaga ariza topshira olmasdi — "siz
            # allaqachon ariza topshirgansiz" degan 409 olardi. Ikki jihatdan
            # noto'g'ri:
            #
            #   1. YOLG'ON: talaba hech qanday ariza topshirmagan. `INTERNAL`
            #      — bu XODIMNING ichki tayyorgarligi;
            #   2. OSHKORA: `INTERNAL` ning butun maqsadi — talaba bilmasligi
            #      (reja §3, §8). Xabar esa aynan shuni aytib qo'yardi.
            #
            # Mavjud qator SAQLANADI: unda AI bahosi va sabablari bor, yangi
            # qator yaratish ularni yo'qotardi.
            existing.candidacy_status = CandidacyStatus.INVITED
            existing.invited_at = datetime.now(UTC)
            # Hodisa YOZILADI: voronka hisoboti bosqichlarni `status_events`
            # dan sanaydi (joriy holatdan emas), ya'ni busiz bu talaba
            # "taklif qilingan" kogortasiga umuman tushmasdi.
            audit.status_event(
                db, entity_type="application", entity_id=existing.id,
                old_status=CandidacyStatus.INTERNAL.value,
                new_status=CandidacyStatus.INVITED.value,
                source="web", reason="talaba o'zi ariza topshirdi",
            )
            await db.flush()
            await db.refresh(existing)
            return existing
        raise HTTPException(status_code=409, detail="Siz bu vakansiyaga allaqachon ariza topshirgansiz")
    # INVARIANT: `invited_at IS NOT NULL` <=> talaba bu nomzodlikdan XABARDOR.
    # Talaba o'zi ariza topshirganda u, tabiiyki, xabardor — shuning uchun vaqt
    # shu yerda qo'yiladi ("o'zini o'zi taklif qildi"). AI saralashi yaratgan
    # nomzodlik esa `INTERNAL` bo'lib, `invited_at` NULL qoladi va talabaga
    # KO'RINMAYDI (reja §3, §8).
    application = Application(
        job_id=job.id,
        student_id=student.id,
        candidacy_status=CandidacyStatus.INVITED,
        invited_at=datetime.now(UTC),
    )
    try:
        # Savepoint: ikki marta bosish (parallel so'rov) `uq_application_job_student`
        # ni buzsa 500 emas, "allaqachon topshirgansiz" — va chaqiruvchining
        # tranzaksiyasi buzilmaydi.
        async with db.begin_nested():
            db.add(application)
            await db.flush()
    except IntegrityError:
        raise HTTPException(
            status_code=409, detail="Siz bu vakansiyaga allaqachon ariza topshirgansiz"
        ) from None
    await db.refresh(application)
    return application


async def list_candidates(
    db: AsyncSession, viewer: User, job_id, *, limit: int = 50, offset: int = 0
) -> list[CandidateRow]:
    """Mas'ul xodim uchun — saralangan nomzodlar (de-anonimlashtirilgan), ball bo'yicha.

    Har nomzodga IZOH qo'shiladi (3-bosqich): qaysi talab bajarilgan, qaysi
    ma'lumot yetishmaydi, dalil nima. Izoh AI chaqiruvisiz, joriy profildan.
    """
    # Lokal import: `assessment_service` vakansiya ko'rinishi uchun shu
    # modulga tayanadi — yuqorida import qilinsa aylanma bo'lardi.
    from app.services import assessment_service

    await get_or_404(db, job_id, viewer=viewer)
    apps = list(
        (await db.execute(
            select(Application)
            # Yo'nalish nomi, ko'nikma, loyiha va hujjatlar (dalil) — yuklanmasa
            # async sessiyada lazy load -> MissingGreenlet.
            .options(*assessment_service.student_loads())
            .where(
                Application.job_id == job_id,
                or_(
                    Application.ai_shortlisted_at.is_not(None),
                    Application.candidacy_status.in_(_ADVANCED_STATUSES),
                ),
            )
            .order_by(Application.match_score.desc().nulls_last())
            .limit(limit)
            .offset(offset)
        )).scalars()
    )
    explained = await assessment_service.explanations(db, apps)
    from app.services import hiring_service

    ids = [a.id for a in apps]
    interviews = await hiring_service.interviews_for(db, ids)
    feedback = await hiring_service.latest_feedback(db, ids)
    out: list[CandidateRow] = []
    for a in apps:
        s = a.student
        out.append(
            CandidateRow(
                application_id=a.id,
                student_id=s.id,
                student_name=f"{s.first_name} {s.last_name}",
                student_id_number=s.student_id_number,
                program=s.program,
                current_gpa=float(s.current_gpa) if s.current_gpa is not None else None,
                graduation_year=s.graduation_year,
                course_year=s.course_year,
                language_level=s.language_level,
                verified_skills=[sk.skill_name for sk in s.skills if sk.is_verified],
                match_score=float(a.match_score) if a.match_score is not None else None,
                ai_reasoning=a.ai_reasoning,
                ai_shortlisted_at=a.ai_shortlisted_at,
                candidacy_status=a.candidacy_status,
                explanation=explained.get(a.id),
                interviews=interviews.get(a.id, []),
                employer_feedback=feedback.get(a.id, []),
                outcome_reason_code=a.outcome_reason_code,
                offer_details=a.offer_details,
            )
        )
    return out


async def list_my_applications(db: AsyncSession, student: Student) -> list[MyApplicationOut]:
    rows = (
        await db.execute(
            select(Application)
            .options(selectinload(Application.job))
            # Ichki tayyorlash (INTERNAL, `invited_at IS NULL`) talabaga
            # KO'RSATILMAYDI — aks holda u hech qachon xabardor qilinmagan
            # nomzodlikni "arizalarim"da ko'rib qolardi (reja §8 qabul mezoni).
            .where(
                Application.student_id == student.id,
                Application.invited_at.is_not(None),
            )
            .order_by(Application.created_at.desc())
        )
    ).scalars()
    rows = list(rows)
    from app.services import hiring_service

    interviews = await hiring_service.interviews_for(db, [a.id for a in rows])
    upcoming = {
        app_id: next((iv for iv in ivs if iv.status == "SCHEDULED"), None)
        for app_id, ivs in interviews.items()
    }
    return [
        MyApplicationOut(
            id=a.id,
            created_at=a.created_at,
            updated_at=a.updated_at,
            job_id=a.job_id,
            student_id=a.student_id,
            match_score=float(a.match_score) if a.match_score is not None else None,
            ai_reasoning=a.ai_reasoning,
            candidacy_status=a.candidacy_status,
            job_title=a.job.title,
            company_name=a.job.company_name,
            next_interview=upcoming.get(a.id),
        )
        for a in rows
    ]
