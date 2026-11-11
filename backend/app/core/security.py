"""Autentifikatsiya va avtorizatsiya: JWT, Telegram initData tekshiruvi, RBAC."""
from __future__ import annotations

import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta
from typing import Annotated
from urllib.parse import parse_qsl

import jwt
from argon2 import PasswordHasher
# InvalidHashError `ValueError` dan meros oladi, `Argon2Error` dan EMAS — uni
# alohida ushlash shart, aks holda bazadagi buzuq xesh login'ni 500 qiladi.
from argon2.exceptions import Argon2Error, InvalidHashError
from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.models.enums import UserRole
from app.models.user import User

def identity_confirmed(user: User) -> bool:
    """Hisob egasi ISBOTLANGANMI (migratsiya 0017).

    Ikki yo'ldan biri yetarli:
      - pochta tasdiqlangan — xodim va eski hisoblarning yo'li;
      - Telegram bog'langan — botdan ro'yxatdan o'tgan talabaning yo'li.
        Bog'lash faqat bot orqali bo'ladi, ya'ni bu ham ISBOT.

    BITTA joyda, chunki shart uchta kirish yo'lida tekshiriladi (parol bilan
    login, Telegram initData, bir martalik kirish tasdig'i). Uchta joyda
    alohida yozilsa, bittasi yangilanmay qolib jim teshik bo'lardi — pochtasiz
    talabani o'z hisobiga kirgizmaslik yoki aksincha, tasdiqlanmagan hisobni
    ichkariga qo'yib yuborish.
    """
    return user.email_verified or user.telegram_id is not None


# ── Parollar (Argon2id) ─────────────────────────────────────────────────────
# DIQQAT: bu funksiyalar ataylab SEKIN va CPU'ni band qiladi (~50–100 ms).
# Asinxron handlerdan TO'G'RIDAN-TO'G'RI chaqirmang — `run_in_threadpool` bilan
# o'rang, aks holda event loop bloklanadi.

_ph = PasswordHasher()
# Foydalanuvchi topilmaganda ham xuddi shuncha vaqt sarflash uchun (timing oracle
# orqali hisob mavjudligini aniqlashning oldini oladi).
_DUMMY_HASH = _ph.hash("ttpu-dummy-password-for-constant-time-login")


def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(password: str, hashed: str | None) -> bool:
    """Parolni tekshiradi. `hashed` None bo'lsa ham SOXTA xesh bilan bir xil
    hisoblash bajariladi — javob vaqti hisob mavjudligini oshkor qilmaydi."""
    try:
        _ph.verify(hashed or _DUMMY_HASH, password)
        return hashed is not None
    except (Argon2Error, InvalidHashError):
        return False


# ── JWT ─────────────────────────────────────────────────────────────────────

def create_access_token(
    subject: str, role: str, extra: dict | None = None, *, token_version: int = 0
) -> str:
    """Kirish tokeni.

    `tv` — SESSIYA VERSIYASI (reja §13). Token o'zi berilgan paytdagi
    `users.token_version` ni olib yuradi; server har so'rovda DB bilan
    solishtiradi. Parol o'zgartirilsa yoki hisob o'chirilsa versiya oshadi
    va barcha eski tokenlar darhol yaroqsiz bo'ladi.

    Standart `0` — eski chaqiruvlar buzilmasin, lekin ular DB'dagi versiya
    0 bo'lgan foydalanuvchida ishlaydi (yangi hisoblarda shunday).
    """
    now = datetime.now(UTC)
    payload = {
        "sub": subject,
        "role": role,
        "tv": token_version,
        "iat": now,
        "exp": now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
        **(extra or {}),
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_token(token: str) -> dict:
    try:
        return jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    except jwt.PyJWTError as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Token yaroqsiz yoki muddati o'tgan"
        ) from exc


# ── Telegram Web App initData tekshiruvi ────────────────────────────────────
# https://core.telegram.org/bots/webapps#validating-data-received-via-the-mini-app

