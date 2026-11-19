"""Talaba biznes mantiq qatlami — profil (onboarding + update), ko'nikmalar,
profil embeddingi.

profile_embedding PII'siz matndan quriladi (ism/telefon KIRMAYDI). Embedding
chaqirig'i best-effort — Gemini yo'q/ishlamasa profil baribir saqlanadi
(embedding None qoladi, M3 saralashда qayta urinish).
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.ai_pipeline.factory import get_ai_provider
from app.core import academic
from app.core.i18n import t
from app.core.config import settings
from app.models.catalog import CatalogItem
from app.models.enums import (
    CatalogItemType,
    DataSource,
    NotificationChannel,
    SkillSource,
    SurveySource,
)
from app.models.student import Student, StudentProject, StudentSkill
from app.models.user import User
from app.schemas.student import ProjectIn, SkillIn, StudentOnboarding, StudentProfileUpdate
from app.schemas.survey import SurveyIn
from app.services import memory_service, outbox_service, registry_service, skill_catalog, survey_service

logger = logging.getLogger("ttpu.student")


async def _program_name(db: AsyncSession, program_id) -> str:
    """Yo'nalish nomini ANIQ so'rov bilan oladi.

    `student.program` atributiga to'g'ridan-to'g'ri murojaat qilinmaydi: obyekt
    `db.add()` bilan kelgan bo'lsa (onboard yo'li) munosabat yuklanmagan bo'ladi
    va lazy load async sessiyada `MissingGreenlet` beradi. `lazy="selectin"` ham
    bu holatni qoplamaydi — u faqat SO'ROV orqali yuklanganda ishlaydi.
    """
    return (
        await db.execute(select(CatalogItem.name_uz).where(CatalogItem.id == program_id))
    ).scalar_one()


def _profile_text(student: Student, program_name: str) -> str:
    """PII'siz profil matni — embedding uchun.

    Yo'nalish KATALOG NOMIDAN olinadi (`Kompyuter injiniringi`), ilgarigi enum
    KODIdan (`COMPUTER_ENGINEERING`) emas: inson tilidagi nom semantik qidiruvda
    ancha aniq. Eski vektorlar kod bilan qurilgani uchun 0006 dan keyin
    `python scripts/reembed.py` ishga tushirilishi SHART — aks holda eski va
    yangi vektorlar bir indeksda aralashib ball jimgina siljiydi.
    """
    skills = ", ".join(s.skill_name for s in student.skills) or "—"
    # Loyihalar (3-bosqich): sarlavha va ko'nikmalar — semantik qidiruv
    # uchun kuchli signal. Tavsif ATAYLAB yo'q: uzun erkin matn vektorni
    # yo'nalish/ko'nikmadan ko'ra ko'proq tortib ketardi.
    #
    # Loyihasi YO'Q talabada qism umuman qo'shilmaydi: "Loyihalar: —"
    # hamma talabaning matn izini (`embedding_hash`) o'zgartirib, bir tikda
    # BARCHA vektorni qayta so'ratardi — bulutli AI'da bu to'g'ridan-to'g'ri
    # pul (qaror HJ).
    projects = "; ".join(
        f"{p.title} ({', '.join(p.skills)})" if p.skills else p.title
        for p in student.projects
    )
    return (
        f"Yo'nalish: {program_name}. "
        # GPA/yil 0022 dan beri ixtiyoriy: "None" matni vektorga tushmasin.
        f"GPA: {_or_dash(student.current_gpa)}. Bitiruv yili: {_or_dash(student.graduation_year)}. "
        f"Til darajasi: {student.language_level.value if student.language_level else '—'}. "
        f"Ko'nikmalar: {skills}. "
        + (f"Loyihalar: {projects}. " if projects else "")
        + f"{student.bio or ''}"
    ).strip()


def _or_dash(value) -> str:
    return "—" if value is None else str(value)


async def _safe_embed(text: str) -> list[float] | None:
    try:
        return await get_ai_provider().embed_text(text)
    except Exception as exc:  # noqa: BLE001 — embedding ixtiyoriy, profil saqlanishi shart
        logger.warning("profile_embedding qurilmadi: %s", exc)
        return None


async def embedding_text(db: AsyncSession, student: Student) -> str:
    """Vektor quriladigan MATN — worker uni izlash uchun ham ishlatadi."""
    return _profile_text(student, await _program_name(db, student.program_id))


async def build_embedding(db: AsyncSession, student: Student) -> list[float] | None:
    """Vektorni HISOBLAYDI — faqat WORKER chaqiradi (`embedding_tasks`)."""
    return await _safe_embed(await embedding_text(db, student))


def _refresh_embedding(student: Student) -> None:
    """Vektorni ESKIRGAN deb belgilaydi. AI chaqiruvi YO'Q.

    NEGA SO'ROV ICHIDA HISOBLANMAYDI: embedding TASHQI AI xizmatiga
    tarmoq chaqiruvi (odatda 200-800 ms). Uni yozish yo'lida qoldirish
    uch narsani buzardi:

      - TEZLIK: eng tez saqlash ham AI qancha javob bersa shuncha kutadi;
      - SIG'IM: kutayotgan so'rov worker'ni va DB ulanishini band qiladi,
        ommaviy kunda navbat shu yerda to'planadi;
      - ISHONCHLILIK: AI sekinlashsa yoki rate-limit bersa TALABA ko'radi,
        garchi vektor uning ishiga aloqador bo'lmasa ham (u faqat
        saralash uchun).

    Belgi ma'lumot bilan BIR tranzaksiyada yoziladi, ya'ni navbat (redis)
    o'chsa ham vazifa DB'da turaveradi (migratsiya 0013).

    ESKI VEKTOR O'CHIRILMAYDI: yangisi hisoblanguncha talaba pgvector
    saralashida qoladi. Aks holda har bio tahriridan keyin u bir necha
    daqiqaga ro'yxatdan tushib ketardi.
    """
    student.embedding_stale_at = datetime.now(UTC)


refresh_embedding = _refresh_embedding  # ro'yxatdan o'tish anketasi uchun (0022)


def apply_registry_match(student: Student, match: registry_service.RegistryMatch) -> None:
    """Reestr natijasini profilga yozadi. Web onboarding ham, bot anketasi ham.

    Kurs REESTRDAN olinadi, agar talaba aytmagan bo'lsa. Ismni ALMASHTIRMAYMIZ:
    reestrda u bitta satr ("FAMILIYA ISM OTASINING ISMI") va uni ism/familiyaga
    bo'lish taxmin bo'lardi — bir nechta so'zli familiyalarda xato beradi.
    """
    if match.verified and match.entry is not None:
        student.registry_entry_id = match.entry.id
        student.registry_matched_at = datetime.now(UTC)
        if student.cohort_year is None and match.entry.course_year:
            # Reestrdagi kurs IMPORT paytidagi holat — cohort shu sanaga
            # nisbatan hisoblanadi, aks holda keyingi o'quv yilida eskirardi.
            student.cohort_year = academic.cohort_from_course(
                match.entry.course_year, at=match.entry.created_at
            )


async def assign_login(db: AsyncSession, user: User, student_id_number: str) -> None:
    """WEB'GA KIRISH NOMI = talaba ID (migratsiya 0017).

    Xodimning `username` i bilan to'qnashsa TEGILMAYDI: begona hisobning
    login nomini o'g'irlagandan ko'ra talabani pochta/Telegram bilan
    qoldirgan ma'qul. Bu juda kam uchraydi va xodim ko'radi.
    """
    login_name = registry_service.normalize_id(student_id_number).lower()
    taken = (
        await db.execute(select(User.id).where(User.username == login_name))
    ).scalar_one_or_none()
    if user.username is None and taken is None:
        user.username = login_name[:50]
    elif taken is not None:
        logger.warning(
            "talaba ID login nomi band, tegilmadi: %s (talaba %s)", login_name, student_id_number,
        )


async def get_by_user(db: AsyncSession, user_id, *, required: bool = True) -> Student | None:
    student = (
        await db.execute(
            select(Student)
            .options(
                selectinload(Student.skills),
                selectinload(Student.program),
                selectinload(Student.projects),
            )
            .where(Student.user_id == user_id)
        )
    ).scalar_one_or_none()
    if student is None and required:
        raise HTTPException(status_code=404, detail=t("student.no_profile"))
    return student


async def _notify_registry_unverified(
    db: AsyncSession, user: User, student: Student
) -> None:
    """Reestrda tasdiqlanmagan talabaga "shaxsan kelib tasdiqlang" xabari.

    Topilmadi va "bir nechta mos qator" uchun BITTA matn: talabaning amali
    ikkalasida ham bir xil — kelib tasdiqlash. Farq XODIMGA kerak, unga esa
    reestr izlashi ko'rsatadi, bildirishnoma emas.
    """
    channel = (
        NotificationChannel.TELEGRAM if user.telegram_id else NotificationChannel.EMAIL
    )
    await outbox_service.enqueue(
        db,
        channel=channel,
        recipient_user_id=user.id,
        template_key="notify.registry_unverified",
        # Talaba bo'yicha BITTA xabar: profil bir marta yaratiladi, lekin
        # tranzaksiya qayta urinishi ikkinchi qator yozmasin.
        dedup_key=f"registry:{student.id}:unverified",
        payload={"office": settings.REGISTRY_VERIFY_OFFICE},
        language=user.language,
    )


async def onboard(db: AsyncSession, user: User, payload: StudentOnboarding) -> Student:
    if await get_by_user(db, user.id, required=False) is not None:
        raise HTTPException(status_code=409, detail=t("student.profile_exists"))
    dup = (
        await db.execute(
            select(Student.id).where(
                registry_service.same_id(Student.student_id_number, payload.student_id_number)
            ).limit(1)
        )
    ).scalar_one_or_none()
    if dup is not None:
        raise HTTPException(status_code=409, detail=t("student.id_taken"))

    # Yo'nalish katalogda va FAOL bo'lishi shart. FK o'zi ham to'xtatadi, lekin
    # xom IntegrityError o'rniga tushunarli 422 beramiz — va nofaol (o'tgan
    # yildagi) yo'nalishni yangi talaba tanlay olmasin.
    program_ok = (
        await db.execute(
            select(CatalogItem.id).where(
                CatalogItem.id == payload.program_id,
                CatalogItem.type == CatalogItemType.PROGRAM,
                CatalogItem.is_active.is_(True),
            )
        )
    ).scalar_one_or_none()
    if program_ok is None:
        raise HTTPException(status_code=422, detail=t("catalog.program_inactive"))

    # ANIQ sanab beriladi, `**payload.model_dump()` EMAS: sxemada `Student`
    # ustuni bo'lmagan maydonlar ham bor (so'rovnoma javoblari) va splat ularni
    # konstruktorga uzatib `TypeError` berardi.
    student = Student(
        user_id=user.id,
        student_id_number=payload.student_id_number,
        first_name=payload.first_name,
        last_name=payload.last_name,
        program_id=payload.program_id,
        current_gpa=payload.current_gpa,
        graduation_year=payload.graduation_year,
        course_year=payload.course_year,
        birth_date=payload.birth_date,
        phone_number=payload.phone_number,
        bio=payload.bio,
    )
    student.skills = []

    # ── Reestr tekshiruvi (migratsiya 0016) ────────────────────────────
    #
    # SHU YERDA, endpointda emas: bot ham, web ham `onboard()` dan
    # o'tadi. Endpointga qo'ysak, ikki kanalning biri tekshiruvsiz
    # qolardi — bot birlamchi kanal bo'lgani uchun aynan u.
    #
    # To'siq YO'Q: topilmagan talaba ham ro'yxatdan o'tadi. Uning o'rniga
    # pastda xabar navbatga qo'yiladi — "shaxsan kelib tasdiqlang".
    match = await registry_service.lookup(
        db, payload.student_id_number,
        first_name=payload.first_name, last_name=payload.last_name,
        birth_date=payload.birth_date,
    )
    apply_registry_match(student, match)

    db.add(student)
    await assign_login(db, user, payload.student_id_number)
    await db.flush()

    # Qaror K: so'rovnoma ro'yxatdan o'tish javoblaridan AVTOMATIK yaratiladi —
    # SHU tranzaksiyada, ya'ni ro'yxatdan o'tgan talabada so'rovnoma hech qachon
    # yo'q bo'lmaydi. `idempotency_key` qayta urinishda dublikat yaratmaydi.
    await survey_service.record(
        db,
        student.id,
        SurveyIn(
            status=payload.employment_status,
            company_name=payload.employment_company,
            position=payload.employment_position,
            seeking_goal=payload.seeking_goal,
            idempotency_key=f"{student.id}:reg",
        ),
        source=SurveySource.REGISTRATION,
    )

    # Tasdiqlanmagan talabaga XABAR. Jim qoldirsak, u o'zini to'liq
    # ro'yxatdan o'tgan deb hisoblar va nega ro'yxatlarga tushmayotganini
    # bilmasdi. `dedup_key` talaba bo'yicha — qayta urinishda takroriy
    # xabar ketmaydi.
    #
    # REESTR BO'SH bo'lsa xabar KETMAYDI: hech kim solishtirilmagan, ya'ni
    # "sizni tasdiqlab bo'lmadi" degani YOLG'ON bo'lardi va yangi
    # o'rnatilgan tizim birinchi importgacha HAR talabani 213-xonaga
    # yuborib, markazni bosib ketardi. To'siq bilan bir xil qoida
    # (`require_verified`) — ikkalasi ham reestr to'ldirilganda yoqiladi.
    if student.registry_matched_at is None and await registry_service.has_data(db):
        await _notify_registry_unverified(db, user, student)

    _refresh_embedding(student)
    await db.flush()
    return await get_by_user(db, user.id)  # server-default vaqt maydonlari + skills bilan


async def update_profile(
    db: AsyncSession, user: User, payload: StudentProfileUpdate
) -> Student:
    student = await get_by_user(db, user.id)
    data = payload.model_dump(exclude_unset=True)

    if "program_id" in data and data["program_id"] != student.program_id:
        # Xodim tasdiqlagandan keyin yo'nalish QULFLANADI: aks holda talaba
        # tasdiqlangan profilni o'zgartirib, korxonaga tekshirilmagan ma'lumot
        # ketishiga yo'l ochardi (qaror I).
        if student.data_source == DataSource.STAFF_VERIFIED:
            raise HTTPException(
                status_code=409,
                detail=t("student.program_locked"),
            )
        program = (
            await db.execute(
                select(CatalogItem).where(
                    CatalogItem.id == data["program_id"],
                    CatalogItem.type == CatalogItemType.PROGRAM,
                    CatalogItem.is_active.is_(True),
                )
            )
        ).scalar_one_or_none()
        if program is None:
            raise HTTPException(
                status_code=422, detail=t("catalog.program_inactive")
            )

    for field, value in data.items():
        setattr(student, field, value)
    await db.flush()
    _refresh_embedding(student)
    await db.flush()
    return await get_by_user(db, user.id)


async def add_skill(db: AsyncSession, user: User, payload: SkillIn) -> Student:
    """Ko'nikma — katalog orqali kanonik nomga ("python3" -> "Python")."""
    student = await get_by_user(db, user.id)
    name = skill_catalog.canonical(payload.skill_name, await skill_catalog.alias_map(db))
    if any(skill_catalog.key(s.skill_name) == skill_catalog.key(name) for s in student.skills):
        raise HTTPException(status_code=409, detail=t("student.skill_exists"))
    student.skills.append(
        StudentSkill(
            skill_name=name[:100],
            proficiency_level=payload.proficiency_level,
            is_verified=False,
            source=SkillSource.SELF.value,
        )
    )
    await db.flush()
    _refresh_embedding(student)
    await db.flush()
    return await get_by_user(db, user.id)


