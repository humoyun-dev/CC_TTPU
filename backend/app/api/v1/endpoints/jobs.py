"""Vakansiyalar — talaba lentasi (faqat ACTIVE) + Quick Apply."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.pagination import Paginate
from app.core.security import ActingUser
from app.schemas.job import ApplicationOut, JobOut
from app.services import job_service, student_service

router = APIRouter()

DB = Annotated[AsyncSession, Depends(get_db)]


@router.get("", response_model=list[JobOut])
async def list_active_jobs(user: ActingUser, db: DB, pg: Paginate) -> list[JobOut]:
    return await job_service.list_active(db, limit=pg.limit, offset=pg.offset)


@router.post("/{job_id}/apply", response_model=ApplicationOut, status_code=status.HTTP_201_CREATED)
async def apply(job_id: uuid.UUID, user: ActingUser, db: DB) -> ApplicationOut:
    student = await student_service.get_by_user(db, user.id)
    return await job_service.apply(db, student, job_id)
