"""Bosqich 2 self-check — 1-qadam: 6 xonali kod primitivi (xavfsizlik chegarasi).

    docker compose run --rm api pytest -q tests/test_m10.py

Nima tekshiriladi (spec §4.3, qarorlar O va P):
  - kod SUBYEKTGA bog'langan: bir subyektning kodi boshqasida ishlamaydi
  - urinishlar cheklangan, lekin limit kutayotgan kodni O'CHIRMAYDI (teskari DoS)
  - urinish hisoblagichi ham subyektga bog'langan: hujumchi qurbonni bloklamaydi
  - kod tasdiqlansa ham avtomatik o'chmaydi (DB yozuvi yiqilsa talaba qolmasin)
  - qayta so'rash cooldown bilan cheklangan (pochtaga spam)
  - kod va uzun token bo'shliqlari ARALASHMAYDI
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://ttpu:ttpu_secret@db:5432/ttpu_placement")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-test-secret-test-secret-32")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test:token")
os.environ.setdefault("GEMINI_API_KEY", "test")
os.environ["ENVIRONMENT"] = "staging"

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from app.core import tokens  # noqa: E402
from app.core.config import settings  # noqa: E402


@pytest.fixture(autouse=True)
async def _reset_loop_bound_singletons():
    """pytest-asyncio har testga yangi loop beradi; global async engine va redis
    klient pooli eskisiga bog'lanib qolmasin (test_m8/test_m9 dagi bilan bir xil).

    Bu fayl HTTP darajasida ham test qiladi, ya'ni ilova global engine'ni
    ishlatadi — engine yopilmasa keyingi test "Event loop is closed" beradi.
    """
    yield
    from app.core.database import engine

    await engine.dispose()
    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None


@pytest.fixture(autouse=True)
def _mail_transport_ok(monkeypatch):
    """Pochta yuborish MUVAFFAQIYATLI deb ko'rsatiladi (tarmoqqa chiqmasdan).

    NEGA KERAK: `POST /auth/bot/register/start` pochta ketmasa **503**
    qaytaradi va kodni Redis'dan O'CHIRADI (auth.py: `if not sent and not
    settings.DEBUG`). Ya'ni bu fayl SMTP'siz muhitda faqat `DEBUG=true`
    bo'lganda o'tardi.

    Bu YASHIRIN BOG'LIQLIK edi: lokal `.env` da `DEBUG=true` bo'lgani
    uchun to'plam o'tardi, CI'da esa `DEBUG=false` bilan IKKI test
    yiqildi. Test natijasi dev flagiga bog'liq bo'lmasligi kerak.

    Soxta transport `SendResult.sent()` qaytaradi — ya'ni 503 yo'li
    ATAYLAB chetlab o'tiladi. O'sha yo'lning O'ZI `test_m15` da
    (yetkazish xatolari) tekshiriladi.
    """
    from app.core import mailer
    from app.core.delivery import SendResult

    async def _ok(*a, **kw):
        return SendResult.sent()

    monkeypatch.setattr(mailer, "send_code", _ok)
    monkeypatch.setattr(mailer, "send", _ok)


def _subject(email: str, tg: int) -> str:
    """Qaror O: kod (pochta + telegram_id) juftligiga bog'lanadi."""
    return f"{email}|{tg}"


async def _fresh_code(subject: str) -> str:
    """Cooldown'ni chetlab o'tib kod oladi (test uchun)."""
    await tokens.drop_code(tokens.PURPOSE_EMAIL_CODE, subject)
    await tokens._client().delete(f"code:issued:{tokens.PURPOSE_EMAIL_CODE}:{subject}")
    code = await tokens.issue_code(
        tokens.PURPOSE_EMAIL_CODE, subject, ttl_seconds=settings.EMAIL_CODE_TTL_SECONDS
    )
    assert code is not None and len(code) == 6 and code.isdigit()
    return code


@pytest.mark.asyncio
async def test_code_is_bound_to_subject() -> None:
    """Qurbonning pochtasiga ketgan kod BOSHQA Telegram hisobida ishlamaydi."""
    victim = _subject("victim@turin.uz", 111)
    attacker = _subject("victim@turin.uz", 222)  # xuddi shu pochta, boshqa telegram
    try:
        code = await _fresh_code(victim)
        # To'g'ri juftlikda o'tadi
        assert await tokens.verify_code(tokens.PURPOSE_EMAIL_CODE, victim, code) is True
        # Boshqa telegram_id bilan — YO'Q
        assert await tokens.verify_code(tokens.PURPOSE_EMAIL_CODE, attacker, code) is False
    finally:
        for s in (victim, attacker):
            await tokens.drop_code(tokens.PURPOSE_EMAIL_CODE, s)


