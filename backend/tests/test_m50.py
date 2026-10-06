"""Tashkilot funksiyalarining xavfsizlik ko'rigi topilmalari (2026-10-05).

    docker compose exec -T api python -m pytest -q tests/test_m50.py

Har test ko'rik topgan bitta zaif joyni qulflaydi (2FA, xodimlar, tasdiq,
jurnal). Yordamchilar test_m46/m47/m48 dan.
"""
from __future__ import annotations

import hashlib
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

from app.core import totp  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.models.enums import ApprovalStatus, UserRole  # noqa: E402
from app.models.event import NotificationOutbox  # noqa: E402
from app.models.user import User  # noqa: E402
from tests import test_m46 as m46  # noqa: E402
from tests import test_m47 as m47  # noqa: E402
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


# ── 1. Tiklash kodlari: uzunroq va kalitli xesh ──────────────────────────

def test_recovery_codes_are_long_and_peppered() -> None:
    """8 belgili kod (~40 bit) va tuzsiz SHA-256 — baza nusxasi bilan
    oflayn bir necha daqiqada ochilardi. Endi ~60 bit va kalitli HMAC."""
    code = totp.new_recovery_codes()[0]
    norm = "".join(ch for ch in code if ch.isalnum())
    assert len(norm) >= 12, code
    assert totp.hash_recovery(code) != hashlib.sha256(norm.encode()).hexdigest()
    assert totp.hash_recovery(code.upper().replace("-", " ")) == totp.hash_recovery(code)


# ── 2. Rahbar hisobiga tegadigan amal — rahbarlarga ogohlantirish ────────

@pytest.mark.asyncio
async def test_head_account_reset_alerts_department_heads() -> None:
    """Texnik admin rahbar parolini/2FA sini tiklab, uning nomidan tasdiq
    bera olardi va buni hech kim bilmasdi. Endi barcha rahbarlar xabar oladi."""
    tag = uuid.uuid4().hex[:8]
    try:
        admin, head, other_head = await m47._staff(
            tag, UserRole.SUPER_ADMIN, UserRole.DEPARTMENT_HEAD, UserRole.DEPARTMENT_HEAD
        )
        async with m47._client() as c:
            r = await c.post(f"/admin/staff/{head.id}/reset-2fa", headers=m47._h(admin))
            assert r.status_code == 200, r.text
        async with AsyncSessionLocal() as db:
            rows = (await db.execute(
                select(NotificationOutbox.recipient_user_id)
                .where(NotificationOutbox.template_key == "notify.staff_security_alert")
            )).scalars().all()
        assert other_head.id in rows and head.id in rows, rows
    finally:
        await m47._purge(tag)


# ── 4 + 5. Tasdiq: eskirgan so'rovchi va ikkinchi so'rovchi ──────────────

@pytest.mark.asyncio
async def test_approval_of_deactivated_requester_is_refused(monkeypatch) -> None:
    """So'rovchi o'chirilgan bo'lsa tasdiq uning nomidan bajarilmaydi (409);
    xodim bo'limi orqali o'chirilganda kutilayotgan so'rovlari bekor bo'ladi."""
    m48._on(monkeypatch)
    tag = uuid.uuid4().hex[:8]
    try:
        w = await m48._world(tag)
        async with m48._m16()._client() as c:
            r = await c.post(f"/admin/requests/{w.request_id}/review", headers=w.headers, json=m48._close())
            assert r.status_code == 200, r.text
            appr_id = r.json()["pending_approval"]["id"]
            async with AsyncSessionLocal() as db:
                officer = await db.get(User, w.officer_id)
                officer.is_active = False
                await db.commit()
            r = await c.post(f"/admin/approvals/{appr_id}/approve", headers=w.head_headers, json={})
            assert r.status_code == 409, r.text

        # Xodim bo'limi orqali o'chirish — kutilayotgan so'rovlar bekor.
        admin = (await m47._staff(f"{tag}a", UserRole.SUPER_ADMIN))[0]
        async with AsyncSessionLocal() as db:
            officer = await db.get(User, w.officer_id)
            officer.is_active = True
            await db.commit()
        async with m47._client() as c:
            r = await c.patch(f"/admin/staff/{w.officer_id}", headers=m47._h(admin), json={"is_active": False})
            assert r.status_code == 200, r.text
        appr = await m48._approval(appr_id)
        assert appr.status == ApprovalStatus.CANCELLED.value
    finally:
        await m48._purge(tag)          # avval tasdiqlar (admin — qaror egasi)
        await m47._purge(f"{tag}a")


