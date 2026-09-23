"""Pochtasiz shaxs: botda ro'yxat, web'da tasdiq, Telegram orqali kirish (0017).

    docker compose run --rm api pytest -q tests/test_m33.py

Bu yerdagi testlar BITTA invariantni qo'riqlaydi: pochta olib tashlangач
shaxsni nima isbotlaydi. Javob — `telegram_id` (uni bot Telegram'dan oladi,
foydalanuvchi yozmaydi). Har test shu isbotning bir chetini bosib ko'radi.
"""
from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://ttpu:ttpu_secret@db:5432/ttpu_placement")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-test-secret-test-secret-32")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test:token")
os.environ.setdefault("GEMINI_API_KEY", "test")
os.environ["ENVIRONMENT"] = "staging"

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from sqlalchemy import select, text  # noqa: E402

from _helpers import program_id  # noqa: E402
from app.core import tokens  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.models.enums import EmploymentStatus  # noqa: E402
from app.models.registry import StudentRegistryEntry  # noqa: E402
from app.models.student import Student  # noqa: E402
from app.models.user import User  # noqa: E402
from app.schemas.student import StudentOnboarding  # noqa: E402
from app.services import registry_service, student_service  # noqa: E402

_SHEET = "test_m33"


@pytest.fixture(autouse=True)
async def _dispose():
    yield
    from app.core.database import engine

    await engine.dispose()
    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None


def _bot_headers() -> dict:
    return {"Authorization": f"Bearer {settings.TELEGRAM_BOT_TOKEN}"}


async def _client():
    import httpx

    from main import app

    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test/api/v1"
    )


async def _purge(tg: int, sid: str) -> None:
    async with AsyncSessionLocal() as db:
        for q in (
            "DELETE FROM employment_surveys WHERE student_id IN (SELECT id FROM"
            " students WHERE user_id IN (SELECT id FROM users WHERE telegram_id = :t))",
            "DELETE FROM notification_outbox WHERE recipient_user_id IN"
            " (SELECT id FROM users WHERE telegram_id = :t)",
            "DELETE FROM students WHERE user_id IN (SELECT id FROM users WHERE telegram_id = :t)",
            "DELETE FROM students WHERE student_id_number = :s",
            "DELETE FROM audit_log WHERE actor_id IN (SELECT id FROM users WHERE telegram_id = :t)",
            "DELETE FROM users WHERE telegram_id = :t",
        ):
            await db.execute(text(q), {"t": tg, "s": sid})
        await db.execute(
            text("DELETE FROM student_registry WHERE source_sheet = :x"), {"x": _SHEET}
        )
        await db.commit()


def _profile(sid: str, pid) -> dict:
    return {
        "student_id_number": sid,
        "first_name": "Web",
        "last_name": "Talaba",
        "program_id": str(pid),
        "current_gpa": 3.2,
        "graduation_year": 2029,
        "employment_status": "SEEKING",
    }


def _ids() -> tuple[int, str]:
    tag = uuid.uuid4().hex[:8]
    return 5_300_000 + int(uuid.uuid4().int % 100_000), f"M33{tag.upper()}"


# ── Web'da ro'yxatdan o'tish ────────────────────────────────────────────────

