"""Talaba profili, ko'nikmalari, portfoliosi."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.core.security import CurrentUser
from app.schemas.student import SkillIn, StudentOut, StudentProfileUpdate

router = APIRouter()


@router.get("/me", response_model=StudentOut)
async def get_my_profile(user: CurrentUser):
    raise HTTPException(status_code=501, detail="TODO: student_service.get_by_user")


@router.patch("/me", response_model=StudentOut)
async def update_my_profile(payload: StudentProfileUpdate, user: CurrentUser):
    raise HTTPException(status_code=501, detail="TODO: student_service.update_profile")


@router.post("/me/skills", response_model=StudentOut)
async def add_skill(payload: SkillIn, user: CurrentUser):
    raise HTTPException(status_code=501, detail="TODO: student_service.add_skill")
