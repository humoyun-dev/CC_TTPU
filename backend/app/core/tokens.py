"""Redis'dagi qisqa umrli autentifikatsiya holati.

Ikki vazifa:
  1. Bir martalik tokenlar — email tasdiqlash havolasi va Telegram bog'lash
     deep-link'i. `consume` GETDEL bilan atomar: token ikki marta ishlamaydi.
  2. Kirish urinishlari hisoblagichi — parolni brute-force qilishga qarshi.
     (Eski `core/otp.py` dagi OTP_MAX_ATTEMPTS mantig'ining o'rnini bosadi.)

`core/otp.py` shu modul foydasiga OLIB TASHLANDI — OTP oqimi butunlay yo'q.
"""
from __future__ import annotations

import secrets

from app.core.config import settings

PURPOSE_EMAIL_VERIFY = "email_verify"
PURPOSE_TELEGRAM_LINK = "tg_link"

_TOK = "tok:"
_FAIL = "login:fail:"
_client_singleton = None


def _client():
    global _client_singleton
    if _client_singleton is None:
        import redis.asyncio as aioredis  # lazy — redis'siz muhitda import qilinmasin

        _client_singleton = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
    return _client_singleton


# ── Bir martalik tokenlar ───────────────────────────────────────────────────

async def issue(purpose: str, subject: str, *, ttl_seconds: int) -> str:
    """`subject` (odatda user.id) uchun bir martalik token yaratadi."""
    token = secrets.token_urlsafe(32)
    await _client().set(f"{_TOK}{purpose}:{token}", subject, ex=ttl_seconds)
    return token


async def consume(purpose: str, token: str) -> str | None:
    """Tokenni ISHLATADI va `subject`ni qaytaradi. Yo'q/eskirgan bo'lsa None.
    GETDEL atomar — bir token ikkinchi marta o'tmaydi."""
    if not token:
        return None
    return await _client().getdel(f"{_TOK}{purpose}:{token}")


# ── Kirish urinishlari (lockout) ────────────────────────────────────────────

async def is_locked(identifier: str) -> bool:
    raw = await _client().get(f"{_FAIL}{identifier}")
    return raw is not None and int(raw) >= settings.LOGIN_MAX_ATTEMPTS


async def record_failure(identifier: str) -> int:
    """Muvaffaqiyatsiz urinishni sanaydi. Har xato oynani qaytadan uzaytiradi."""
    r = _client()
    key = f"{_FAIL}{identifier}"
    n = await r.incr(key)
    await r.expire(key, settings.LOGIN_LOCKOUT_SECONDS)
    return int(n)


async def clear_failures(identifier: str) -> None:
    await _client().delete(f"{_FAIL}{identifier}")
