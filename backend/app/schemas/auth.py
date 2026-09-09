from __future__ import annotations

from pydantic import BaseModel, EmailStr

from app.models.enums import UserRole


class OTPRequest(BaseModel):
    identifier: str  # @turin.uz pochta yoki talaba ID raqami


class OTPVerify(BaseModel):
    identifier: str
    code: str
    telegram_id: int | None = None


class TelegramInitLogin(BaseModel):
    init_data: str  # Telegram WebApp initData xom qatori


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: UserRole


class MeOut(BaseModel):
    id: str
    corporate_email: EmailStr
    role: UserRole
    telegram_id: int | None = None
