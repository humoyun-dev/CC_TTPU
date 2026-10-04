"""Bandlik so'rovnomasi — biznes mantiq qatlami.

Bot va web SHU qatlamni ishlatadi; kanalga qarab alohida qoida yo'q (reja §6).

APPEND-ONLY: jadval UPDATE qilinmaydi. "Hozirgi holat" = eng oxirgi qator.
Yangi javob eski tarixni o'chirmaydi (reja §3) — shuning uchun `update()` yo'q.
"""
from __future__ import annotations

import logging
import uuid

from sqlalchemy import desc, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import SurveySource
from app.models.placement import EmploymentSurvey
from app.schemas.survey import SurveyIn

logger = logging.getLogger("ttpu.survey")


async def _by_idempotency_key(db: AsyncSession, key: str) -> EmploymentSurvey | None:
    return (
        await db.execute(
            select(EmploymentSurvey).where(EmploymentSurvey.idempotency_key == key)
        )
    ).scalar_one_or_none()


async def record(
    db: AsyncSession,
    student_id: uuid.UUID,
    payload: SurveyIn,
    *,
    source: SurveySource = SurveySource.SURVEY,
    recorded_by: uuid.UUID | None = None,
) -> EmploymentSurvey:
    """Yangi javobni yozadi. Takroriy `idempotency_key` YANGI qator yaratmaydi.

    `recorded_by=None` — talaba o'zi javob berdi. Xodim qayd etsa uning id'si
    yoziladi: hisobotlarda o'zi bildirgan bandlik bilan markaz tasdiqlagani
    ajratiladi (reja §12).
    """
    if payload.idempotency_key:
        existing = await _by_idempotency_key(db, payload.idempotency_key)
        if existing is not None:
            # Takroriy submit — YANGI ichki hodisa yaratilmaydi (reja §9).
            logger.info("survey: takroriy idempotency_key, mavjud qator qaytarildi")
            return existing

    survey = EmploymentSurvey(
        student_id=student_id,
        status=payload.status,
        company_name=(payload.company_name or "").strip() or None,
        position=(payload.position or "").strip() or None,
        seeking_goal=payload.seeking_goal,
        answers=payload.answers,
        source=source,
        idempotency_key=payload.idempotency_key,
        recorded_by=recorded_by,
    )
    try:
        # SAVEPOINT, `db.rollback()` emas: rollback chaqiruvchining yozuvlarini
        # ham bekor qilardi (masalan anketa yakunidagi `completed_at`).
        async with db.begin_nested():
            db.add(survey)
            await db.flush()
    except IntegrityError:
        # Parallel so'rov SHU kalit bilan bizdan oldin yozib ulgurdi (TOCTOU:
        # yuqoridagi SELECT va bu FLUSH orasida). UNIQUE indeks yakuniy hakam —
        # 500 emas, mavjud qatorni qaytaramiz.
        if payload.idempotency_key:
            existing = await _by_idempotency_key(db, payload.idempotency_key)
            if existing is not None:
                return existing
        raise
    await db.refresh(survey)
    return survey


async def latest(db: AsyncSession, student_id: uuid.UUID) -> EmploymentSurvey | None:
    """Talabaning HOZIRGI bandlik holati = eng oxirgi javob.

    `idx_surveys_student_time` (student_id, created_at) indeksi shu so'rov uchun.
    """
    return (
        await db.execute(
            select(EmploymentSurvey)
            .where(EmploymentSurvey.student_id == student_id)
            .order_by(desc(EmploymentSurvey.created_at))
            .limit(1)
        )
    ).scalar_one_or_none()


async def history(
    db: AsyncSession, student_id: uuid.UUID, *, limit: int = 50, offset: int = 0
) -> list[EmploymentSurvey]:
    """Barcha javoblar, yangisidan eskisiga."""
    return list(
        (
            await db.execute(
                select(EmploymentSurvey)
                .where(EmploymentSurvey.student_id == student_id)
                .order_by(desc(EmploymentSurvey.created_at))
                .limit(limit)
                .offset(offset)
            )
        ).scalars()
    )


def is_job_seeking(survey: EmploymentSurvey | None) -> bool:
    """Talaba ish izlayaptimi — eng oxirgi javobdan HOSIL QILINADI.

    ponytail: `Student` ga denormallashtirilgan `is_job_seeking` ustuni QO'YILMADI.
    Referens repo shunday qilgan, lekin u ikkinchi haqiqat manbai yaratadi va
    so'rovnoma append-only bo'lganda darhol eskirib qoladi. TTPU hajmida (bir
    necha ming talaba) oxirgi javobni JOIN bilan olish yetadi. Agar filtrlash
    sekinlashsa — materiallashtirilgan ko'rinish yoki trigger bilan yangilanadigan
    ustun qo'shiladi.
    """
    from app.models.enums import EmploymentStatus

    if survey is None:
        return False
    return survey.status is EmploymentStatus.SEEKING