async def delete_skill(db: AsyncSession, user: User, skill_id) -> Student:
    """Talaba o'z ko'nikmasini o'chiradi — asosan CV noto'g'ri o'qiganini
    tuzatish uchun (reja 3-bosqich: "talaba noto'g'ri ajratilgan ma'lumotni
    tuzatishi mumkin"). Egalik tekshiriladi: faqat o'z profilidagi qator."""
    student = await get_by_user(db, user.id)
    skill = next((s for s in student.skills if s.id == skill_id), None)
    if skill is None:
        raise HTTPException(status_code=404, detail=t("student.skill_not_found"))
    student.skills.remove(skill)
    await db.flush()
    _refresh_embedding(student)
    await db.flush()
    return await get_by_user(db, user.id)


async def add_project(db: AsyncSession, user: User, payload: ProjectIn) -> Student:
    student = await get_by_user(db, user.id)
    data = payload.model_dump()
    data["skills"] = await skill_catalog.normalize(db, data["skills"])
    data["title"] = data["title"].strip()
    student.projects.append(StudentProject(**data))
    await db.flush()
    _refresh_embedding(student)
    await db.flush()
    return await get_by_user(db, user.id)


async def delete_project(db: AsyncSession, user: User, project_id) -> Student:
    student = await get_by_user(db, user.id)
    project = next((p for p in student.projects if p.id == project_id), None)
    if project is None:
        raise HTTPException(status_code=404, detail=t("student.project_not_found"))
    student.projects.remove(project)
    await db.flush()
    _refresh_embedding(student)
    await db.flush()
    return await get_by_user(db, user.id)


