"""Vakansiyalar — talaba lentasi + ariza topshirish."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException

from app.core.security import CurrentUser
from app.schemas.job import ApplicationOut, JobOut

router = APIRouter()


@router.get("", response_model=list[JobOut])
async def list_active_jobs(user: CurrentUser):
    raise HTTPException(status_code=501, detail="TODO: job_service.list_active")


@router.post("/{job_id}/apply", response_model=ApplicationOut, status_code=201)
async def apply(job_id: uuid.UUID, user: CurrentUser):
    raise HTTPException(status_code=501, detail="TODO: job_service.apply (Quick Apply)")