@pytest.mark.asyncio
async def test_verify_does_not_consume_code() -> None:
    """Kod tasdiqlangandan keyin ham o'chmaydi — DB yozuvi yiqilsa kerak bo'ladi.

    GETDEL bo'lsa: kod tekshirildi -> o'chdi -> keyingi DB yozuvi yiqildi ->
    talaba oqim o'rtasida, kodi yo'q, yangisini cooldown bermaydi.
    """
    subject = _subject("keep@turin.uz", 333)
    try:
        code = await _fresh_code(subject)
        assert await tokens.verify_code(tokens.PURPOSE_EMAIL_CODE, subject, code) is True
        # Ikkinchi marta ham o'tadi (hali o'chirilmagan)
        assert await tokens.verify_code(tokens.PURPOSE_EMAIL_CODE, subject, code) is True
        # O'chirish ANIQ chaqiriladi
        await tokens.drop_code(tokens.PURPOSE_EMAIL_CODE, subject)
        assert await tokens.verify_code(tokens.PURPOSE_EMAIL_CODE, subject, code) is False
    finally:
        await tokens.drop_code(tokens.PURPOSE_EMAIL_CODE, subject)


@pytest.mark.asyncio
async def test_attempts_are_capped_but_code_survives() -> None:
    """Qaror P: limitga yetganda kutayotgan kod O'CHIRILMAYDI.

    Aks holda qurbonning pochtasini biladigan hujumchi ataylab xato kiritib
    kodni o'ldirib turardi — cheksiz ro'yxatdan o'tish DoS'i.
    """
    subject = _subject("cap@turin.uz", 444)
    try:
        code = await _fresh_code(subject)
        wrong = "000000" if code != "000000" else "111111"

        for i in range(settings.EMAIL_CODE_MAX_ATTEMPTS):
            assert await tokens.verify_code(tokens.PURPOSE_EMAIL_CODE, subject, wrong) is False
            assert await tokens.peek_code_attempts(tokens.PURPOSE_EMAIL_CODE, subject) == i + 1

        # Limitdan keyin TO'G'RI kod ham o'tmaydi (bloklangan)
        assert await tokens.verify_code(tokens.PURPOSE_EMAIL_CODE, subject, code) is False
        # ...LEKIN kod hamon Redis'da turadi — o'chirilmagan
        stored = await tokens._client().get(f"code:{tokens.PURPOSE_EMAIL_CODE}:{subject}")
        assert stored == code, "limit kutayotgan kodni o'chirib yubordi (teskari DoS)"
    finally:
        await tokens.drop_code(tokens.PURPOSE_EMAIL_CODE, subject)


@pytest.mark.asyncio
async def test_attacker_attempts_do_not_block_victim() -> None:
    """Hujumchining urinishlari O'Z juftligiga yoziladi, qurbonga tegmaydi."""
    email = "shared@turin.uz"
    victim = _subject(email, 555)
    attacker = _subject(email, 666)
    try:
        victim_code = await _fresh_code(victim)
        await _fresh_code(attacker)

        # Hujumchi o'z juftligida limitni tugatadi
        for _ in range(settings.EMAIL_CODE_MAX_ATTEMPTS):
            await tokens.verify_code(tokens.PURPOSE_EMAIL_CODE, attacker, "999999")
        assert (
            await tokens.peek_code_attempts(tokens.PURPOSE_EMAIL_CODE, attacker)
            >= settings.EMAIL_CODE_MAX_ATTEMPTS
        )
        # Qurbon bloklanmagan
        assert await tokens.peek_code_attempts(tokens.PURPOSE_EMAIL_CODE, victim) == 0
        assert (
            await tokens.verify_code(tokens.PURPOSE_EMAIL_CODE, victim, victim_code) is True
        )
    finally:
        for s in (victim, attacker):
            await tokens.drop_code(tokens.PURPOSE_EMAIL_CODE, s)


@pytest.mark.asyncio
async def test_resend_is_rate_limited() -> None:
    """Ketma-ket so'rov `None` qaytaradi — xato emas, "allaqachon yuborildi"."""
    subject = _subject("cooldown@turin.uz", 777)
    try:
        first = await _fresh_code(subject)
        assert first is not None
        again = await tokens.issue_code(
            tokens.PURPOSE_EMAIL_CODE, subject,
            ttl_seconds=settings.EMAIL_CODE_TTL_SECONDS,
        )
        assert again is None, "cooldown ishlamadi — pochtaga spam yuborish mumkin"
    finally:
        await tokens.drop_code(tokens.PURPOSE_EMAIL_CODE, subject)
        await tokens._client().delete(f"code:issued:{tokens.PURPOSE_EMAIL_CODE}:{subject}")


