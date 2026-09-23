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
from app.ai_pipeline import budget as ai_budget
from app.ai_pipeline import evaluation as ai_eval
from app.services import ops_service, registry_service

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
    # AI sarfi: pul QAYERGA ketayotganini bilmasdan optimizatsiya qilib
    # bo'lmaydi. Chegara 80% ga yetganda `needs_attention` yonadi — "tugadi"
    # xabari allaqachon kechikkan xabar.
    ai = await ai_budget.usage()
    # Talabalar reestri (0016): bo'sh bo'lsa HAR yangi talaba
    # "tasdiqlab bo'lmadi" xabarini oladi — bu jim nosozlik.
    registry = await registry_service.stats(db)
    # AI saralash sifati (3-bosqich): bazaviy o'lchov JORIY model va prompt
    # bilan olinganmi. Model `.env` da almashsa CI buni bilmaydi — shu yerda
    # ko'rinadi va `scripts/ai_eval.py` qayta ishga tushiriladi.
    evaluation = ai_eval.status()
    return {
        "outbox": outbox,
        "followups": followups,
        "embeddings": embeddings,
        "ai": ai,
        "registry": registry,
        "ai_evaluation": evaluation,
        "needs_attention": (
            outbox["needs_attention"]
            + followups["needs_attention"]
            + embeddings["needs_attention"]
            + ai["needs_attention"]
            + registry["needs_attention"]
            + evaluation["needs_attention"]
        ),
    }

