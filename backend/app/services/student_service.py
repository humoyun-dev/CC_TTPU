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
from app.models.catalog import CatalogItem
from app.models.enums import CatalogItemType, DataSource, SurveySource
from app.models.student import Student, StudentSkill
from app.models.user import User
from app.schemas.student import SkillIn, StudentOnboarding, StudentProfileUpdate
from app.schemas.survey import SurveyIn
from app.services import survey_service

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
    return (
        f"Yo'nalish: {program_name}. "
        f"GPA: {student.current_gpa}. Bitiruv yili: {student.graduation_year}. "
        f"Til darajasi: {student.language_level.value if student.language_level else '—'}. "
        f"Ko'nikmalar: {skills}. "
        f"{student.bio or ''}".strip()
    )


async def _safe_embed(text: str) -> list[float] | None:
    try:
        return await get_ai_provider().embed_text(text)
    except Exception as exc:  # noqa: BLE001 — embedding ixtiyoriy, profil saqlanishi shart
        logger.warning("profile_embedding qurilmadi: %s", exc)
        return None


async def build_embedding(db: AsyncSession, student: Student) -> list[float] | None:
    """Vektorni HISOBLAYDI — faqat WORKER chaqiradi (`embedding_tasks`)."""
    name = await _program_name(db, student.program_id)
    return await _safe_embed(_profile_text(student, name))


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


async def get_by_user(db: AsyncSession, user_id, *, required: bool = True) -> Student | None:
    student = (
        await db.execute(
            select(Student)
            .options(selectinload(Student.skills), selectinload(Student.program))
            .where(Student.user_id == user_id)
        )
    ).scalar_one_or_none()
    if student is None and required:
        raise HTTPException(status_code=404, detail="Talaba profili to'ldirilmagan")
    return student


async def onboard(db: AsyncSession, user: User, payload: StudentOnboarding) -> Student:
    if await get_by_user(db, user.id, required=False) is not None:
        raise HTTPException(status_code=409, detail="Profil allaqachon mavjud")
    dup = (
        await db.execute(
            select(Student.id).where(Student.student_id_number == payload.student_id_number)
        )
    ).scalar_one_or_none()
    if dup is not None:
        raise HTTPException(status_code=409, detail="Bu talaba ID raqami band")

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
        raise HTTPException(status_code=422, detail="Bunday faol yo'nalish katalogda yo'q")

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
        phone_number=payload.phone_number,
        bio=payload.bio,
    )
    student.skills = []
    db.add(student)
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
                detail="Yo'nalish tasdiqlangan — o'zgartirish uchun bandlik "
                       "bo'limiga murojaat qiling",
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
                status_code=422, detail="Bunday faol yo'nalish katalogda yo'q"
            )

    for field, value in data.items():
        setattr(student, field, value)
    await db.flush()
    _refresh_embedding(student)
    await db.flush()
    return await get_by_user(db, user.id)


async def add_skill(db: AsyncSession, user: User, payload: SkillIn) -> Student:
    student = await get_by_user(db, user.id)
    exists = any(s.skill_name.lower() == payload.skill_name.lower() for s in student.skills)
    if exists:
        raise HTTPException(status_code=409, detail="Bu ko'nikma allaqachon qo'shilgan")
    student.skills.append(
        StudentSkill(
            skill_name=payload.skill_name,
            proficiency_level=payload.proficiency_level,
            is_verified=False,
        )
    )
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
    course_year: int | None = None,
    employment_status=None,
    language_level=None,
    min_gpa: float | None = None,
    skill: str | None = None,
    verified_skills_only: bool = False,
    include_archived: bool = False,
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
        selectinload(Student.skills), selectinload(Student.program)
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
    if program_id is not None:
        stmt = stmt.where(Student.program_id == program_id)
    if graduation_year is not None:
        stmt = stmt.where(Student.graduation_year == graduation_year)
    if course_year is not None:
        stmt = stmt.where(Student.course_year == course_year)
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
    stmt = (
        stmt.order_by(Student.current_gpa.desc(), Student.last_name)
        .limit(limit)
        .offset(offset)
    )
    return list((await db.execute(stmt)).scalars())
