"""Xodimlar — ro'yxat, ish yuklamasi, hisob boshqaruvi — `/admin/staff` (migratsiya 0025).

  GET   /admin/staff                    → ro'yxat + ish yuklamasi (rahbar, texnik admin)
  POST  /admin/staff                    → hisob + bir martalik havola (texnik admin)
  PATCH /admin/staff/{id}               → ism, pochta, rol, faollik (texnik admin)
  POST  /admin/staff/{id}/reset-password → yangi havola (texnik admin)
  POST  /admin/staff/{id}/reset-2fa     → 2FA o'chadi (texnik admin)
  POST  /admin/staff/{id}/logout        → barcha sessiyalar tugaydi (texnik admin)
  POST  /admin/staff/{id}/reassign      → ochiq arizalar boshqa xodimga (rahbar, qaror R)

Hisobni texnik admin boshqaradi, ishni esa rahbar taqsimlaydi: `USER_ADMIN`
biznes vakolati emas (reja §5), `STAFF_TASK_ASSIGN` esa texnik emas.
"""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import ClientIP
from app.core.database import get_db
from app.core.permissions import Perm, require_any_perm, require_perm
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.staff import (
    ReassignIn,
    ReassignOut,
    SetupLinkOut,
    StaffCreateIn,
    StaffCreateOut,
    StaffOut,
    StaffUpdateIn,
)
from app.services import staff_service

router = APIRouter()

DB = Annotated[AsyncSession, Depends(get_db)]
StaffReader = Annotated[
    User, Depends(require_any_perm(Perm.STAFF_TASK_ASSIGN, Perm.USER_ADMIN))
]
UserAdmin = Annotated[User, Depends(require_perm(Perm.USER_ADMIN))]
TaskAssigner = Annotated[User, Depends(require_perm(Perm.STAFF_TASK_ASSIGN))]


@router.get("", response_model=list[StaffOut])
async def list_staff(
    _: StaffReader,
    db: DB,
    role: Annotated[UserRole | None, Query()] = None,
    active: Annotated[bool | None, Query()] = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
) -> list[StaffOut]:
    return await staff_service.list_staff(db, role=role, active=active, q=q)


@router.post("", response_model=StaffCreateOut, status_code=status.HTTP_201_CREATED)
async def create_staff(
    payload: StaffCreateIn, admin: UserAdmin, db: DB, ip: ClientIP
) -> StaffCreateOut:
    return await staff_service.create(db, payload, actor=admin, ip=ip)


@router.patch("/{user_id}", response_model=StaffOut)
async def update_staff(
    user_id: uuid.UUID, payload: StaffUpdateIn, admin: UserAdmin, db: DB, ip: ClientIP
) -> StaffOut:
    target = await staff_service.get_or_404(db, user_id)
    await staff_service.update(db, target, payload, actor=admin, ip=ip)
    return await staff_service.one(db, target)


@router.post("/{user_id}/reset-password", response_model=SetupLinkOut)
async def reset_password(
    user_id: uuid.UUID, admin: UserAdmin, db: DB, ip: ClientIP
) -> SetupLinkOut:
    target = await staff_service.get_or_404(db, user_id)
    return await staff_service.reset_password(db, target, actor=admin, ip=ip)


@router.post("/{user_id}/reset-2fa", response_model=StaffOut)
async def reset_2fa(user_id: uuid.UUID, admin: UserAdmin, db: DB, ip: ClientIP) -> StaffOut:
    target = await staff_service.get_or_404(db, user_id)
    await staff_service.reset_2fa(db, target, actor=admin, ip=ip)
    return await staff_service.one(db, target)


@router.post("/{user_id}/logout", response_model=StaffOut)
async def logout(user_id: uuid.UUID, admin: UserAdmin, db: DB, ip: ClientIP) -> StaffOut:
    target = await staff_service.get_or_404(db, user_id)
    await staff_service.logout(db, target, actor=admin, ip=ip)
    return await staff_service.one(db, target)


@router.post("/{user_id}/reassign", response_model=ReassignOut)
async def reassign(
    user_id: uuid.UUID, payload: ReassignIn, head: TaskAssigner, db: DB, ip: ClientIP
) -> ReassignOut:
    source = await staff_service.get_or_404(db, user_id)
    moved = await staff_service.reassign(db, source, payload.to_user_id, actor=head, ip=ip)
    return ReassignOut(moved=moved)
