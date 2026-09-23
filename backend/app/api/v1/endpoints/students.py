"""Talaba profili, ko'nikmalari, portfoliosi (Web / TWA / bot — bitta endpoint)."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import ActingUser
from app.schemas.assistant import NextStepsOut
from app.services import career_service, student_service
from app.schemas.student import (
    ProjectIn,
    SkillIn,
    StudentOnboarding,
    StudentOut,
    StudentProfileUpdate,
)

router = APIRouter()

DB = Annotated[AsyncSession, Depends(get_db)]


@router.get("/me", response_model=StudentOut)
async def get_my_profile(user: ActingUser, db: DB) -> StudentOut:
    return await student_service.get_by_user(db, user.id)


@router.post("/me", response_model=StudentOut, status_code=status.HTTP_201_CREATED)
async def onboard_profile(payload: StudentOnboarding, user: ActingUser, db: DB) -> StudentOut:
    return await student_service.onboard(db, user, payload)


@router.patch("/me", response_model=StudentOut)
async def update_my_profile(payload: StudentProfileUpdate, user: ActingUser, db: DB) -> StudentOut:
    return await student_service.update_profile(db, user, payload)


@router.post("/me/skills", response_model=StudentOut, status_code=status.HTTP_201_CREATED)
async def add_skill(payload: SkillIn, user: ActingUser, db: DB) -> StudentOut:
    return await student_service.add_skill(db, user, payload)


@router.delete("/me/skills/{skill_id}", response_model=StudentOut)
async def delete_skill(skill_id: uuid.UUID, user: ActingUser, db: DB) -> StudentOut:
    """O'z ko'nikmasini o'chirish — asosan CV noto'g'ri o'qiganini tuzatish (3-bosqich)."""
    return await student_service.delete_skill(db, user, skill_id)


@router.post("/me/projects", response_model=StudentOut, status_code=status.HTTP_201_CREATED)
async def add_project(payload: ProjectIn, user: ActingUser, db: DB) -> StudentOut:
    """Loyiha — ko'nikmaning dalili (3-bosqich)."""
    return await student_service.add_project(db, user, payload)


@router.delete("/me/projects/{project_id}", response_model=StudentOut)
async def delete_project(project_id: uuid.UUID, user: ActingUser, db: DB) -> StudentOut:
    return await student_service.delete_project(db, user, project_id)


@router.get("/me/next-steps", response_model=NextStepsOut)
async def next_steps(user: ActingUser, db: DB) -> NextStepsOut:
    """Keyingi qadamlar (5-bosqich) — har biri SABABI bilan, muhimlik tartibida."""
    return await career_service.next_steps(db, user)
