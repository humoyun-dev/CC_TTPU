"""QR-kodli rasmiy "Nomzodlar Dosyesi" (PDF) — bir vakansiya bo'yicha saralangan
talabalar; generatsiyadan keyin arizalar RECOMMENDED holatiga o'tadi.
"""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core import audit
from app.core.audit import ClientIP
from app.core.database import get_db
from app.core.security import require_roles
from app.models.application import Application
from app.models.enums import AppStatus, UserRole
from app.models.job import Job
from app.models.student import Student
from app.models.user import User
from app.services import dossier_service

router = APIRouter(
    dependencies=[Depends(require_roles(UserRole.PLACEMENT_OFFICER, UserRole.SUPER_ADMIN))]
)

Officer = Annotated[User, Depends(require_roles(UserRole.PLACEMENT_OFFICER, UserRole.SUPER_ADMIN))]
DB = Annotated[AsyncSession, Depends(get_db)]

_ELIGIBLE = (AppStatus.SHORTLISTED, AppStatus.RECOMMENDED, AppStatus.ACCEPTED)


@router.post(
    "/jobs/{job_id}/dossier.pdf",
    responses={
        200: {"content": {"application/pdf": {}}, "description": "Nomzodlar Dosyesi PDF"},
        404: {"description": "Vakansiya yoki saralangan nomzod topilmadi"},
    },
)
async def generate_dossier(
    job_id: uuid.UUID,
    officer: Officer,
    db: DB,
    ip: ClientIP,
    student_ids: Annotated[list[uuid.UUID] | None, Query()] = None,
) -> Response:
    # POST — GET emas: SHORTLISTED -> RECOMMENDED o'tishi + audit yozadi;
    # brauzer prefetch / havola skaneri / ikki-klik pipeline'ni ilgari surmasin.
    job = (await db.execute(select(Job).where(Job.id == job_id))).scalar_one_or_none()
    if job is None:
        raise HTTPException(status_code=404, detail="Vakansiya topilmadi")

    q = (
        select(Application)
        .options(selectinload(Application.student).selectinload(Student.skills))
        .where(Application.job_id == job_id, Application.status.in_(_ELIGIBLE))
        .order_by(Application.match_score.desc().nulls_last())
    )
    if student_ids:
        q = q.where(Application.student_id.in_(student_ids))
    apps = list((await db.execute(q)).scalars())
    if not apps:
        raise HTTPException(status_code=404, detail="Saralangan nomzodlar yo'q")

    candidates = [
        {
            "name": f"{a.student.first_name} {a.student.last_name}",
            "student_id_number": a.student.student_id_number,
            "department": a.student.department.value,
            "current_gpa": float(a.student.current_gpa),
            "graduation_year": a.student.graduation_year,
            "language_level": a.student.language_level.value if a.student.language_level else None,
            "verified_skills": [s.skill_name for s in a.student.skills if s.is_verified],
            "match_score": float(a.match_score) if a.match_score is not None else None,
            "ai_reasoning": a.ai_reasoning,
        }
        for a in apps
    ]
    pdf = dossier_service.build_pdf(
        job={
            "id": str(job.id),
            "title": job.title,
            "company_name": job.company_name,
            "target_department": job.target_department.value,
            "min_gpa": float(job.min_gpa),
            "min_language_level": job.min_language_level.value if job.min_language_level else None,
        },
        candidates=candidates,
    )

    for a in apps:
        if a.status == AppStatus.SHORTLISTED:
            a.status = AppStatus.RECOMMENDED
    audit.record(
        db, action="dossier.export", actor=officer, target_type="job", target_id=job_id,
        meta={"candidates": len(apps)}, ip=ip,
    )
    await db.flush()

    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="ttpu_dossier_{job_id}.pdf"'},
    )
