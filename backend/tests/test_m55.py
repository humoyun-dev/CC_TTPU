"""Egasi topilmalari (2026-10-06): "Tasdiqlash" tugmasi va arizalar bo'limi.

    docker compose exec -T api python -m pytest -q tests/test_m55.py

1. 2FA'ni yoqishda besh marta 400, keyin 429 — xodim nima noto'g'ri ekanini
   bilmasdi. Kod BOSHQA vaqt qadamida to'g'ri bo'lsa (telefon va server
   soati farqi), server buni aniq aytadi — lekin kodni QABUL QILMAYDI;
   noto'g'ri kodda qolgan urinishlar soni aytiladi.
2. Arizalar navbatida talaba haqida faqat ism va ID bor edi: kurs, GPA,
   telefon, Telegram, reestr tasdig'i, mas'ul xodim ismi va qidiruv yo'q.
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
from sqlalchemy import text  # noqa: E402

from app.core import totp  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.core.i18n import t  # noqa: E402
from app.models.user import User  # noqa: E402
from tests import test_m46 as m46  # noqa: E402
from tests import test_m48 as m48  # noqa: E402


@pytest.fixture(autouse=True)
async def _dispose():
    yield
    from app.core import tokens
    from app.core.database import engine

    await engine.dispose()
    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None


# ── 1. 2FA: soat farqi va qolgan urinishlar ──────────────────────────────

@pytest.mark.asyncio
async def test_enable_explains_clock_skew_and_attempts_left(monkeypatch) -> None:
    monkeypatch.setattr(settings, "STAFF_2FA_REQUIRED", True)
    uid, username, password = await m46._staff()
    try:
        async with m46._client() as c:
            r = await c.post("/auth/login", json={"identifier": username, "password": password})
            mfa_token = r.json()["mfa_token"]
            secret = (await c.post("/auth/2fa/setup", json={"mfa_token": mfa_token})).json()["secret"]

            # Telefon soati 2 daqiqa oldinda: kod 4 qadam keyingi vaqt uchun.
            ahead = totp.totp(secret, totp.current_step() + 4)
            r = await c.post("/auth/2fa/enable", json={"mfa_token": mfa_token, "code": ahead})
            assert r.status_code == 400, r.text
            assert r.json()["detail"] == t("auth.mfa_clock_skew", minutes=2), r.text

            # Umuman noto'g'ri kod — qancha urinish qolgani aytiladi.
            r = await c.post("/auth/2fa/enable", json={
                "mfa_token": mfa_token, "code": m46._wrong(m46._now_code(secret)),
            })
            assert r.status_code == 400
            left = settings.MFA_MAX_ATTEMPTS - 2
            assert t("auth.mfa_attempts_left", left=left) in r.json()["detail"], r.text

            # Soat farqi kodni QABUL QILMAYDI, to'g'ri kod esa ishlaydi.
            r = await c.post("/auth/2fa/enable", json={"mfa_token": mfa_token, "code": m46._now_code(secret)})
            assert r.status_code == 200, r.text
        async with AsyncSessionLocal() as db:
            actions = (await db.execute(text(
                "SELECT action FROM audit_log WHERE actor_id = :u"
            ), {"u": str(uid)})).scalars().all()
        # Yoqishdagi xato urinish ham jurnalda (ilgari faqat kirishdagi edi).
        assert "auth.2fa_failed" in actions, actions
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(text("DELETE FROM audit_log WHERE actor_id = :u"), {"u": str(uid)})
            await db.execute(text("DELETE FROM users WHERE id = :u"), {"u": str(uid)})
            await db.commit()


# ── 2. Arizalar navbati: talaba haqida yetarli ma'lumot ──────────────────

@pytest.mark.asyncio
async def test_request_queue_row_describes_student_and_supports_search() -> None:
    tag = uuid.uuid4().hex[:8]
    try:
        w = await m48._world(tag)
        async with AsyncSessionLocal() as db:
            officer = await db.get(User, w.officer_id)
            officer_name = officer.full_name or officer.corporate_email
            sid_number = (await db.execute(text(
                "SELECT student_id_number FROM students WHERE id = :i"
            ), {"i": w.student_id})).scalar_one()
        async with m48._m16()._client() as c:
            r = await c.post(f"/admin/requests/{w.request_id}/claim", headers=w.headers)
            assert r.status_code == 200, r.text
            r = await c.get("/admin/requests", headers=w.headers, params={"q": sid_number[-6:]})
        assert r.status_code == 200, r.text
        rows = r.json()
        assert [x["id"] for x in rows] == [str(w.request_id)], rows
        row = rows[0]
        assert row["assignee_name"] == officer_name
        for key in ("course_year", "current_gpa", "phone_number", "registry_verified", "has_telegram"):
            assert key in row, key
        assert row["current_gpa"] is not None
    finally:
        await m48._purge(tag)
