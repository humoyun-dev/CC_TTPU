from __future__ import annotations

from typing import Literal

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


class BotRegisterIn(BaseModel):
    """Bot -> backend: POCHTASIZ hisob yaratish (0017).

    `telegram_id` ni bot Telegram'dan OLADI, foydalanuvchi yozmaydi — shu
    sababli u shaxs isboti. Endpoint bot-service krediti bilan yopilgan.
    """

    telegram_id: int
    language: UserLanguage | None = None


class ConfirmInBotIn(BaseModel):
    """Bot -> backend: brauzer boshlagan amalni TASDIQLASH.

    Bitta shakl ikkala oqim uchun (ro'yxatdan o'tish va kirish): ikkalasida
    ham bot faqat "shu token, shu Telegram hisobi" deydi.
    """

    token: str = Field(min_length=8, max_length=128)
    telegram_id: int


class PendingOut(BaseModel):
    """Brauzerga: "botda tasdiqlang" — token, havola va muddat."""

    token: str
    deep_link: str
    expires_in: int


class RegisterWebIn(BaseModel):
    """Web'da ro'yxatdan o'tish formasi — POCHTASIZ (0017).

    Profil maydonlari `StudentOnboarding` bilan BIR XIL bo'lishi kerak, lekin
    bu yerda takrorlanmaydi: `profile` xom `dict` bo'lib keladi va
    `StudentOnboarding` bilan SHU YERDA tekshiriladi. Ikki joyda sanab
    chiqilsa, biriga yangi maydon qo'shilib ikkinchisi orqada qolardi.
    """

    profile: dict
    language: UserLanguage | None = None


class AddEmailIn(BaseModel):
    """Profilga pochta qo'shish (ixtiyoriy, 0017)."""

    email: EmailStr


class ConfirmEmailIn(BaseModel):
    """Profilga qo'shilayotgan pochtaga ketgan 6 xonali kod."""

    email: EmailStr
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


class PasswordResetIn(BaseModel):
    """Web'da boshlanadi. Javob HAR DOIM 202 — hisob mavjudligi oshkor bo'lmasin.

    `identifier` — POCHTA yoki TALABA ID (0017). Faqat pochta bo'lsa,
    pochtasiz ro'yxatdan o'tgan talaba parolini hech qachon tiklay olmasdi;
    u esa aynan parolni unutadigan foydalanuvchi, chunki web'ga kamdan-kam
    kiradi.
    """

    identifier: str = Field(min_length=1, max_length=255)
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
    # None — xodimdan 2FA so'ralmoqda (`mfa`): token kod tasdiqlangach beriladi
    # (`/auth/2fa/verify` yoki `/auth/2fa/enable`). Talabada har doim bor.
    access_token: str | None = None
    token_type: str = "bearer"
    role: UserRole
    is_new_user: bool = False  # True → frontend boshlang'ich anketani ko'rsatadi
    mfa: Literal["verify", "setup"] | None = None
    mfa_token: str | None = None


class MeOut(BaseModel):
    id: str
    # 0017: pochta IXTIYORIY. Botdan ro'yxatdan o'tgan talabada NULL —
    # `EmailStr` qoldirilsa serializatsiya yiqilardi.
    corporate_email: EmailStr | None = None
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
    # 0025: xodim 2FA holati va ismi.
    totp_enabled: bool = False
    full_name: str | None = None


class MeUpdate(BaseModel):
    language: UserLanguage
