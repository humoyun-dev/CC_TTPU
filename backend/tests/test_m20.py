"""Reja §14 — majburiy yakuniy tekshiruvlardan qoplanmagan bandlar.

    docker compose run --rm api pytest -q tests/test_m20.py

Uch band:
  1. PARALLEL WORKER — outbox uchun (kuzatuv uchun test_m18 da bor edi);
  2. testlar TASHQI SERVISGA chiqmasligi (drift qo'riqchisi);
  3. yopiq vakansiya KANALGA publish qilinmasligi.
"""
from __future__ import annotations

import os
import re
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

from app.core import tokens  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.core.delivery import SendResult  # noqa: E402
from app.models.enums import (  # noqa: E402
    NotificationChannel,
    OutboxStatus,
    UserLanguage,
)
from app.models.event import NotificationOutbox  # noqa: E402
from app.models.user import User  # noqa: E402
from app.services import outbox_service  # noqa: E402


@pytest.fixture(autouse=True)
async def _dispose():
    yield
    from app.core.database import engine

    await engine.dispose()
    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None


async def _purge(tag: str) -> None:
    async with AsyncSessionLocal() as db:
        await db.execute(
            text(
                "DELETE FROM notification_outbox WHERE recipient_user_id IN"
                " (SELECT id FROM users WHERE corporate_email LIKE :u)"
            ),
            {"u": f"%{tag}@turin.uz"},
        )
        await db.execute(
            text("DELETE FROM users WHERE corporate_email LIKE :u"),
            {"u": f"%{tag}@turin.uz"},
        )
        await db.commit()


# ── 1. PARALLEL WORKER — outbox (reja §14) ────────────────────────────────

@pytest.mark.asyncio
async def test_parallel_outbox_workers_do_not_send_twice(monkeypatch) -> None:
    """`FOR UPDATE SKIP LOCKED`: ikkinchi worker qulflangan qatorni
    O'TKAZIB YUBORADI va xuddi shu xabarni ikkinchi marta yubormaydi.

    `skip_locked` bo'lmasa ikkalasi ham bir xil qatorni o'qib, talaba
    xabarni IKKI MARTA olardi. Bu reja §14 dagi "parallel worker" bandi —
    kuzatuv uchun test bor edi, outbox uchun YO'Q edi.
    """
    from app.workers import notification_tasks as nt

    tag = uuid.uuid4().hex[:8]
    sent: list[str] = []

    async def _fake(chat_id, text_, **kw):
        sent.append(text_)
        return SendResult.sent("1")

    monkeypatch.setattr(nt.notifications, "send_message", _fake)

    try:
        async with AsyncSessionLocal() as db:
            u = User(
                corporate_email=f"m20.{tag}@turin.uz", email_verified=True,
                telegram_id=9_900_000 + int(tag, 16) % 10_000,
            )
            db.add(u)
            await db.flush()
            await outbox_service.enqueue(
                db, channel=NotificationChannel.TELEGRAM, recipient_user_id=u.id,
                template_key="notify.request_submitted", dedup_key=f"m20:{tag}",
                payload={"type": "JOB"}, language=UserLanguage.UZ,
            )
            await db.commit()
            uid = u.id

        # Birinchi "worker" qatorni QULFLAYDI va tranzaksiyani ochiq tutadi
        db1 = AsyncSessionLocal()
        row1 = await nt._claim_one(db1)
        assert row1 is not None, "birinchi worker qatorni olmadi"

        # Ikkinchi "worker" — XUDDI SHU paytda
        async with AsyncSessionLocal() as db2:
            row2 = await nt._claim_one(db2)
            assert row2 is None, "ikkinchi worker qulflangan qatorni oldi"

        # Birinchi yetkazadi va commit qiladi
        user = await db1.get(User, uid)
        result = await nt._deliver(row1, user)
        assert result.ok
        row1.status = OutboxStatus.SENT
        await db1.commit()
        await db1.close()

        # Ikkinchi worker endi navbatni bo'sh ko'radi
        async with AsyncSessionLocal() as db3:
            assert await nt._claim_one(db3) is None

        assert len(sent) == 1, f"xabar {len(sent)} marta yuborildi"

        async with AsyncSessionLocal() as db:
            row = (
                await db.execute(
                    select(NotificationOutbox).where(
                        NotificationOutbox.recipient_user_id == uid
                    )
                )
            ).scalar_one()
        assert row.status is OutboxStatus.SENT
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_dedup_key_blocks_duplicate_enqueue() -> None:
    """Takroriy amal YANGI ichki hodisa yaratmaydi (reja §9/§14).

    `ON CONFLICT DO NOTHING` ATAYLAB: oddiy INSERT `IntegrityError` berib
    CHAQIRUVCHINING BUTUN tranzaksiyasini bekor qilardi — ya'ni takroriy
    bildirishnoma talabaning arizasini ham yo'q qilib yuborardi.
    """
    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            u = User(corporate_email=f"m20.{tag}@turin.uz", email_verified=True)
            db.add(u)
            await db.flush()
            for _ in range(3):
                await outbox_service.enqueue(
                    db, channel=NotificationChannel.EMAIL, recipient_user_id=u.id,
                    template_key="notify.request_submitted",
                    dedup_key=f"m20dup:{tag}", language=UserLanguage.UZ,
                )
            await db.commit()
            uid = u.id

        async with AsyncSessionLocal() as db:
            n = (
                await db.execute(
                    text(
                        "SELECT count(*) FROM notification_outbox"
                        " WHERE recipient_user_id = :u"
                    ),
                    {"u": str(uid)},
                )
            ).scalar_one()
        assert n == 1, f"dedup ishlamadi: {n} qator"
    finally:
        await _purge(tag)


