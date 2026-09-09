"""Redis asosidagi bir martalik parol (OTP).

- Kod TTL = settings.TELEGRAM_OTP_TTL_SECONDS (default 300s).
- settings.DEBUG=True bo'lганда kod generatsiya qilinmaydi — OTP_DEV_STATIC_CODE
  qaytariladi (dev/test uchun).
- Muvaffaqiyatli tekshiruvdan keyin kod o'chiriladi (bir marta ishlaydi).

ponytail: urinishlar soni / so'rov chastotasi cheklovi yo'q — M6 (xavfsizlik
auditi) da Redis counter bilan qo'shiladi.
"""
from __future__ import annotations

import hmac
import secrets

from app.core.config import settings

_KEY_PREFIX = "otp:"
_client_singleton = None


def _client():
    global _client_singleton
    if _client_singleton is None:
        import redis.asyncio as aioredis  # lazy — redis'siz muhitda import qilinmasin

        _client_singleton = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
    return _client_singleton


def _key(identifier: str) -> str:
    return f"{_KEY_PREFIX}{identifier.strip().lower()}"


def generate_code() -> str:
    if settings.DEBUG:
        return settings.OTP_DEV_STATIC_CODE
    return f"{secrets.randbelow(1_000_000):06d}"


async def issue(identifier: str) -> str:
    """Yangi OTP yaratib Redis'ga TTL bilan yozadi va kodni qaytaradi
    (chaqiruvchi uni yetkazadi: Telegram / email / dev-log)."""
    code = generate_code()
    await _client().set(_key(identifier), code, ex=settings.TELEGRAM_OTP_TTL_SECONDS)
    return code


async def verify(identifier: str, code: str) -> bool:
    key = _key(identifier)
    stored = await _client().get(key)
    if stored is None:
        return False
    ok = hmac.compare_digest(stored, code.strip())
    if ok:
        await _client().delete(key)
    return ok
