"""Xodim uchun ikki bosqichli kirish (2FA, TOTP) — migratsiya 0025.

YAGONA DARVOZA — `issue()`. Foydalanuvchiga kirish tokeni beradigan HAR
yo'l shu funksiyadan o'tadi (`auth.py`: parol, parol o'rnatish, pochta
tasdig'i, Telegram TWA, "Telegram orqali kirish", bot). Yo'llar oltita va
bittasi unutilsa, o'sha yo'l 2FA ni chetlab o'tadigan eshik bo'lardi.

Xodim uchun parol — faqat BIRINCHI bosqich: javobda token o'rniga
`mfa_token` (Redis'dagi bir martalik, foydalanuvchiga bog'langan token)
qaytadi va kirish `/auth/2fa/verify` (yoki birinchi marta `/enable`) da
tugaydi. Talabaga tegishli emas — uning shaxsini Telegram tasdiqlaydi.

URINISHLAR CHEGARASI FOYDALANUVCHIGA bog'langan (`mfa:fail:{user_id}`),
tokenga emas: tokenga bog'lansa, parolni bilgan odam qayta kirib yangi
token olar va har biriga yana `MFA_MAX_ATTEMPTS` taxmin qilardi. Narxi —
parolni bilgan hujumchi egasini `MFA_TOKEN_TTL_SECONDS` ga kuttirib qo'ya
oladi; parol allaqachon qo'lida bo'lgani uchun bu kichik zarar.

DB HOLATI: `totp_secret IS NOT NULL` — 2FA yoqilgan. Boshqa ustunlar
(`totp_enabled_at`, `totp_last_step`, `recovery_codes`) u bilan birga
yoziladi va birga tozalanadi (`reset`).
"""
from __future__ import annotations

import base64
import io
from datetime import UTC, datetime

import qrcode
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit, tokens, totp
from app.core.config import settings
from app.core.i18n import t
from app.core.security import create_access_token, revoke_sessions
from app.models.user import User
from app.schemas.auth import TokenOut
from app.schemas.mfa import MfaSetupOut, MfaStatusOut, RecoveryCodesOut

PURPOSE_MFA = "mfa"
# Yoqilmagan sir — DB'ga emas, Redis'ga (shifrlangan): sozlashni boshlab
# tashlab ketilgan urinish hisobda iz qoldirmasin.
PURPOSE_MFA_PENDING = "mfa_pending"
_FAIL = "mfa:fail:"


def enabled(user: User) -> bool:
    return user.totp_secret is not None


def required(user: User) -> bool:
    return user.is_staff and settings.STAFF_2FA_REQUIRED


# ── Darvoza ──────────────────────────────────────────────────────────────

async def issue(user: User, *, is_new_user: bool = False) -> TokenOut:
    """Kirish natijasi: token YOKI 2FA chaqirig'i (xodim uchun)."""
    if user.is_staff and (enabled(user) or settings.STAFF_2FA_REQUIRED):
        # `token_version` bilan bog'lanadi: kod kutilayotganda parol
        # tiklansa (sessiyalar bekor), eski chaqiriq ham o'ladi.
        mfa_token = await tokens.issue(
            PURPOSE_MFA, f"{user.id}:{user.token_version}",
            ttl_seconds=settings.MFA_TOKEN_TTL_SECONDS,
        )
        return TokenOut(
            role=user.role, mfa="verify" if enabled(user) else "setup", mfa_token=mfa_token
        )
    return _grant(user, is_new_user=is_new_user)


def _grant(user: User, *, is_new_user: bool = False) -> TokenOut:
    user.last_login_at = datetime.now(UTC)
    return TokenOut(
        access_token=create_access_token(
            str(user.id), user.role.value, token_version=user.token_version
        ),
        role=user.role,
        is_new_user=is_new_user,
    )


async def challenge_user(db: AsyncSession, mfa_token: str) -> User:
    """`mfa_token` egasi. Yo'q/eskirgan bo'lsa 401 — frontend parol
    bosqichiga qaytadi (bu yo'lda bearer token yo'q, ya'ni admin SPA uni
    sessiya tugashi deb tushunmaydi)."""
    raw = await tokens.peek(PURPOSE_MFA, mfa_token) or ""
    uid, _, tv = raw.partition(":")
    user = None
    if uid:
        user = (await db.execute(select(User).where(User.id == uid))).scalar_one_or_none()
    if user is None or not user.is_active or tv != str(user.token_version):
        raise HTTPException(status_code=401, detail=t("auth.mfa_session_expired"))
    return user


# ── Kodni tekshirish ─────────────────────────────────────────────────────

async def _audit_failure(db: AsyncSession | None, user: User, action: str) -> None:
    """Xato urinish JURNALGA — va darhol commit: 400/429 javobi so'rov
    tranzaksiyasini bekor qiladi va yozuv u bilan yo'qolardi. Bu yo'lda boshqa
    o'zgartirilgan ma'lumot yo'q (urinishlar soni Redis'da). Parol egasining
    kod tanlashi yoki xodimni qulflashga urinishi shu yozuvlardan ko'rinadi."""
    if db is None:
        return
    audit.record(db, action=action, actor=user, target_type="user", target_id=user.id)
    await db.commit()


