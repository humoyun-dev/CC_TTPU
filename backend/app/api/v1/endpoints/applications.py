"""Talabaning arizalari — holat kuzatuvi (Web / TWA / bot)."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import ActingUser
from app.schemas.job import MyApplicationOut
from app.services import job_service, student_service

router = APIRouter()

DB = Annotated[AsyncSession, Depends(get_db)]


@router.get("/me", response_model=list[MyApplicationOut])
async def my_applications(user: ActingUser, db: DB) -> list[MyApplicationOut]:
    student = await student_service.get_by_user(db, user.id)
    return await job_service.list_my_applications(db, student)
