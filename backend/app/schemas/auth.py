from __future__ import annotations

from pydantic import BaseModel, EmailStr, Field

from app.core.config import settings
from app.models.enums import UserLanguage, UserRole

_Password = Field(min_length=settings.PASSWORD_MIN_LENGTH, max_length=128)


class RegisterIn(BaseModel):
    """Talaba self-registration. Faqat ALLOWED_EMAIL_DOMAIN dagi pochta."""

    email: EmailStr
    password: str = _Password
    language: UserLanguage | None = None


class ResendVerificationIn(BaseModel):
    """Parol SO'RALMAYDI: havola faqat pochta egasiga ketadi, demak bu hisobni
    egallashga yo'l ochmaydi."""

    email: EmailStr
    language: UserLanguage | None = None


class LoginIn(BaseModel):
    """identifier — xodim uchun username, talaba uchun @turin.uz pochta."""

    identifier: str = Field(min_length=1, max_length=255)
    # min_length YO'Q: qisqa parol ham 401 bo'lishi kerak, 422 emas — aks holda
    # javob kodi parol uzunligini oshkor qiladi.
    password: str = Field(min_length=1, max_length=128)


class VerifyEmailIn(BaseModel):
    token: str = Field(min_length=1, max_length=256)


class PasswordChangeIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = _Password


class TelegramInitLogin(BaseModel):
    init_data: str  # Telegram WebApp initData xom qatori


class TelegramLinkOut(BaseModel):
    """Web'da olinadi, botga deep-link orqali uzatiladi (parol chatga tushmaydi)."""

    token: str
    deep_link: str
    expires_in: int


class BotRegisterStartIn(BaseModel):
    """Bot -> backend. Bot-service krediti bilan chaqiriladi (qaror A/B)."""

    email: EmailStr
    telegram_id: int
    language: UserLanguage | None = None


class BotRegisterVerifyIn(BaseModel):
    """Kod (pochta + telegram_id) JUFTLIGIGA bog'langan (qaror O) — ikkalasi ham
    kerak, aks holda qurbonning pochtasiga ketgan kodni boshqa Telegram hisobi
    ishlatib olardi."""

    email: EmailStr
    telegram_id: int
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")
    language: UserLanguage | None = None


class PasswordResetIn(BaseModel):
    """Web'da boshlanadi. Javob HAR DOIM 202 — hisob mavjudligi oshkor bo'lmasin."""

    email: EmailStr
    language: UserLanguage | None = None


class PasswordConfirmIn(BaseModel):
    """Bot -> backend, tugma bosilganda. `telegram_id` tokenning egasiga MOS
    kelishi tekshiriladi (qaror Q): `require_bot_service` bot jarayonini
    autentifikatsiya qiladi, foydalanuvchini aniqlamaydi."""

    token: str = Field(min_length=1, max_length=256)
    telegram_id: int
    approve: bool = True


class PasswordSetIn(BaseModel):
    """Web'da yakunlanadi — bir martalik token bilan."""

    token: str = Field(min_length=1, max_length=256)
    new_password: str = _Password


class TelegramLinkConsumeIn(BaseModel):
    """Bot -> backend. Bot-service krediti bilan chaqiriladi."""

    token: str = Field(min_length=1, max_length=256)
    telegram_id: int


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: UserRole
    is_new_user: bool = False  # True → frontend boshlang'ich anketani ko'rsatadi


class MeOut(BaseModel):
    id: str
    corporate_email: EmailStr
    username: str | None = None
    role: UserRole
    language: UserLanguage
    email_verified: bool = False
    telegram_id: int | None = None
    has_student_profile: bool = False
    # Bot orqali o'tgan talabada parol YO'Q (qaror D). Web UI shu bayroqqa
    # qarab "parol o'rnatish" taklifini ko'rsatadi — busiz u hech qachon
    # web'ga kira olmasligini bilmasdi (qaror G "profil to'liq emas").
    has_password: bool = False
    # Rolning BARCHA ruxsatlari (`permissions.perms_for`). UI shu ro'yxatga
    # qarab ekran/tugma ko'rsatadi va rollarni QO'LDA sanamaydi — aks holda
    # matritsa ikki joyda yashab, ular bir-biridan jimgina uzoqlashardi.
    # Talabada ro'yxat BO'SH bo'ladi, ya'ni xodim UI'si uni kiritmaydi.
    permissions: list[str] = []


class MeUpdate(BaseModel):
    language: UserLanguage
