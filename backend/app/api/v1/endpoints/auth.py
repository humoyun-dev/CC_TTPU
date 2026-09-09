"""Autentifikatsiya: Telegram OTP bog'lash + initData 1-click login.

TODO: OTP saqlash Redis'da (TTL = settings.TELEGRAM_OTP_TTL_SECONDS).
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import CurrentUser, create_access_token, verify_telegram_init_data
from app.models.user import User
from app.schemas.auth import MeOut, OTPRequest, OTPVerify, TelegramInitLogin, TokenOut

router = APIRouter()


@router.post("/otp/request", status_code=status.HTTP_202_ACCEPTED)
async def request_otp(payload: OTPRequest) -> dict:
    # TODO: identifikatorni tekshirish, OTP generatsiya, Redis'ga yozish, botga yuborish
    raise HTTPException(status_code=501, detail="OTP request hali yozilmagan")


@router.post("/otp/verify", response_model=TokenOut)
async def verify_otp(payload: OTPVerify, db: Annotated[AsyncSession, Depends(get_db)]) -> TokenOut:
    # TODO: Redis'dan OTP solishtirish, telegram_id ni User ga bog'lash
    raise HTTPException(status_code=501, detail="OTP verify hali yozilmagan")


@router.post("/telegram", response_model=TokenOut)
async def telegram_login(
    payload: TelegramInitLogin, db: Annotated[AsyncSession, Depends(get_db)]
) -> TokenOut:
    tg_user = verify_telegram_init_data(payload.init_data)
    tg_id = tg_user.get("id")
    if not tg_id:
        raise HTTPException(status_code=401, detail="initData ichida user.id yo'q")
    user = (await db.execute(select(User).where(User.telegram_id == tg_id))).scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=404, detail="Telegram hisobi hali bog'lanmagan (OTP kerak)")
    token = create_access_token(str(user.id), user.role.value)
    return TokenOut(access_token=token, role=user.role)


@router.get("/me", response_model=MeOut)
async def me(user: CurrentUser) -> MeOut:
    return MeOut(
        id=str(user.id),
        corporate_email=user.corporate_email,
        role=user.role,
        telegram_id=user.telegram_id,
    )
