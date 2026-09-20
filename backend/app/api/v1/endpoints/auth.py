"""Autentifikatsiya — parol asosida, 3 kanal, yagona JWT.

  POST /auth/register              → talaba self-registration (@turin.uz + parol)
  POST /auth/verify-email          → pochtadagi havola tokeni → tasdiq + avto-kirish
  POST /auth/resend-verification   → havolani qayta yuborish
  POST /auth/login                 → username (xodim) yoki pochta (talaba) + parol
  POST /auth/password              → o'z parolini almashtirish
  POST /auth/telegram              → TWA initData 1-click (oldindan bog'langan hisob)
  POST /auth/telegram/link         → web'da bir martalik bog'lash deep-link'i
  POST /auth/telegram/link/consume → bot tokenni ishlatadi va Telegram ID ni bog'laydi
  GET/PATCH /auth/me               → joriy foydalanuvchi

OTP butunlay olib tashlandi (`core/otp.py` o'chirildi). Parolni brute-force
qilishga qarshi `core/tokens.py` dagi (identifikator + IP) lockout ishlaydi.
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.core import audit, mailer, notifications, tokens
from app.core.audit import ClientIP
from app.core.config import settings
from app.core.database import get_db
from app.core.i18n import normalize_lang, t
from app.core.identifiers import classify_identifier
from app.core.permissions import perms_for
from app.core.security import (
    ActingUser,
    CurrentUser,
    create_access_token,
    hash_password,
    require_bot_service,
    revoke_sessions,
    verify_password,
    verify_telegram_init_data,
)
from app.models.enums import UserLanguage, UserRole
from app.models.student import Student
from app.models.user import User
from app.schemas.auth import (
    BotRegisterStartIn,
    BotRegisterVerifyIn,
    LoginIn,
    MeOut,
    MeUpdate,
    PasswordChangeIn,
    PasswordConfirmIn,
    PasswordResetIn,
    PasswordSetIn,
    RegisterIn,
    ResendVerificationIn,
    TelegramInitLogin,
    TelegramLinkConsumeIn,
    TelegramLinkOut,
    TokenOut,
    VerifyEmailIn,
)

router = APIRouter()
logger = logging.getLogger("ttpu.auth")

DB = Annotated[AsyncSession, Depends(get_db)]


def _is_stale_unverified(user: User) -> bool:
    """Tasdiqlanmagan va tasdiqlash oynasi o'tib ketgan qatormi?

    Faqat shunday qator qayta da'vo qilinishi mumkin — begona odam pochtani
    "band qilib" qo'yishining oldini oladi, lekin bu oyna ichida u hali ham
    da'vogar bo'lib turadi (qoldiq xavf, docs/security-checklist.md ga yozilgan).
    """
    if user.email_verified or user.password_hash is None:
        return False
    age = datetime.now(UTC) - user.created_at
    return age > timedelta(hours=settings.EMAIL_VERIFY_TTL_HOURS)


async def _bind_telegram(db: AsyncSession, user: User, telegram_id: int) -> None:
    """`telegram_id` ni hisobga bog'laydi. IKKITA chaqiruvchi bor, shuning uchun
    poyga (TOCTOU) mantig'i shu yerda — nusxalanib, biri tuzatilmasin.

    `telegram_id` UNIQUE: boshqa hisobga bog'langan bo'lsa aniq 409 beramiz (xom
    IntegrityError 500 bo'lib chiqardi). SELECT va FLUSH orasida boshqa so'rov
    aynan shu ID'ni bog'lab ulgurishi mumkin — UNIQUE indeks yakuniy hakam.

    PRESHART: `user.email_verified` TRUE bo'lishi kerak. `POST /auth/telegram`
    faqat `telegram_id` bo'yicha to'liq JWT beradi, ya'ni bog'lash tasdiqlangan
    pochta o'rnini bosadigan huquq — tasdiqlanmagan qatorga bog'lash parol ham,
    pochta tasdig'i ham talab qilmaydigan kirish yo'lini ochardi.
    """
    if not user.email_verified:
        raise HTTPException(
            status_code=403, detail=t("auth.email_not_verified", user.language)
        )
    other = (
        await db.execute(
            select(User).where(User.telegram_id == telegram_id, User.id != user.id)
        )
    ).scalar_one_or_none()
    if other is not None:
        raise HTTPException(status_code=409, detail=t("auth.telegram_taken", user.language))

    user.telegram_id = telegram_id
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=409, detail=t("auth.telegram_taken", user.language)
        ) from exc


async def _verification_link(user: User) -> str:
    token = await tokens.issue(
        tokens.PURPOSE_EMAIL_VERIFY,
        str(user.id),
        ttl_seconds=settings.EMAIL_VERIFY_TTL_HOURS * 3600,
    )
    # HashRouter — marshrut `#` dan keyin turadi.
    return f"{settings.PUBLIC_BASE_URL.rstrip('/')}/#/verify-email?token={token}"


# ── Ro'yxatdan o'tish va pochtani tasdiqlash ────────────────────────────────

@router.post("/register", status_code=status.HTTP_202_ACCEPTED)
async def register(
    payload: RegisterIn,
    db: DB,
    ip: ClientIP,
    accept_language: Annotated[str | None, Header()] = None,
) -> dict:
    """Har doim 202 — pochta bandligini OSHKOR QILMAYDI."""
    lang = payload.language or normalize_lang(accept_language)
    kind = classify_identifier(payload.email)
    if kind is None or kind[0] != "email":
        raise HTTPException(status_code=400, detail=t("auth.email_domain_invalid", lang))
    _, address = kind

    user = (
        await db.execute(select(User).where(User.corporate_email == address))
    ).scalar_one_or_none()

    if user is not None and not _is_stale_unverified(user):
        # MAVJUD qatorga autentifikatsiyasiz so'rov HECH QACHON yozmaydi.
        #
        # Bu qat'iylik shart: 0004 migratsiyasi barcha eski (OTP davridagi)
        # hisoblarni `password_hash IS NULL` + `email_verified = TRUE` holatiga
        # keltiradi. Agar bu yerda "parolsiz bo'lsa qo'yamiz" desak, istalgan
        # begona odam `admin@turin.uz` ni ro'yxatdan o'tkazib SUPER_ADMIN
        # hisobini egallab olardi.
        #
        # YAGONA istisno — muddati o'tgan TASDIQLANMAGAN qator: aks holda begona
        # odam pochtangizni "band qilib" qo'yib, siz umuman ro'yxatdan o'ta
        # olmasdingiz. Bu oyna EMAIL_VERIFY_TTL_HOURS bilan cheklangan.
        logger.info("register: mavjud hisob uchun so'rov e'tiborsiz qoldirildi (%s)", address)
        return {"detail": t("auth.register_accepted", lang)}

    pw_hash = await run_in_threadpool(hash_password, payload.password)
    if user is None:
        user = User(
            corporate_email=address,
            role=UserRole.STUDENT,
            language=payload.language or UserLanguage.UZ,
            is_active=True,
            email_verified=False,
            password_hash=pw_hash,
        )
        db.add(user)
    else:
        # Muddati o'tgan tasdiqlanmagan qator qayta da'vo qilinmoqda.
        user.password_hash = pw_hash
        user.email_verified = False
        if payload.language:
            user.language = payload.language

    await db.flush()
    audit.record(
        db, action="auth.register", actor=user, target_type="user", target_id=user.id,
        meta={"channel": "web"}, ip=ip,
    )
    link = await _verification_link(user)
    # Avval COMMIT, keyin pochta — rollback bo'lsa o'lik havola ketmaydi.
    await db.commit()
    await mailer.send_verification(address, link, user.language.value)
    return {"detail": t("auth.register_accepted", lang)}


@router.post("/resend-verification", status_code=status.HTTP_202_ACCEPTED)
async def resend_verification(
    payload: ResendVerificationIn, db: DB,
    accept_language: Annotated[str | None, Header()] = None,
) -> dict:
    """Har doim 202 — mavjudlikni oshkor qilmaydi. Parol TEKSHIRILMAYDI: havola
    faqat pochta egasiga ketadi, demak bu hisobni egallashga yo'l ochmaydi."""
    lang = payload.language or normalize_lang(accept_language)
    kind = classify_identifier(payload.email)
    if kind is None or kind[0] != "email":
        raise HTTPException(status_code=400, detail=t("auth.email_domain_invalid", lang))
    user = (
        await db.execute(select(User).where(User.corporate_email == kind[1]))
    ).scalar_one_or_none()
    if user is not None and not user.email_verified:
        link = await _verification_link(user)
        await mailer.send_verification(user.corporate_email, link, user.language.value)
    return {"detail": t("auth.register_accepted", lang)}


@router.post("/verify-email", response_model=TokenOut)
async def verify_email(payload: VerifyEmailIn, db: DB, ip: ClientIP) -> TokenOut:
    user_id = await tokens.consume(tokens.PURPOSE_EMAIL_VERIFY, payload.token)
    if user_id is None:
        raise HTTPException(status_code=400, detail=t("auth.verify_token_invalid"))
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=404, detail=t("user.not_found"))
    if not user.is_active:
        raise HTTPException(status_code=403, detail=t("user.inactive", user.language))

    user.email_verified = True
    await db.flush()
    audit.record(
        db, action="auth.email_verified", actor=user, target_type="user",
        target_id=user.id, ip=ip,
    )
    has_profile = await _has_student_profile(db, user)
    return TokenOut(
        access_token=create_access_token(
            str(user.id), user.role.value, token_version=user.token_version
        ),
        role=user.role,
        is_new_user=not has_profile,
    )