@pytest.mark.asyncio
async def test_second_coordinator_closure_is_not_silently_merged(monkeypatch) -> None:
    """Ikkinchi koordinator yopishni so'rasa — birinchisining so'rovi jimgina
    qaytardi va uning sababi yo'qolardi. Endi 409 (kim kutayotgani aytiladi)."""
    m48._on(monkeypatch)
    tag = uuid.uuid4().hex[:8]
    try:
        w = await m48._world(tag)
        second, second_h = await m48._staff(tag, UserRole.PLACEMENT_OFFICER, "o2")
        async with m48._m16()._client() as c:
            r1 = await c.post(f"/admin/requests/{w.request_id}/review", headers=w.headers, json=m48._close())
            assert r1.status_code == 200, r1.text
            r2 = await c.post(
                f"/admin/requests/{w.request_id}/review", headers=second_h,
                json=m48._close("Boshqa sabab: talaba o'qishni davom ettiradi"),
            )
        assert r2.status_code == 409, r2.text
    finally:
        await m48._purge(tag)


# ── 7. Parol havolasi: faqat oxirgisi ishlaydi ───────────────────────────

@pytest.mark.asyncio
async def test_only_latest_password_link_works() -> None:
    """Qayta berilgan havola eskisini bekor qilmasdi — oshkor bo'lgan havola
    72 soat ishlayverardi."""
    tag = uuid.uuid4().hex[:8]
    try:
        admin, officer = await m47._staff(tag, UserRole.SUPER_ADMIN, UserRole.PLACEMENT_OFFICER)
        async with m47._client() as c:
            first = (await c.post(f"/admin/staff/{officer.id}/reset-password", headers=m47._h(admin))).json()
            second = (await c.post(f"/admin/staff/{officer.id}/reset-password", headers=m47._h(admin))).json()
            t1 = first["setup_link"].split("token=")[1]
            t2 = second["setup_link"].split("token=")[1]
            pw = uuid.uuid4().hex
            old = await c.post("/auth/set-password", json={"token": t1, "new_password": pw})
            new = await c.post("/auth/set-password", json={"token": t2, "new_password": pw})
        assert old.status_code == 400, old.text
        assert new.status_code == 200, new.text
    finally:
        await m47._purge(tag)


# ── 8. 2FA xatosi jurnalda ───────────────────────────────────────────────

@pytest.mark.asyncio
async def test_wrong_2fa_code_is_audited(monkeypatch) -> None:
    monkeypatch.setattr(settings, "STAFF_2FA_REQUIRED", True)
    secret = totp.new_secret()
    user_id, username, password = await m46._staff(secret=secret)
    try:
        async with m46._client() as c:
            r = await c.post("/auth/login", json={"identifier": username, "password": password})
            mfa_token = r.json()["mfa_token"]
            bad = await c.post("/auth/2fa/verify", json={
                "mfa_token": mfa_token, "code": m46._wrong(m46._now_code(secret)),
            })
            assert bad.status_code == 400
        async with AsyncSessionLocal() as db:
            actions = (await db.execute(text(
                "SELECT action FROM audit_log WHERE actor_id = :u"
            ), {"u": str(user_id)})).scalars().all()
        assert "auth.2fa_failed" in actions, actions
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(text("DELETE FROM audit_log WHERE actor_id = :u"), {"u": str(user_id)})
            await db.execute(text("DELETE FROM users WHERE id = :u"), {"u": str(user_id)})
            await db.commit()


# ── 9. Jurnal filtri: LIKE belgilari oddiy matn ──────────────────────────

@pytest.mark.asyncio
async def test_audit_prefix_wildcards_are_literal() -> None:
    tag = uuid.uuid4().hex[:8]
    try:
        head, actor = await m47._staff(tag, UserRole.DEPARTMENT_HEAD, UserRole.PLACEMENT_OFFICER)
        from app.core import audit

        async with AsyncSessionLocal() as db:
            audit.record(db, action="request.claim", actor=await db.get(User, actor.id))
            await db.commit()
        async with m47._client() as c:
            r = await c.get("/admin/audit", headers=m47._h(head), params={"prefix": "%", "actor_id": str(actor.id)})
        assert r.status_code == 200 and r.json() == [], r.text
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(text(
                "DELETE FROM audit_log WHERE actor_id IN (SELECT id FROM users WHERE username LIKE :p)"
            ), {"p": f"%{tag}%"})
            await db.commit()
        await m47._purge(tag)


# ── 3. Oxirgi texnik admin — qator qulfi bilan ───────────────────────────

def test_last_admin_check_locks_rows() -> None:
    """Ikki admin bir vaqtda bir-birini o'chirsa ikkalasi ham "boshqa admin
    bor" deb ko'rardi. Sanash qulf ostida bo'lishi kerak (kod qo'riqchisi:
    haqiqiy poygani testda ishonchli qayta yaratib bo'lmaydi)."""
    import inspect

    from app.services import staff_service

    src = inspect.getsource(staff_service)
    assert "with_for_update" in src, "SUPER_ADMIN sanash qulfsiz"
