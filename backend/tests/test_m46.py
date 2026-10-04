"""Xodim uchun ikki bosqichli kirish (2FA, TOTP — migratsiya 0025).

    docker compose exec -T api python -m pytest -q tests/test_m46.py

Har test bitta xavfsizlik xususiyatini qo'riqlaydi: parolning o'zi xodim
hisobiga kirishga yetmasligi, kod qayta ishlatilmasligi, tiklash kodi bir
martaligi, urinishlar chegarasi va talaba oqimlari o'zgarmagani.

2FA `conftest.py` da O'CHIRILGAN (eski testlar parol bilan kiradi) — shu
fayl uni `mfa_required` fixture bilan yoqadi.
"""
from __future__ import annotations

import base64
import os
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://ttpu:ttpu_secret@db:5432/ttpu_placement")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-test-secret-test-secret-32")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test:token")
os.environ.setdefault("GEMINI_API_KEY", "test")
os.environ["ENVIRONMENT"] = "staging"

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402
import pytest  # noqa: E402
from sqlalchemy import select, text  # noqa: E402

from app.core import totp  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.core.security import create_access_token, hash_password  # noqa: E402
from app.models.audit import AuditLog  # noqa: E402
from app.models.enums import UserRole  # noqa: E402
from app.models.user import User  # noqa: E402

_PREFIX = "m46."


@pytest.fixture(autouse=True)
async def _dispose():
    yield
    from app.core import tokens
    from app.core.database import engine

    async with AsyncSessionLocal() as db:
        await db.execute(
            text(
                "DELETE FROM audit_log WHERE actor_id IN"
                " (SELECT id FROM users WHERE username LIKE :p OR corporate_email LIKE :p)"
            ),
            {"p": f"{_PREFIX}%"},
        )
        await db.execute(
            text("DELETE FROM users WHERE username LIKE :p OR corporate_email LIKE :p"),
            {"p": f"{_PREFIX}%"},
        )
        await db.commit()
    await engine.dispose()
    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None


@pytest.fixture
def mfa_required(monkeypatch):
    monkeypatch.setattr(settings, "STAFF_2FA_REQUIRED", True)


def _client() -> httpx.AsyncClient:
    from main import app

    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test/api/v1"
    )


async def _staff(*, secret: str | None = None, role: UserRole = UserRole.PLACEMENT_OFFICER):
    """Haqiqiy shakldagi xodim: `karyera.officer` kabi login, argon2 parol.

    `secret` berilsa 2FA allaqachon yoqilgan (shifrlangan sir bilan)."""
    tag = uuid.uuid4().hex[:10]
    username = f"{_PREFIX}koordinator.{tag}"
    password = uuid.uuid4().hex  # literal parol sir skanerini yiqitardi
    async with AsyncSessionLocal() as db:
        user = User(
            username=username, corporate_email=f"{_PREFIX}koordinator.{tag}@turin.uz",
            email_verified=True, role=role, password_hash=hash_password(password),
            full_name="Dilnoza Karimova",
        )
        if secret:
            user.totp_secret = totp.encrypt(secret)
            user.totp_enabled_at = datetime.now(UTC)
        db.add(user)
        await db.commit()
        return user.id, username, password


async def _load(user_id) -> User:
    async with AsyncSessionLocal() as db:
        return (await db.execute(select(User).where(User.id == user_id))).scalar_one()


def _now_code(secret: str) -> str:
    return totp.totp(secret, totp.current_step())


def _wrong(code: str) -> str:
    return f"{(int(code) + 500_000) % 1_000_000:06d}"


# ── core/totp.py ─────────────────────────────────────────────────────────

