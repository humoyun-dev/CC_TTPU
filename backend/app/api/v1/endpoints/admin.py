"""Mas'ul xodim (Placement Officer) paneli — vakansiya CRUD, Kanban, shortlist,
hujjat audit (Human-in-the-Loop). Audit jurnali — faqat Super Admin.
"""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.audit import ClientIP
from app.core.database import get_db
from app.core.pagination import Paginate
from app.core.security import require_roles
from app.models.audit import AuditLog
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.audit import AuditRow
from app.schemas.document import DocumentOut, DocumentReviewIn, ReviewQueueRow
from app.schemas.job import (
    CandidateRow,
    JobCreate,
    JobOut,
    JobUpdate,
    PipelineJob,
    ShortlistResult,
)
from app.services import document_service, job_service
from app.workers.shortlisting_tasks import run_shortlist

# RBAC: har handler'da Officer/SuperAdmin param dep bor -> router-darajасidagi
# takroriy require_roles olib tashlandi (JWT 2 marta dekod qilinardi).
router = APIRouter()

Officer = Annotated[User, Depends(require_roles(UserRole.PLACEMENT_OFFICER, UserRole.SUPER_ADMIN))]
SuperAdmin = Annotated[User, Depends(require_roles(UserRole.SUPER_ADMIN))]
DB = Annotated[AsyncSession, Depends(get_db)]


@router.post("/jobs", response_model=JobOut, status_code=201)
async def create_job(payload: JobCreate, officer: Officer, db: DB, ip: ClientIP) -> JobOut:
    job = await job_service.create(db, officer, payload)
    audit.record(
        db, action="job.create", actor=officer, target_type="job", target_id=job.id,
        meta={"title": job.title, "company": job.company_name}, ip=ip,
    )
    return job


@router.patch("/jobs/{job_id}", response_model=JobOut)
async def update_job(
    job_id: uuid.UUID, payload: JobUpdate, officer: Officer, db: DB, ip: ClientIP
) -> JobOut:
    job = await job_service.update(db, job_id, payload)
    audit.record(
        db, action="job.update", actor=officer, target_type="job", target_id=job_id,
        meta=payload.model_dump(exclude_unset=True, mode="json"), ip=ip,
    )
    return job


@router.post("/jobs/{job_id}/shortlist", response_model=ShortlistResult)
async def shortlist(
    job_id: uuid.UUID,
    officer: Officer,
    db: DB,
    ip: ClientIP,
    top_n: Annotated[int, Query(ge=1, le=50)] = 10,
) -> ShortlistResult:
    # ponytail: sinxron (officer Top-N ni kutadi). Sekin bo'lsa -> .delay + poll.
    # audit run_shortlist ning O'Z sessiyasида, ariza ballari bilan bitta commitда.
    res = await run_shortlist(str(job_id), top_n, officer.language.value, actor=officer, ip=ip)
    if res.get("error") == "not_found":
        raise HTTPException(status_code=404, detail="Vakansiya topilmadi")
    return ShortlistResult(**res)


@router.get("/jobs/{job_id}/candidates", response_model=list[CandidateRow])
async def job_candidates(
    job_id: uuid.UUID, officer: Officer, db: DB, pg: Paginate
) -> list[CandidateRow]:
    return await job_service.list_candidates(db, job_id, limit=pg.limit, offset=pg.offset)


@router.get("/pipeline", response_model=list[PipelineJob])
async def pipeline(officer: Officer, db: DB, pg: Paginate) -> list[PipelineJob]:
    return await job_service.pipeline(db, limit=pg.limit, offset=pg.offset)


@router.get("/documents/review-queue", response_model=list[ReviewQueueRow])
async def review_queue(officer: Officer, db: DB, pg: Paginate) -> list[ReviewQueueRow]:
    return await document_service.review_queue(db, limit=pg.limit, offset=pg.offset)


@router.post("/documents/{document_id}/review", response_model=DocumentOut)
async def review_document(
    document_id: uuid.UUID, payload: DocumentReviewIn, officer: Officer, db: DB, ip: ClientIP
) -> DocumentOut:
    # audit apply_review ning commitи ichida — hujjat holati bilan bitta tranzaksiyada
    return await document_service.apply_review(db, officer, document_id, payload, ip=ip)


@router.get("/audit", response_model=list[AuditRow])
async def audit_log(
    admin: SuperAdmin,
    db: DB,
    action: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[AuditRow]:
    q = select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit).offset(offset)
    if action:
        q = q.where(AuditLog.action == action)
    return list((await db.execute(q)).scalars())