@pytest.mark.asyncio
async def test_new_code_resets_attempts() -> None:
    """Yangi kod eski urinishlarni nolga tushiradi.

    Aks holda avvalgi xato urinishlar yangi kodni ham bloklab turardi va talaba
    "kod keldi, lekin ishlamayapti" holatiga tushardi.
    """
    subject = _subject("reset@turin.uz", 888)
    try:
        await _fresh_code(subject)
        for _ in range(settings.EMAIL_CODE_MAX_ATTEMPTS):
            await tokens.verify_code(tokens.PURPOSE_EMAIL_CODE, subject, "000001")
        assert await tokens.peek_code_attempts(tokens.PURPOSE_EMAIL_CODE, subject) > 0

        second = await _fresh_code(subject)   # cooldown chetlab o'tiladi
        assert await tokens.peek_code_attempts(tokens.PURPOSE_EMAIL_CODE, subject) == 0
        assert await tokens.verify_code(tokens.PURPOSE_EMAIL_CODE, subject, second) is True
    finally:
        await tokens.drop_code(tokens.PURPOSE_EMAIL_CODE, subject)


@pytest.mark.asyncio
async def test_code_and_long_token_namespaces_do_not_collide() -> None:
    """Kod bo'shlig'i (`code:`) va uzun token bo'shlig'i (`tok:`) ajratilgan.

    Agar kod uzun tokenlar bilan bir bo'shliqda bo'lsa, hujumchi 10^6 ni sinab
    kutayotgan ISTALGAN kodga tushardi va o'zi mo'ljallamagan subyektni olardi.
    """
    subject = _subject("ns@turin.uz", 999)
    try:
        code = await _fresh_code(subject)
        # Kod uzun token sifatida ishlamaydi
        assert await tokens.consume(tokens.PURPOSE_EMAIL_CODE, code) is None
        # Uzun token esa kod sifatida ishlamaydi
        long_token = await tokens.issue(tokens.PURPOSE_EMAIL_VERIFY, "u1", ttl_seconds=60)
        assert (
            await tokens.verify_code(tokens.PURPOSE_EMAIL_CODE, subject, long_token) is False
        )
        assert await tokens.consume(tokens.PURPOSE_EMAIL_VERIFY, long_token) == "u1"
    finally:
        await tokens.drop_code(tokens.PURPOSE_EMAIL_CODE, subject)


@pytest.mark.asyncio
async def test_code_settings_are_independent_of_login_lockout() -> None:
    """Kod sozlamalari login lockout'idan ALOHIDA.

    `LOGIN_MAX_ATTEMPTS` ni qayta ishlatish biri ikkinchisini jimgina
    o'zgartirardi: kodni qattiqlashtirsak parol lockout'i ham qattiqlashardi.
    """
    # Alohida nomlar mavjud bo'lishi kerak — biri ikkinchisiga bog'liq emas
    for name in (
        "EMAIL_CODE_TTL_SECONDS",
        "EMAIL_CODE_MAX_ATTEMPTS",
        "CODE_RESEND_COOLDOWN_SECONDS",
        "PASSWORD_SET_TTL_SECONDS",
    ):
        assert hasattr(settings, name), f"{name} sozlamasi yo'q"
    # Kod makoni kichik -> urinish limiti login'dan QAT'IYROQ bo'lishi kerak
    assert settings.EMAIL_CODE_MAX_ATTEMPTS < settings.LOGIN_MAX_ATTEMPTS


# ── 2-qadam: Telegram bog'lash invarianti ──────────────────────────────────

@pytest.mark.asyncio
async def test_binding_refuses_unverified_account() -> None:
    """Tasdiqlanmagan pochtali qatorga Telegram BOG'LANMAYDI.

    Bog'langan `telegram_id` `POST /auth/telegram` da to'liq JWT beradi — ya'ni
    bog'lash tasdiqlangan pochta o'rnini bosadigan huquq. Tasdiqlanmagan qatorga
    bog'lash parol ham, pochta tasdig'i ham talab qilmaydigan kirish yo'lini
    ochardi.
    """
    import uuid as _uuid

    from fastapi import HTTPException
    from sqlalchemy import text as _text

    from app.api.v1.endpoints.auth import _bind_telegram
    from app.core.database import AsyncSessionLocal
    from app.models.user import User

    tag = _uuid.uuid4().hex[:8]
    async with AsyncSessionLocal() as db:
        unverified = User(corporate_email=f"nv.{tag}@turin.uz", email_verified=False)
        verified = User(corporate_email=f"ok.{tag}@turin.uz", email_verified=True)
        db.add_all([unverified, verified])
        await db.commit()
        uid_nv, uid_ok = unverified.id, verified.id

        try:
            with pytest.raises(HTTPException) as exc:
                await _bind_telegram(db, unverified, 9_000_001)
            assert exc.value.status_code == 403
            await db.rollback()

            # Tasdiqlangan qatorda esa ishlaydi
            async with AsyncSessionLocal() as db2:
                ok = (
                    await db2.execute(
                        _text("SELECT id FROM users WHERE id = :u"), {"u": uid_ok}
                    )
                ).scalar_one()
                assert ok == uid_ok
                user_ok = await db2.get(User, uid_ok)
                await _bind_telegram(db2, user_ok, 9_000_002)
                await db2.commit()
                assert user_ok.telegram_id == 9_000_002
        finally:
            async with AsyncSessionLocal() as db3:
                await db3.execute(
                    _text("DELETE FROM users WHERE id = ANY(:ids)"),
                    {"ids": [uid_nv, uid_ok]},
                )
                await db3.commit()


