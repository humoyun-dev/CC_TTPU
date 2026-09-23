"""Ro'yxatdan o'tish anketasi (0022) — bot har javobni shu yerga yozadi."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import ActingUser
from app.schemas.registration import AnswerIn, RegistrationState
from app.services import registration_service

router = APIRouter()

DB = Annotated[AsyncSession, Depends(get_db)]


@router.get("/me", response_model=RegistrationState)
async def my_registration(user: ActingUser, db: DB) -> dict:
    """Qaysi qadamdan davom etish va menyu ochiladimi (bot `/start`)."""
    return await registration_service.status(db, user)


@router.patch("/me", response_model=RegistrationState)
async def answer(payload: AnswerIn, user: ActingUser, db: DB) -> dict:
    return await registration_service.save_answer(db, user, payload.step, payload.value)
