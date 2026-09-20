"""Operatsion holat (reja §13) — `AUDIT_READ` ruxsati ostida.

Nega `AUDIT_READ`: bu tizimning ichki holati (xato matnlari, navbat
uzunligi), biznes ma'lumoti emas. `AUDIT_READ` = {rahbar, texnik admin} —
aynan shu ikki rol tizim holatini kuzatadi.

PII YO'Q: qabul qiluvchi kim ekani qaytarilmaydi, faqat kanal, shablon
kaliti va xato matni.
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.permissions import Perm, require_perm
from app.models.user import User
from app.services import ops_service

router = APIRouter()

DB = Annotated[AsyncSession, Depends(get_db)]
OpsReader = Annotated[User, Depends(require_perm(Perm.AUDIT_READ))]


@router.get("/health")
async def ops_health(reader: OpsReader, db: DB) -> dict:
    """Xabar navbati va kuzatuv navbatining holati.

    `needs_attention` — panelda ko'rsatiladigan YAGONA son: nol bo'lmasa
    biror narsa e'tibor talab qiladi.
    """
    outbox = await ops_service.outbox_health(db)
    followups = await ops_service.followup_health(db)
    # Embedding navbati: AI xizmati o'lsa foydalanuvchi ko'rmaydi (vektor
    # so'rovdan tashqarida hisoblanadi), lekin KIMDIR ko'rishi kerak.
    embeddings = await ops_service.embedding_health(db)
    return {
        "outbox": outbox,
        "followups": followups,
        "embeddings": embeddings,
        "needs_attention": (
            outbox["needs_attention"]
            + followups["needs_attention"]
            + embeddings["needs_attention"]
        ),
    }