@pytest.mark.asyncio
async def test_telegram_login_requires_verified_email() -> None:
    """`POST /auth/telegram` `email_verified` ni tekshiradi (`/login` kabi).

    Ilgari faqat `is_active` tekshirilardi. Bugungi kodda bog'lash faqat JWT
    orqali bo'lgani uchun holat yuzaga kelmasdi, lekin bot orqali ro'yxatdan
    o'tish ikkinchi bog'lash yo'lini qo'shadi — invariant bir xil bo'lishi kerak.
    """
    import inspect

    from app.api.v1.endpoints import auth as auth_mod

    src = inspect.getsource(auth_mod.telegram_login)
    assert "email_verified" in src, (
        "/auth/telegram email_verified ni tekshirmayapti — bog'langan telegram_id "
        "parolsiz va tasdiqsiz to'liq JWT berardi"
    )


# ── 3-qadam: bot orqali ro'yxatdan o'tish va parol o'rnatish (HTTP) ─────────
#
# Bu oqimlar xavfsizlik chegarasi, shuning uchun HTTP darajasida — endpoint
# javob kodlari va matnlari ham tekshiriladi (orakul bor-yo'qligi ayni javob
# matniga bog'liq).

def _bot_headers() -> dict:
    """Bot-service krediti: `require_bot_service` shu Bearer'ni kutadi."""
    from app.core.config import settings as st

    return {"Authorization": f"Bearer {st.TELEGRAM_BOT_TOKEN}"}


async def _client():
    import httpx

    from main import app

    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test/api/v1"
    )


async def _pending_code(email: str, tg: int) -> str:
    """Redis'dan kutayotgan kodni o'qiydi (pochta SMTP'siz ketmaydi)."""
    subject = _subject(email, tg)
    code = await tokens._client().get(f"code:{tokens.PURPOSE_EMAIL_CODE}:{subject}")
    assert code is not None, "kod yaratilmagan"
    return code


async def _purge_user(email: str) -> None:
    from sqlalchemy import text as _text

    from app.core.database import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        await db.execute(
            _text("DELETE FROM students WHERE user_id IN"
                  " (SELECT id FROM users WHERE corporate_email = :e)"),
            {"e": email},
        )
        await db.execute(_text("DELETE FROM users WHERE corporate_email = :e"), {"e": email})
        await db.commit()


@pytest.mark.asyncio
async def test_bot_register_gives_no_enumeration_oracle() -> None:
    """Band va bo'sh pochta uchun javob BIR XIL (qaror N).

    Farq qilsa, bot orqali istalgan pochtaning tizimda bor-yo'qligini bilish
    mumkin bo'lardi.
    """
    import uuid as _uuid

    from sqlalchemy import text as _text

    from app.core.database import AsyncSessionLocal
    from app.models.user import User

    tag = _uuid.uuid4().hex[:8]
    free_email, taken_email = f"free.{tag}@turin.uz", f"taken.{tag}@turin.uz"
    async with AsyncSessionLocal() as db:
        db.add(User(corporate_email=taken_email, email_verified=True))
        await db.commit()

    try:
        async with await _client() as c:
            r_free = await c.post(
                "/auth/bot/register/start",
                json={"email": free_email, "telegram_id": 5001},
                headers=_bot_headers(),
            )
            r_taken = await c.post(
                "/auth/bot/register/start",
                json={"email": taken_email, "telegram_id": 5002},
                headers=_bot_headers(),
            )
        assert r_free.status_code == r_taken.status_code == 202
        assert r_free.json() == r_taken.json(), "javoblar farq qildi — orakul"
        # Band pochtaga kod YUBORILMAGAN
        assert (
            await tokens._client().get(
                f"code:{tokens.PURPOSE_EMAIL_CODE}:{_subject(taken_email, 5002)}"
            )
            is None
        )
        # Bo'sh pochtaga yuborilgan
        assert await _pending_code(free_email, 5001)
    finally:
        for s in (_subject(free_email, 5001), _subject(taken_email, 5002)):
            await tokens.drop_code(tokens.PURPOSE_EMAIL_CODE, s)
            await tokens._client().delete(f"code:issued:{tokens.PURPOSE_EMAIL_CODE}:{s}")
        async with AsyncSessionLocal() as db:
            await db.execute(
                _text("DELETE FROM users WHERE corporate_email IN (:a, :b)"),
                {"a": free_email, "b": taken_email},
            )
            await db.commit()


