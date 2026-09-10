"""Audit jurnali — muhim o'zgartiruvchi amallarni yozib boradi.

Yozuv chaqiruvchining sessiyasiga qo'shiladi (alohida commit yo'q): amal
rollback bo'lsa audit ham bekor bo'ladi — bo'lmagan ish yozilmaydi.
"""
from __future__ import annotations

import logging
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit import AuditLog
from app.models.user import User

logger = logging.getLogger("ttpu.audit")


def get_client_ip(request: Request) -> str:
    # #29: X-Forwarded-For[0] to'liq mijoz nazoratида — ishonmaymiz. Nginx
    # X-Real-IP ni $remote_addr bilan o'zi qo'yadi; aks holда to'g'ridan-to'g'ri
    # ulanish manzili.
    real = request.headers.get("x-real-ip")
    if real:
        return real.strip()
    return request.client.host if request.client else "-"


ClientIP = Annotated[str, Depends(get_client_ip)]


def record(
    db: AsyncSession,
    *,
    action: str,
    actor: User | None = None,
    actor_email: str | None = None,
    target_type: str | None = None,
    target_id: str | None = None,
    meta: dict | None = None,
    ip: str | None = None,
) -> None:
    db.add(
        AuditLog(
            actor_id=actor.id if actor else None,
            actor_email=actor_email or (actor.corporate_email if actor else None),
            action=action,
            target_type=target_type,
            target_id=str(target_id) if target_id is not None else None,
            meta=meta or {},
            ip=ip,
        )
    )