# ── Xodim uchun qidiruv (reja §8) ──────────────────────────────────────────

async def staff_search(
    db: AsyncSession,
    *,
    q: str | None = None,
    program_id=None,
    graduation_year: int | None = None,
    degree_level: str | None = None,
    course_year: int | None = None,
    graduated: bool | None = None,
    employment_status=None,
    language_level=None,
    min_gpa: float | None = None,
    skill: str | None = None,
    verified_skills_only: bool = False,
    registry_verified: bool | None = None,
    region_id=None,
    include_archived: bool = False,
    newest_first: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> list[Student]:
    """Nomzodlar ro'yxatini yig'ish uchun talaba qidiruvi.

    Reja §8 filtrlari: yo'nalish, kurs, ish izlash holati, ko'nikma, til.
    Busiz xodim ro'yxatga kimni qo'shishini FAQAT AI saralagan nomzodlar
    orasidan tanlardi — ya'ni AI ko'rmagan talaba hech qachon ro'yxatga
    tushmasdi.

    `employment_status` so'rovnomadan olinadi (`is_job_seeking` hisoblanadigan
    qiymat emas, saqlanadigan maydon) — shuning uchun oxirgi so'rovnomaga
    JOIN qilinadi.
    """
    from app.models.placement import EmploymentSurvey

    stmt = select(Student).options(
        selectinload(Student.skills), selectinload(Student.program), selectinload(Student.region)
    )
    if not include_archived:
        stmt = stmt.where(Student.archived_at.is_(None))
    if q:
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Student.first_name.ilike(pattern),
                Student.last_name.ilike(pattern),
                Student.student_id_number.ilike(pattern),
            )
        )
    if registry_verified is not None:
        # Tasdiqlanmaganlar NAVBATI — xodim ularni chaqirib tasdiqlaydi.
        # `idx_students_unmatched` (0016) shu so'rov uchun qurilgan.
        stmt = stmt.where(
            Student.registry_matched_at.isnot(None)
            if registry_verified
            else Student.registry_matched_at.is_(None)
        )
    if program_id is not None:
        stmt = stmt.where(Student.program_id == program_id)
    if region_id is not None:
        stmt = stmt.where(Student.region_id == region_id)
    if graduation_year is not None:
        stmt = stmt.where(Student.graduation_year == graduation_year)
    if degree_level:
        stmt = stmt.where(Student.degree_level == degree_level)
    if course_year is not None:
        stmt = stmt.where(Student.course_year == course_year)
    if graduated is True:
        stmt = stmt.where(Student.course_year == academic.GRADUATED)
    elif graduated is False:
        # Bitirmaganlar: kursi noma'lum (cohort yo'q) talaba ham shu yerda — "bitirgan" deb
        # tasdiqlanmagan, alumni ro'yxatiga tushmasligi kerak.
        stmt = stmt.where(or_(Student.cohort_year.is_(None), Student.course_year < academic.GRADUATED))
    if language_level is not None:
        # CEFR — TARTIBLI enum: "B2 va yuqori" ma'nosini beradi. Tenglik
        # bo'lsa C1 talaba B2 talab qilingan qidiruvdan tushib qolardi.
        stmt = stmt.where(Student.language_level >= language_level)
    if min_gpa is not None:
        stmt = stmt.where(Student.current_gpa >= min_gpa)
    if skill:
        sq = select(StudentSkill.student_id).where(
            StudentSkill.skill_name.ilike(f"%{skill.strip()}%")
        )
        if verified_skills_only:
            sq = sq.where(StudentSkill.is_verified.is_(True))
        stmt = stmt.where(Student.id.in_(sq))
    if employment_status is not None:
        # Oxirgi so'rovnomadagi holat. Talabaning bir nechta so'rovnomasi
        # bo'lishi mumkin (append-only), shuning uchun ENG YANGISI olinadi.
        latest = (
            select(
                EmploymentSurvey.student_id,
                func.max(EmploymentSurvey.created_at).label("t"),
            )
            .group_by(EmploymentSurvey.student_id)
            .subquery()
        )
        stmt = stmt.where(
            Student.id.in_(
                select(EmploymentSurvey.student_id)
                .join(
                    latest,
                    (latest.c.student_id == EmploymentSurvey.student_id)
                    & (latest.c.t == EmploymentSurvey.created_at),
                )
                # Maydon nomi `status` — `employment_status` EMAS (model
                # `placement.EmploymentSurvey.status`).
                .where(EmploymentSurvey.status == employment_status)
            )
        )
    # Talabalar bo'limi — yangi ro'yxatdan o'tganlar tepada; nomzod qidiruvi — GPA.
    order = (
        (Student.created_at.desc(),) if newest_first
        else (Student.current_gpa.desc().nulls_last(), Student.last_name)
    )
    stmt = stmt.order_by(*order).limit(limit).offset(offset)
    return list((await db.execute(stmt)).scalars())