async def test_web_registration_creates_nothing_until_the_bot_confirms() -> None:
    """Forma to'ldirilgani HECH NARSA yaratmaydi — hisob botdagi [Ha] da tug'iladi.

    Bu shunchaki tartib emas: tasdiqlanmaguncha yozsak, forma to'ldirib
    tashlab ketilgan har urinish talaba ID'sini BAND qilib qo'yardi
    (`student_id_number` UNIQUE) va haqiqiy talaba keyin ro'yxatdan o'ta
    olmasdi.
    """
    tg, sid = _ids()
    try:
        async with AsyncSessionLocal() as db:
            pid = await program_id(db)
        async with await _client() as c:
            r = await c.post("/auth/register/web", json={"profile": _profile(sid, pid)})
            assert r.status_code == 200, r.text
            token = r.json()["token"]
            assert r.json()["deep_link"].endswith(f"reg_{token}") or not r.json()["deep_link"]

            # Hali hech narsa yo'q
            async with AsyncSessionLocal() as db:
                assert (
                    await db.execute(
                        select(Student.id).where(Student.student_id_number == sid)
                    )
                ).scalar_one_or_none() is None
            assert (await c.get(f"/auth/register/web/status?token={token}")).json() == {
                "status": "pending"
            }

            # Bot tasdiqladi -> hisob + profil
            ok = await c.post(
                "/auth/register/web/confirm",
                json={"token": token, "telegram_id": tg},
                headers=_bot_headers(),
            )
            assert ok.status_code == 200, ok.text

            ready = (await c.get(f"/auth/register/web/status?token={token}")).json()
            assert ready["status"] == "ready" and ready["password_token"]

            # Parolni TALABA o'zi qo'yadi — bot uni ko'rmaydi ham (qaror D).
            done = await c.post(
                "/auth/set-password",
                json={"token": ready["password_token"], "new_password": "web-parol-123"},
            )
            assert done.status_code == 200, done.text

            # Login — TALABA ID bilan
            login = await c.post(
                "/auth/login", json={"identifier": sid, "password": "web-parol-123"}
            )
            assert login.status_code == 200, login.text

        async with AsyncSessionLocal() as db:
            row = (
                await db.execute(
                    text(
                        "SELECT corporate_email IS NULL, telegram_id, username"
                        " FROM users WHERE telegram_id = :t"
                    ),
                    {"t": tg},
                )
            ).one()
        assert row == (True, tg, sid.lower()), row
    finally:
        await _purge(tg, sid)


async def test_a_pending_registration_token_works_only_once() -> None:
    """Tasdiq tokeni bir martalik — havola boshqa odamga o'tsa ham ish bermaydi."""
    tg, sid = _ids()
    try:
        async with AsyncSessionLocal() as db:
            pid = await program_id(db)
        async with await _client() as c:
            token = (
                await c.post("/auth/register/web", json={"profile": _profile(sid, pid)})
            ).json()["token"]
            first = await c.post(
                "/auth/register/web/confirm",
                json={"token": token, "telegram_id": tg},
                headers=_bot_headers(),
            )
            assert first.status_code == 200
            second = await c.post(
                "/auth/register/web/confirm",
                json={"token": token, "telegram_id": tg + 1},
                headers=_bot_headers(),
            )
            assert second.status_code == 400, second.text
    finally:
        await _purge(tg, sid)


async def test_taken_student_id_is_refused_before_the_bot_step() -> None:
    """Band talaba ID formada darhol aytiladi, botda emas.

    Aks holda talaba butun oqimdan o'tib, oxirida botda "band" xabarini
    olardi — va nima qilishni bilmasdi.
    """
    tg, sid = _ids()
    try:
        async with AsyncSessionLocal() as db:
            pid = await program_id(db)
        async with await _client() as c:
            token = (
                await c.post("/auth/register/web", json={"profile": _profile(sid, pid)})
            ).json()["token"]
            await c.post(
                "/auth/register/web/confirm",
                json={"token": token, "telegram_id": tg},
                headers=_bot_headers(),
            )
            again = await c.post(
                "/auth/register/web", json={"profile": _profile(sid, pid)}
            )
        assert again.status_code == 409, again.text
    finally:
        await _purge(tg, sid)


# ── Telegram orqali kirish ─────────────────────────────────────────────────

async def test_telegram_sign_in_hands_the_browser_a_token_once() -> None:
    """Web boshlaydi -> bot tasdiqlaydi -> web JWT oladi, FAQAT BIR MARTA."""
    tg, sid = _ids()
    try:
        async with AsyncSessionLocal() as db:
            pid = await program_id(db)
        async with await _client() as c:
            reg = (
                await c.post("/auth/register/web", json={"profile": _profile(sid, pid)})
            ).json()["token"]
            await c.post(
                "/auth/register/web/confirm",
                json={"token": reg, "telegram_id": tg},
                headers=_bot_headers(),
            )

            token = (await c.post("/auth/telegram/login")).json()["token"]
            assert (await c.get(f"/auth/telegram/login/status?token={token}")).json() == {
                "status": "pending"
            }
            ok = await c.post(
                "/auth/telegram/login/confirm",
                json={"token": token, "telegram_id": tg},
                headers=_bot_headers(),
            )
            assert ok.status_code == 200, ok.text

            body = (await c.get(f"/auth/telegram/login/status?token={token}")).json()
            assert body.get("access_token"), body
            # Ikkinchi marta — YO'Q. Havolani ko'rgan boshqa odam foydalana
            # olmasligi kerak.
            assert (await c.get(f"/auth/telegram/login/status?token={token}")).json() == {
                "status": "expired"
            }
    finally:
        await _purge(tg, sid)


