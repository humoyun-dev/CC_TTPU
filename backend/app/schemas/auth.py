from __future__ import annotations

from pydantic import BaseModel, EmailStr

from app.models.enums import UserLanguage, UserRole


class OTPRequest(BaseModel):
    identifier: str  # @turin.uz pochta yoki talaba ID raqami


class OTPVerify(BaseModel):
    identifier: str
    code: str
    telegram_id: int | None = None
    language: UserLanguage | None = None  # tanlangan bo'lsa profilga yoziladi


class TelegramInitLogin(BaseModel):
    init_data: str  # Telegram WebApp initData xom qatori


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: UserRole
    is_new_user: bool = False  # True → frontend boshlang'ich anketani ko'rsatadi


class MeOut(BaseModel):
    id: str
    corporate_email: EmailStr
    role: UserRole
    language: UserLanguage
    telegram_id: int | None = None
    has_student_profile: bool = False


class MeUpdate(BaseModel):
    language: UserLanguage