async def _attempt(user: User, mfa_token: str | None, db: AsyncSession | None = None) -> int:
    """INCR BIRINCHI (`tokens.verify_code` kabi): parallel taxminlar
    chegarani birga o'tib keta olmaydi. Muvaffaqiyatda `_clear_attempts`."""
    r = tokens.client()
    key = f"{_FAIL}{user.id}"
    # Kalit AVVAL TTL bilan yaratiladi: INCR dan keyin EXPIRE yozilmay jarayon
    # yiqilsa, hisoblagich abadiy qolib xodimni butunlay qulflardi.
    await r.set(key, 0, ex=settings.MFA_TOKEN_TTL_SECONDS, nx=True)
    n = await r.incr(key)
    if n > settings.MFA_MAX_ATTEMPTS:
        if mfa_token:
            await tokens.consume(PURPOSE_MFA, mfa_token)
        await _audit_failure(db, user, "auth.2fa_locked")
        raise HTTPException(status_code=429, detail=t("auth.mfa_too_many"))
    return n


async def _reject(db: AsyncSession | None, user: User, secret: str | None, code: str, n: int):
    """Noto'g'ri kod: jurnal + TUSHUNARLI 400.

    Kod boshqa vaqt qadamida to'g'ri bo'lsa — telefon va server soati farqi
    aytiladi (kod baribir qabul qilinmaydi); aks holda qolgan urinishlar.
    Ilgari har safar bir xil "kod noto'g'ri" chiqardi va xodim beshinchi
    urinishdan keyin qulflanib qolardi (egasi, 2026-10-06).
    """
    await _audit_failure(db, user, "auth.2fa_failed")
    skew = totp.skew_steps(secret, code) if secret else None
    if skew is not None:
        minutes = max(1, round(abs(skew) * totp.STEP_SECONDS / 60))
        raise HTTPException(status_code=400, detail=t("auth.mfa_clock_skew", minutes=minutes))
    left = max(0, settings.MFA_MAX_ATTEMPTS - n)
    raise HTTPException(
        status_code=400,
        detail=f"{t('auth.mfa_code_invalid')} {t('auth.mfa_attempts_left', left=left)}",
    )


async def _clear_attempts(user: User) -> None:
    await tokens.client().delete(f"{_FAIL}{user.id}")


async def _check_code(
    db: AsyncSession, user: User, code: str, mfa_token: str | None = None
) -> bool:
    """TOTP yoki tiklash kodi. To'g'ri bo'lmasa 400. True — tiklash kodi ishlatildi.

    Qator `FOR UPDATE` bilan qayta o'qiladi: bir kod (yoki bitta tiklash
    kodi) bilan parallel kelgan ikki so'rov ketma-ket bajariladi va ikkinchisi
    birinchisi yozgan `totp_last_step` / qisqargan ro'yxatni ko'radi.
    """
    n = await _attempt(user, mfa_token, db)
    await db.refresh(user, with_for_update=True)
    code = "".join(code.split())
    used_recovery = False
    secret = None
    if len(code) == totp.DIGITS and code.isdigit():
        secret = totp.decrypt(user.totp_secret) if user.totp_secret else None
        step = totp.verify(secret, code, user.totp_last_step) if secret else None
        ok = step is not None
        if ok:
            user.totp_last_step = step
    else:
        h = totp.hash_recovery(code)
        ok = used_recovery = h in user.recovery_codes
        if ok:
            user.recovery_codes = [x for x in user.recovery_codes if x != h]
    if not ok:
        await _reject(db, user, secret, code, n)
    await _clear_attempts(user)
    return used_recovery


def _new_recovery_codes(user: User) -> list[str]:
    codes = totp.new_recovery_codes()
    user.recovery_codes = [totp.hash_recovery(c) for c in codes]
    return codes


# ── Endpoint amallari ────────────────────────────────────────────────────

async def verify(db: AsyncSession, mfa_token: str, code: str, *, ip: str) -> TokenOut:
    user = await challenge_user(db, mfa_token)
    if not enabled(user):
        # "setup" chaqirig'i bilan verify — kod tekshiradigan sir yo'q.
        raise HTTPException(status_code=401, detail=t("auth.mfa_session_expired"))
    used_recovery = await _check_code(db, user, code, mfa_token)
    # GETDEL — bitta chaqiriq bilan faqat bitta token beriladi.
    if await tokens.consume(PURPOSE_MFA, mfa_token) is None:
        raise HTTPException(status_code=401, detail=t("auth.mfa_session_expired"))
    audit.record(
        db, action="auth.2fa_verify", actor=user, target_type="user", target_id=user.id,
        meta={"method": "recovery" if used_recovery else "totp"}, ip=ip,
    )
    if used_recovery:
        audit.record(
            db, action="auth.recovery_code_used", actor=user, target_type="user",
            target_id=user.id, meta={"left": len(user.recovery_codes)}, ip=ip,
        )
    return _grant(user)


