"""Talaba profili, ko'nikmalari, portfoliosi (Web / TWA / bot — bitta endpoint)."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import ActingUser
from app.services import student_service
from app.schemas.student import (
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
