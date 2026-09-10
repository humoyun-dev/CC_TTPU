"""Vakansiya biznes mantiq qatlami — CRUD (+ job_embedding), talaba lentasi,
Quick Apply, "arizalarim".
"""
from __future__ import annotations

import logging

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.ai_pipeline.factory import get_ai_provider
from app.models.application import Application
from app.models.enums import AppStatus, JobStatus
from app.models.job import Job
from app.models.student import Student
from app.models.user import User
from app.schemas.job import (
    CandidateRow,
    JobCreate,
    JobUpdate,
    MyApplicationOut,
    PipelineJob,
)

_SHORTLIST_STATUSES = (AppStatus.SHORTLISTED, AppStatus.RECOMMENDED, AppStatus.ACCEPTED)

logger = logging.getLogger("ttpu.job")


def _job_text(job: Job) -> str:
    skills = ", ".join(job.required_skills) or "—"
    lang = job.min_language_level.value if job.min_language_level else "—"
    return (
        f"{job.title} — {job.company_name}. "
        f"Yo'nalish: {job.target_department.value}. "
        f"Talab qilinadigan ko'nikmalar: {skills}. "
        f"Min GPA: {job.min_gpa}. Min til: {lang}. "
        f"{job.description}".strip()
    )


async def _safe_embed(text: str) -> list[float] | None:
    try:
        return await get_ai_provider().embed_text(text)
    except Exception as exc:  # noqa: BLE001 — embedding ixtiyoriy
        logger.warning("job_embedding qurilmadi: %s", exc)
        return None


async def _refresh_embedding(job: Job) -> None:
    """Xato bo'lsa eski job_embedding saqlanadi (None qilinmaydi)."""
    vec = await _safe_embed(_job_text(job))
    if vec is not None:
        job.job_embedding = vec


async def get_or_404(db: AsyncSession, job_id) -> Job:
    job = (await db.execute(select(Job).where(Job.id == job_id))).scalar_one_or_none()
    if job is None:
        raise HTTPException(status_code=404, detail="Vakansiya topilmadi")
    return job


async def create(db: AsyncSession, officer: User, payload: JobCreate) -> Job:
    job = Job(created_by=officer.id, **payload.model_dump())
    db.add(job)
    await db.flush()
    await _refresh_embedding(job)
    await db.flush()
    await db.refresh(job)  # server-default created_at/updated_at
    return job


async def update(db: AsyncSession, job_id, payload: JobUpdate) -> Job:
    job = await get_or_404(db, job_id)
    data = payload.model_dump(exclude_unset=True)
    for field, value in data.items():
        setattr(job, field, value)
    await db.flush()
    if {"title", "description", "required_skills", "min_gpa", "min_language_level"} & data.keys():
        await _refresh_embedding(job)
        await db.flush()
    await db.refresh(job)
    return job


async def list_active(db: AsyncSession, *, limit: int = 50, offset: int = 0) -> list[Job]:
    return list(
        (
            await db.execute(
                select(Job)
                .where(Job.status == JobStatus.ACTIVE)
                .order_by(Job.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
        ).scalars()
    )


async def apply(db: AsyncSession, student: Student, job_id) -> Application:
    job = await get_or_404(db, job_id)
    if job.status != JobStatus.ACTIVE:
        raise HTTPException(status_code=409, detail="Vakansiya faol emas")
    existing = (
        await db.execute(
            select(Application).where(
                Application.job_id == job.id, Application.student_id == student.id
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=409, detail="Siz bu vakansiyaga allaqachon ariza topshirgansiz")
    application = Application(job_id=job.id, student_id=student.id, status=AppStatus.APPLIED)
    db.add(application)
    await db.flush()
    await db.refresh(application)
    return application


async def list_candidates(
    db: AsyncSession, job_id, *, limit: int = 50, offset: int = 0
) -> list[CandidateRow]:
    """Mas'ul xodim uchun — saralangan nomzodlar (de-anonimlashtirilgan), ball bo'yicha."""
    await get_or_404(db, job_id)
    apps = (
        await db.execute(
            select(Application)
            .options(selectinload(Application.student).selectinload(Student.skills))
            .where(
                Application.job_id == job_id,
                Application.status.in_(_SHORTLIST_STATUSES),
            )
            .order_by(Application.match_score.desc().nulls_last())
            .limit(limit)
            .offset(offset)
        )
    ).scalars()
    out: list[CandidateRow] = []
    for a in apps:
        s = a.student
        out.append(
            CandidateRow(
                application_id=a.id,
                student_id=s.id,
                student_name=f"{s.first_name} {s.last_name}",
                student_id_number=s.student_id_number,
                department=s.department,
                current_gpa=float(s.current_gpa),
                graduation_year=s.graduation_year,
                language_level=s.language_level,
                verified_skills=[sk.skill_name for sk in s.skills if sk.is_verified],
                match_score=float(a.match_score) if a.match_score is not None else None,
                ai_reasoning=a.ai_reasoning,
                status=a.status,
            )
        )
    return out


async def pipeline(db: AsyncSession, *, limit: int = 50, offset: int = 0) -> list[PipelineJob]:
    """Kanban — faol vakansiyalar bo'yicha ariza holatlari soni."""
    jobs = list(
        (
            await db.execute(
                select(Job)
                .where(Job.status == JobStatus.ACTIVE)
                .order_by(Job.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
        ).scalars()
    )
    counts_rows = (
        await db.execute(
            select(Application.job_id, Application.status, func.count())
            .group_by(Application.job_id, Application.status)
        )
    ).all()
    by_job: dict = {}
    for job_id, status, n in counts_rows:
        by_job.setdefault(job_id, {})[status.value] = n
    return [
        PipelineJob(
            job_id=j.id,
            title=j.title,
            company_name=j.company_name,
            status=j.status,
            counts=by_job.get(j.id, {}),
            total=sum(by_job.get(j.id, {}).values()),
        )
        for j in jobs
    ]


async def list_my_applications(db: AsyncSession, student: Student) -> list[MyApplicationOut]:
    rows = (
        await db.execute(
            select(Application)
            .options(selectinload(Application.job))
            .where(Application.student_id == student.id)
            .order_by(Application.created_at.desc())
        )
    ).scalars()
    return [
        MyApplicationOut(
            id=a.id,
            created_at=a.created_at,
            updated_at=a.updated_at,
            job_id=a.job_id,
            student_id=a.student_id,
            match_score=float(a.match_score) if a.match_score is not None else None,
            ai_reasoning=a.ai_reasoning,
            status=a.status,
            job_title=a.job.title,
            company_name=a.job.company_name,
        )
        for a in rows
    ]