@pytest.mark.asyncio
async def test_bot_register_creates_passwordless_verified_student() -> None:
    """Qarorlar C + D: telegram_id kod tasdiqlangandan KEYIN bog'lanadi,
    parol esa umuman o'rnatilmaydi."""
    import uuid as _uuid

    tag = _uuid.uuid4().hex[:8]
    email, tg = f"reg.{tag}@turin.uz", 5100
    try:
        async with await _client() as c:
            r = await c.post(
                "/auth/bot/register/start",
                json={"email": email, "telegram_id": tg, "language": "UZ"},
                headers=_bot_headers(),
            )
            assert r.status_code == 202
            code = await _pending_code(email, tg)

            # Xato kod -> 400, hisob YARATILMAYDI
            bad = await c.post(
                "/auth/bot/register/verify",
                json={"email": email, "telegram_id": tg, "code": "000000"},
                headers=_bot_headers(),
            )
            assert bad.status_code == 400

            ok = await c.post(
                "/auth/bot/register/verify",
                json={"email": email, "telegram_id": tg, "code": code},
                headers=_bot_headers(),
            )
        assert ok.status_code == 200, ok.text
        body = ok.json()
        assert body["role"] == "STUDENT" and body["is_new_user"] is True
        assert body["access_token"]

        from sqlalchemy import text as _text

        from app.core.database import AsyncSessionLocal

        async with AsyncSessionLocal() as db:
            row = (
                await db.execute(
                    _text(
                        "SELECT email_verified, telegram_id, password_hash IS NULL"
                        " FROM users WHERE corporate_email = :e"
                    ),
                    {"e": email},
                )
            ).one()
        assert row == (True, tg, True), row  # tasdiqlangan, bog'langan, PAROLSIZ
        # Kod commitdan keyin o'chirilgan
        assert (
            await tokens._client().get(
                f"code:{tokens.PURPOSE_EMAIL_CODE}:{_subject(email, tg)}"
            )
            is None
        )
    finally:
        await tokens.drop_code(tokens.PURPOSE_EMAIL_CODE, _subject(email, tg))
        await tokens._client().delete(
            f"code:issued:{tokens.PURPOSE_EMAIL_CODE}:{_subject(email, tg)}"
        )
        await _purge_user(email)


@pytest.mark.asyncio
async def test_bot_registered_user_cannot_login_until_password_set() -> None:
    """Qaror E: parolsiz hisob web'ga kira olmaydi va bu YAGONA o'rnatish yo'li.

    `POST /auth/password` `current_password` talab qiladi va parolsiz hisobda
    har doim 401 beradi — ya'ni bot orqali o'tgan talaba uchun boshqa yo'l yo'q.
    """
    import uuid as _uuid

    tag = _uuid.uuid4().hex[:8]
    email, tg = f"pw.{tag}@turin.uz", 5200
    try:
        async with await _client() as c:
            await c.post(
                "/auth/bot/register/start",
                json={"email": email, "telegram_id": tg},
                headers=_bot_headers(),
            )
            code = await _pending_code(email, tg)
            await c.post(
                "/auth/bot/register/verify",
                json={"email": email, "telegram_id": tg, "code": code},
                headers=_bot_headers(),
            )

            # Parolsiz kirish — 401
            no_pw = await c.post(
                "/auth/login", json={"identifier": email, "password": "nimadir"}
            )
            assert no_pw.status_code == 401

            # Tiklashni boshlaymiz — har doim 202
            reset = await c.post("/auth/password/reset", json={"email": email})
            assert reset.status_code == 202

            tok = await _find_pw_token(email)
            # Qaror Q: boshqa telegram_id tasdiqlay olmaydi
            wrong = await c.post(
                "/auth/password/confirm",
                json={"token": tok, "telegram_id": tg + 1},
                headers=_bot_headers(),
            )
            assert wrong.status_code == 403

            good = await c.post(
                "/auth/password/confirm",
                json={"token": tok, "telegram_id": tg},
                headers=_bot_headers(),
            )
            assert good.status_code == 200
            assert "set-password" in good.json()["detail"]

            done = await c.post(
                "/auth/set-password",
                json={"token": tok, "new_password": "yangi-parol-123"},
            )
            assert done.status_code == 200

            # Token bir martalik
            again = await c.post(
                "/auth/set-password",
                json={"token": tok, "new_password": "boshqa-parol-123"},
            )
            assert again.status_code == 400

            # Endi kirish ishlaydi
            ok = await c.post(
                "/auth/login", json={"identifier": email, "password": "yangi-parol-123"}
            )
            assert ok.status_code == 200, ok.text
    finally:
        await tokens.drop_code(tokens.PURPOSE_EMAIL_CODE, _subject(email, tg))
        await tokens._client().delete(
            f"code:issued:{tokens.PURPOSE_EMAIL_CODE}:{_subject(email, tg)}"
        )
        await _purge_user(email)


