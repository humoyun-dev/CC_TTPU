"""Redis'dagi qisqa umrli autentifikatsiya holati.

Uch vazifa:
  1. **Uzun bir martalik tokenlar** — pochta tasdiqlash havolasi, Telegram
     bog'lash deep-link'i, parol o'rnatish havolasi. Qiymat `token_urlsafe(32)`
     (256 bit), kalit `tok:{purpose}:{token}`. `consume` GETDEL bilan atomar.
  2. **Qisqa kodlar** (6 xonali, botda qo'lda kiritiladi). Kalit SUBYEKTGA
     bog'langan — `code:{purpose}:{subject}` — va KOD QIYMATDA turadi. Shu
     sababli tekshirish `compare_digest` bilan vaqt bo'yicha xavfsiz, va bitta
     subyektda bir vaqtda faqat bitta kod bo'ladi (yangisi eskisini almashtiradi).
  3. **Urinishlar hisoblagichi** — brute-force'ga qarshi.

NEGA KOD UCHUN ALOHIDA KALIT SHAKLI (qaror O). 6 xonali kod makoni 10⁶ — uzun
token bilan solishtirsa juda kichik. Agar kod uzun tokenlar bilan bir xil
`tok:{purpose}:{token}` bo'shlig'iga yozilsa, hujumchi `000000..999999` ni sinab
o'sha paytda kutayotgan ISTALGAN kodga tushadi va o'zi mo'ljallamagan hisobning
subyektini oladi. Subyektga bog'langan kalitda esa hujumchi aniq bir subyektni
nishonga olishi kerak va urinishlari hisoblanadi.

`subject` — qaror O bo'yicha (pochta + telegram_id) juftligi, masalan
`"aziz@turin.uz|123456789"`. Shu sababli qurbonning pochtasiga ketgan kod
BOSHQA Telegram hisobidan ishlatilmaydi.

`core/otp.py` shu modul foydasiga OLIB TASHLANDI — eski OTP oqimi yo'q.
"""
from __future__ import annotations

import hmac
import secrets

from app.core.config import settings

PURPOSE_EMAIL_VERIFY = "email_verify"
PURPOSE_TELEGRAM_LINK = "tg_link"
# Botda qo'lda kiritiladigan 6 xonali kod (qaror B).
PURPOSE_EMAIL_CODE = "email_code"
# Parol o'rnatish/tiklash havolasi (qaror E) — o'rnatish ham, tiklash ham SHU
# mexanizm: botda parol so'ralmagani uchun hisob parolsiz yaratiladi.
PURPOSE_PASSWORD_SET = "pw_set"

# ── Brauzer boshlaydi, bot tasdiqlaydi (0017) ──────────────────────────────
#
# Ikkala oqim bir xil shaklda: web token oladi -> talaba botda tasdiqlaydi ->
# web o'sha token bilan natijani so'raydi. Token qiymatida KUTILAYOTGAN ish
# turadi (ro'yxatdan o'tish ma'lumoti yoki "kirish kutilmoqda"), natija esa
# `_READY` maydonida — ya'ni "tasdiqlandimi?" degan savolga javob berish
# uchun alohida jadval kerak emas.
PURPOSE_REGISTER_PENDING = "reg_pending"
PURPOSE_REGISTER_READY = "reg_ready"
PURPOSE_TG_LOGIN_PENDING = "tglogin_pending"
PURPOSE_TG_LOGIN_READY = "tglogin_ready"

_TOK = "tok:"
_CODE = "code:"
_FAIL = "login:fail:"
_ATTEMPT = "code:fail:"
_ISSUED = "code:issued:"
_client_singleton = None


def _client():
    global _client_singleton
    if _client_singleton is None:
        import redis.asyncio as aioredis  # lazy — redis'siz muhitda import qilinmasin

        _client_singleton = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
    return _client_singleton


def client():
    """Umumiy Redis klienti. Boshqa modullar SHU NI ishlatsin — o'zi
    `from_url` chaqirsa ikkinchi ulanish pooli paydo bo'lardi va testlardagi
    `_client_singleton = None` tozalashi uni yopmasdi."""
    return _client()


# ── Bir martalik tokenlar ───────────────────────────────────────────────────

# Faqat OXIRGI berilgan token ishlaydigan maqsadlar: qayta berilgan parol
# havolasi eskisini bekor qiladi (oshkor bo'lgan havola 72 soat yashamasin).
_LATEST_ONLY = frozenset({"pw_set"})


async def issue(purpose: str, subject: str, *, ttl_seconds: int) -> str:
    """`subject` (odatda user.id) uchun bir martalik token yaratadi."""
    token = secrets.token_urlsafe(32)
    await _client().set(f"{_TOK}{purpose}:{token}", subject, ex=ttl_seconds)
    if purpose in _LATEST_ONLY:
        await _client().set(f"{_TOK}{purpose}:latest:{subject}", token, ex=ttl_seconds)
    return token


async def consume(purpose: str, token: str) -> str | None:
    """Tokenni ISHLATADI va `subject`ni qaytaradi. Yo'q/eskirgan bo'lsa None.
    GETDEL atomar — bir token ikkinchi marta o'tmaydi."""
    if not token:
        return None
    subject = await _client().getdel(f"{_TOK}{purpose}:{token}")
    if subject is not None and purpose in _LATEST_ONLY:
        latest = await _client().get(f"{_TOK}{purpose}:latest:{subject}")
        if latest != token:
            return None  # undan keyin yangi havola berilgan — bu eskirgan
    return subject


