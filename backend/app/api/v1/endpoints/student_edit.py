"""Xodim talaba ma'lumotlarini tahrirlaydi (qaror LG) — `/admin/students/{id}`."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.permissions import Perm, require_perm
from app.models.user import User
from app.schemas.student_admin import StaffStudentProfile
from app.schemas.student_edit import StaffStudentPatch
from app.services import student_edit_service, student_service

router = APIRouter()

DB = Annotated[AsyncSession, Depends(get_db)]
Editor = Annotated[User, Depends(require_perm(Perm.STUDENT_EDIT))]


@router.patch("/{student_id}", response_model=StaffStudentProfile)
async def edit_student(student_id: uuid.UUID, payload: StaffStudentPatch, user: Editor, db: DB) -> dict:
    await student_edit_service.edit_fields(db, student_id, payload, user)
    return await student_service.staff_profile(db, student_id)
