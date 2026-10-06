"""Autentifikatsiya — parol asosida, 3 kanal, yagona JWT.

  POST /auth/register              → talaba self-registration (@turin.uz + parol)
  POST /auth/verify-email          → pochtadagi havola tokeni → tasdiq + avto-kirish
  POST /auth/resend-verification   → havolani qayta yuborish
  POST /auth/login                 → username/talaba ID (0017) yoki pochta + parol
  POST /auth/password              → o'z parolini almashtirish
  POST /auth/telegram              → TWA initData 1-click (oldindan bog'langan hisob)
  POST /auth/telegram/link         → web'da bir martalik bog'lash deep-link'i
  POST /auth/telegram/link/consume → bot tokenni ishlatadi va Telegram ID ni bog'laydi
  POST /auth/bot/register          → botda POCHTASIZ hisob (0017)
  GET  /auth/register/programs     → forma uchun yo'nalishlar (ANONIM, 0017)
  POST /auth/register/web          → web forma → botda tasdiqlash havolasi (0017)
  GET  /auth/register/web/status   → brauzer poll qiladi → parol o'rnatish tokeni
  POST /auth/telegram/login        → "Telegram orqali kirish" ni boshlaydi (0017)
  GET  /auth/telegram/login/status → brauzer poll qiladi → JWT
  GET/PATCH /auth/me               → joriy foydalanuvchi

OTP butunlay olib tashlandi (`core/otp.py` o'chirildi). Parolni brute-force
qilishga qarshi `core/tokens.py` dagi (identifikator + IP) lockout ishlaydi.
"""
from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Query, status
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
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
    identity_confirmed,
    require_bot_service,
    revoke_sessions,
    verify_password,
    verify_telegram_init_data,
)
from app.models.enums import CatalogItemType, UserLanguage, UserRole
from app.models.student import Student
from app.models.user import User
from app.schemas.catalog import CatalogOption
from app.schemas.student import StudentOnboarding
from app.schemas.auth import (
    AddEmailIn,
    BotRegisterIn,
    ConfirmEmailIn,
    ConfirmInBotIn,
    LoginIn,
    MeOut,
    MeUpdate,
    PasswordChangeIn,
    PasswordConfirmIn,
    PasswordResetIn,
    PasswordSetIn,
    PendingOut,
    RegisterIn,
    RegisterWebIn,
    ResendVerificationIn,
    TelegramInitLogin,
    TelegramLinkConsumeIn,
    TelegramLinkOut,
    TokenOut,
    VerifyEmailIn,
)
from app.services import catalog_service, student_service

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

    BOG'LASHGA HUQUQ bu yerda tekshirilMAYDI — CHAQIRUVCHIDA. Sabab: huquq
    yo'lga qarab boshqacha isbotlanadi. Mavjud hisobga bog'lashda isbot —
    tasdiqlangan pochta (`telegram_link_consume`). Ro'yxatdan o'tishda esa
    hisob AYNAN shu bog'lash bilan tug'iladi va isbot boshqa: brauzerdagi
    bir martalik token + botdagi tasdiq. Shartni shu yerda qoldirsak,
    pochtasiz ro'yxatdan o'tish umuman mumkin bo'lmasdi.
    """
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
    background: BackgroundTasks,
    accept_language: Annotated[str | None, Header()] = None,
) -> dict:
    """Har doim 202 — pochta bandligini OSHKOR QILMAYDI.

    VAQT ham oshkor qilmasin: har ikki yo'lda parol xeshlanadi (argon2 —
    sekin) va pochta javobdan KEYIN, fonda yuboriladi (SMTP kechikishi).
    Ilgari mavjud hisob uchun javob darhol qaytardi, yangisi uchun esa xesh
    va pochtani kutardi — farq pochta ro'yxatda borligini aytib qo'yardi.
    """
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
        await run_in_threadpool(hash_password, payload.password)  # vaqtni tenglash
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
    background.add_task(mailer.send_verification, address, link, user.language.value)
    return {"detail": t("auth.register_accepted", lang)}


@router.post("/resend-verification", status_code=status.HTTP_202_ACCEPTED)
async def resend_verification(
    payload: ResendVerificationIn, db: DB, background: BackgroundTasks,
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
        # Fonda — SMTP kechikishi pochta borligini vaqt orqali oshkor qilmasin.
        background.add_task(mailer.send_verification, user.corporate_email, link, user.language.value)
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
    #
    # 0017 dan keyin pochta YOKI Telegram yetarli: botdan kelgan talabada
    # pochta umuman yo'q va eski shart uni O'Z hisobiga kirgizmasdi.
    if not identity_confirmed(user):
        raise HTTPException(status_code=403, detail=t("auth.identity_unconfirmed", user.language))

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



# ── Bot orqali ro'yxatdan o'tish (qarorlar A, C, D) ─────────────────────────

def _code_subject(email: str, owner: object) -> str:
    """Kod SUBYEKTI — (pochta + EGASI) juftligi (qaror O).

    Egasi kim bo'lishi oqimga bog'liq: profilga pochta qo'shishda —
    `user.id`. Juftlik SHART: faqat pochta bo'yicha kalitlansa, qurbonning
    manziliga ketgan kodni BOSHQA hisob ishlatib olardi. Xato urinishlar ham
    shu juftlikka yoziladi, ya'ni hujumchi qurbonning hisoblagichini
    to'ldirib uni bloklab qo'ya olmaydi (qaror P).
    """
    return f"{email}|{owner}"


def _deep_link(token: str, prefix: str) -> str:
    """Botga `/start <prefix>_<token>` deep-link'i.

    PREFIKS SHART: bot `/start` payload'idan tokenning MAQSADINI bilishi kerak
    (bog'lash, ro'yxatdan o'tish, kirish). Tokenning o'zi uch maqsadda bir xil
    ko'rinadi, ya'ni prefikssiz bot uni noto'g'ri oqimga yuborardi.
    """
    bot = settings.TELEGRAM_BOT_USERNAME.lstrip("@")
    return f"https://t.me/{bot}?start={prefix}_{token}" if bot else ""


@router.post(
    "/bot/register",
    response_model=TokenOut,
    dependencies=[Depends(require_bot_service)],
)
async def bot_register(payload: BotRegisterIn, db: DB, ip: ClientIP) -> TokenOut:
    """Botdan kelgan talaba uchun POCHTASIZ hisob yaratadi (0017).

    SHAXS ISBOTI — `telegram_id`: uni bot Telegram'dan oladi, foydalanuvchi
    yozmaydi. Ilgari isbot pochtaga ketgan kod edi; u pochtasi bo'lmagan
    talabani (yoki pochtasini ishlatmaydiganini) tizimdan butunlay chiqarib
    tashlardi.

    IDEMPOTENT: shu `telegram_id` uchun hisob bor bo'lsa YANGISI yaratilmaydi
    va o'sha hisobning tokeni qaytadi. Bot tarmoq xatosidan keyin qayta
    urinishi mumkin, va ikkinchi hisob talabani o'z profilidan ajratib
    qo'yardi.

    Parol SO'RALMAYDI (qaror D): `password_hash` NULL qoladi. Web'ga kirish
    uchun talaba keyin botdan parol o'rnatadi.
    """
    lang = payload.language or UserLanguage.UZ
    user = (
        await db.execute(select(User).where(User.telegram_id == payload.telegram_id))
    ).scalar_one_or_none()
    if user is None:
        user = User(
            corporate_email=None,          # 0017: pochta ixtiyoriy
            telegram_id=payload.telegram_id,
            role=UserRole.STUDENT,
            language=lang,
            is_active=True,
            email_verified=False,          # pochta YO'Q — Telegram isbotlaydi
            password_hash=None,            # qaror D
        )
        db.add(user)
        await db.flush()
        audit.record(
            db, action="auth.bot_register", actor=user, target_type="user",
            target_id=user.id, meta={"channel": "bot"}, ip=ip,
        )
        await db.commit()
    elif not user.is_active:
        raise HTTPException(status_code=403, detail=t("user.inactive", user.language))

    has_profile = await _has_student_profile(db, user)
    return TokenOut(
        access_token=create_access_token(
            str(user.id), user.role.value, token_version=user.token_version
        ),
        role=user.role,
        is_new_user=not has_profile,
    )


# ── Web'da ro'yxatdan o'tish: forma -> bot tasdig'i -> parol (0017) ─────────
#
# NEGA BOT TASDIG'I: pochta olib tashlangach, "bu odam haqiqiy" deyishning
# yagona qolgan yo'li — Telegram hisobi. Formani to'ldirgan har kim emas,
# BOTDA tasdiqlagan odam hisob oladi.
#
# NEGA MA'LUMOT REDIS'DA, YARIM HISOBDA EMAS: tasdiqlanmaguncha `users` va
# `students` ga hech narsa yozilmaydi. Aks holda forma to'ldirib tashlab
# ketilgan har urinish talaba ID'sini BAND qilib qo'yardi (`student_id_number`
# UNIQUE) va haqiqiy talaba keyin ro'yxatdan o'ta olmasdi.

@router.get("/register/programs", response_model=list[CatalogOption])
async def register_programs(
    db: DB,
    accept_language: Annotated[str | None, Header()] = None,
) -> list[CatalogOption]:
    """Ro'yxatdan o'tish formasi uchun yo'nalishlar — ANONIM.

    0017 dan keyin forma autentifikatsiyadan OLDIN to'ldiriladi, ya'ni
    `/catalog/PROGRAM/options` (ActingUser talab qiladi) unga yaramaydi va
    ro'yxat bo'sh chiqib, talaba umuman ro'yxatdan o'ta olmasdi.

    ALOHIDA endpoint, katalogni ochib qo'yish EMAS: bu yerdan FAQAT
    yo'nalishlar chiqadi. Katalogni butunlay anonim qilsak, viloyat va soha
    ro'yxatlari ham ochilib ketardi — hech qanday foyda bermaydigan
    kengayish.
    """
    return await catalog_service.options(
        db, CatalogItemType.PROGRAM, normalize_lang(accept_language)
    )


@router.post("/register/web", response_model=PendingOut)
async def register_web_start(payload: RegisterWebIn, db: DB) -> PendingOut:
    """Formani TEKSHIRADI va botda tasdiqlash uchun havola qaytaradi."""
    lang = payload.language or UserLanguage.UZ
    try:
        profile = StudentOnboarding.model_validate(payload.profile)
    except ValidationError as exc:
        # Pydantic xatolarini AYNAN o'sha shaklda qaytaramiz — web forma ularni
        # maydonlarga joylaydi (odatdagi 422 bilan bir xil ko'rinish).
        raise RequestValidationError(exc.errors()) from exc

    # Band talaba ID'sini DARHOL aytamiz. Bu "orakul" emas: talaba ID pochta
    # kabi shaxsiy manzil emas, va aks holda talaba butun oqimdan o'tib,
    # oxirida botda "band" xabarini olardi.
    taken = (
        await db.execute(
            select(Student.id).where(
                Student.student_id_number == profile.student_id_number
            )
        )
    ).scalar_one_or_none()
    if taken is not None:
        raise HTTPException(status_code=409, detail=t("auth.student_id_taken", lang))

    token = await tokens.issue(
        tokens.PURPOSE_REGISTER_PENDING,
        json.dumps({"profile": payload.profile, "language": lang.value}),
        ttl_seconds=settings.TELEGRAM_LINK_TTL_SECONDS,
    )
    return PendingOut(
        token=token,
        deep_link=_deep_link(token, "reg"),
        expires_in=settings.TELEGRAM_LINK_TTL_SECONDS,
    )


@router.post(
    "/register/web/confirm",
    dependencies=[Depends(require_bot_service)],
)
async def register_web_confirm(payload: ConfirmInBotIn, db: DB, ip: ClientIP) -> dict:
    """Bot [Ha] bosdi: hisob + profil BITTA tranzaksiyada yaratiladi."""
    raw = await tokens.consume(tokens.PURPOSE_REGISTER_PENDING, payload.token)
    if raw is None:
        raise HTTPException(status_code=400, detail=t("auth.link_token_invalid"))
    data = json.loads(raw)
    lang = UserLanguage(data.get("language", UserLanguage.UZ.value))
    profile = StudentOnboarding.model_validate(data["profile"])

    existing = (
        await db.execute(select(User).where(User.telegram_id == payload.telegram_id))
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=409, detail=t("auth.telegram_taken", lang))

    user = User(
        corporate_email=None,
        role=UserRole.STUDENT,
        language=lang,
        is_active=True,
        email_verified=False,
        password_hash=None,
    )
    db.add(user)
    await db.flush()
    await _bind_telegram(db, user, payload.telegram_id)
    await student_service.onboard(db, user, profile)
    audit.record(
        db, action="auth.web_register", actor=user, target_type="user",
        target_id=user.id, meta={"channel": "web+bot"}, ip=ip,
    )
    await db.commit()

    # Natija BRAUZER kutayotgan token ostiga yoziladi. Parol o'rnatish tokeni
    # AYNAN shu yerda beriladi: bot parolni so'ramaydi ham, yubormaydi ham
    # (qaror D) — u faqat "endi web'da parol qo'ying" deydi.
    pw_token = await tokens.issue(
        tokens.PURPOSE_PASSWORD_SET, str(user.id),
        ttl_seconds=settings.PASSWORD_SET_TTL_SECONDS,
    )
    await tokens.put(
        tokens.PURPOSE_REGISTER_READY, payload.token, pw_token,
        ttl_seconds=settings.TELEGRAM_LINK_TTL_SECONDS,
    )
    # `auth.register_accepted` EMAS: u matni pochta haqida ("tasdiqlash
    # havolasi yuborildi") va bu oqimda pochta umuman yo'q.
    return {"detail": t("auth.register_confirmed", lang)}


@router.get("/register/web/status")
async def register_web_status(
    token: Annotated[str, Query(min_length=8, max_length=128)],
) -> dict:
    """Brauzer shu yerni so'raydi: tasdiqlandimi?

    `peek` — `consume` EMAS: sahifa bir necha marta so'raydi (poll) va
    birinchi javobdan keyin token o'chib ketsa, tarmoq uzilishi talabani
    parolsiz qoldirardi. Token o'z muddati bilan o'chadi.
    """
    ready = await tokens.peek(tokens.PURPOSE_REGISTER_READY, token)
    if ready:
        return {"status": "ready", "password_token": ready}
    if await tokens.peek(tokens.PURPOSE_REGISTER_PENDING, token):
        return {"status": "pending"}
    return {"status": "expired"}


# ── Telegram orqali KIRISH (0017) ──────────────────────────────────────────
#
# Shakli ro'yxatdan o'tish bilan BIR XIL: web boshlaydi -> bot tasdiqlaydi ->
# web natijani oladi. Telegram Login Widget'dan farqi — domen sozlash va
# tashqi skript kerak emas, va oqim botning ichida qoladi (qaror A).

@router.post("/telegram/login", response_model=PendingOut)
async def telegram_login_start() -> PendingOut:
    """Kirish so'rovini boshlaydi. Hech qanday shaxsiy ma'lumot SO'RALMAYDI."""
    token = await tokens.issue(
        tokens.PURPOSE_TG_LOGIN_PENDING, "wait",
        ttl_seconds=settings.TELEGRAM_LINK_TTL_SECONDS,
    )
    return PendingOut(
        token=token,
        deep_link=_deep_link(token, "login"),
        expires_in=settings.TELEGRAM_LINK_TTL_SECONDS,
    )


@router.post(
    "/telegram/login/confirm",
    dependencies=[Depends(require_bot_service)],
)
async def telegram_login_confirm(payload: ConfirmInBotIn, db: DB, ip: ClientIP) -> dict:
    """Bot [Ha] bosdi: shu Telegram hisobining egasiga kirish ruxsati."""
    if await tokens.consume(tokens.PURPOSE_TG_LOGIN_PENDING, payload.token) is None:
        raise HTTPException(status_code=400, detail=t("auth.link_token_invalid"))
    user = (
        await db.execute(select(User).where(User.telegram_id == payload.telegram_id))
    ).scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=404, detail=t("auth.telegram_not_linked"))
    if not user.is_active:
        raise HTTPException(status_code=403, detail=t("user.inactive", user.language))

    audit.record(
        db, action="auth.login", actor=user, target_type="user", target_id=user.id,
        meta={"channel": "telegram_confirm"}, ip=ip,
    )
    await db.commit()
    # Tayyor JWT EMAS, foydalanuvchi ID: token Redis'da turadi va JWT ni
    # brauzer so'raganda yasaymiz. Shu sababli botdagi tasdiqdan keyin
    # hisob bloklansa, brauzer baribir ichkariga kira olmaydi.
    await tokens.put(
        tokens.PURPOSE_TG_LOGIN_READY, payload.token, str(user.id),
        ttl_seconds=settings.TELEGRAM_LINK_TTL_SECONDS,
    )
    return {"detail": t("auth.login_confirmed", user.language)}