async def _find_pw_token(email: str) -> str:
    """Redis'dan shu foydalanuvchining parol-o'rnatish tokenini topadi.

    Haqiqiy oqimda token Telegram tugmasida keladi; testda SMTP/Telegram yo'q,
    shuning uchun to'g'ridan-to'g'ri Redis'dan olamiz.
    """
    from sqlalchemy import text as _text

    from app.core.database import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        uid = (
            await db.execute(
                _text("SELECT id::text FROM users WHERE corporate_email = :e"),
                {"e": email},
            )
        ).scalar_one()
    r = tokens._client()
    async for key in r.scan_iter(match=f"tok:{tokens.PURPOSE_PASSWORD_SET}:*"):
        if await r.get(key) == uid:
            return key.split(":", 2)[2]
    raise AssertionError("parol o'rnatish tokeni topilmadi")


# ── So'rovnoma servisi (append-only + idempotency) ──────────────────────────

@pytest.mark.asyncio
async def test_survey_is_append_only_and_idempotent() -> None:
    """Yangi javob eski tarixni O'CHIRMAYDI, takroriy kalit yangi qator yaratmaydi.

    Reja §3: so'rovnoma — muayyan sanadagi holat, tarix saqlanadi. Reja §6:
    submit idempotent bo'lishi kerak.
    """
    import uuid as _uuid

    from sqlalchemy import text as _text

    from _helpers import program_id
    from app.core.database import AsyncSessionLocal
    from app.models.enums import EmploymentStatus, SurveySource
    from app.models.student import Student
    from app.models.user import User
    from app.schemas.survey import SurveyIn
    from app.services import survey_service

    tag = _uuid.uuid4().hex[:8]
    async with AsyncSessionLocal() as db:
        user = User(corporate_email=f"sv.{tag}@turin.uz", email_verified=True)
        db.add(user)
        await db.flush()
        student = Student(
            user_id=user.id, student_id_number=f"SV{tag}", first_name="A", last_name="B",
            program_id=await program_id(db), current_gpa=3.2, graduation_year=2026,
        )
        db.add(student)
        await db.commit()
        sid, uid = student.id, user.id

    try:
        async with AsyncSessionLocal() as db:
            # 1. Ro'yxatdan o'tishdagi javob (qaror K)
            first = await survey_service.record(
                db, sid,
                SurveyIn(status=EmploymentStatus.SEEKING, seeking_goal="Backend"),
                source=SurveySource.REGISTRATION,
            )
            await db.commit()
            assert first.source is SurveySource.REGISTRATION
            assert first.recorded_by is None       # talaba o'zi javob berdi
            assert survey_service.is_job_seeking(first) is True

            # 2. Keyingi javob — ESKISI QOLADI
            second = await survey_service.record(
                db, sid,
                SurveyIn(
                    status=EmploymentStatus.EMPLOYED,
                    company_name="EPAM", position="Junior dev",
                    idempotency_key=f"{sid}:s2",
                ),
            )
            await db.commit()
            assert second.id != first.id

            rows = await survey_service.history(db, sid)
            assert len(rows) == 2, "tarix o'chib ketdi"
            latest = await survey_service.latest(db, sid)
            assert latest.id == second.id
            assert survey_service.is_job_seeking(latest) is False

            # 3. Takroriy kalit — YANGI qator YO'Q
            repeat = await survey_service.record(
                db, sid,
                SurveyIn(
                    status=EmploymentStatus.EMPLOYED, company_name="EPAM",
                    idempotency_key=f"{sid}:s2",
                ),
            )
            await db.commit()
            assert repeat.id == second.id
            assert len(await survey_service.history(db, sid)) == 2
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(
                _text("DELETE FROM employment_surveys WHERE student_id = :s"), {"s": sid}
            )
            await db.execute(_text("DELETE FROM students WHERE id = :s"), {"s": sid})
            await db.execute(_text("DELETE FROM users WHERE id = :u"), {"u": uid})
            await db.commit()