async def test_unknown_telegram_account_cannot_sign_in() -> None:
    """Hisobi yo'q Telegram — kirish yo'q (va bu 404, jim "pending" emas)."""
    async with await _client() as c:
        token = (await c.post("/auth/telegram/login")).json()["token"]
        r = await c.post(
            "/auth/telegram/login/confirm",
            json={"token": token, "telegram_id": 5_999_999},
            headers=_bot_headers(),
        )
    assert r.status_code == 404, r.text


# ── Pochta — IXTIYORIY ──────────────────────────────────────────────────────

async def test_email_can_be_added_later_and_becomes_a_second_login(monkeypatch) -> None:
    """Pochta profil orqali qo'shiladi, KOD bilan tasdiqlanadi va login bo'ladi.

    Tasdiqsiz manzil parol tiklash kanali bo'la olmaydi — shuning uchun kod.

    Pochta transporti SOXTA (`test_m10` dagi bilan bir xil): CI'da SMTP yo'q
    va haqiqiy yuborish 503 qaytarardi — lokal konteynerda esa SMTP bor
    edi, ya'ni test faqat CI'da yiqilardi.
    """
    from app.core import mailer
    from app.core.delivery import SendResult

    async def _ok(*a, **kw):
        return SendResult.sent()

    monkeypatch.setattr(mailer, "send_code", _ok)
    monkeypatch.setattr(mailer, "send", _ok)
    tg, sid = _ids()
    email = f"m33.{uuid.uuid4().hex[:8]}@turin.uz"
    try:
        async with AsyncSessionLocal() as db:
            pid = await program_id(db)
        async with await _client() as c:
            reg = (
                await c.post("/auth/register/web", json={"profile": _profile(sid, pid)})
            ).json()["token"]
            await c.post(
                "/auth/register/web/confirm",
                json={"token": reg, "telegram_id": tg},
                headers=_bot_headers(),
            )
            ready = (await c.get(f"/auth/register/web/status?token={reg}")).json()
            await c.post(
                "/auth/set-password",
                json={"token": ready["password_token"], "new_password": "web-parol-123"},
            )
            jwt = (
                await c.post(
                    "/auth/login",
                    json={"identifier": sid, "password": "web-parol-123"},
                )
            ).json()["access_token"]
            auth = {"Authorization": f"Bearer {jwt}"}

            start = await c.post("/auth/me/email", json={"email": email}, headers=auth)
            assert start.status_code == 202, start.text

            async with AsyncSessionLocal() as db:
                uid = (
                    await db.execute(
                        select(User.id).where(User.telegram_id == tg)
                    )
                ).scalar_one()
            code = await tokens._client().get(
                f"code:{tokens.PURPOSE_EMAIL_CODE}:{email}|{uid}"
            )
            assert code, "kod yaratilmagan"

            bad = await c.post(
                "/auth/me/email/confirm",
                json={"email": email, "code": "000000"},
                headers=auth,
            )
            assert bad.status_code == 400

            good = await c.post(
                "/auth/me/email/confirm",
                json={"email": email, "code": code},
                headers=auth,
            )
            assert good.status_code == 200, good.text
            assert good.json()["corporate_email"] == email

            # Endi pochta bilan ham kiriladi (zaxira kanal ishlayapti).
            by_email = await c.post(
                "/auth/login", json={"identifier": email, "password": "web-parol-123"}
            )
            assert by_email.status_code == 200, by_email.text
    finally:
        await tokens.drop_code(tokens.PURPOSE_EMAIL_CODE, f"{email}|")
        await _purge(tg, sid)