async def latest_statuses(db: AsyncSession, student_ids: list) -> dict:
    """Talabalar ro'yxati uchun: har talabaning OXIRGI so'rovnoma holati (bitta so'rov)."""
    from app.models.placement import EmploymentSurvey

    if not student_ids:
        return {}
    rows = await db.execute(
        select(EmploymentSurvey.student_id, EmploymentSurvey.status)
        .where(EmploymentSurvey.student_id.in_(student_ids))
        .distinct(EmploymentSurvey.student_id)
        .order_by(EmploymentSurvey.student_id, EmploymentSurvey.created_at.desc())
    )
    return {sid: status.value for sid, status in rows.all()}


async def group_names(db: AsyncSession, students: list) -> dict:
    """Talaba ID -> guruh (reestrdan). Reestr bilan bog'lanmagan talabada guruh yo'q."""
    from app.models.registry import StudentRegistryEntry

    entry_of = {s.id: s.registry_entry_id for s in students if s.registry_entry_id}
    if not entry_of:
        return {}
    rows = await db.execute(
        select(StudentRegistryEntry.id, StudentRegistryEntry.group_name)
        .where(StudentRegistryEntry.id.in_(set(entry_of.values())))
    )
    by_entry = {eid: g for eid, g in rows.all() if g}
    return {sid: by_entry[eid] for sid, eid in entry_of.items() if eid in by_entry}


