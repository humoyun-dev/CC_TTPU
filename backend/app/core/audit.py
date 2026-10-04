"""Audit jurnali va holat o'zgarishlari — ikkalasi ham chaqiruvchining
sessiyasiga qo'shiladi (alohida commit YO'Q): amal rollback bo'lsa yozuv ham
bekor bo'ladi — bo'lmagan ish jurnalga tushmaydi.

Ikki xil yozuv, ATAYLAB ajratilgan (reja §5):
  - `record()`    — KIM nima amal qildi (`auth.login`, `document.verify`).
  - `status_event()` — obyekt holati NIMADAN NIMAGA o'tdi, NEGA va qaysi manbadan.

Ikkalasida ham `actor_id`/`entity_id` da FK YO'Q: obyekt o'chirilsa yoki
arxivlansa ham tarix qolishi kerak.
"""
from __future__ import annotations

import logging
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit import AuditLog
from app.models.event import StatusEvent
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
            # nginx `X-Real-IP` ni o'zi qo'yadi; to'g'ridan-to'g'ri :8000 ga
            # kelgan uzun sarlavha VARCHAR(64) ni toshirib 500 bermasin.
            ip=ip[:64] if ip else None,
        )
    )


# Sabab MAJBURIY bo'lgan holatlar: terminal holatga o'tish yoki bosqichni
# o'tkazib yuborish. Reja §8: "sabab va audit talab qil".
_REASON_REQUIRED = frozenset({
    "CLOSED", "REJECTED", "WITHDRAWN", "CANCELLED", "DECLINED",
})


def status_event(
    db: AsyncSession,
    *,
    entity_type: str,
    entity_id,
    old_status: str | None,
    new_status: str,
    source: str,
    actor: User | None = None,
    reason: str | None = None,
    meta: dict | None = None,
) -> StatusEvent:
    """Holat o'zgarishini yozadi va sabab majburiyligini TEKSHIRADI.

    Sabab yo'q terminal o'tish `ValueError` beradi — jimgina o'tib ketmaydi.
    Bu DB CHECK'dan oldingi qatlam: `ck_requests_closed_needs_reason` faqat
    `employment_requests` ni qoplaydi, bu funksiya esa barcha obyekt turlarini.

    `source`: `web` | `bot` | `system` | `ai` | `employer_link`.
    """
    if new_status in _REASON_REQUIRED and not (reason or "").strip():
        raise ValueError(
            f"{entity_type}.{new_status} — sabab MAJBURIY (reja §8): "
            "terminal holatga sababsiz o'tib bo'lmaydi"
        )
    event = StatusEvent(
        entity_type=entity_type,
        entity_id=entity_id,
        old_status=old_status,
        new_status=new_status,
        reason=(reason or "").strip() or None,
        source=source,
        actor_id=actor.id if actor else None,
        actor_email=actor.corporate_email if actor else None,
        meta=meta or {},
    )
    db.add(event)
    return event