# ── Kirish ──────────────────────────────────────────────────────────────────

@router.post("/login", response_model=TokenOut)
async def login(payload: LoginIn, db: DB, ip: ClientIP) -> TokenOut:
    kind = classify_identifier(payload.identifier)
    # Format xato bo'lsa ham xuddi shunday 401 — identifikator shakli oshkor bo'lmasin.
    normalized = kind[1] if kind else payload.identifier.strip().lower()[:255]

    # Qulf kaliti IDENTIFIKATOR + IP: faqat identifikator bo'yicha qulflash begona
    # odamga istalgan hisobni (masalan `admin`) cheksiz bloklash imkonini berardi —
    # tiklash yo'li yo'q xizmatdan voz kechirish hujumi.
    lock_key = f"{normalized}|{ip}"
    if await tokens.is_locked(lock_key):
        raise HTTPException(status_code=429, detail=t("auth.too_many_attempts"))

    user: User | None = None
    if kind is not None:
        column = User.corporate_email if kind[0] == "email" else User.username
        user = (await db.execute(select(User).where(column == normalized))).scalar_one_or_none()

    # Foydalanuvchi topilmasa ham SOXTA xesh bilan tekshiriladi — javob vaqti
    # hisob mavjudligini bildirmaydi.
    ok = await run_in_threadpool(
        verify_password, payload.password, user.password_hash if user else None
    )
    if user is None or not ok:
        n = await tokens.record_failure(lock_key)
        logger.info("login muvaffaqiyatsiz (%s), urinish %s", normalized, n)
        raise HTTPException(status_code=401, detail=t("auth.credentials_invalid"))

    if not user.is_active:
        raise HTTPException(status_code=403, detail=t("user.inactive", user.language))
    # Tasdiqlash BARCHA rollar uchun talab qilinadi. Faqat talabalar uchun
    # tekshirish xodim qatorlarini himoyasiz qoldirardi; seed va administrator
    # yaratgan hisoblar `email_verified=True` bilan keladi, shuning uchun bu
    # ularga xalaqit bermaydi.
    if not user.email_verified:
        raise HTTPException(status_code=403, detail=t("auth.email_not_verified", user.language))

    await tokens.clear_failures(lock_key)
    audit.record(
        db, action="auth.login", actor=user, target_type="user", target_id=user.id,
        meta={"channel": "password", "kind": kind[0] if kind else "unknown"}, ip=ip,
    )
    has_profile = await _has_student_profile(db, user)
    return TokenOut(
        access_token=create_access_token(
            str(user.id), user.role.value, token_version=user.token_version
        ),
        role=user.role,
        is_new_user=user.role == UserRole.STUDENT and not has_profile,
    )