def verify_telegram_init_data(init_data: str, *, max_age_seconds: int = 86400) -> dict:
    """initData qatorini tekshiradi va `user` obyektini qaytaradi. Xato bo'lsa 401."""
    try:
        parsed = dict(parse_qsl(init_data, strict_parsing=True))
    except ValueError as exc:  # noqa: BLE001
        raise HTTPException(status_code=401, detail="initData formati buzuq") from exc

    received_hash = parsed.pop("hash", None)
    # `signature` (Ed25519, uchinchi tomon tekshiruvi uchun) OLIB TASHLANMAYDI: bot token
    # bilan HMAC tekshiruvida data-check-string "barcha qabul qilingan maydonlar"dan
    # (faqat `hash` dan tashqari) tuziladi. Uni chiqarib tashlash yangi Telegram
    # mijozlarida (initData'da `signature` bor) har bir Mini App kirishini 401 qilardi.
    # `hash` bilan birga faqat Ed25519 tekshiruvida chiqariladi — bu yerda emas.
    if not received_hash:
        raise HTTPException(status_code=401, detail="initData: hash yo'q")

    data_check_string = "\n".join(f"{k}={parsed[k]}" for k in sorted(parsed))
    secret_key = hmac.new(b"WebAppData", settings.TELEGRAM_BOT_TOKEN.encode(), hashlib.sha256).digest()
    calc_hash = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()

    if not hmac.compare_digest(calc_hash, received_hash):
        raise HTTPException(status_code=401, detail="initData imzosi noto'g'ri")

    auth_date = int(parsed.get("auth_date", "0"))
    if auth_date <= 0:  # #28: yo'q/0 -> muddat tekshiruvini o'tkazib yubormaymiz
        raise HTTPException(status_code=401, detail="initData: auth_date yo'q")
    if (datetime.now(UTC).timestamp() - auth_date) > max_age_seconds:
        raise HTTPException(status_code=401, detail="initData muddati o'tgan")

    return json.loads(parsed.get("user", "{}"))


# ── FastAPI dependencies (RBAC) ────────────────────────────────────────────

_bearer = HTTPBearer(auto_error=True)


async def _load_active_user(
    db: AsyncSession, user_id: str | None, *, token_version: int | None = None
) -> User:
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Foydalanuvchi topilmadi yoki faol emas")
    # SESSIYA VERSIYASI (reja §13). `None` — tekshirilmaydi (bot-service yo'li:
    # u tokenni foydalanuvchi nomidan emas, BOT nomidan ko'rsatadi).
    #
    # `!=` ishlatiladi, `<` emas: kelajakdan kelgan versiya ham yaroqsiz —
    # bunday token faqat buzilgan yoki qo'lda yasalgan bo'ladi.
    if token_version is not None and token_version != user.token_version:
        raise HTTPException(
            status_code=401,
            detail="Sessiya bekor qilingan — qaytadan kiring",
        )
    return user