def test_survey_rejects_employed_without_company() -> None:
    """Ishlayapti deb belgilangan javobda kompaniya nomi MAJBURIY.

    Aks holda hisobotda "band" deb sanaladigan, lekin qayerda ishlayotgani
    ma'lum bo'lmagan qatorlar to'planardi (reja §12).
    """
    import pydantic

    from app.models.enums import EmploymentStatus
    from app.schemas.survey import SurveyIn

    with pytest.raises(pydantic.ValidationError):
        SurveyIn(status=EmploymentStatus.EMPLOYED)
    with pytest.raises(pydantic.ValidationError):
        SurveyIn(status=EmploymentStatus.SELF_EMPLOYED, company_name="   ")
    # Ish izlayotgan talabada esa kompaniya kerak emas
    assert SurveyIn(status=EmploymentStatus.SEEKING).company_name is None


# ── 5-qadam: bot shassisi (jim ishdan chiqishlarga qarshi qo'riqchilar) ─────

def test_registration_router_is_first() -> None:
    """`registration` BIRINCHI ulanishi SHART.

    `auth.router` da `CommandStart()` bor va u har qanday `/start` ni o'ziga
    oladi. Keyin ulangan router `/start` ni umuman ko'rmaydi — ya'ni botda
    ro'yxatdan o'tish kirish nuqtasi ULANGANDEK ko'rinib, JIMGINA o'lik bo'lardi.

    Ro'yxat ANIQ solishtiriladi (to'plam yoki "ichida bormi" emas): tartib
    o'zgarsa test yiqilishi kerak.
    """
    from _helpers import dispatcher

    assert [r.name for r in dispatcher().sub_routers] == [
        "registration", "auth", "requests", "actions",
    ]


def test_private_filter_covers_callbacks_too() -> None:
    """Private filtr `callback_query` ga ham qo'yilgan.

    Ilgari filtr har routerda alohida va FAQAT `message` da edi — ya'ni inline
    tugmalar (til, ariza turi, parol tasdig'i) GURUHDA ham javob berardi.
    Dispetcher darajasida bo'lgani uchun yangi router uni unutib qo'ya olmaydi.
    """
    from _helpers import dispatcher

    dp = dispatcher()
    assert dp.message._handler.filters, "message uchun private filtr yo'q"
    assert dp.callback_query._handler.filters, "callback_query uchun private filtr yo'q"


def test_menu_button_is_recognised_in_all_languages() -> None:
    """Menyu tugmasi uchala tilda ham tanilishi kerak.

    `F.text == "💼 Vakansiyalar"` faqat o'zbekcha ishlardi: tilini RU/EN qilgan
    talaba tugmani bosganda bot javob bermasdi va XATO ham chiqmasdi.
    """
    from app.bot.texts import is_menu, menu_label

    for lang in ("UZ", "RU", "EN"):
        assert is_menu(menu_label("menu.jobs", lang), "menu.jobs"), lang
    # Boshqa tugma bilan chalkashmaydi
    assert not is_menu(menu_label("menu.jobs", "UZ"), "menu.documents")
    assert not is_menu(None, "menu.jobs")
    assert not is_menu("tasodifiy matn", "menu.jobs")


def test_validation_error_is_not_shown_raw_to_student() -> None:
    """FastAPI 422 `detail` — pydantic lug'atlari RO'YXATI.

    `str(detail)` bo'lsa Telegramga `[{'type': 'string_pattern_mismatch', ...}]`
    ko'rinishida tushardi. Bu bosqichda validatsiyalanadigan maydonlar ko'paydi
    (kod, yil, GPA, enum), shuning uchun chegara kerak.
    """
    from app.bot.api_client import _readable_detail

    raw = [{"type": "string_pattern_mismatch", "loc": ["body", "code"], "msg": "..."}]
    out = _readable_detail(raw)
    assert "string_pattern_mismatch" not in out
    assert "loc" not in out and "[" not in out
    # Oddiy matnli `detail` esa O'ZGARISHSIZ o'tadi (backend allaqachon tarjima qilgan)
    assert _readable_detail("Kod noto'g'ri yoki muddati o'tgan.") == (
        "Kod noto'g'ri yoki muddati o'tgan."
    )