async def staff_profile(db: AsyncSession, student_id) -> dict:
    """Admin panelidagi talaba profili — bitta sahifada hamma narsa.

    Reestr qatorlari (ism, sana) ham qaytariladi: reestrda topilmagan yoki
    ismi mos kelmagan talabani xodim shu yerda solishtirib, qo'lda tasdiqlaydi.
    """
    from app.models.application import Application
    from app.models.placement import EmploymentRequest
    from app.models.registration import RegistrationDraft
    from app.models.registry import StudentRegistryEntry
    from app.services import document_service, student_edit_service, survey_service

    student = (
        await db.execute(
            select(Student)
            .options(
                selectinload(Student.user), selectinload(Student.program), selectinload(Student.region),
                selectinload(Student.skills), selectinload(Student.languages),
                selectinload(Student.projects),
            )
            .where(Student.id == student_id)
        )
    ).scalar_one_or_none()
    if student is None:
        raise HTTPException(status_code=404, detail=t("student.not_found"))
    user = student.user
    verifier = await db.get(User, student.registry_verified_by) if student.registry_verified_by else None
    draft = await db.get(RegistrationDraft, student.user_id)
    entries = (
        await db.execute(
            select(StudentRegistryEntry).where(
                StudentRegistryEntry.student_id_number
                == registry_service.normalize_id(student.student_id_number),
                StudentRegistryEntry.is_active.is_(True),
            ).limit(3)
        )
    ).scalars().all()
    requests = (
        await db.execute(
            select(EmploymentRequest)
            .where(EmploymentRequest.student_id == student.id)
            .order_by(EmploymentRequest.created_at.desc())
        )
    ).scalars().all()
    apps = (
        await db.execute(
            select(Application)
            .options(selectinload(Application.job))
            .where(Application.student_id == student.id)
            .order_by(Application.created_at.desc())
        )
    ).scalars().all()
    return {
        "id": student.id,
        "user_id": student.user_id,
        "first_name": student.first_name,
        "last_name": student.last_name,
        "student_id_number": student.student_id_number,
        "birth_date": student.birth_date,
        "gender": student.gender.value if student.gender else None,
        "phone_number": student.phone_number,
        "email": user.corporate_email,
        "telegram_linked": user.telegram_id is not None,
        "login": user.username,
        "language": user.language.value,
        "program": student.program,
        "region": student.region,
        "course_year": student.course_year,
        "cohort_year": student.cohort_year,
        "graduation_year": student.graduation_year,
        "current_gpa": float(student.current_gpa) if student.current_gpa is not None else None,
        "language_level": student.language_level.value if student.language_level else None,
        "data_source": student.data_source.value,
        "share_with_employers": student.share_with_employers,
        "created_at": student.created_at,
        "updated_at": student.updated_at,
        "version": student_edit_service.version(student),
        "bio": student.bio,
        "work_mode": student.work_mode.value if student.work_mode else None,
        "available_from": student.available_from,
        "portfolio_url": student.portfolio_url,
        "registry": {
            "verified": student.registry_matched_at is not None,
            "verified_at": student.registry_matched_at,
            "verified_by": (verifier.username or verifier.corporate_email) if verifier else None,
            "check": (draft.answers or {}).get("registry_check") if draft else None,
            "entries": [
                {"full_name": e.full_name, "birth_date": e.birth_date, "group_name": e.group_name,
                 "course_year": e.course_year, "program_hint": e.program_hint}
                for e in entries
            ],
        },
        "registration": (
            {"step": draft.step, "completed_at": draft.completed_at,
             "suggestion": (draft.answers or {}).get("suggestion"),
             # Botdagi har javob — admin profili savol-javob ko'rinishida chizadi.
             "answers": dict(draft.answers or {})}
            if draft else None
        ),
        "surveys": await survey_service.history(db, student.id, limit=20),
        "requests": [
            {"id": r.id, "type": r.type.value, "status": r.status.value,
             "submitted_at": r.submitted_at, "staff_reply": r.staff_reply,
             "source": (r.draft_data or {}).get("source")}
            for r in requests
        ],
        "documents": await document_service.for_staff_view(db, student.id),
        "applications": [
            {"id": a.id, "job_id": a.job_id, "job_title": a.job.title, "company_name": a.job.company_name,
             "candidacy_status": a.candidacy_status.value, "match_score": a.match_score,
             "created_at": a.created_at}
            for a in apps
        ],
        "assistant_memory": await memory_service.staff_view(db, student.id),
        "skills": [
            {"id": s.id, "name": s.skill_name, "verified": s.is_verified, "source": s.source}
            for s in student.skills
        ],
        "languages": [
            {"id": x.id, "code": x.language_code, "level": x.level.value, "verified": x.is_verified}
            for x in student.languages
        ],
        "projects": [
            {"id": p.id, "title": p.title, "description": p.description, "url": p.url,
             "skills": list(p.skills)}
            for p in student.projects
        ],
    }