async def get_current_user(
    creds: Annotated[HTTPAuthorizationCredentials, Depends(_bearer)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    payload = decode_token(creds.credentials)
    # `tv` bo'lmasa `None` EMAS, `0` deb hisoblanadi: 0009 dan oldin berilgan
    # tokenlar `tv` siz va ular versiya 0 bo'lgan hisobda ishlashi kerak.
    # Versiya oshirilgan zahoti ular ham yaroqsiz bo'ladi — aynan kerakli
    # xatti-harakat.
    return await _load_active_user(
        db, payload.get("sub"), token_version=int(payload.get("tv") or 0)
    )


def require_roles(*roles: UserRole):
    """`Depends(require_roles(UserRole.PLACEMENT_OFFICER))` ko'rinishida ishlatiladi."""

    async def _dep(user: Annotated[User, Depends(get_current_user)]) -> User:
        if user.role not in roles:
            raise HTTPException(status_code=403, detail="Ruxsat yetarli emas")
        return user

    return _dep


CurrentUser = Annotated[User, Depends(get_current_user)]


def revoke_sessions(user: User) -> None:
    """Foydalanuvchining BARCHA sessiyalarini bekor qiladi (reja §13).

    Commit QILMAYDI — chaqiruvchining tranzaksiyasiga qo'shiladi. Shu
    ataylab: parol o'zgarishi rollback bo'lsa sessiya bekor qilish ham
    qaytishi kerak, aks holda foydalanuvchi eski paroli bilan qolib,
    sessiyasi esa o'chib ketardi.
    """
    user.token_version = (user.token_version or 0) + 1


# ── Telegram bot ichki xizmati ────────────────────────────────────────────
# Bot foydalanuvchi nomidan ish qiladi (hujjat yuklash, ariza). U alohida
# endpoint EMAS — mavjud endpointlarга `Authorization: Bearer <TELEGRAM_BOT_TOKEN>`
# bilan murojaat qiladi; kim ekanini `X-Telegram-Id` sarlavhasi bildiradi.

def _is_bot_token(value: str) -> bool:
    """Doimiy vaqtli solishtirish BAYTLARDA: `str` bilan ASCII bo'lmagan
    sarlavha (`Bearer tokén`) `compare_digest` da TypeError -> 500 berardi."""
    return hmac.compare_digest(value.encode(), settings.TELEGRAM_BOT_TOKEN.encode())


async def require_bot_service(
    creds: Annotated[HTTPAuthorizationCredentials, Depends(_bearer)],
) -> None:
    if not _is_bot_token(creds.credentials):
        raise HTTPException(status_code=403, detail="Bot xizmati tokeni noto'g'ri")


async def user_from_telegram_id(db: AsyncSession, telegram_id: int) -> User:
    """Bog'langan Telegram ID bo'yicha foydalanuvchini topadi (bot oqimi uchun)."""
    user = (
        await db.execute(select(User).where(User.telegram_id == telegram_id))
    ).scalar_one_or_none()
    if user is None or not user.is_active:
        raise HTTPException(status_code=404, detail="Telegram hisobi bog'lanmagan yoki faol emas")
    return user


async def get_acting_user(
    creds: Annotated[HTTPAuthorizationCredentials, Depends(_bearer)],
    db: Annotated[AsyncSession, Depends(get_db)],
    x_telegram_id: Annotated[int | None, Header()] = None,
) -> User:
    """Talaba resurslariga kirish — ikki rejim (bitta endpoint):
      - oddiy foydalanuvchi JWT (Web / TWA)
      - `Bearer <TELEGRAM_BOT_TOKEN>` + `X-Telegram-Id: <id>` (bot foydalanuvchi nomidan)
    """
    if _is_bot_token(creds.credentials):
        if x_telegram_id is None:
            raise HTTPException(status_code=400, detail="X-Telegram-Id sarlavhasi kerak")
        return await user_from_telegram_id(db, x_telegram_id)
    payload = decode_token(creds.credentials)
    return await _load_active_user(
        db, payload.get("sub"), token_version=int(payload.get("tv") or 0)
    )


ActingUser = Annotated[User, Depends(get_acting_user)]


def acting_channel(
    x_telegram_id: Annotated[str | None, Header()] = None,
) -> str:
    """So'rov qaysi kanaldan kelgani — FAQAT audit uchun.

    Biznes qoidasi kanalga qarab O'ZGARMAYDI (reja §6). Bu qiymat `status_events
    .source` ga yoziladi, ya'ni keyinchalik "bu ariza botdanmi yoki web'danmi"
    degan savolga javob beradi.

    `X-Telegram-Id` — bot-service so'rovining belgisi (`get_acting_user` ham
    shu sarlavha bo'yicha ishlaydi).
    """
    return "bot" if x_telegram_id else "web"


ActingChannel = Annotated[str, Depends(acting_channel)]
