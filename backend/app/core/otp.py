"""Redis asosidagi bir martalik parol (OTP).

- Kod TTL = settings.TELEGRAM_OTP_TTL_SECONDS (default 300s).
- Statik kod FAQAT settings.DEBUG *va* settings.is_dev bo'lganda (staging/prod'da
  hech qachon — production+DEBUG startup'da rad etiladi).
- `issue`: bir identifikator uchun so'rov cooldown'i (OTP_REQUEST_COOLDOWN_SECONDS).
- `verify`: noto'g'ri kod urinishlari hisoblanadi; OTP_MAX_ATTEMPTS ga yetganда
  kod bekor qilinadi (brute-force: 10^6 makon, TTL 300s).
"""
from __future__ import annotations

import hmac
import secrets

from app.core.config import settings

_KEY = "otp:code:"
_CD = "otp:cd:"        # request cooldown
_FAIL = "otp:fail:"    # noto'g'ri urinishlar hisoblagichi
_client_singleton = None


def _client():
    global _client_singleton
    if _client_singleton is None:
        import redis.asyncio as aioredis  # lazy — redis'siz muhitда import qilinmasin

        _client_singleton = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
    return _client_singleton


def _norm(identifier: str) -> str:
    return identifier.strip().lower()


def generate_code() -> str:
    if settings.DEBUG and settings.is_dev:
        return settings.OTP_DEV_STATIC_CODE
    return f"{secrets.randbelow(1_000_000):06d}"


async def issue(identifier: str) -> str | None:
    """Yangi OTP yaratib Redis'ga TTL bilan yozadi. Cooldown faol bo'lsa None
    (chaqiruvchi baribir 202 qaytaради — mavjudlik oshkor qilinmaydi)."""
    ident = _norm(identifier)
    r = _client()
    if not await r.set(f"{_CD}{ident}", "1", ex=settings.OTP_REQUEST_COOLDOWN_SECONDS, nx=True):
        return None
    code = generate_code()
    ttl = settings.TELEGRAM_OTP_TTL_SECONDS
    await r.set(f"{_KEY}{ident}", code, ex=ttl)
    await r.delete(f"{_FAIL}{ident}")
    return code


async def verify(identifier: str, code: str) -> bool:
    ident = _norm(identifier)
    r = _client()
    stored = await r.get(f"{_KEY}{ident}")
    if stored is None:
        return False
    if hmac.compare_digest(stored, code.strip()):
        await r.delete(f"{_KEY}{ident}", f"{_FAIL}{ident}")
        return True
    fails = await r.incr(f"{_FAIL}{ident}")
    await r.expire(f"{_FAIL}{ident}", settings.TELEGRAM_OTP_TTL_SECONDS)
    if fails >= settings.OTP_MAX_ATTEMPTS:
        await r.delete(f"{_KEY}{ident}")  # kod bekor — qaytadan so'rash kerak
    return False