@router.post("/password", response_model=MeOut)
async def change_password(
    payload: PasswordChangeIn, user: CurrentUser, db: DB, ip: ClientIP
) -> MeOut:
    ok = await run_in_threadpool(verify_password, payload.current_password, user.password_hash)
    if not ok:
        raise HTTPException(status_code=401, detail=t("auth.credentials_invalid", user.language))
    user.password_hash = await run_in_threadpool(hash_password, payload.new_password)
    # Parol o'zgardi -> BARCHA eski sessiyalar bekor (reja §13). Busiz
    # o'g'irlangan token muddati tugagunicha ishlashda davom etardi va
    # foydalanuvchi "parolni o'zgartirdim, endi xavfsiz" deb o'ylardi.
    revoke_sessions(user)
    audit.record(
        db, action="auth.password_change", actor=user, target_type="user",
        target_id=user.id, ip=ip,
    )
    await db.flush()
    return await _me_out(user, db)



# ── Bot orqali ro'yxatdan o'tish (qarorlar A, B, C, D, N, O) ────────────────

def _code_subject(email: str, telegram_id: int) -> str:
    """Kod SUBYEKTI — (pochta + telegram_id) juftligi (qaror O).

    Shu sababli qurbonning pochtasiga ketgan kod BOSHQA Telegram hisobidan
    ishlatilmaydi, va hujumchining xato urinishlari qurbonning hisoblagichiga
    yozilmaydi (qaror P).
    """
    return f"{email}|{telegram_id}"