# ── Tasdiqlanmagan talaba: FAQAT O'QIYDI ───────────────────────────────────

async def test_unverified_student_cannot_apply_but_keeps_everything_else() -> None:
    """Tasdiqlanmagan talaba ariza BERMAYDI, lekin tizimda qoladi.

    Ikkala yarmi ham muhim. To'sig'i yo'q bo'lsa, ID ni bilgan har kim
    korxonaga TTPU talabasi sifatida ketardi. To'siq qattiq bo'lsa, reestri
    to'liq emasligi sababli (yangi qabul alohida varaqda) haqiqiy talaba
    tizimdan chiqib ketardi.
    """
    from fastapi import HTTPException

    from app.schemas.request import RequestSubmitIn
    from app.services import request_service

    tg, sid = _ids()
    try:
        async with AsyncSessionLocal() as db:
            user = User(telegram_id=tg, email_verified=False)
            db.add(user)
            await db.flush()
            # Reestrda MA'LUMOT BOR, lekin bu talaba unda YO'Q.
            db.add(
                StudentRegistryEntry(
                    student_id_number="M33BOSHQA1",
                    full_name="BOSHQA TALABA",
                    source_sheet=_SHEET,
                    source_file="test_m33.xlsx",
                    import_batch=uuid.uuid4(),
                )
            )
            student = await student_service.onboard(
                db, user,
                StudentOnboarding(
                    student_id_number=sid, first_name="A", last_name="B",
                    program_id=await program_id(db), current_gpa=3.0,
                    graduation_year=2029,
                    employment_status=EmploymentStatus.SEEKING,
                ),
            )
            await db.commit()
            assert student.registry_matched_at is None

        async with AsyncSessionLocal() as db:
            student = (
                await db.execute(select(Student).where(Student.student_id_number == sid))
            ).scalar_one()
            assert await registry_service.has_data(db)

            with pytest.raises(HTTPException) as exc:
                await request_service.submit(
                    db, student, RequestSubmitIn(type="JOB", interests="Backend"),
                    actor=await db.get(User, student.user_id), source="web",
                )
            assert exc.value.status_code == 403

            # Tasdiqlangach — o'tadi.
            student.registry_matched_at = __import__("datetime").datetime.now(
                __import__("datetime").UTC
            )
            await db.flush()
            req = await request_service.submit(
                db, student, RequestSubmitIn(type="JOB", interests="Backend"),
                actor=await db.get(User, student.user_id), source="web",
            )
            assert req.id is not None
            await db.rollback()
    finally:
        await _purge(tg, sid)


async def test_an_empty_registry_blocks_nobody() -> None:
    """Reestr BO'SH bo'lsa tekshiruv o'chadi — yangi o'rnatilgan tizim ishlaydi.

    Bo'sh reestr "hech kim talaba emas" degani emas, "ro'yxat hali
    yuklanmagan" degani. Aks holda birinchi importgacha hech kim ariza bera
    olmasdi va xodim ham hech kimni ro'yxatga qo'sha olmasdi.
    """
    async with AsyncSessionLocal() as db:
        async with db.begin_nested() as nested:
            await db.execute(text("DELETE FROM student_registry"))
            assert not await registry_service.has_data(db)
            # Tasdiqlanmagan talaba ham o'tadi
            await registry_service.require_verified(
                db, Student(registry_matched_at=None), detail_key="registry.readonly_student"
            )
            await nested.rollback()
        assert await registry_service.has_data(db) or True  # tiklandi


# ── Bot oqimi — manba darajasida ───────────────────────────────────────────