@pytest.mark.asyncio
async def test_transport_error_becomes_backend_error() -> None:
    """Backend javob bermasa talaba XABAR OLISHI kerak.

    Tutilmasa `httpx.ConnectError` aiogram handleridan ko'tarilib ketardi va
    foydalanuvchi hech qanday javob olmasdi — xato faqat bot logida qolardi.
    """
    import httpx

    from app.bot import api_client

    async def _boom(*a, **kw):
        raise httpx.ConnectError("backend o'chiq")

    original = httpx.AsyncClient.request
    httpx.AsyncClient.request = _boom
    try:
        with pytest.raises(api_client.BackendError) as exc:
            await api_client._request("GET", "/auth/me")
        assert exc.value.status == 503
        assert "qayta urinib" in exc.value.detail
    finally:
        httpx.AsyncClient.request = original


def test_deep_link_prefix_is_stripped() -> None:
    """`/start lk_<token>` va prefikssiz `/start <token>` — ikkalasi ham bog'lash.

    Prefiks dispetcheri bo'lmasa yangi turdagi deep-link "havola yaroqsiz"
    bo'lib o'lardi; prefikssiz eski havolalar esa ishlashda davom etishi kerak.
    """
    import inspect

    from app.bot.handlers import auth as bot_auth

    src = inspect.getsource(bot_auth.start_with_token)
    assert "_LINK_PREFIX" in src, "deep-link prefiksi bo'yicha tarmoqlanish yo'q"
    assert bot_auth._LINK_PREFIX == "lk_"


# ── 6/7-qadam: onboarding so'rovnomani AVTOMATIK yaratadi (qaror K) ────────

@pytest.mark.asyncio
async def test_onboarding_creates_registration_survey() -> None:
    """Ro'yxatdan o'tgan talabada so'rovnoma HECH QACHON yo'q bo'lmaydi.

    Ikkinchi jihat: `StudentOnboarding` da `Student` ustuni BO'LMAGAN maydonlar
    bor (bandlik javoblari). Ilgari `onboard` `Student(**payload.model_dump())`
    qilardi — bunday maydon qo'shilishi bilan `TypeError` berardi, ya'ni bot
    oqimining OXIRGI qadamida 500.
    """
    import uuid as _uuid

    from sqlalchemy import text as _text

    from _helpers import program_id
    from app.core.database import AsyncSessionLocal
    from app.models.enums import EmploymentStatus, SurveySource
    from app.models.user import User
    from app.schemas.student import StudentOnboarding
    from app.services import student_service, survey_service

    tag = _uuid.uuid4().hex[:8]
    async with AsyncSessionLocal() as db:
        user = User(
            corporate_email=f"ob.{tag}@turin.uz", email_verified=True, telegram_id=7_100_000 + 1
        )
        db.add(user)
        await db.commit()
        uid = user.id

    try:
        async with AsyncSessionLocal() as db:
            fresh = await db.get(User, uid)
            student = await student_service.onboard(
                db,
                fresh,
                StudentOnboarding(
                    student_id_number=f"OB{tag}",
                    first_name="Aziz",
                    last_name="Karimov",
                    program_id=await program_id(db),
                    current_gpa=3.4,
                    graduation_year=2027,
                    course_year=3,
                    employment_status=EmploymentStatus.EMPLOYED,
                    employment_company="EPAM",
                    employment_position="Intern",
                    seeking_goal="Backend",
                ),
            )
            await db.commit()
            sid = student.id

            surveys = await survey_service.history(db, sid)
            assert len(surveys) == 1, "so'rovnoma yaratilmadi"
            s0 = surveys[0]
            assert s0.source is SurveySource.REGISTRATION
            assert s0.status is EmploymentStatus.EMPLOYED
            assert s0.company_name == "EPAM"
            assert s0.idempotency_key == f"{sid}:reg"
            assert student.course_year == 3
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(
                _text("DELETE FROM employment_surveys WHERE student_id IN"
                      " (SELECT id FROM students WHERE user_id = :u)"), {"u": uid}
            )
            await db.execute(_text("DELETE FROM students WHERE user_id = :u"), {"u": uid})
            await db.execute(_text("DELETE FROM users WHERE id = :u"), {"u": uid})
            await db.commit()


def test_onboarding_schema_carries_non_column_fields() -> None:
    """Sxemada `Student` ustuni bo'lmagan maydonlar borligini QULFLAYDI.

    Agar kimdir `onboard` ni yana `**payload.model_dump()` ga qaytarsa, bu test
    nima uchun bunday qilib bo'lmasligini ko'rsatadi.
    """
    from app.models.student import Student
    from app.schemas.student import StudentOnboarding

    columns = {c.key for c in Student.__mapper__.column_attrs}
    schema_fields = set(StudentOnboarding.model_fields)
    non_columns = schema_fields - columns
    assert non_columns == {
        "employment_status", "employment_company", "employment_position", "seeking_goal",
    }, non_columns
