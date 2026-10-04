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

import uuid
from datetime import datetime

from fastapi import HTTPException
from pydantic import BaseModel, Field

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

    Har blok bitta savolga javob beradi va har elementda `qadam` (kod)
    bor — reja qabul mezoni "har nomzod va vakansiyaning keyingi qadami
    aniq" deb talab qiladi.

    `kechikkan` — shu xodimning muddati o'tgan ishlari (butun bo'lim emas).
    """
    return await workbench_service.workbench(db, officer.id)


class BulkIn(BaseModel):
    """Bir necha arizaga bitta amal.

    `ids` UZUN bo'lishi mumkin, shuning uchun servis `BULK_LIMIT` bilan
    cheklaydi va chegaradan oshganini JAVOBDA aytadi — jimgina kesib
    tashlash koordinatorni "hammasi bajarildi" deb o'ylatardi.
    """

    ids: list[uuid.UUID] = Field(min_length=1)
    # `assign` YO'Q: boshqa xodimga biriktirish `STAFF_TASK_ASSIGN` (rahbar),
    # bu endpoint esa `REQUEST_REVIEW` (koordinator) — ikkisi bir rolda yo'q,
    # amal hech kimga ochilmas edi. Rahbar `/admin/requests/{id}/assign`
    # bilan biriktiradi (qaror R).
    action: str = Field(pattern="^(claim|due)$")
    # `null` — muddatni OLIB TASHLASH (bo'sh qiymat "tegilmadi" degani
    # emas; amalning o'zi `due` bo'lgani uchun niyat aniq).
    due_at: datetime | None = None


@router.post("/bulk")
async def bulk(payload: BulkIn, officer: Coordinator, db: DB) -> dict:
    """Ommaviy amal — natija HAR ELEMENT bo'yicha.

    NEGA OMMAVIY: koordinatorning ishi partiyalar bilan keladi va
    ularning ko'pi bir xil amalni talab qiladi. Har birini alohida ochish
    ishning O'ZIDAN ko'proq vaqt olardi.

    NEGA HAR ELEMENT ALOHIDA: bitta yopilgan ariza butun partiyani bekor
    qilmasligi kerak. "20 tadan 19 tasi bajarildi, mana bu biri nega
    bo'lmadi" — "xato" dan ancha foydali javob.
    """
    try:
        return await workbench_service.bulk_requests(
            db,
            officer=officer,
            ids=payload.ids,
            action=payload.action,
            due_at=payload.due_at,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
