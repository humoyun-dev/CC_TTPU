"""Mas'ul xodim (Placement Officer) paneli — vakansiya CRUD, Kanban, shortlist,
hujjat audit (Human-in-the-Loop).
"""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import require_roles
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.document import DocumentReviewIn
from app.schemas.job import JobCreate, JobOut, JobUpdate, ShortlistRow
from app.services import job_service

router = APIRouter(
    dependencies=[Depends(require_roles(UserRole.PLACEMENT_OFFICER, UserRole.SUPER_ADMIN))]
)

Officer = Annotated[User, Depends(require_roles(UserRole.PLACEMENT_OFFICER, UserRole.SUPER_ADMIN))]
DB = Annotated[AsyncSession, Depends(get_db)]


@router.post("/jobs", response_model=JobOut, status_code=201)
async def create_job(payload: JobCreate, officer: Officer, db: DB) -> JobOut:
    return await job_service.create(db, officer, payload)


@router.patch("/jobs/{job_id}", response_model=JobOut)
async def update_job(job_id: uuid.UUID, payload: JobUpdate, officer: Officer, db: DB) -> JobOut:
    return await job_service.update(db, job_id, payload)


@router.post("/jobs/{job_id}/shortlist", response_model=list[ShortlistRow])
async def run_shortlist(job_id: uuid.UUID, officer: Officer, top_n: int = 10):
    # TODO (Path B): shortlisting_tasks.shortlist_job.delay(job_id, top_n) yoki sync
    raise HTTPException(status_code=501, detail="TODO: Path B — hybrid shortlist")


@router.get("/documents/review-queue")
async def review_queue(officer: Officer):
    # NEEDS_REVIEW holatidagi hujjatlar (split-screen audit uchun)
    raise HTTPException(status_code=501, detail="TODO: document_service.review_queue")


@router.post("/documents/{document_id}/review")
async def review_document(document_id: uuid.UUID, payload: DocumentReviewIn, officer: Officer):
    raise HTTPException(status_code=501, detail="TODO: document_service.apply_review")