async def _students_with_users(db: AsyncSession, student_ids: list) -> list[Student]:
    return list(
        (
            await db.execute(
                select(Student)
                .options(selectinload(Student.user), selectinload(Student.program), selectinload(Student.region))
                .where(Student.id.in_(student_ids))
            )
        ).scalars()
    )


async def message_students(db: AsyncSession, student_ids: list, text: str, *, actor: User) -> dict:
    """Tanlangan talabalarga botda xabar (admin «Talabalar» amali, 0022).

    Outbox orqali — so'rov ichida Telegram'ga chiqilmaydi, qayta urinish va
    holat (yuborildi / xato) bildirishnomalar tizimida ko'rinadi. Telegramsiz
    talaba SANALADI, jimgina tashlanmaydi: xodim kimga yetmaganini bilsin.
    Matn oddiy matn bo'lib ketadi (parse_mode yo'q) — ekranlash kerak emas.
    """
    import uuid as _uuid

    from app.models.enums import NotificationChannel

    batch = _uuid.uuid4().hex[:12]
    queued, no_telegram = 0, []
    for st in await _students_with_users(db, student_ids):
        if not st.user.telegram_id:
            no_telegram.append(st.student_id_number)
            continue
        await outbox_service.enqueue(
            db, channel=NotificationChannel.TELEGRAM, recipient_user_id=st.user_id,
            template_key="notify.staff_message", dedup_key=f"staffmsg:{batch}:{st.id}",
            payload={"text": text}, language=st.user.language,
        )
        queued += 1
    from app.core import audit

    audit.record(
        db, action="student.message", actor=actor, target_type="student_batch", target_id=batch,
        meta={"queued": queued, "no_telegram": len(no_telegram), "text": text[:200]},
    )
    await db.flush()
    return {"queued": queued, "no_telegram": no_telegram}


