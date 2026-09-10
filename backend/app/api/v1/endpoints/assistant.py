"""24/7 AI karyera yordamchisi — chat / mock interview / skill-gap (3 kanal)."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import ActingUser
from app.schemas.assistant import ChatIn, ChatOut, SkillGapIn, SkillGapOut
from app.services import assistant_service

router = APIRouter()

DB = Annotated[AsyncSession, Depends(get_db)]


@router.post("/chat", response_model=ChatOut)
async def chat(payload: ChatIn, user: ActingUser) -> ChatOut:
    reply = await assistant_service.chat(user, payload.messages, payload.mode)
    return ChatOut(reply=reply)


@router.post("/skill-gap", response_model=SkillGapOut)
async def skill_gap(payload: SkillGapIn, user: ActingUser, db: DB) -> SkillGapOut:
    return await assistant_service.skill_gap(db, user, payload.job_id)