@router.post(
    "/bot/register/start",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(require_bot_service)],
)
async def bot_register_start(payload: BotRegisterStartIn, db: DB) -> dict:
    """Botda ro'yxatdan o'tishni boshlaydi: pochtaga 6 xonali kod yuboradi.

    HAR DOIM bir xil matn qaytaradi (qaror N). Pochta allaqachon band bo'lsa
    kod YUBORILMAYDI va javob O'ZGARMAYDI:
      - band hisobga yozish yo'li yopiladi (hisobni egallash);
      - "band" va "yuborildi" javoblari farq qilsa, bu pochta mavjudligini
        oshkor qiluvchi orakul bo'lardi.
    Mavjud hisobni Telegramga bog'lash — web -> bot deep-link yo'li (o'zgarmadi).
    """
    lang = payload.language or UserLanguage.UZ
    kind = classify_identifier(payload.email)
    if kind is None or kind[0] != "email":
        raise HTTPException(status_code=400, detail=t("auth.email_domain_invalid", lang))
    _, address = kind

    existing = (
        await db.execute(select(User).where(User.corporate_email == address))
    ).scalar_one_or_none()
    if existing is not None:
        logger.info("bot register: mavjud hisob uchun so'rov e'tiborsiz qoldirildi")
        return {"detail": t("auth.code_sent", lang)}

    subject = _code_subject(address, payload.telegram_id)
    code = await tokens.issue_code(
        tokens.PURPOSE_EMAIL_CODE, subject,
        ttl_seconds=settings.EMAIL_CODE_TTL_SECONDS,
    )
    if code is None:
        # Cooldown — kod allaqachon yuborilgan. Javob BIR XIL.
        return {"detail": t("auth.code_sent", lang)}

    # `register` dan farqli: bu yerda talaba botda kodni KUTIB turadi, shuning
    # uchun pochta ketmaganini jimgina o'tkazib yubormaymiz.
    sent = await mailer.send_code(address, code, lang.value)
    if not sent and not settings.DEBUG:
        await tokens.drop_code(tokens.PURPOSE_EMAIL_CODE, subject)
        raise HTTPException(status_code=503, detail=t("auth.code_send_failed", lang))
    return {"detail": t("auth.code_sent", lang)}


