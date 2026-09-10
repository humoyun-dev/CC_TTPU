"""Talaba biznes mantiq qatlami — profil (onboarding + update), ko'nikmalar,
profil embeddingi.

profile_embedding PII'siz matndan quriladi (ism/telefon KIRMAYDI). Embedding
chaqirig'i best-effort — Gemini yo'q/ishlamasa profil baribir saqlanadi
(embedding None qoladi, M3 saralashда qayta urinish).
"""
from __future__ import annotations

import logging

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.ai_pipeline.factory import get_ai_provider
from app.models.student import Student, StudentSkill
from app.models.user import User
from app.schemas.student import SkillIn, StudentOnboarding, StudentProfileUpdate

logger = logging.getLogger("ttpu.student")


def _profile_text(student: Student) -> str:
    skills = ", ".join(s.skill_name for s in student.skills) or "—"
    return (
        f"Yo'nalish: {student.department.value}. "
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


async def _refresh_embedding(student: Student) -> None:
    """Embedding'ni yangilaydi — XATO bo'lsa ESKI vektor saqlanadi (None qilinmaydi;
    aks holда rate-limit paytida bio tahrirlansa talaba pgvector saralashдан tushib
    qolardi)."""
    vec = await _safe_embed(_profile_text(student))
    if vec is not None:
        student.profile_embedding = vec


async def get_by_user(db: AsyncSession, user_id, *, required: bool = True) -> Student | None:
    student = (
        await db.execute(
            select(Student)
            .options(selectinload(Student.skills))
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

    student = Student(user_id=user.id, **payload.model_dump())
    student.skills = []
    db.add(student)
    await db.flush()
    await _refresh_embedding(student)
    await db.flush()
    return await get_by_user(db, user.id)  # server-default vaqt maydonlari + skills bilan


async def update_profile(
    db: AsyncSession, user: User, payload: StudentProfileUpdate
) -> Student:
    student = await get_by_user(db, user.id)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(student, field, value)
    await db.flush()
    await _refresh_embedding(student)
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
    await _refresh_embedding(student)
    await db.flush()
    return await get_by_user(db, user.id)