async def put(purpose: str, token: str, value: str, *, ttl_seconds: int) -> None:
    """Qiymatni MA'LUM token ostiga yozadi (`issue` yangi token yasaydi).

    Kerak, chunki tasdiqlash oqimida token BRAUZERDA allaqachon bor: bot
    tasdiqlaganda natija o'SHA token ostiga yozilishi kerak, aks holda
    brauzer uni qaysi kalitdan izlashni bilmasdi.
    """
    await _client().set(f"{_TOK}{purpose}:{token}", value, ex=ttl_seconds)


async def peek(purpose: str, token: str) -> str | None:
    """Tokenni O'CHIRMASDAN o'qiydi.

    Kerak, chunki parol o'rnatish oqimi ikki qadamda: bot [Ha] bosganda token
    hali ISHLATILMAYDI (uni web'dagi `/auth/set-password` ishlatadi). `consume`
    ishlatilsa, tasdiqlash tugmasi tokenni yo'q qilib, havolani foydasiz
    qilardi.
    """
    if not token:
        return None
    return await _client().get(f"{_TOK}{purpose}:{token}")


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


# ── Qisqa kodlar (botda qo'lda kiritiladi) ──────────────────────────────────

def _code_key(purpose: str, subject: str) -> str:
    return f"{_CODE}{purpose}:{subject}"


async def issue_code(purpose: str, subject: str, *, ttl_seconds: int) -> str | None:
    """`subject` uchun 6 xonali kod yaratadi. Juda tez qayta so'ralsa `None`.

    `None` qaytishi — RESEND COOLDOWN: pochtaga spam yuborilmasin va hujumchi
    qurbonning pochtasini xatlar bilan to'ldirmasin. Chaqiruvchi buni
    "kod allaqachon yuborilgan" deb ko'rsatishi kerak, XATO EMAS.

    Yangi kod eskisini ALMASHTIRADI (bitta subyektda bir vaqtda bitta kod) va
    urinishlar hisoblagichini nolga tushiradi — aks holda eski urinishlar yangi
    kodni ham bloklab turardi.
    """
    r = _client()
    cooldown_key = f"{_ISSUED}{purpose}:{subject}"
    # SET NX — atomar: parallel ikki so'rov ikki xat yubormaydi.
    fresh = await r.set(
        cooldown_key, "1", ex=settings.CODE_RESEND_COOLDOWN_SECONDS, nx=True
    )
    if not fresh:
        return None

    code = f"{secrets.randbelow(10 ** 6):06d}"
    await r.set(_code_key(purpose, subject), code, ex=ttl_seconds)
    await r.delete(f"{_ATTEMPT}{purpose}:{subject}")
    return code


async def peek_code_attempts(purpose: str, subject: str) -> int:
    raw = await _client().get(f"{_ATTEMPT}{purpose}:{subject}")
    return int(raw) if raw is not None else 0


async def verify_code(purpose: str, subject: str, code: str) -> bool:
    """Kodni tekshiradi. Kodni O'CHIRMAYDI — buni `drop_code` qiladi.

    NEGA GETDEL EMAS: kod tasdiqlanishi bilan o'chirilsa, undan keyingi DB
    yozuvi (foydalanuvchi yaratish + telegram_id bog'lash) biror sababdan
    yiqilsa, talaba oqim o'rtasida qolib ketadi — kodi yo'q, yangisini esa
    cooldown bermaydi. Shuning uchun kod faqat DB yozuvi MUVAFFAQIYATLI
    bo'lgandan keyin o'chiriladi.

    Limitga yetganda kutayotgan kod O'CHIRILMAYDI (qaror P): o'chirilsa,
    qurbonning pochtasini biladigan hujumchi ataylab xato kiritib kodni
    o'ldirib turardi.
    """
    if not code:
        return False
    r = _client()
    attempt_key = f"{_ATTEMPT}{purpose}:{subject}"
    # INCR BIRINCHI: ilgari "o'qi -> solishtir -> INCR" edi va bir vaqtda
    # yuborilgan taxminlar hammasi chegarani o'tib ketardi (hech biri
    # boshqasining INCR ini ko'rmasdi). Atomar INCR har urinishga tartib
    # raqami beradi. To'g'ri urinish ham sanaladi — muvaffaqiyatdan keyin
    # `drop_code` hisoblagichni o'chiradi.
    # Oyna kod umrining o'zi bilan cheklanadi. Kalit AVVAL TTL bilan: INCR
    # dan keyin EXPIRE yozilmay qolsa hisoblagich abadiy qolardi.
    await r.set(attempt_key, 0, ex=settings.EMAIL_CODE_TTL_SECONDS, nx=True)
    n = await r.incr(attempt_key)
    if n > settings.EMAIL_CODE_MAX_ATTEMPTS:
        return False

    stored = await r.get(_code_key(purpose, subject))
    # Vaqt bo'yicha solishtirish: kod qisqa, oqish ma'lumot beradi. Baytlar —
    # `str` bilan ASCII bo'lmagan kirish TypeError (500) berardi.
    return stored is not None and hmac.compare_digest(
        str(stored).encode(), code.encode()
    )


async def drop_code(purpose: str, subject: str) -> None:
    """Kodni va urinishlar hisoblagichini o'chiradi — DB yozuvi commit bo'lgach."""
    r = _client()
    await r.delete(_code_key(purpose, subject), f"{_ATTEMPT}{purpose}:{subject}")