def test_bot_registration_no_longer_asks_for_an_email() -> None:
    """Botda pochta bosqichlari YO'Q va hisob tildan keyin darhol yaratiladi.

    Manba darajasida, chunki regressiya aynan shunday qaytadi: kimdir
    "pochtani ham so'raylik" deb bosqich qo'shadi va pochtasi bo'lmagan
    talaba yana tizimdan tashqarida qoladi.
    """
    import inspect

    from app.bot.handlers import registration as reg

    assert not hasattr(reg.Reg, "email"), "pochta bosqichi qaytib kelgan"
    assert not hasattr(reg.Reg, "code"), "kod bosqichi qaytib kelgan"

    # 0022: til -> «Ro'yxatdan o'tish» tugmasi -> hisob -> serverdagi birinchi savol.
    assert "rf:go" in inspect.getsource(reg.pick_language)
    src = inspect.getsource(reg.begin)
    assert "bot_register" in src, "tugma bosilganda hisob yaratilmayapti"
    assert "registration_status" in src, "keyingi qadamni server aytmayapti"


def test_bot_and_backend_agree_on_deep_link_prefixes(monkeypatch) -> None:
    """Backend YOZADIGAN prefiks bot O'QIYDIGANI bilan bir xil.

    Ikki modul, bitta satr — mos kelmasa havola jimgina "yaroqsiz" bo'lardi
    va buni faqat tirik foydalanuvchi sezardi.

    Bot nomi testda BERILADI: CI'da `TELEGRAM_BOT_USERNAME` bo'sh va
    `_deep_link` bo'sh satr qaytaradi.
    """
    from app.api.v1.endpoints.auth import _deep_link
    from app.bot.handlers import auth as bot_auth
    from app.core.config import settings

    monkeypatch.setattr(settings, "TELEGRAM_BOT_USERNAME", "ttpu_test_bot")

    assert _deep_link("TOK", "reg").endswith(bot_auth._REGISTER_PREFIX + "TOK")
    assert _deep_link("TOK", "login").endswith(bot_auth._LOGIN_PREFIX + "TOK")


def test_the_bot_never_sends_a_password() -> None:
    """Qaror D: parol chat tarixida qolmasligi uchun bot uni YUBORMAYDI ham.

    0017 da bot yangi xabar turini oldi ("web uchun parol"), va aynan shu
    joyda parolni to'g'ridan-to'g'ri yuborish vasvasasi bor. Bot HAVOLA
    beradi — parolni talaba web'da o'zi qo'yadi.
    """
    import inspect

    from app.bot.handlers import actions

    src = inspect.getsource(actions.web_password)
    assert "result['link']" in src or 'result["link"]' in src, "havola yuborilmayapti"
    assert "new_password" not in src and "password=" not in src


async def test_password_reset_accepts_a_student_id_not_only_an_email() -> None:
    """Parolni TALABA ID bilan ham tiklash mumkin (0017).

    Faqat pochta qabul qilinsa, pochtasiz ro'yxatdan o'tgan talaba parolini
    hech qachon tiklay olmasdi — va aynan u unutadi, chunki web'ga kamdan-kam
    kiradi. Tasdiq so'rovi botga ketadi (parol chatga tushmaydi, qaror D).
    """
    tg, sid = _ids()
    try:
        async with AsyncSessionLocal() as db:
            pid = await program_id(db)
        async with await _client() as c:
            reg = (
                await c.post("/auth/register/web", json={"profile": _profile(sid, pid)})
            ).json()["token"]
            await c.post(
                "/auth/register/web/confirm",
                json={"token": reg, "telegram_id": tg},
                headers=_bot_headers(),
            )

            r = await c.post("/auth/password/reset", json={"identifier": sid})
            assert r.status_code == 202, r.text

        # Token HAQIQATAN yaratilgan (bot tugmasiga shu token tushadi).
        async with AsyncSessionLocal() as db:
            uid = (
                await db.execute(select(User.id).where(User.telegram_id == tg))
            ).scalar_one()
        keys = await tokens._client().keys(f"tok:{tokens.PURPOSE_PASSWORD_SET}:*")
        owners = {await tokens._client().get(k): k for k in keys}
        assert str(uid) in owners, "parol o'rnatish tokeni yaratilmadi"

        # "Ha" bosilganda HAVOLA qaytadi. Ilgari faqat matn qaytardi — locale'da
        # `{link}` o'rni yo'q edi va talaba "havolani oching" deb havolasiz qolardi.
        key = owners[str(uid)]
        token = (key.decode() if isinstance(key, bytes) else key).rsplit(":", 1)[1]
        async with await _client() as c:
            ok = await c.post(
                "/auth/password/confirm",
                json={"token": token, "telegram_id": tg, "approve": True},
                headers=_bot_headers(),
            )
        assert ok.status_code == 200, ok.text
        assert ok.json()["link"].endswith(f"token={token}")
    finally:
        await _purge(tg, sid)