@router.get("/telegram/login/status", response_model=TokenOut | dict)
async def telegram_login_status(
    token: Annotated[str, Query(min_length=8, max_length=128)], db: DB,
) -> TokenOut | dict:
    """Brauzer poll qiladi. Tasdiqlangan bo'lsa JWT qaytadi.

    Token SHU YERDA ishlatiladi (`consume`): JWT bir marta beriladi, ya'ni
    havolani ko'rgan boshqa odam uni qayta ishlatolmaydi.
    """
    if await tokens.peek(tokens.PURPOSE_TG_LOGIN_PENDING, token):
        return {"status": "pending"}
    user_id = await tokens.consume(tokens.PURPOSE_TG_LOGIN_READY, token)
    if user_id is None:
        return {"status": "expired"}
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if user is None or not user.is_active or not identity_confirmed(user):
        return {"status": "expired"}
    has_profile = await _has_student_profile(db, user)
    return TokenOut(
        access_token=create_access_token(
            str(user.id), user.role.value, token_version=user.token_version
        ),
        role=user.role,
        is_new_user=user.role == UserRole.STUDENT and not has_profile,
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
    kind = classify_identifier(payload.identifier)
    if kind is None:
        # Shakl xato — javob BIR XIL 202. Xato kod bersak, identifikator
        # shakli oshkor bo'lardi.
        return {"detail": t("auth.password_reset_accepted", lang)}
    column = User.corporate_email if kind[0] == "email" else User.username
    user = (
        await db.execute(select(User).where(column == kind[1]))
    ).scalar_one_or_none()
    # Shaxs TASDIQLANGAN bo'lishi shart (0017): pochta tasdiqlangan YOKI
    # Telegram bog'langan. Aks holda begona odam tasdiqlanmagan qatorga
    # parol o'rnatib, uni egallab olardi.
    if user is None or not user.is_active or not identity_confirmed(user):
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
    elif user.corporate_email:
        # Qaror F: Telegramsiz hisob butunlay qulflanib qolmasin.
        await mailer.send_password_set(
            user.corporate_email, _password_set_link(token), user.language.value
        )
    else:
        # Na Telegram, na pochta. Bu holat 0017 dan keyin nazariy (hisob
        # Telegram bilan tug'iladi), lekin xodim qo'lda yaratsa yuzaga
        # kelishi mumkin. Tokenni O'CHIRAMIZ: uni hech kim ololmaydi va
        # bekorga 15 daqiqa yashab turishi ma'nosiz.
        await tokens.consume(tokens.PURPOSE_PASSWORD_SET, token)
        logger.warning("parol tiklash: %s uchun kanal yo'q", user.id)
    return {"detail": t("auth.password_reset_accepted", lang)}


@router.post(
    "/bot/password",
    dependencies=[Depends(require_bot_service)],
)
async def bot_password_link(payload: BotRegisterIn, db: DB) -> dict:
    """Botdan parol o'rnatish havolasini so'raydi (0017).

    NEGA ALOHIDA YO'L: `/auth/password/reset` POCHTA bilan ishlaydi, pochtasiz
    talabada esa yozadigan manzil yo'q — u web'ga umuman kira olmasdi. Bu
    yerda kalit `telegram_id`: uni bot Telegram'dan oladi, foydalanuvchi
    yozmaydi, ya'ni "bu chatning egasi" isbotlangan.

    TASDIQLASH TUGMASI KERAK EMAS (`/password/reset` dan farqi): u yerda
    so'rovni BEGONA odam boshlashi mumkin va qurbon nazoratni tugma orqali
    oladi. Bu yerda so'rovni chat egasining O'ZI yozmoqda — o'zidan
    tasdiqlashni so'rash ma'nosiz.
    """
    user = (
        await db.execute(select(User).where(User.telegram_id == payload.telegram_id))
    ).scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=404, detail=t("auth.telegram_not_linked"))
    if not user.is_active:
        raise HTTPException(status_code=403, detail=t("user.inactive", user.language))

    # Spamga qarshi: bir vaqtda bitta so'rov (`/password/reset` bilan bir xil).
    if await tokens.issue_code(
        "pw_reset_cooldown", str(user.id),
        ttl_seconds=settings.CODE_RESEND_COOLDOWN_SECONDS,
    ) is None:
        raise HTTPException(status_code=429, detail=t("auth.too_many_attempts"))

    token = await tokens.issue(
        tokens.PURPOSE_PASSWORD_SET, str(user.id),
        ttl_seconds=settings.PASSWORD_SET_TTL_SECONDS,
    )
    return {"link": _password_set_link(token), "detail": t("auth.password_set_link", user.language)}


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
        "detail": t("auth.password_set_link", user.language),
        "link": _password_set_link(payload.token),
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
    if not identity_confirmed(user):
        raise HTTPException(
            status_code=403, detail=t("auth.identity_unconfirmed", user.language)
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

    # Bog'lash huquqi: MAVJUD hisobga bog'lashda pochta tasdiqlangan bo'lishi
    # shart. `POST /auth/telegram` faqat `telegram_id` bo'yicha to'liq JWT
    # beradi, ya'ni bog'lash tasdiqlangan pochta o'rnini bosadigan huquq —
    # tasdiqlanmagan qatorga bog'lash parolsiz va pochta tasdig'isiz kirish
    # yo'lini ochardi.
    if not user.email_verified:
        raise HTTPException(
            status_code=403, detail=t("auth.email_not_verified", user.language)
        )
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


# ── Pochtani KEYIN qo'shish (ixtiyoriy, 0017) ──────────────────────────────
#
# Pochta endi ro'yxatdan o'tish sharti emas, lekin ZAXIRA KANAL sifatida
# qimmatli: Telegram yo'qolsa (raqam almashdi, hisob bloklandi) pochtasiz
# talabaning yagona yo'li — 213-xonaga borish. Shuning uchun uni profildan
# qo'shish mumkin, va qo'shilgani KOD bilan tasdiqlanadi: tasdiqsiz manzil
# parol tiklash kanali bo'la olmaydi.

@router.post("/me/email", status_code=status.HTTP_202_ACCEPTED)
async def add_email_start(payload: AddEmailIn, user: CurrentUser, db: DB) -> dict:
    """Profilga pochta qo'shishni boshlaydi: manzilga 6 xonali kod yuboradi."""
    kind = classify_identifier(payload.email)
    if kind is None or kind[0] != "email":
        raise HTTPException(
            status_code=400, detail=t("auth.email_domain_invalid", user.language)
        )
    _, address = kind

    # Band manzil — BU YERDA oshkor qilinadi va bu to'g'ri: foydalanuvchi
    # allaqachon autentifikatsiyadan o'tgan, ya'ni "kimdir bormi?" degan
    # anonim orakul emas. Jimgina qabul qilsak, talaba kodni bekorga kutardi.
    other = (
        await db.execute(
            select(User.id).where(User.corporate_email == address, User.id != user.id)
        )
    ).scalar_one_or_none()
    if other is not None:
        raise HTTPException(
            status_code=409, detail=t("auth.email_taken", user.language)
        )

    code = await tokens.issue_code(
        tokens.PURPOSE_EMAIL_CODE, _code_subject(address, user.id),
        ttl_seconds=settings.EMAIL_CODE_TTL_SECONDS,
    )
    if code is None:
        # Cooldown — kod hali kuchda. Yangisini yubormaymiz, lekin bu xato emas.
        return {"detail": t("auth.code_sent", user.language)}
    if not await mailer.send_code(address, code, user.language.value) and not settings.DEBUG:
        await tokens.drop_code(tokens.PURPOSE_EMAIL_CODE, _code_subject(address, user.id))
        raise HTTPException(
            status_code=503, detail=t("auth.code_send_failed", user.language)
        )
    return {"detail": t("auth.code_sent", user.language)}


@router.post("/me/email/confirm", response_model=MeOut)
async def add_email_confirm(
    payload: ConfirmEmailIn, user: CurrentUser, db: DB, ip: ClientIP
) -> MeOut:
    """Kodni tekshiradi va manzilni hisobga YOZADI."""
    kind = classify_identifier(payload.email)
    if kind is None or kind[0] != "email":
        raise HTTPException(
            status_code=400, detail=t("auth.email_domain_invalid", user.language)
        )
    _, address = kind
    subject = _code_subject(address, user.id)

    if await tokens.peek_code_attempts(
        tokens.PURPOSE_EMAIL_CODE, subject
    ) >= settings.EMAIL_CODE_MAX_ATTEMPTS:
        raise HTTPException(
            status_code=429, detail=t("auth.code_too_many", user.language)
        )
    if not await tokens.verify_code(tokens.PURPOSE_EMAIL_CODE, subject, payload.code):
        raise HTTPException(
            status_code=400, detail=t("auth.code_invalid", user.language)
        )

    user.corporate_email = address
    user.email_verified = True
    try:
        await db.flush()
    except IntegrityError as exc:
        # Kod yuborilgandan keyin boshqa hisob shu manzilni olgan bo'lishi
        # mumkin. UNIQUE indeks yakuniy hakam — xom 500 o'rniga aniq javob.
        await db.rollback()
        raise HTTPException(
            status_code=409, detail=t("auth.email_taken", user.language)
        ) from exc
    audit.record(
        db, action="auth.email_added", actor=user, target_type="user",
        target_id=user.id, ip=ip,
    )
    await db.commit()
    await tokens.drop_code(tokens.PURPOSE_EMAIL_CODE, subject)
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