# Talabalar ro'yxati eksporti — egasi (2026-10-15): Talaba ID, ism, familiya, yo'nalish, kurs, yosh,
# telefon, hudud (+ jins). Faqat Excel (qaror LN).
EXPORT_COLUMNS = (
    "student_id_number", "first_name", "last_name", "gender", "program",
    "course_year", "age", "phone_number", "region",
)
# ponytail: butun ro'yxat eksporti shu chegarada to'xtaydi (bitta so'rovda xotiraga olinadi);
# talabalar soni bir necha baravar oshsa — sahifalab yoki oqim bilan yoziladi.
EXPORT_CAP = 20_000


def _export_row(s: Student, lang: str, today) -> dict:
    from app.services import export_service as ex

    return {
        "student_id_number": s.student_id_number,
        "first_name": s.first_name,
        "last_name": s.last_name,
        "gender": ex.val_label("gender", s.gender, lang),
        "program": s.program.label(lang) if s.program else None,
        "course_year": ex.course_label(s.course_year, lang),
        "age": ex.age_years(s.birth_date, today),
        "phone_number": s.phone_number,
        "region": s.region.label(lang) if s.region else None,
    }


def _export_sorted(students: list[Student], lang: str) -> list[dict]:
    from app.core.academic import TZ

    today = datetime.now(TZ).date()
    ordered = sorted(students, key=lambda x: (x.last_name.casefold(), x.first_name.casefold()))
    return [_export_row(s, lang, today) for s in ordered]