async def setup(user: User) -> MfaSetupOut:
    """Yangi sir — Redis'da kutadi, `/enable` kod bilan tasdiqlaganda DB'ga.

    Yoqilgan hisobda 409: aks holda parolni (yoki sessiyani) qo'lga
    kiritgan odam o'z telefonini ulab, 2FA ni egasidan tortib olardi.
    """
    if enabled(user):
        raise HTTPException(status_code=409, detail=t("auth.mfa_already_enabled"))
    secret = totp.new_secret()
    await tokens.put(
        PURPOSE_MFA_PENDING, str(user.id), totp.encrypt(secret),
        ttl_seconds=settings.MFA_TOKEN_TTL_SECONDS,
    )
    uri = totp.otpauth_uri(
        secret, user.username or user.corporate_email or str(user.id), settings.TOTP_ISSUER
    )
    buf = io.BytesIO()
    qrcode.make(uri).save(buf, format="PNG")
    return MfaSetupOut(
        secret=secret, otpauth_uri=uri,
        qr_data_url="data:image/png;base64," + base64.b64encode(buf.getvalue()).decode(),
    )


async def enable(
    db: AsyncSession, user: User, code: str, *, mfa_token: str | None, ip: str
) -> RecoveryCodesOut:
    await db.refresh(user, with_for_update=True)  # parallel ikki yoqish ketma-ket
    if enabled(user):
        raise HTTPException(status_code=409, detail=t("auth.mfa_already_enabled"))
    n = await _attempt(user, mfa_token, db)
    pending = await tokens.peek(PURPOSE_MFA_PENDING, str(user.id))
    secret = totp.decrypt(pending) if pending else None
    if secret is None:
        raise HTTPException(status_code=400, detail=t("auth.mfa_setup_expired"))
    step = totp.verify(secret, code, None)
    if step is None:
        await _reject(db, user, secret, code, n)
    if mfa_token and await tokens.consume(PURPOSE_MFA, mfa_token) is None:
        raise HTTPException(status_code=401, detail=t("auth.mfa_session_expired"))
    await tokens.consume(PURPOSE_MFA_PENDING, str(user.id))
    await _clear_attempts(user)

    user.totp_secret = pending  # allaqachon shifrlangan
    user.totp_enabled_at = datetime.now(UTC)
    user.totp_last_step = step
    codes = _new_recovery_codes(user)
    audit.record(
        db, action="auth.2fa_enabled", actor=user, target_type="user", target_id=user.id,
        meta={"channel": "login" if mfa_token else "settings"}, ip=ip,
    )
    out = RecoveryCodesOut(recovery_codes=codes)
    if mfa_token:
        out.access_token = _grant(user).access_token
    return out


async def disable(db: AsyncSession, user: User, code: str, *, ip: str) -> None:
    if required(user):
        raise HTTPException(status_code=409, detail=t("auth.mfa_required_policy"))
    if not enabled(user):
        raise HTTPException(status_code=409, detail=t("auth.mfa_not_enabled"))
    await _check_code(db, user, code)
    _clear(user)
    audit.record(
        db, action="auth.2fa_disabled", actor=user, target_type="user",
        target_id=user.id, ip=ip,
    )


async def regenerate(db: AsyncSession, user: User, code: str, *, ip: str) -> RecoveryCodesOut:
    if not enabled(user):
        raise HTTPException(status_code=409, detail=t("auth.mfa_not_enabled"))
    await _check_code(db, user, code)
    codes = _new_recovery_codes(user)
    audit.record(
        db, action="auth.recovery_codes_regenerated", actor=user, target_type="user",
        target_id=user.id, ip=ip,
    )
    return RecoveryCodesOut(recovery_codes=codes)


def status(user: User) -> MfaStatusOut:
    return MfaStatusOut(
        enabled=enabled(user), enabled_at=user.totp_enabled_at,
        required=required(user), recovery_codes_left=len(user.recovery_codes or []),
    )


def _clear(user: User) -> None:
    user.totp_secret = None
    user.totp_enabled_at = None
    user.totp_last_step = None
    user.recovery_codes = []


def reset(user: User) -> None:
    """Administrator 2FA ni qayta o'rnatadi (telefon yo'qolgan xodim).

    Barcha 2FA maydonlari tozalanadi va sessiyalar bekor qilinadi — keyingi
    kirishda (siyosat talab qilsa) xodim autentifikatorni qaytadan ulaydi.
    Commit QILMAYDI va audit YOZMAYDI — chaqiruvchi o'z tranzaksiyasida
    o'zi (kim reset qilganini u biladi).
    """
    _clear(user)
    revoke_sessions(user)
