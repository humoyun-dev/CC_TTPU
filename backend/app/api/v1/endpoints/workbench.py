"""Koordinator ish joyi (reja 2-bosqich).

ALOHIDA router, `ops` ichida EMAS: `ops` — texnik holat paneli va
`AUDIT_READ` (rahbar, texnik admin) talab qiladi. Ish joyi esa
KOORDINATORNING kundalik ekrani va u `REQUEST_REVIEW` bilan ishlaydi —
arizalar navbati bilan bir xil ruxsat, chunki mazmuni ham o'sha ish.
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.permissions import Perm, require_perm
from app.models.user import User
from app.services import workbench_service

router = APIRouter()

DB = Annotated[AsyncSession, Depends(get_db)]
Coordinator = Annotated[User, Depends(require_perm(Perm.REQUEST_REVIEW))]


@router.get("")
async def workbench(officer: Coordinator, db: DB) -> dict:
    """Koordinatorning BUGUNGI ishi — bitta ekran.

    Ilgari koordinator o'z ishini to'rt-besh sahifadan yig'ib olardi
    (arizalar, kuzatuv, hujjat tekshiruvi, nomzodlar) va "bugun nima
    qilishim kerak?" degan savolga hech biri javob bermasdi.

    Har blok bitta savolga javob beradi va har elementda `keyingi_qadam`
    bor — reja qabul mezoni "har nomzod va vakansiyaning keyingi qadami
    aniq" deb talab qiladi.

    `e_tibor` — panelning YAGONA soni: nol bo'lmasa bugun ish bor.
    """
    return await workbench_service.workbench(db, officer.id)
