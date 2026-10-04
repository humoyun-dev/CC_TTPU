"""Xodim 2FA (TOTP) — `/auth/2fa` so'rov va javob shakllari."""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

# Parol bosqichidan keyingi oraliq token (`tokens.issue` — 43 belgi).
_MfaToken = Field(min_length=20, max_length=128)


class MfaVerifyIn(BaseModel):
    mfa_token: str = _MfaToken
    # 6 xonali TOTP YOKI `abcd-efgh` tiklash kodi (bo'sh joy bilan ham).
    code: str = Field(min_length=6, max_length=20)


class MfaSetupIn(BaseModel):
    """`mfa_token` — kirishdagi "setup" bosqichi; yo'q bo'lsa bearer token
    (Xavfsizlik sahifasidan ixtiyoriy yoqish)."""

    mfa_token: str | None = Field(default=None, min_length=20, max_length=128)


class MfaSetupOut(BaseModel):
    secret: str
    otpauth_uri: str
    qr_data_url: str  # data:image/png;base64,...


class MfaEnableIn(BaseModel):
    code: str = Field(min_length=6, max_length=8)
    mfa_token: str | None = Field(default=None, min_length=20, max_length=128)


class MfaCodeIn(BaseModel):
    """Joriy TOTP kodi yoki tiklash kodi — o'chirish va kodlarni yangilash uchun."""

    code: str = Field(min_length=6, max_length=20)


class RecoveryCodesOut(BaseModel):
    """Kodlar OCHIQ MATNDA faqat shu javobda — DB'da xesh."""

    recovery_codes: list[str]
    # `/enable` kirish bosqichida chaqirilsa — kirish shu bilan tugaydi.
    access_token: str | None = None


class MfaStatusOut(BaseModel):
    enabled: bool
    enabled_at: datetime | None
    # Siyosat talab qiladi (xodim + STAFF_2FA_REQUIRED) — o'chirib bo'lmaydi.
    required: bool
    recovery_codes_left: int