@router.post(
    "/bot/register/verify",
    response_model=TokenOut,
    dependencies=[Depends(require_bot_service)],
)
async def bot_register_verify(
    payload: BotRegisterVerifyIn, db: DB, ip: ClientIP
) -> TokenOut:
    """Kodni tekshiradi va hisobni BITTA tranzaksiyada yaratadi.

    Tartib muhim (qaror C): `telegram_id` faqat kod tasdiqlangandan KEYIN
    bog'lanadi — undan oldin bog'lasak, begona odam istalgan `@turin.uz`
    pochtani kiritib o'z Telegramini band qilib qo'yardi.

    Parol SO'RALMAYDI (qaror D): `password_hash` NULL qoladi. Web'ga kirish
    uchun talaba parolni `/auth/password/reset` -> bot tasdig'i orqali
    o'rnatadi (qaror E) — bu bot orqali o'tgan hisob uchun YAGONA yo'l.
    """
    lang = payload.language or UserLanguage.UZ
    kind = classify_identifier(payload.email)
    if kind is None or kind[0] != "email":
        raise HTTPException(status_code=400, detail=t("auth.email_domain_invalid", lang))
    _, address = kind
    subject = _code_subject(address, payload.telegram_id)

    if await tokens.peek_code_attempts(
        tokens.PURPOSE_EMAIL_CODE, subject
    ) >= settings.EMAIL_CODE_MAX_ATTEMPTS:
        raise HTTPException(status_code=429, detail=t("auth.code_too_many", lang))
    if not await tokens.verify_code(tokens.PURPOSE_EMAIL_CODE, subject, payload.code):
        raise HTTPException(status_code=400, detail=t("auth.code_invalid", lang))

    # Kod tasdiqlandi, lekin qatorni YANA tekshiramiz: start bilan verify
    # orasida o'sha pochta web orqali ro'yxatdan o'tgan bo'lishi mumkin.
    existing = (
        await db.execute(select(User).where(User.corporate_email == address))
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=409, detail=t("auth.telegram_taken", lang))

    user = User(
        corporate_email=address,
        role=UserRole.STUDENT,
        language=lang,
        is_active=True,
        email_verified=True,   # kod pochta egaligini isbotladi
        password_hash=None,    # qaror D
    )
    db.add(user)
    await db.flush()
    await _bind_telegram(db, user, payload.telegram_id)
    audit.record(
        db, action="auth.bot_register", actor=user, target_type="user",
        target_id=user.id, meta={"channel": "bot"}, ip=ip,
    )
    await db.commit()
    # Kod faqat COMMITDAN KEYIN o'chiriladi: yuqorida biror narsa yiqilsa,
    # talaba kodi bilan qayta urinib ko'radi (cooldown yangisini bermaydi).
    await tokens.drop_code(tokens.PURPOSE_EMAIL_CODE, subject)
    return TokenOut(
        access_token=create_access_token(
            str(user.id), user.role.value, token_version=user.token_version
        ),
        role=user.role,
        is_new_user=True,
    )


# ── Parol o'rnatish / tiklash (qarorlar D, E, F, Q) ─────────────────────────

def _password_set_link(token: str) -> str:
    # HashRouter — marshrut `#` dan keyin turadi (`_verification_link` bilan bir xil).
    return f"{settings.PUBLIC_BASE_URL.rstrip('/')}/#/set-password?token={token}"


@router.post("/password/reset", status_code=status.HTTP_202_ACCEPTED)
async def password_reset(
    payload: PasswordResetIn,
    db: DB,
    accept_language: Annotated[str | None, Header()] = None,
) -> dict:
    """Parol o'rnatish/tiklashni BOSHLAYDI. Har doim 202 — mavjudlik oshkor emas.

    Bot orqali o'tgan hisobda parol umuman yo'q, shuning uchun bu endpoint
    "tiklash" ham, "birinchi marta o'rnatish" ham (qaror E).

    Telegram bog'langan bo'lsa tasdiqlash SO'ROVI botga ketadi — havola emas.
    Havolani darhol yuborsak, so'rovni boshlagan har kim (hujumchi bo'lsa ham)
    qurbonning chatidagi havolani... ko'rmaydi, lekin qurbon nima uchun havola
    kelganini bilmaydi. Tasdiqlash tugmasi qurbonga NAZORAT beradi.

    Telegram bog'lanmagan bo'lsa — pochtaga havola (qaror F zaxira yo'li).
    """
    lang = payload.language or normalize_lang(accept_language)
    kind = classify_identifier(payload.email)
    if kind is None or kind[0] != "email":
        raise HTTPException(status_code=400, detail=t("auth.email_domain_invalid", lang))
    user = (
        await db.execute(select(User).where(User.corporate_email == kind[1]))
    ).scalar_one_or_none()
    if user is None or not user.is_active or not user.email_verified:
        return {"detail": t("auth.password_reset_accepted", lang)}

    # Bir subyektga bir vaqtda bitta so'rov — spam va chalkashlikka qarshi.
    fresh = await tokens.issue_code(
        "pw_reset_cooldown", str(user.id),
        ttl_seconds=settings.CODE_RESEND_COOLDOWN_SECONDS,
    )
    if fresh is None:
        return {"detail": t("auth.password_reset_accepted", lang)}

    token = await tokens.issue(
        tokens.PURPOSE_PASSWORD_SET, str(user.id),
        ttl_seconds=settings.PASSWORD_SET_TTL_SECONDS,
    )
    if user.telegram_id:
        await notifications.send_message(
            user.telegram_id,
            t("auth.password_confirm_prompt", user.language),
            reply_markup={
                "inline_keyboard": [[
                    {"text": t("auth.password_confirm_yes", user.language),
                     "callback_data": f"pw:y:{token}"},
                    {"text": t("auth.password_confirm_no", user.language),
                     "callback_data": f"pw:n:{token}"},
                ]]
            },
        )
    else:
        # Qaror F: Telegramsiz hisob butunlay qulflanib qolmasin.
        await mailer.send_password_set(
            user.corporate_email, _password_set_link(token), user.language.value
        )
    return {"detail": t("auth.password_reset_accepted", lang)}


