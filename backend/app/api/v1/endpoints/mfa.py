"""Xodim uchun ikki bosqichli kirish (2FA, TOTP) — `/auth/2fa` (migratsiya 0025).

  GET  /status          (bearer)                → holat (Xavfsizlik sahifasi)
  POST /verify          {mfa_token, code}       → TokenOut (kirish tugaydi)
  POST /setup           {mfa_token} | bearer    → {secret, otpauth_uri, qr_data_url}
  POST /enable          {code, mfa_token?}      → {recovery_codes, access_token?}
  POST /disable         {code} (bearer)         → {detail}; siyosat talab qilsa 409
  POST /recovery-codes  {code} (bearer)         → {recovery_codes}

Noto'g'ri kod — 400, 401 EMAS: admin SPA autentifikatsiyalangan so'rovdagi
har 401 ni sessiya tugashi deb oladi va xodimni tizimdan chiqarib yuboradi.
401 faqat `mfa_token` yaroqsiz bo'lganda (kirish oqimi, bearer yo'q).
Mantiq — `services/mfa_service.py`.
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import ClientIP
from app.core.database import get_db
from app.core.i18n import t
from app.core.security import CurrentUser, get_current_user
from app.models.user import User
from app.schemas.auth import TokenOut
from app.schemas.mfa import (
    MfaCodeIn,
    MfaEnableIn,
    MfaSetupIn,
    MfaSetupOut,
    MfaStatusOut,
    MfaVerifyIn,
    RecoveryCodesOut,
)
from app.services import mfa_service

router = APIRouter()

DB = Annotated[AsyncSession, Depends(get_db)]
# Ixtiyoriy bearer: `/setup` va `/enable` kirish oqimida (`mfa_token`) ham,
# Xavfsizlik sahifasida (sessiya) ham chaqiriladi.
OptionalCreds = Annotated[
    HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))
]


def _staff_only(user: User) -> User:
    # Talaba 2FA dan foydalanmaydi (shaxsini Telegram tasdiqlaydi) — yoqsa
    # ham darvoza uni so'ramasdi va "himoyalangan" degan yolg'on holat qolardi.
    if not user.is_staff:
        raise HTTPException(status_code=403, detail=t("auth.forbidden"))
    return user


async def _actor(db: AsyncSession, mfa_token: str | None, creds) -> User:
    if mfa_token:
        return await mfa_service.challenge_user(db, mfa_token)
    if creds is None:
        raise HTTPException(status_code=401, detail=t("auth.mfa_session_expired"))
    return _staff_only(await get_current_user(creds, db))


@router.get("/status", response_model=MfaStatusOut)
async def mfa_status(user: CurrentUser) -> MfaStatusOut:
    return mfa_service.status(_staff_only(user))


@router.post("/verify", response_model=TokenOut)
async def mfa_verify(payload: MfaVerifyIn, db: DB, ip: ClientIP) -> TokenOut:
    return await mfa_service.verify(db, payload.mfa_token, payload.code, ip=ip)


@router.post("/setup", response_model=MfaSetupOut)
async def mfa_setup(
    db: DB, creds: OptionalCreds, payload: MfaSetupIn | None = None
) -> MfaSetupOut:
    user = await _actor(db, payload.mfa_token if payload else None, creds)
    return await mfa_service.setup(user)


@router.post("/enable", response_model=RecoveryCodesOut)
async def mfa_enable(
    payload: MfaEnableIn, db: DB, creds: OptionalCreds, ip: ClientIP
) -> RecoveryCodesOut:
    user = await _actor(db, payload.mfa_token, creds)
    return await mfa_service.enable(
        db, user, payload.code, mfa_token=payload.mfa_token, ip=ip
    )


@router.post("/disable")
async def mfa_disable(payload: MfaCodeIn, user: CurrentUser, db: DB, ip: ClientIP) -> dict:
    await mfa_service.disable(db, _staff_only(user), payload.code, ip=ip)
    return {"detail": t("auth.mfa_disabled")}


@router.post("/recovery-codes", response_model=RecoveryCodesOut)
async def mfa_recovery_codes(
    payload: MfaCodeIn, user: CurrentUser, db: DB, ip: ClientIP
) -> RecoveryCodesOut:
    return await mfa_service.regenerate(db, _staff_only(user), payload.code, ip=ip)
