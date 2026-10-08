"""Xodim talaba ma'lumotlarini tahrirlaydi (qaror LG) — `/admin/students/{id}`."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import ClientIP
from app.core.database import get_db
from app.core.permissions import Perm, require_perm
from app.models.user import User
from app.schemas.student_admin import StaffStudentProfile
from app.schemas.student_edit import (
    ProjectIn,
    StaffEmploymentIn,
    StaffLanguageIn,
    StaffLanguagePatch,
    StaffProjectPatch,
    StaffSkillIn,
    StaffSkillPatch,
    StaffStudentPatch,
)
from app.services import student_edit_service, student_service

router = APIRouter()

DB = Annotated[AsyncSession, Depends(get_db)]
Editor = Annotated[User, Depends(require_perm(Perm.STUDENT_EDIT))]


@router.patch("/{student_id}", response_model=StaffStudentProfile)
async def edit_student(student_id: uuid.UUID, payload: StaffStudentPatch, user: Editor, db: DB, ip: ClientIP) -> dict:
    await student_edit_service.edit_fields(db, student_id, payload, user, ip=ip)
    return await student_service.staff_profile(db, student_id)


async def _profile(db, student_id) -> dict:
    return await student_service.staff_profile(db, student_id)


@router.post("/{student_id}/skills", response_model=StaffStudentProfile)
async def add_skill(student_id: uuid.UUID, payload: StaffSkillIn, user: Editor, db: DB, ip: ClientIP) -> dict:
    await student_edit_service.add_skill(db, student_id, payload, user, ip=ip)
    return await _profile(db, student_id)


@router.patch("/{student_id}/skills/{item_id}", response_model=StaffStudentProfile)
async def set_skill(student_id: uuid.UUID, item_id: uuid.UUID, payload: StaffSkillPatch,
                    user: Editor, db: DB, ip: ClientIP) -> dict:
    await student_edit_service.set_skill(db, student_id, item_id, payload, user, ip=ip)
    return await _profile(db, student_id)


@router.delete("/{student_id}/skills/{item_id}", response_model=StaffStudentProfile)
async def remove_skill(student_id: uuid.UUID, item_id: uuid.UUID, user: Editor, db: DB, ip: ClientIP) -> dict:
    await student_edit_service.remove_skill(db, student_id, item_id, user, ip=ip)
    return await _profile(db, student_id)


@router.post("/{student_id}/languages", response_model=StaffStudentProfile)
async def add_language(student_id: uuid.UUID, payload: StaffLanguageIn, user: Editor, db: DB, ip: ClientIP) -> dict:
    await student_edit_service.add_language(db, student_id, payload, user, ip=ip)
    return await _profile(db, student_id)


@router.patch("/{student_id}/languages/{item_id}", response_model=StaffStudentProfile)
async def set_language(student_id: uuid.UUID, item_id: uuid.UUID, payload: StaffLanguagePatch,
                       user: Editor, db: DB, ip: ClientIP) -> dict:
    await student_edit_service.set_language(db, student_id, item_id, payload, user, ip=ip)
    return await _profile(db, student_id)


@router.delete("/{student_id}/languages/{item_id}", response_model=StaffStudentProfile)
async def remove_language(student_id: uuid.UUID, item_id: uuid.UUID, user: Editor, db: DB, ip: ClientIP) -> dict:
    await student_edit_service.remove_language(db, student_id, item_id, user, ip=ip)
    return await _profile(db, student_id)


@router.post("/{student_id}/projects", response_model=StaffStudentProfile)
async def add_project(student_id: uuid.UUID, payload: ProjectIn, user: Editor, db: DB, ip: ClientIP) -> dict:
    await student_edit_service.add_project(db, student_id, payload, user, ip=ip)
    return await _profile(db, student_id)


@router.patch("/{student_id}/projects/{item_id}", response_model=StaffStudentProfile)
async def set_project(student_id: uuid.UUID, item_id: uuid.UUID, payload: StaffProjectPatch,
                      user: Editor, db: DB, ip: ClientIP) -> dict:
    await student_edit_service.set_project(db, student_id, item_id, payload, user, ip=ip)
    return await _profile(db, student_id)


@router.delete("/{student_id}/projects/{item_id}", response_model=StaffStudentProfile)
async def remove_project(student_id: uuid.UUID, item_id: uuid.UUID, user: Editor, db: DB, ip: ClientIP) -> dict:
    await student_edit_service.remove_project(db, student_id, item_id, user, ip=ip)
    return await _profile(db, student_id)


@router.post("/{student_id}/employment", response_model=StaffStudentProfile)
async def record_employment(student_id: uuid.UUID, payload: StaffEmploymentIn, user: Editor, db: DB, ip: ClientIP) -> dict:
    await student_edit_service.record_employment(db, student_id, payload, user, ip=ip)
    return await _profile(db, student_id)