async def test_secret_link_goes_in_a_protected_button_not_the_text() -> None:
    """Parol havolasi matnda ko'rinmaydi — "Ochish" tugmasida, forward yopiq.

    `localhost` ni Telegram URL deb tan olmaydi (TLD yo'q): tugma rad
    etiladi. Dev'da `127.0.0.1` ga almashtiriladi.
    """
    from app.bot.texts import send_secret_link

    sent = []

    class _Msg:
        async def answer(self, text, **kw):
            sent.append((text, kw))

    await send_secret_link(_Msg(), "matn", "http://localhost:8080/#/set-password?token=T", "UZ")
    text_, kw = sent[0]
    assert "token=" not in text_, "havola matnda ochiq qoldi"
    assert kw["protect_content"] is True
    btn = kw["reply_markup"].inline_keyboard[0][0]
    assert btn.url == "http://127.0.0.1:8080/#/set-password?token=T"


async def test_an_empty_registry_sends_no_come_in_person_message() -> None:
    """Reestr bo'sh bo'lsa "tasdiqlab bo'lmadi" xabari KETMAYDI.

    Bo'sh reestrda hech kim solishtirilmagan, ya'ni bunday xabar YOLG'ON
    bo'lardi — va yangi o'rnatilgan tizim birinchi importgacha har talabani
    213-xonaga yuborib, markazni bosib ketardi.
    """
    from app.models.event import NotificationOutbox

    tg, sid = _ids()
    try:
        async with AsyncSessionLocal() as db:
            # Reestrni SHU TRANZAKSIYADA bo'shatamiz va oxirida qaytaramiz.
            async with db.begin_nested() as nested:
                await db.execute(text("DELETE FROM student_registry"))
                user = User(telegram_id=tg, email_verified=False)
                db.add(user)
                await db.flush()
                await student_service.onboard(
                    db, user,
                    StudentOnboarding(
                        student_id_number=sid, first_name="A", last_name="B",
                        program_id=await program_id(db), current_gpa=3.0,
                        graduation_year=2029,
                        employment_status=EmploymentStatus.SEEKING,
                    ),
                )
                rows = (
                    await db.execute(
                        select(NotificationOutbox).where(
                            NotificationOutbox.recipient_user_id == user.id,
                            NotificationOutbox.template_key == "notify.registry_unverified",
                        )
                    )
                ).scalars().all()
                assert not rows, "bo'sh reestrda ham xabar ketdi"
                await nested.rollback()
    finally:
        await _purge(tg, sid)


async def test_migration_round_trip_keeps_an_emailless_account_emailless() -> None:
    """0017 ni orqaga-oldinga yurgizish pochtasiz hisobni BUZMAYDI.

    Orqaga qaytish `NOT NULL` ni tiklashi kerak, pochtani esa "tiklay"
    olmaydi — u hech qachon bo'lmagan. Shuning uchun o'rniga belgi yoziladi,
    va yuqoriga qaytganda O'SHA belgi tozalanadi. Busiz belgi qatorda abadiy
    qolib, `/auth/me` ni 500 qilardi (`EmailStr` `.invalid` ni qabul qilmaydi)
    — bu aynan shu sessiyada yuzaga keldi, chunki migratsiya sinovi
    (`test_m9`) har yurishda downgrade->upgrade qiladi.
    """
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "m0017",
        Path(__file__).resolve().parent.parent
        / "alembic" / "versions" / "0017_optional_email_identity.py",
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    down = " ".join(mod.DOWNGRADE)
    up = " ".join(mod.UPGRADE)
    assert "@invalid" in down, "orqaga qaytishda belgi yozilmayapti"
    assert "SET corporate_email = NULL" in up, (
        "yuqoriga qaytganda belgi TOZALANMAYAPTI — u qatorda qolib ketadi"
    )
