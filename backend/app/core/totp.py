"""TOTP (RFC 6238) — xodim 2FA si uchun, faqat stdlib + `cryptography.fernet`.

Kutubxona (pyotp) olinmadi: algoritm 10 qator, va standart ilovalar
(Google Authenticator, Microsoft Authenticator, Authy) bilan mosligini
RFC test vektorlari qulflaydi (`tests/test_m46.py`).

SIR SHIFRLANADI. Kalit `JWT_SECRET_KEY` dan olinadi — alohida kalit
boshqaruvi kerak bo'lmasin. Oqibat: **`JWT_SECRET_KEY` almashtirilsa, barcha
2FA ulanishlari yaroqsiz bo'ladi** (`decrypt` None qaytaradi). Xodim tiklash
kodi bilan kiradi (ular xesh, kalitga bog'liq emas) yoki administrator 2FA
ni qayta o'rnatadi (`mfa_service.reset`).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings

STEP_SECONDS = 30
DIGITS = 6
# Tiklash kodi alifbosi — chalkash belgilarsiz (0/o, 1/l/i): kod qog'ozdan
# qo'lda ko'chiriladi.
_RECOVERY_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"


def new_secret() -> str:
    """20 bayt (160 bit, RFC 4226 tavsiyasi) -> 32 belgili base32, to'ldiruvchisiz."""
    return base64.b32encode(secrets.token_bytes(20)).decode()


def current_step(now: float | None = None) -> int:
    return int((time.time() if now is None else now) // STEP_SECONDS)


def totp(secret: str, step: int, *, digits: int = DIGITS) -> str:
    key = base64.b32decode(secret.upper() + "=" * (-len(secret) % 8))
    mac = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    offset = mac[-1] & 0x0F
    value = struct.unpack(">I", mac[offset:offset + 4])[0] & 0x7FFFFFFF
    return f"{value % 10 ** digits:0{digits}d}"


def verify(secret: str, code: str, last_step: int | None) -> int | None:
    """To'g'ri bo'lsa qabul qilingan QADAMNI qaytaradi, aks holda None.

    ±1 qadam oynasi — telefon soati 30 soniyagacha farq qilishi mumkin.
    `last_step` va undan oldingi qadamlar RAD etiladi (replay): ko'rib
    qolingan kod oyna ichida ikkinchi marta o'tmasin. Chaqiruvchi qaytgan
    qadamni `users.totp_last_step` ga yozadi.
    """
    code = "".join(code.split())
    if len(code) != DIGITS or not code.isdigit():
        return None
    now = current_step()
    for step in (now - 1, now, now + 1):
        if last_step is not None and step <= last_step:
            continue
        if hmac.compare_digest(totp(secret, step), code):
            return step
    return None


def skew_steps(secret: str, code: str, window: int = 10) -> int | None:
    """Kod ±1 oynada emas, lekin ±`window` qadam ichida to'g'ri bo'lsa — farq
    (qadamlarda, ishorasi bilan). Faqat TASHXIS: kod QABUL QILINMAYDI.

    Egasi besh marta "kod noto'g'ri" olib, nima qilishini bilmadi (2026-10-06):
    telefon va server soati farq qilsa, xodimga aynan shuni aytish kerak.
    """
    code = "".join(code.split())
    if len(code) != DIGITS or not code.isdigit():
        return None
    now = current_step()
    for delta in sorted(range(-window, window + 1), key=abs):
        if abs(delta) > 1 and hmac.compare_digest(totp(secret, now + delta), code):
            return delta
    return None


def otpauth_uri(secret: str, account: str, issuer: str) -> str:
    """Autentifikator ilovasi QR kodidan o'qiydigan URI (Key Uri Format)."""
    label = f"{quote(issuer)}:{quote(account)}"
    return (
        f"otpauth://totp/{label}?secret={secret}&issuer={quote(issuer)}"
        f"&algorithm=SHA1&digits={DIGITS}&period={STEP_SECONDS}"
    )


# ── Sirni shifrlash ──────────────────────────────────────────────────────

def _fernet() -> Fernet:
    # Domen yorlig'i: xuddi shu kalitdan JWT imzosi ham olinadi — ikki
    # maqsadga bir xil bayt ishlatilmasin.
    raw = hashlib.sha256(b"ttpu-totp-secret:" + settings.JWT_SECRET_KEY.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(raw))


def encrypt(secret: str) -> str:
    return _fernet().encrypt(secret.encode()).decode()


def decrypt(token: str) -> str | None:
    """None — qiymat buzilgan yoki `JWT_SECRET_KEY` almashtirilgan."""
    try:
        return _fernet().decrypt(token.encode()).decode()
    except (InvalidToken, ValueError):
        return None


# ── Tiklash kodlari ──────────────────────────────────────────────────────

def new_recovery_codes(n: int = 10) -> list[str]:
    """`abcd-efgh-jkmn` shaklidagi bir martalik kodlar (~59 bit har biri).

    8 belgi (~40 bit) baza nusxasi bilan GPU'da daqiqalarda ochilardi
    (xavfsizlik ko'rigi, 2026-10-05)."""
    def one() -> str:
        s = "".join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(12))
        return f"{s[:4]}-{s[4:8]}-{s[8:]}"
    return [one() for _ in range(n)]


def hash_recovery(code: str) -> str:
    """Kalitli HMAC-SHA256 (qalampir — `JWT_SECRET_KEY` dan, domen yorlig'i
    bilan): faqat baza nusxasi bilan kodlarni oflayn sanab chiqib bo'lmaydi.
    Kiritish normallashtiriladi: katta harf, bo'sh joy va chiziq farq
    qilmaydi — qog'ozdan ko'chirgan xodim xato qilmasin."""
    norm = "".join(ch for ch in code.lower() if ch.isalnum())
    key = hashlib.sha256(b"ttpu-recovery-pepper:" + settings.JWT_SECRET_KEY.encode()).digest()
    return hmac.new(key, norm.encode(), hashlib.sha256).hexdigest()