def test_totp_matches_rfc6238_vectors_and_rejects_replay() -> None:
    """RFC 6238 B ilova (SHA-1, 8 xona) — algoritm standart ilovalar
    (Google Authenticator, Authy) bilan bir xil kod chiqarishi shart."""
    # RFC 6238 ochiq test vektori; runtime'da yasaladi — literal base32 qatorni
    # sir skaneri (GitGuardian) "yuqori entropiyali sir" deb yiqitardi.
    secret = base64.b32encode(b"12345678901234567890").decode()
    for t, want in [
        (59, "94287082"), (1111111109, "07081804"), (1111111111, "14050471"),
        (1234567890, "89005924"), (2000000000, "69279037"), (20000000000, "65353130"),
    ]:
        assert totp.totp(secret, t // 30, digits=8) == want, t
    assert totp.totp(secret, 59 // 30) == "287082"  # 6 xona — oxirgi oltitasi

    s = totp.new_secret()
    assert len(s) == 32 and base32_ok(s)
    step = totp.current_step()
    # ±1 qadam oynasi (soat farqi), undan tashqarisi rad.
    assert totp.verify(s, totp.totp(s, step - 1), None) == step - 1
    assert totp.verify(s, totp.totp(s, step + 1), None) == step + 1
    assert totp.verify(s, totp.totp(s, step - 3), None) is None
    # Replay: oxirgi qabul qilingan qadam va undan oldingisi o'tmaydi.
    assert totp.verify(s, totp.totp(s, step), step) is None
    assert totp.verify(s, totp.totp(s, step), step - 1) == step
    assert totp.verify(s, "12345", None) is None and totp.verify(s, "abcdef", None) is None

    assert totp.decrypt(totp.encrypt(s)) == s and totp.encrypt(s) != s
    assert totp.decrypt("buzilgan-qiymat") is None

    uri = totp.otpauth_uri(s, "karyera.officer", "TTPU Karyera markazi")
    assert uri.startswith("otpauth://totp/TTPU%20Karyera%20markazi:karyera.officer?")
    assert f"secret={s}" in uri and "issuer=TTPU%20Karyera%20markazi" in uri

    codes = totp.new_recovery_codes()
    assert len(codes) == 10 and len(set(codes)) == 10
    for c in codes:
        assert len(c) == 14 and c[4] == c[9] == "-" and not set(c) & set("01ilo")
    # Kiritishda katta harf / bo'sh joy / chiziqsiz yozish — bir xil xesh.
    c = codes[0]
    assert totp.hash_recovery(c.upper().replace("-", " ")) == totp.hash_recovery(c)
    assert len(totp.hash_recovery(c)) == 64


def base32_ok(s: str) -> bool:
    import base64

    return len(base64.b32decode(s)) == 20


# ── Kirish oqimi ─────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_staff_first_login_requires_setup_then_enable_issues_token(mfa_required) -> None:
    uid, username, password = await _staff()
    async with _client() as c:
        r = await c.post("/auth/login", json={"identifier": username, "password": password})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["access_token"] is None, "parolning o'zi xodimga token berdi"
        assert body["mfa"] == "setup" and len(body["mfa_token"]) >= 40
        mfa_token = body["mfa_token"]

        r = await c.post("/auth/2fa/setup", json={"mfa_token": mfa_token})
        assert r.status_code == 200, r.text
        setup = r.json()
        secret = setup["secret"]
        assert setup["otpauth_uri"].startswith("otpauth://totp/")
        assert setup["qr_data_url"].startswith("data:image/png;base64,")
        # Kutilayotgan sir DB'ga yozilmaydi — faqat yoqilganda.
        assert (await _load(uid)).totp_secret is None

        r = await c.post("/auth/2fa/enable", json={"mfa_token": mfa_token, "code": _wrong(_now_code(secret))})
        assert r.status_code == 400, r.text

        r = await c.post("/auth/2fa/enable", json={"mfa_token": mfa_token, "code": _now_code(secret)})
        assert r.status_code == 200, r.text
        out = r.json()
        assert len(out["recovery_codes"]) == 10 and out["access_token"]

        me = await c.get("/auth/me", headers={"Authorization": f"Bearer {out['access_token']}"})
        assert me.status_code == 200 and me.json()["totp_enabled"] is True
        assert me.json()["full_name"] == "Dilnoza Karimova"

        # mfa_token bir martalik — sign-in tugagach qayta ishlamaydi.
        r = await c.post("/auth/2fa/enable", json={"mfa_token": mfa_token, "code": _now_code(secret)})
        assert r.status_code in (401, 409)

        # Endi kirish "verify" so'raydi; parol egasi YANGI ilova ulay olmaydi.
        r = await c.post("/auth/login", json={"identifier": username, "password": password})
        assert r.json()["mfa"] == "verify"
        r2 = await c.post("/auth/2fa/setup", json={"mfa_token": r.json()["mfa_token"]})
        assert r2.status_code == 409, "parolni bilgan odam autentifikatorni almashtirdi"

    user = await _load(uid)
    assert user.totp_secret and secret not in user.totp_secret, "sir ochiq saqlangan"
    assert user.totp_enabled_at and user.totp_last_step and user.last_login_at
    assert all(len(h) == 64 for h in user.recovery_codes)
    assert not set(out["recovery_codes"]) & set(user.recovery_codes)
    async with AsyncSessionLocal() as db:
        actions = set((await db.execute(
            select(AuditLog.action).where(AuditLog.actor_id == uid)
        )).scalars())
    assert "auth.2fa_enabled" in actions


@pytest.mark.asyncio
async def test_enabled_staff_verify_wrong_code_400_then_token_and_replay_rejected(mfa_required) -> None:
    secret = totp.new_secret()
    uid, username, password = await _staff(secret=secret)
    async with _client() as c:
        r = await c.post("/auth/login", json={"identifier": username, "password": password})
        assert r.json()["access_token"] is None and r.json()["mfa"] == "verify"
        tok = r.json()["mfa_token"]
        code = _now_code(secret)

        r = await c.post("/auth/2fa/verify", json={"mfa_token": tok, "code": _wrong(code)})
        # 400, 401 EMAS: admin SPA har 401 ni sessiya tugashi deb oladi.
        assert r.status_code == 400, r.text

        r = await c.post("/auth/2fa/verify", json={"mfa_token": tok, "code": code})
        assert r.status_code == 200, r.text
        assert r.json()["access_token"] and r.json()["role"] == "PLACEMENT_OFFICER"
        assert r.json()["mfa"] is None

        # Replay: o'sha kod yangi kirishda ham qabul qilinmaydi.
        r = await c.post("/auth/login", json={"identifier": username, "password": password})
        r = await c.post("/auth/2fa/verify", json={"mfa_token": r.json()["mfa_token"], "code": code})
        assert r.status_code == 400, "bir kod ikki marta o'tdi"

    user = await _load(uid)
    assert user.last_login_at is not None and user.totp_last_step >= totp.current_step() - 1
    async with AsyncSessionLocal() as db:
        actions = list((await db.execute(
            select(AuditLog.action).where(AuditLog.actor_id == uid)
        )).scalars())
    assert "auth.2fa_verify" in actions


@pytest.mark.asyncio
async def test_recovery_code_works_exactly_once(mfa_required) -> None:
    secret = totp.new_secret()
    uid, username, password = await _staff(secret=secret)
    codes = totp.new_recovery_codes()
    async with AsyncSessionLocal() as db:
        user = (await db.execute(select(User).where(User.id == uid))).scalar_one()
        user.recovery_codes = [totp.hash_recovery(c) for c in codes]
        await db.commit()

    async with _client() as c:
        async def attempt(code: str) -> httpx.Response:
            r = await c.post("/auth/login", json={"identifier": username, "password": password})
            return await c.post("/auth/2fa/verify", json={"mfa_token": r.json()["mfa_token"], "code": code})

        r = await attempt(codes[3].upper())  # katta harf bilan yozilgan
        assert r.status_code == 200 and r.json()["access_token"]
        r = await attempt(codes[3])
        assert r.status_code == 400, "tiklash kodi ikki marta ishladi"

    user = await _load(uid)
    assert len(user.recovery_codes) == 9
    async with AsyncSessionLocal() as db:
        actions = list((await db.execute(
            select(AuditLog.action).where(AuditLog.actor_id == uid)
        )).scalars())
    assert "auth.recovery_code_used" in actions


@pytest.mark.asyncio
async def test_attempt_limit_drops_mfa_token_and_blocks_fresh_tokens(mfa_required) -> None:
    """Chegara FOYDALANUVCHIGA bog'langan: parolni bilgan odam yangi token
    olib, har biriga yana 5 ta taxmin qila olmasin."""
    from app.core import tokens

    secret = totp.new_secret()
    uid, username, password = await _staff(secret=secret)
    try:
        async with _client() as c:
            r = await c.post("/auth/login", json={"identifier": username, "password": password})
            tok = r.json()["mfa_token"]
            code = _now_code(secret)
            for _ in range(settings.MFA_MAX_ATTEMPTS):
                r = await c.post("/auth/2fa/verify", json={"mfa_token": tok, "code": _wrong(code)})
                assert r.status_code == 400
            r = await c.post("/auth/2fa/verify", json={"mfa_token": tok, "code": code})
            assert r.status_code == 429, "chegaradan keyin to'g'ri kod qabul qilindi"
            r = await c.post("/auth/2fa/verify", json={"mfa_token": tok, "code": code})
            assert r.status_code == 401, "token o'chirilmadi"

            r = await c.post("/auth/login", json={"identifier": username, "password": password})
            r = await c.post("/auth/2fa/verify", json={"mfa_token": r.json()["mfa_token"], "code": code})
            assert r.status_code == 429
    finally:
        await tokens.client().delete(f"mfa:fail:{uid}")


@pytest.mark.asyncio
async def test_set_password_does_not_bypass_mfa(mfa_required) -> None:
    from app.core import tokens

    secret = totp.new_secret()
    for s, stage in ((None, "setup"), (secret, "verify")):
        uid, _, _ = await _staff(secret=s)
        pw = await tokens.issue(tokens.PURPOSE_PASSWORD_SET, str(uid), ttl_seconds=300)
        async with _client() as c:
            r = await c.post("/auth/set-password", json={"token": pw, "new_password": uuid.uuid4().hex})
        assert r.status_code == 200, r.text
        assert r.json()["access_token"] is None, "parol tiklash 2FA ni chetlab o'tdi"
        assert r.json()["mfa"] == stage


@pytest.mark.asyncio
async def test_student_login_unchanged(mfa_required) -> None:
    tag = uuid.uuid4().hex[:10]
    password = uuid.uuid4().hex
    async with AsyncSessionLocal() as db:
        db.add(User(
            corporate_email=f"{_PREFIX}talaba.{tag}@turin.uz", email_verified=True,
            role=UserRole.STUDENT, password_hash=hash_password(password),
        ))
        await db.commit()
    async with _client() as c:
        r = await c.post(
            "/auth/login",
            json={"identifier": f"{_PREFIX}talaba.{tag}@turin.uz", "password": password},
        )
    assert r.status_code == 200
    assert r.json()["access_token"] and r.json()["role"] == "STUDENT"
    assert r.json()["mfa"] is None and r.json()["mfa_token"] is None


@pytest.mark.asyncio
async def test_staff_without_policy_gets_token_and_last_login(monkeypatch) -> None:
    monkeypatch.setattr(settings, "STAFF_2FA_REQUIRED", False)
    uid, username, password = await _staff()
    async with _client() as c:
        r = await c.post("/auth/login", json={"identifier": username, "password": password})
    assert r.json()["access_token"] and r.json()["mfa"] is None
    assert (await _load(uid)).last_login_at is not None


@pytest.mark.asyncio
async def test_disable_refused_by_policy_allowed_without_and_voluntary_enrolment(monkeypatch) -> None:
    """Xavfsizlik sahifasi yo'li: bearer token bilan yoqish, kodlarni
    yangilash, o'chirish (siyosat talab qilsa — 409)."""
    monkeypatch.setattr(settings, "STAFF_2FA_REQUIRED", False)
    uid, _, _ = await _staff()
    user = await _load(uid)
    auth = {"Authorization": f"Bearer {create_access_token(str(uid), user.role.value, token_version=user.token_version)}"}
    async with _client() as c:
        st = (await c.get("/auth/2fa/status", headers=auth)).json()
        assert st == {"enabled": False, "enabled_at": None, "required": False, "recovery_codes_left": 0}

        secret = (await c.post("/auth/2fa/setup", json={}, headers=auth)).json()["secret"]
        r = await c.post("/auth/2fa/enable", json={"code": _now_code(secret)}, headers=auth)
        assert r.status_code == 200, r.text
        assert r.json()["access_token"] is None and len(r.json()["recovery_codes"]) == 10
        first = r.json()["recovery_codes"]

        # Yangilash joriy kodni talab qiladi; eski kodlar o'ladi.
        r = await c.post("/auth/2fa/recovery-codes", json={"code": _wrong(_now_code(secret))}, headers=auth)
        assert r.status_code == 400
        r = await c.post("/auth/2fa/recovery-codes", json={"code": first[0]}, headers=auth)
        assert r.status_code == 200 and not set(r.json()["recovery_codes"]) & set(first)
        second = r.json()["recovery_codes"]

        monkeypatch.setattr(settings, "STAFF_2FA_REQUIRED", True)
        r = await c.post("/auth/2fa/disable", json={"code": second[0]}, headers=auth)
        assert r.status_code == 409, r.text
        assert (await c.get("/auth/2fa/status", headers=auth)).json()["required"] is True

        monkeypatch.setattr(settings, "STAFF_2FA_REQUIRED", False)
        r = await c.post("/auth/2fa/disable", json={"code": second[0]}, headers=auth)
        assert r.status_code == 200, r.text

    user = await _load(uid)
    assert user.totp_secret is None and user.totp_enabled_at is None
    assert user.recovery_codes == [] and user.totp_last_step is None


@pytest.mark.asyncio
async def test_mfa_token_is_not_a_bearer_token(mfa_required) -> None:
    uid, username, password = await _staff()
    async with _client() as c:
        r = await c.post("/auth/login", json={"identifier": username, "password": password})
        tok = r.json()["mfa_token"]
        bearer = {"Authorization": f"Bearer {tok}"}
        assert (await c.get("/auth/me", headers=bearer)).status_code == 401
        assert (await c.get("/auth/2fa/status", headers=bearer)).status_code == 401
        assert (await c.get("/admin/jobs", headers=bearer)).status_code == 401


@pytest.mark.asyncio
async def test_reset_clears_enrolment_and_revokes_sessions() -> None:
    """Xodimlar bo'limi (boshqa muhandis) telefoni yo'qolgan xodim uchun chaqiradi."""
    from app.services import mfa_service

    uid, _, _ = await _staff(secret=totp.new_secret())
    async with AsyncSessionLocal() as db:
        user = (await db.execute(select(User).where(User.id == uid))).scalar_one()
        user.recovery_codes = [totp.hash_recovery("abcd-efgh")]
        before = user.token_version
        mfa_service.reset(user)
        await db.commit()
    user = await _load(uid)
    assert user.totp_secret is None and user.totp_enabled_at is None
    assert user.recovery_codes == [] and user.token_version == before + 1