@router.post("/password/confirm", dependencies=[Depends(require_bot_service)])
async def password_confirm(payload: PasswordConfirmIn, db: DB, ip: ClientIP) -> dict:
    """Bot tugmasi bosilganda. Tasdiqlansa — havola, rad etilsa — token o'chadi.

    `require_bot_service` bot JARAYONINI autentifikatsiya qiladi, foydalanuvchini
    ANIQLAMAYDI. Shuning uchun `telegram_id` tokenning egasiga mos kelishi
    tekshiriladi (qaror Q) — aks holda tokenni ko'rgan istalgan telegram_id uni
    ishlatib olardi.

    Token bu yerda ISHLATILMAYDI (faqat rad etilganda o'chadi): uni web'dagi
    `/auth/set-password` ishlatadi. Ikki marta "Ha" bosilsa bir xil havola
    qaytadi — zararsiz.
    """
    user_id = await tokens.peek(tokens.PURPOSE_PASSWORD_SET, payload.token)
    if user_id is None:
        raise HTTPException(status_code=400, detail=t("auth.link_token_invalid"))
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if user is None or not user.is_active:
        raise HTTPException(status_code=404, detail=t("user.not_found"))
    if user.telegram_id != payload.telegram_id:
        # Token egasi emas — tokenni o'chirmaymiz ham (haqiqiy egasi ishlatsin).
        raise HTTPException(status_code=403, detail=t("auth.forbidden", user.language))

    if not payload.approve:
        await tokens.consume(tokens.PURPOSE_PASSWORD_SET, payload.token)
        audit.record(
            db, action="auth.password_reset_denied", actor=user,
            target_type="user", target_id=user.id, ip=ip,
        )
        return {"detail": t("auth.password_confirm_denied", user.language)}

    return {
        "detail": t(
            "auth.password_set_link", user.language,
            link=_password_set_link(payload.token),
        )
    }


@router.post("/set-password", response_model=TokenOut)
async def set_password(payload: PasswordSetIn, db: DB, ip: ClientIP) -> TokenOut:
    """Bir martalik token bilan parol o'rnatadi va darhol kirgizadi."""
    user_id = await tokens.consume(tokens.PURPOSE_PASSWORD_SET, payload.token)
    if user_id is None:
        raise HTTPException(status_code=400, detail=t("auth.link_token_invalid"))
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if user is None or not user.is_active:
        raise HTTPException(status_code=404, detail=t("user.not_found"))

    user.password_hash = await run_in_threadpool(hash_password, payload.new_password)
    # Parol TIKLANDI -> eski sessiyalar bekor (reja §13). Tiklash aynan
    # "hisobim boshqa qo'lda" holatida ishlatiladi, ya'ni eski tokenlarni
    # tirik qoldirish tiklashning ma'nosini yo'q qilardi.
    #
    # Tartib MUHIM: versiya OSHIRILGANDAN keyin token yaratiladi, shunda
    # yangi token yangi versiyani olib yuradi va darhol ishlaydi.
    revoke_sessions(user)
    # Lockout'ni tozalaymiz: 10 marta xato parol kiritib o'zini qulflagan talaba
    # parolni tiklagandan keyin ham 429 olardi va yangi parol ishlamayapti deb
    # o'ylardi. Kalit `{identifikator}|{ip}` bo'lgani uchun ikkalasi ham kerak.
    await tokens.clear_failures(f"{user.corporate_email}|{ip}")
    if user.username:
        await tokens.clear_failures(f"{user.username}|{ip}")
    audit.record(
        db, action="auth.password_set", actor=user, target_type="user",
        target_id=user.id, ip=ip,
    )
    await db.flush()
    has_profile = await _has_student_profile(db, user)
    return TokenOut(
        access_token=create_access_token(
            str(user.id), user.role.value, token_version=user.token_version
        ),
        role=user.role,
        is_new_user=user.role == UserRole.STUDENT and not has_profile,
    )


# ── Telegram ────────────────────────────────────────────────────────────────

