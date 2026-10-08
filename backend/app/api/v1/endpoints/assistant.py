"""24/7 AI karyera yordamchisi — chat / mock interview / skill-gap (3 kanal)."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import ActingUser
from app.schemas.assistant import (
    ChatIn,
    ChatOut,
    CVReviewIn,
    CVReviewOut,
    JobIn,
    PrepareOut,
    SkillGapIn,
    SkillGapOut,
    SourceOut,
)
from app.services import assistant_service, career_service

router = APIRouter()

DB = Annotated[AsyncSession, Depends(get_db)]


@router.post("/chat", response_model=ChatOut)
async def chat(payload: ChatIn, user: ActingUser, db: DB) -> ChatOut:
    reply, hits = await assistant_service.chat(
        user, payload.messages, payload.mode, db=db, job_id=payload.job_id
    )
    return ChatOut(reply=reply, sources=[SourceOut(n=h.n, title=h.title) for h in hits])


@router.post("/skill-gap", response_model=SkillGapOut)
async def skill_gap(payload: SkillGapIn, user: ActingUser, db: DB) -> SkillGapOut:
    return await assistant_service.skill_gap(db, user, payload.job_id)


@router.post("/prepare", response_model=PrepareOut)
async def prepare(payload: JobIn, user: ActingUser, db: DB) -> PrepareOut:
    """Tanlangan vakansiyaga tayyorgarlik (5-bosqich): izoh, vazifalar, maslahat."""
    return await career_service.prepare(db, user, payload.job_id)


@router.post("/cv-review", response_model=CVReviewOut)
async def cv_review(payload: CVReviewIn, user: ActingUser, db: DB) -> CVReviewOut:
    """CV tahlili (5-bosqich): nima o'qildi / sifat tavsiyasi / vakansiyaga moslik."""
    return await career_service.cv_review(db, user, payload.job_id)