async def export_rows(
    db: AsyncSession, student_ids: list, *, actor: User, lang: str = "uz"
) -> list[dict]:
    """TANLANGAN talabalar — Excel qatorlari. PII: kim yuklab olgani auditda qoladi."""
    from app.core import audit

    students = await _students_with_users(db, student_ids)
    audit.record(
        db, action="student.export", actor=actor, target_type="student_batch",
        target_id=None, meta={"count": len(students), "format": "xlsx", "scope": "selected"},
    )
    return _export_sorted(students, lang)


async def export_all_rows(db: AsyncSession, *, actor: User, lang: str = "uz", filters: dict) -> list[dict]:
    """Sahifadagi qidiruv va filtrlarga mos BARCHA talabalar (sahifalarsiz) — Excel qatorlari."""
    from app.core import audit

    students = await staff_search(db, **filters, limit=EXPORT_CAP, offset=0)
    audit.record(
        db, action="student.export", actor=actor, target_type="student_batch", target_id=None,
        meta={
            "count": len(students), "format": "xlsx", "scope": "all",
            # filtr QIYMATLARI emas, faqat nomlari: qidiruv matni shaxsiy ma'lumot bo'lishi mumkin.
            "filters": sorted(k for k, v in filters.items() if v not in (None, False, "")),
        },
    )
    return _export_sorted(students, lang)


async def latest_surveys(db: AsyncSession, student_ids: list) -> dict:
    """Har talabaning OXIRGI so'rovnomasi (holat, ish joyi, lavozim, javoblar) — bitta so'rov."""
    from app.models.placement import EmploymentSurvey

    if not student_ids:
        return {}
    rows = await db.execute(
        select(EmploymentSurvey)
        .where(EmploymentSurvey.student_id.in_(student_ids))
        .distinct(EmploymentSurvey.student_id)
        .order_by(EmploymentSurvey.student_id, EmploymentSurvey.created_at.desc())
    )
    return {sv.student_id: sv for sv in rows.scalars()}