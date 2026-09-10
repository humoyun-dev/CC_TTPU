"""Autentifikatsiya — 3 kanal, yagona JWT.

- POST /auth/otp/request  → @turin.uz pochta / talaba ID ga OTP yuborish
- POST /auth/otp/verify   → OTP tasdiqlash, (kerak bo'lsa) profil ochish, JWT
- POST /auth/telegram     → TWA initData 1-click login (oldindan bog'langan hisob)
- GET  /auth/me           → joriy foydalanuvchi

Barcha yo'llar bitta `create_access_token(...)` ga tayanadi.
"""
from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit, otp
from app.core.audit import ClientIP
from app.core.config import settings
from app.core.database import get_db
from app.core.i18n import normalize_lang, t
from app.core.identifiers import classify_identifier
from app.core.security import (
    ActingUser,
    create_access_token,
    verify_telegram_init_data,
)
from app.models.enums import UserLanguage, UserRole
from app.models.student import Student
from app.models.user import User
from app.schemas.auth import (
    MeOut,
    MeUpdate,
    OTPRequest,
    OTPVerify,
    TelegramInitLogin,
    TokenOut,
)

router = APIRouter()
logger = logging.getLogger("ttpu.auth")


@router.post("/otp/request", status_code=status.HTTP_202_ACCEPTED)
async def request_otp(
    payload: OTPRequest,
    accept_language: Annotated[str | None, Header()] = None,
) -> dict:
    """Har doim 202 qaytaradi (identifikator mavjudligini oshkor qilmaydi)."""
    lang = normalize_lang(accept_language)
    kind = classify_identifier(payload.identifier)
    if kind is None:
        raise HTTPException(status_code=400, detail=t("auth.identifier_invalid", lang))

    _, normalized = kind
    code = await otp.issue(normalized)
    if code is None:  # cooldown faol — mavjudlikni oshkor qilmaymiz, baribir 202
        logger.info("OTP so'rovi rad etildi (cooldown): %s", normalized)
    else:
        minutes = settings.TELEGRAM_OTP_TTL_SECONDS // 60
        # ponytail: SMS/email gateway yo'q — dev'da kod log'ga yoziladi.
        logger.info("OTP %s uchun: %s (%s daqiqa)", normalized, code, minutes)
    return {"detail": t("otp.sent", lang)}


@router.post("/otp/verify", response_model=TokenOut)
async def verify_otp(
    payload: OTPVerify, db: Annotated[AsyncSession, Depends(get_db)], ip: ClientIP
) -> TokenOut:
    lang = payload.language or UserLanguage.UZ
    kind = classify_identifier(payload.identifier)
    if kind is None:
        raise HTTPException(status_code=400, detail=t("auth.identifier_invalid", lang))
    id_kind, value = kind
    is_new = False

    # #30: student_id yo'lida foydalanuvchini AVVAL tekshirамиз — mavjud bo'lmasa
    # 404, va bunда haqiqiy OTP iste'mol qilinmaydi.
    user: User | None = None
    if id_kind == "email":
        user = (
            await db.execute(select(User).where(User.corporate_email == value))
        ).scalar_one_or_none()
    else:  # student_id
        user = (
            await db.execute(
                select(User).join(Student).where(Student.student_id_number == value)
            )
        ).scalar_one_or_none()
        if user is None:
            raise HTTPException(status_code=404, detail=t("auth.student_id_unknown", lang))

    if not await otp.verify(value, payload.code):
        raise HTTPException(status_code=401, detail=t("otp.invalid", lang))

    if id_kind == "email" and user is None:
        # Gibrid model: @turin.uz egasi birinchi kirishда avtomatik profil
        user = User(
            corporate_email=value, role=UserRole.STUDENT, language=lang, is_active=True
        )
        db.add(user)
        is_new = True

    if not user.is_active:
        raise HTTPException(status_code=403, detail=t("user.inactive", lang))
    if payload.telegram_id and user.telegram_id is None:
        user.telegram_id = payload.telegram_id
    if payload.language:
        user.language = payload.language

    await db.flush()  # yangi foydalanuvchi uchun user.id ni to'ldiradi
    audit.record(
        db, action="auth.login", actor=user, target_type="user", target_id=user.id,
        meta={"channel": "otp", "new_user": is_new, "kind": id_kind}, ip=ip,
    )
    token = create_access_token(str(user.id), user.role.value)
    return TokenOut(access_token=token, role=user.role, is_new_user=is_new)


@router.post("/telegram", response_model=TokenOut)
async def telegram_login(
    payload: TelegramInitLogin, db: Annotated[AsyncSession, Depends(get_db)]
) -> TokenOut:
    tg_user = verify_telegram_init_data(payload.init_data)
    tg_id = tg_user.get("id")
    if not tg_id:
        raise HTTPException(status_code=401, detail=t("auth.telegram_no_user_id"))
    user = (
        await db.execute(select(User).where(User.telegram_id == tg_id))
    ).scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=404, detail=t("auth.telegram_not_linked"))
    if not user.is_active:
        raise HTTPException(status_code=403, detail=t("user.inactive", user.language))
    token = create_access_token(str(user.id), user.role.value)
    return TokenOut(access_token=token, role=user.role)


@router.patch("/me", response_model=MeOut)
async def update_me(
    payload: MeUpdate, user: ActingUser, db: Annotated[AsyncSession, Depends(get_db)]
) -> MeOut:
    user.language = payload.language
    await db.flush()
    return await _me_out(user, db)


@router.get("/me", response_model=MeOut)
async def me(user: ActingUser, db: Annotated[AsyncSession, Depends(get_db)]) -> MeOut:
    # ActingUser: oddiy JWT (Web/TWA) YOKI bot-service (Bearer bot-token + X-Telegram-Id).
    # Bot /start da "bog'langanmi?" tekshiruvi shu yo'l orqali ishlaydi.
    return await _me_out(user, db)


async def _me_out(user: User, db: AsyncSession) -> MeOut:
    has_profile = (
        await db.execute(select(Student.id).where(Student.user_id == user.id))
    ).scalar_one_or_none() is not None
    return MeOut(
        id=str(user.id),
        corporate_email=user.corporate_email,
        role=user.role,
        language=user.language,
        telegram_id=user.telegram_id,
        has_student_profile=has_profile,
    )