@router.post("/telegram", response_model=TokenOut)
async def telegram_login(payload: TelegramInitLogin, db: DB) -> TokenOut:
    tg_user = verify_telegram_init_data(payload.init_data)
    tg_id = tg_user.get("id")
    if not tg_id:
        raise HTTPException(status_code=401, detail=t("auth.telegram_no_user_id"))
    user = (
        await db.execute(select(User).where(User.telegram_id == tg_id))
    ).scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=404, detail=t("auth.telegram_not_linked"))
    if not user.is_active:
        raise HTTPException(status_code=403, detail=t("user.inactive", user.language))
    # `/login` bu tekshiruvni BARCHA rollar uchun qiladi (:235) — bu yerda yo'q
    # edi. Bog'langan `telegram_id` bu yerda to'liq JWT beradi, ya'ni parolsiz
    # va pochta tasdig'isiz kirish yo'li bo'lib qolardi. Bugungi kodda bog'lash
    # faqat JWT orqali bo'lgani uchun holat yuzaga kelmasdi, lekin bot orqali
    # ro'yxatdan o'tish IKKINCHI bog'lash yo'lini qo'shadi — invariant bir xil
    # bo'lishi kerak.
    if not user.email_verified:
        raise HTTPException(
            status_code=403, detail=t("auth.email_not_verified", user.language)
        )
    return TokenOut(
        access_token=create_access_token(
            str(user.id), user.role.value, token_version=user.token_version
        ), role=user.role
    )


@router.post("/telegram/link", response_model=TelegramLinkOut)
async def telegram_link(user: CurrentUser) -> TelegramLinkOut:
    """Web/TWA'da chaqiriladi. Parol Telegram chatiga HECH QACHON kirmaydi —
    foydalanuvchi shu deep-link'ni bosadi, bot tokenni ishlatadi."""
    token = await tokens.issue(
        tokens.PURPOSE_TELEGRAM_LINK, str(user.id),
        ttl_seconds=settings.TELEGRAM_LINK_TTL_SECONDS,
    )
    bot = settings.TELEGRAM_BOT_USERNAME.lstrip("@")
    return TelegramLinkOut(
        token=token,
        deep_link=f"https://t.me/{bot}?start={token}" if bot else "",
        expires_in=settings.TELEGRAM_LINK_TTL_SECONDS,
    )


@router.post(
    "/telegram/link/consume",
    response_model=MeOut,
    dependencies=[Depends(require_bot_service)],
)
async def telegram_link_consume(payload: TelegramLinkConsumeIn, db: DB, ip: ClientIP) -> MeOut:
    user_id = await tokens.consume(tokens.PURPOSE_TELEGRAM_LINK, payload.token)
    if user_id is None:
        raise HTTPException(status_code=400, detail=t("auth.link_token_invalid"))
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if user is None or not user.is_active:
        raise HTTPException(status_code=404, detail=t("user.not_found"))

    await _bind_telegram(db, user, payload.telegram_id)
    audit.record(
        db, action="auth.telegram_linked", actor=user, target_type="user",
        target_id=user.id, ip=ip,
    )
    return await _me_out(user, db)


# ── Joriy foydalanuvchi ─────────────────────────────────────────────────────

@router.patch("/me", response_model=MeOut)
async def update_me(payload: MeUpdate, user: ActingUser, db: DB) -> MeOut:
    user.language = payload.language
    await db.flush()
    return await _me_out(user, db)


@router.get("/me", response_model=MeOut)
async def me(user: ActingUser, db: DB) -> MeOut:
    # ActingUser: oddiy JWT (Web/TWA) YOKI bot-service (Bearer bot-token + X-Telegram-Id).
    return await _me_out(user, db)


async def _has_student_profile(db: AsyncSession, user: User) -> bool:
    return (
        await db.execute(select(Student.id).where(Student.user_id == user.id))
    ).scalar_one_or_none() is not None


async def _me_out(user: User, db: AsyncSession) -> MeOut:
    return MeOut(
        id=str(user.id),
        corporate_email=user.corporate_email,
        username=user.username,
        role=user.role,
        language=user.language,
        email_verified=user.email_verified,
        telegram_id=user.telegram_id,
        has_student_profile=await _has_student_profile(db, user),
        # Bot orqali o'tgan hisobda parol yo'q (qaror D) — UI shuni ko'rsatadi.
        has_password=user.password_hash is not None,
        permissions=perms_for(user.role),
    )
