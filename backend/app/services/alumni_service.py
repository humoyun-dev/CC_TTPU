"""Bitiruvchi (alumni) profili (migratsiya 0030).

Faqat BITIRGAN talabaga yoziladi: boshqa talabaga "ish joyi" yozish ma'nosiz,
va bu jadval alumni ro'yxati uchun. Ma'lumotni xodim kiritadi (bitiruvchi bilan
bog'lanib), shuning uchun talabaning o'z profiliga umuman aralashmaydi.
"""
from __future__ import annotations

import uuid

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import academic, audit
from app.core.i18n import t
from app.models.student import AlumniProfile, Student
from app.models.user import User
from app.schemas.alumni import AlumniProfileIn, AlumniProfileOut


def to_out(row: AlumniProfile | None, degree: str | None = None) -> AlumniProfileOut:
    """`degree` — talabaning oxirgi darajasi (`students.degree_level`); profil qatori bo'lmasa ham chiqadi."""
    if row is None:
        return AlumniProfileOut(degree_level=degree)
    return AlumniProfileOut(
        workplace=row.workplace, position=row.position, contact=row.contact,
        study_place=row.study_place, access_granted=row.access_granted, comment=row.comment,
        degree_level=degree, updated_at=row.updated_at,
    )


async def profiles_for(db: AsyncSession, student_ids: list[uuid.UUID]) -> dict[uuid.UUID, AlumniProfileOut]:
    """Ro'yxat uchun: bitta so'rov bilan hamma qator (N+1 yo'q)."""
    if not student_ids:
        return {}
    rows = await db.execute(
        select(AlumniProfile, Student.degree_level)
        .join(Student, Student.id == AlumniProfile.student_id)
        .where(AlumniProfile.student_id.in_(student_ids))
    )
    return {r.student_id: to_out(r, degree) for r, degree in rows.all()}


async def _graduate_or_409(db: AsyncSession, student_id: uuid.UUID, actor: User) -> Student:
    student = await db.get(Student, student_id)
    if student is None:
        raise HTTPException(status_code=404, detail=t("alumni.err.not_found", actor.language))
    if student.course_year != academic.GRADUATED:
        raise HTTPException(status_code=409, detail=t("alumni.err.not_graduated", actor.language))
    return student


async def get(db: AsyncSession, student_id: uuid.UUID, actor: User) -> AlumniProfileOut:
    student = await _graduate_or_409(db, student_id, actor)
    return to_out(await db.get(AlumniProfile, student_id), student.degree_level)


async def save(
    db: AsyncSession, student_id: uuid.UUID, payload: AlumniProfileIn, *, actor: User, ip: str | None = None,
) -> AlumniProfileOut:
    student = await _graduate_or_409(db, student_id, actor)
    row = await db.get(AlumniProfile, student_id)
    data = payload.model_dump(exclude={"degree_level"})
    if payload.degree_level is not None:
        student.degree_level = payload.degree_level
    if row is None:
        row = AlumniProfile(student_id=student_id, **data, updated_by=actor.id)
        db.add(row)
    else:
        for key, value in data.items():
            setattr(row, key, value)
        row.updated_by = actor.id
    # Izoh matni auditga yozilmaydi (erkin matn, shaxsiy bo'lishi mumkin) — faqat qaysi
    # maydonlar to'ldirilgani.
    audit.record(
        db, action="alumni.update", actor=actor, target_type="student", target_id=str(student_id),
        meta={"filled": sorted(k for k, v in data.items() if v not in ("", False)),
              "degree_level": student.degree_level, "access_granted": payload.access_granted},
        ip=ip,
    )
    await db.flush()
    await db.refresh(row)
    return to_out(row, student.degree_level)