# ── 2. Testlar tashqi servisga chiqmasligi (reja §14) ─────────────────────

def test_fake_provider_is_active(_no_external_ai) -> None:
    """`conftest` fixture'i HAQIQATAN o'rnatilganini tekshiradi.

    Fixture jim ishlamay qo'yishi mumkin (masalan modul nomi o'zgarsa
    `raising=True` bilan yiqiladi, lekin ro'yxatdan TUSHIB QOLSA jimgina
    o'tib ketadi). Shu test har chaqiruv joyini alohida tekshiradi.
    """
    import importlib

    from tests.conftest import AI_CALL_SITES

    for mod_name in AI_CALL_SITES:
        mod = importlib.import_module(mod_name)
        assert mod.get_ai_provider().name == "fake", mod_name


def test_no_unpatched_ai_call_sites() -> None:
    """DRIFT QO'RIQCHISI: `get_ai_provider` ni import qilgan yangi modul
    `conftest.AI_CALL_SITES` ga qo'shilishi SHART.

    Aks holda yangi modul testlarda HAQIQIY Gemini'ga chiqib ketardi va
    buni hech kim sezmasdi — `_safe_embed` xatoni yutadi, ya'ni test
    yiqilmaydi, faqat sekinlashadi va kvota yeydi.
    """
    from tests.conftest import AI_CALL_SITES

    root = Path(__file__).resolve().parent.parent / "app"
    pattern = re.compile(r"^from app\.ai_pipeline\.factory import get_ai_provider", re.M)
    found: set[str] = set()
    for path in root.rglob("*.py"):
        if pattern.search(path.read_text()):
            rel = path.relative_to(root.parent)
            found.add(str(rel.with_suffix("")).replace("/", "."))

    # `app.ai_pipeline.__init__` faqat qayta eksport qiladi — chaqirmaydi.
    found.discard("app.ai_pipeline.__init__")
    missing = found - set(AI_CALL_SITES)
    assert not missing, (
        f"bu modullar `get_ai_provider` ni import qiladi, lekin "
        f"conftest.AI_CALL_SITES da YO'Q: {sorted(missing)}"
    )
    # Teskarisi ham: ro'yxatda bor, lekin import qilmaydigan modul —
    # eskirgan yozuv, `monkeypatch` `raising=True` bilan yiqilardi.
    stale = set(AI_CALL_SITES) - found
    assert not stale, f"AI_CALL_SITES da eskirgan yozuv: {sorted(stale)}"
