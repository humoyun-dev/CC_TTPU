"""Rahbar tasdig'i — so'rovlar navbati va qaror — `/admin/approvals` (migratsiya 0025).

Qaror (`approve`/`reject`) — faqat `CLOSURE_APPROVE` (bo'lim rahbari).
Ro'yxat, nishon va qaytarib olish — so'rov yubora oladigan har xodim; rahbar
hammasini ko'radi, qolganlar faqat o'z so'rovlarini (servis cheklaydi).
"""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import ClientIP
from app.core.database import get_db
from app.core.pagination import Paginate
from app.core.permissions import Perm, require_any_perm, require_perm
from app.models.enums import ApprovalKind, ApprovalStatus
from app.models.user import User
from app.schemas.approval import ApprovalOut, ApprovalSummary, ApproveIn, RejectIn
from app.services import approval_service

router = APIRouter()

DB = Annotated[AsyncSession, Depends(get_db)]
Decider = Annotated[User, Depends(require_perm(Perm.CLOSURE_APPROVE))]
# So'rov yuboruvchilar (yopish — REQUEST_REVIEW, taqdim etish — LIST_SHARE) + rahbar.
Participant = Annotated[
    User,
    Depends(require_any_perm(Perm.CLOSURE_APPROVE, Perm.REQUEST_REVIEW, Perm.LIST_SHARE)),
]


@router.get("", response_model=list[ApprovalOut])
async def list_approvals(
    user: Participant,
    db: DB,
    pg: Paginate,
    status: Annotated[ApprovalStatus | None, Query()] = None,
    kind: Annotated[ApprovalKind | None, Query()] = None,
) -> list[ApprovalOut]:
    return await approval_service.list_for(
        db, user, status=status, kind=kind, limit=pg.limit, offset=pg.offset
    )


@router.get("/summary", response_model=ApprovalSummary)
async def approvals_summary(user: Participant, db: DB) -> ApprovalSummary:
    """Yon ustun nishoni: rahbarga — kutilayotgan hammasi, boshqaga — o'ziniki."""
    return ApprovalSummary(**await approval_service.summary(db, user))


@router.post("/{approval_id}/approve", response_model=ApprovalOut)
async def approve(
    approval_id: uuid.UUID, payload: ApproveIn, head: Decider, db: DB, ip: ClientIP
) -> ApprovalOut:
    """Tasdiq — amal SHU PAYTDA so'rovchi nomidan bajariladi. Xato bersa so'rov PENDING qoladi."""
    return await approval_service.decide(
        db, approval_id, head, approve=True, note=payload.note, ip=ip
    )


@router.post("/{approval_id}/reject", response_model=ApprovalOut)
async def reject(
    approval_id: uuid.UUID, payload: RejectIn, head: Decider, db: DB, ip: ClientIP
) -> ApprovalOut:
    return await approval_service.decide(
        db, approval_id, head, approve=False, note=payload.note, ip=ip
    )


@router.post("/{approval_id}/cancel", response_model=ApprovalOut)
async def cancel(approval_id: uuid.UUID, user: Participant, db: DB, ip: ClientIP) -> ApprovalOut:
    return await approval_service.cancel(db, approval_id, user, ip=ip)
