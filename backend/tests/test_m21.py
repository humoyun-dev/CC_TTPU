"""Reja §7 qabul mezoni: "yopiq vakansiya kanalga publish qilinmaydi."

    docker compose run --rm api pytest -q tests/test_m21.py

Publish YO'LI shu bosqichda qo'shildi. Qo'riqchini yo'l bilan BIRGA yozish
kerak edi: reja mezoni yo'l paydo bo'lgan zahoti tekshiriladigan bo'ladi,
keyin qo'shilgan qo'riqchi esa kechikadi.

Uch qatlam alohida tekshiriladi: servis (409), BAZA (CHECK) va HTTP.
Baza qatlami muhim — servisni chetlab o'tgan kelajakdagi kod (yangi
endpoint, qo'lda SQL, migratsiya) uchun yagona ishonchli to'siq.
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
from asyncpg.exceptions import CheckViolationError  # noqa: E402
from fastapi import HTTPException  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.exc import IntegrityError  # noqa: E402

from _helpers import program_id  # noqa: E402

from app.core import tokens  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.core.delivery import SendResult  # noqa: E402
from app.models.enums import JobStatus, UserRole, Visibility, WorkMode  # noqa: E402
from app.models.job import Job  # noqa: E402
from app.models.user import User  # noqa: E402
from app.services import job_channel_service  # noqa: E402

CHANNEL = "@ttpu_test_channel"


@pytest.fixture(autouse=True)
async def _dispose():
    yield
    from app.core.database import engine

    await engine.dispose()
    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None


@pytest.fixture(autouse=True)
def _channel_configured(monkeypatch):
    """Kanal SOZLANGAN holat — testlarning aksariyati shuni talab qiladi.

    `settings` — `lru_cache` bilan yaratilgan yagona nusxa, shuning uchun
    atributni to'g'ridan-to'g'ri almashtiramiz; `monkeypatch` testdan keyin
    o'zi qaytaradi.
    """
    monkeypatch.setattr(settings, "TELEGRAM_CHANNEL_ID", CHANNEL)
    monkeypatch.setattr(settings, "TELEGRAM_BOT_USERNAME", "ttpu_test_bot")


class _Recorder:
    """Telegram o'rniga yozib oladi. Tarmoqqa CHIQMAYDI."""

    def __init__(self, result: SendResult | None = None) -> None:
        self.calls: list[tuple] = []
        # `is None` ATAYLAB: `SendResult.__bool__` `ok` ni qaytaradi, ya'ni
        # `result or ...` MUVAFFAQIYATSIZ natijani jimgina almashtirib
        # yuborardi va test har doim "yuborildi" yo'lini sinardi.
        self.result = SendResult.sent("777") if result is None else result

    async def __call__(self, chat_id, text_, **kw):
        self.calls.append((chat_id, text_))
        return self.result


async def _build(db, *, visibility=Visibility.PUBLIC, status=JobStatus.ACTIVE) -> tuple:
    tag = uuid.uuid4().hex[:8]
    officer = User(
        corporate_email=f"m21.o.{tag}@turin.uz", email_verified=True,
        role=UserRole.PLACEMENT_OFFICER,
    )
    db.add(officer)
    await db.flush()
    job = Job(
        created_by=officer.id, company_name=f"M21 {tag}", title=f"Muhandis-{tag}",
        target_program_id=await program_id(db), description="  bir   necha    bo'sh joy  ",
        visibility=visibility, status=status, headcount=3, work_mode=WorkMode.HYBRID,
        required_skills=["Python", "SQL"],
    )
    db.add(job)
    await db.flush()
    await db.commit()
    return tag, officer, job


async def _purge(tag: str) -> None:
    async with AsyncSessionLocal() as db:
        await db.execute(
            text("DELETE FROM audit_log WHERE target_id IN"
                 " (SELECT id::text FROM jobs WHERE company_name LIKE :p)"),
            {"p": f"M21 {tag}%"},
        )
        await db.execute(
            text("DELETE FROM jobs WHERE company_name LIKE :p"), {"p": f"M21 {tag}%"}
        )
        await db.execute(
            text("DELETE FROM notification_outbox WHERE recipient_user_id IN (SELECT id FROM users WHERE corporate_email LIKE :u)"),
            {"u": f"%{tag}@turin.uz"},
        )
        await db.execute(
            text("DELETE FROM users WHERE corporate_email LIKE :u"),
            {"u": f"%{tag}@turin.uz"},
        )
        await db.commit()


# ── 1. Servis qatlami ─────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_private_job_is_not_posted_to_channel(monkeypatch) -> None:
    """REJA §7 QABUL MEZONI. Yopiq vakansiya kanalga CHIQMAYDI.

    Ikki narsa tekshiriladi: 409 qaytishi VA Telegramga hech narsa
    YUBORILMAGANI. Ikkinchisi muhimroq — endpoint xato qaytarib, lekin
    postni allaqachon yuborib qo'ygan bo'lishi mumkin edi.
    """
    rec = _Recorder()
    monkeypatch.setattr(job_channel_service.notifications, "send_message", rec)

    async with AsyncSessionLocal() as db:
        tag, officer, job = await _build(db, visibility=Visibility.PRIVATE)
    try:
        async with AsyncSessionLocal() as db:
            row = await db.get(Job, job.id)
            with pytest.raises(HTTPException) as exc:
                await job_channel_service.publish(db, row, program_name="Dasturlash")
        assert exc.value.status_code == 409
        assert not rec.calls, "yopiq vakansiya Telegramga YUBORILDI"

        async with AsyncSessionLocal() as db:
            saved = await db.get(Job, job.id)
            assert saved.channel_message_id is None
            assert saved.channel_posted_at is None
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_public_active_job_is_posted_once(monkeypatch) -> None:
    """Ommaviy faol vakansiya joylanadi; IKKINCHI marta joylanmaydi.

    Takroriy post talabalarga bir vakansiyani ikki marta ko'rsatadi va
    biri eskirganda (muddat o'zgarsa) qaysi biri haqiqiy ekani bilinmaydi.
    """
    rec = _Recorder()
    monkeypatch.setattr(job_channel_service.notifications, "send_message", rec)

    async with AsyncSessionLocal() as db:
        tag, officer, job = await _build(db)
    try:
        async with AsyncSessionLocal() as db:
            row = await db.get(Job, job.id)
            res = await job_channel_service.publish(db, row, program_name="Dasturlash")
            assert res.ok
            await db.commit()

        assert len(rec.calls) == 1
        chat_id, body = rec.calls[0]
        assert chat_id == CHANNEL
        assert f"Muhandis-{tag}" in body
        assert f"M21 {tag}" in body, "korxona nomi postda bo'lishi kerak"
        assert "Gibrid" in body, "ish tartibi tarjima qilinmadi"
        assert "work_mode." not in body, "i18n kaliti xom holda chiqdi"
        assert "channel." not in body, "i18n kaliti xom holda chiqdi"
        assert "t.me/ttpu_test_bot" in body
        # Tavsifdagi ketma-ket bo'sh joylar siqilgan bo'lishi kerak.
        assert "bir necha bo'sh joy" in body

        async with AsyncSessionLocal() as db:
            saved = await db.get(Job, job.id)
            assert saved.channel_message_id == "777"
            assert saved.channel_posted_at is not None

            with pytest.raises(HTTPException) as exc:
                await job_channel_service.publish(db, saved, program_name="Dasturlash")
            assert exc.value.status_code == 409
        assert len(rec.calls) == 1, "ikkinchi post ketdi"
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_draft_and_closed_jobs_are_refused(monkeypatch) -> None:
    """Faqat ACTIVE joylanadi.

    Yopilgan vakansiyaga ariza kelsa, talaba javob kutib qoladi va hech
    kim javob bermaydi — shuning uchun CLOSED ham rad etiladi.
    """
    rec = _Recorder()
    monkeypatch.setattr(job_channel_service.notifications, "send_message", rec)

    for st in (JobStatus.DRAFT, JobStatus.CLOSED, JobStatus.ARCHIVED):
        async with AsyncSessionLocal() as db:
            tag, officer, job = await _build(db, status=st)
        try:
            async with AsyncSessionLocal() as db:
                row = await db.get(Job, job.id)
                with pytest.raises(HTTPException) as exc:
                    await job_channel_service.publish(db, row, program_name="P")
                assert exc.value.status_code == 409, st
            assert not rec.calls, f"{st.value} holatida post ketdi"
        finally:
            await _purge(tag)


@pytest.mark.asyncio
async def test_unconfigured_channel_refuses_loudly(monkeypatch) -> None:
    """Kanal sozlanmagan bo'lsa 503 — JIMGINA "OK" EMAS.

    Jim muvaffaqiyat eng yomon variant: xodim e'lon ketdi deb o'ylab,
    talabalarning arizasini kutib o'tirardi.
    """
    monkeypatch.setattr(settings, "TELEGRAM_CHANNEL_ID", "")
    rec = _Recorder()
    monkeypatch.setattr(job_channel_service.notifications, "send_message", rec)

    async with AsyncSessionLocal() as db:
        tag, officer, job = await _build(db)
    try:
        async with AsyncSessionLocal() as db:
            row = await db.get(Job, job.id)
            with pytest.raises(HTTPException) as exc:
                await job_channel_service.publish(db, row, program_name="P")
        assert exc.value.status_code == 503
        assert not rec.calls
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_failed_send_leaves_column_empty(monkeypatch) -> None:
    """Telegram xatosi: ustun BO'SH qoladi, ya'ni qayta urinish MUMKIN.

    Aks holda hech joylanmagan vakansiya "joylangan" bo'lib qolardi va
    uni qayta joylashning yo'li yo'q edi.
    """
    rec = _Recorder(SendResult.failed("Telegram 400: chat not found"))
    monkeypatch.setattr(job_channel_service.notifications, "send_message", rec)

    async with AsyncSessionLocal() as db:
        tag, officer, job = await _build(db)
    try:
        async with AsyncSessionLocal() as db:
            row = await db.get(Job, job.id)
            res = await job_channel_service.publish(db, row, program_name="P")
            assert not res.ok
            assert row.channel_message_id is None
            await db.commit()

        async with AsyncSessionLocal() as db:
            saved = await db.get(Job, job.id)
            assert saved.channel_message_id is None
            assert saved.channel_posted_at is None
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_missing_message_id_still_marks_posted(monkeypatch) -> None:
    """200 kelib `message_id` o'qilmasa ham "joylandi" deb belgilanadi.

    Ustunni bo'sh qoldirsak xodim qayta bosib TAKROR post yuborardi.
    """
    rec = _Recorder(SendResult.sent(None))
    monkeypatch.setattr(job_channel_service.notifications, "send_message", rec)

    async with AsyncSessionLocal() as db:
        tag, officer, job = await _build(db)
    try:
        async with AsyncSessionLocal() as db:
            row = await db.get(Job, job.id)
            res = await job_channel_service.publish(db, row, program_name="P")
            assert res.ok
            await db.commit()

        async with AsyncSessionLocal() as db:
            saved = await db.get(Job, job.id)
            assert saved.channel_message_id == "?"
            assert saved.channel_posted_at is not None
    finally:
        await _purge(tag)


# ── 2. BAZA qatlami: servisni chetlab o'tgan kod ham to'xtatiladi ─────────

@pytest.mark.asyncio
async def test_check_constraint_blocks_private_posted_row() -> None:
    """`ck_jobs_private_not_posted` — servisdan MUSTAQIL to'siq.

    Servisdagi tekshiruv kodni o'zgartirgan har kim uchun ishonchli emas.
    CHECK esa har qanday yo'l bilan yozilgan qatorni rad etadi.
    """
    async with AsyncSessionLocal() as db:
        tag, officer, job = await _build(db, visibility=Visibility.PRIVATE)
    try:
        async with AsyncSessionLocal() as db:
            with pytest.raises(IntegrityError) as exc:
                await db.execute(
                    text(
                        "UPDATE jobs SET channel_message_id = '1',"
                        " channel_posted_at = now() WHERE id = :i"
                    ),
                    {"i": str(job.id)},
                )
                await db.commit()
        assert isinstance(exc.value.orig.__cause__, CheckViolationError)
        assert "ck_jobs_private_not_posted" in str(exc.value)
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_check_constraint_blocks_half_written_post() -> None:
    """ID va vaqt BIRGA yoziladi — yarim holat yo'q.

    Faqat ID yozilsa "qachon joylandi?" degan savolga javob yo'q; faqat
    vaqt yozilsa postni topib bo'lmaydi.
    """
    async with AsyncSessionLocal() as db:
        tag, officer, job = await _build(db)
    try:
        async with AsyncSessionLocal() as db:
            with pytest.raises(IntegrityError) as exc:
                await db.execute(
                    text("UPDATE jobs SET channel_message_id = '1' WHERE id = :i"),
                    {"i": str(job.id)},
                )
                await db.commit()
        assert "ck_jobs_channel_post_complete" in str(exc.value)
    finally:
        await _purge(tag)


# ── 3. HTTP qatlami ──────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_http_publish_path(monkeypatch) -> None:
    """Endpoint: PUBLIC -> 200, PRIVATE -> 409, mavjud emas -> 404.

    PRIVATE uchun 409 (404 EMAS): xodim vakansiyani ko'rish huquqiga ega,
    faqat AMAL man qilingan. 404 bergan bo'lsak, u vakansiya o'chib ketgan
    deb o'ylardi va qayta yaratishga urinardi.
    """
    import httpx

    from app.core.security import create_access_token
    from main import app

    rec = _Recorder()
    monkeypatch.setattr(job_channel_service.notifications, "send_message", rec)

    async with AsyncSessionLocal() as db:
        tag, officer, public = await _build(db)
        priv = Job(
            created_by=officer.id, company_name=f"M21 {tag} priv", title="Yopiq",
            target_program_id=await program_id(db), description="maxfiy",
            visibility=Visibility.PRIVATE,
        )
        db.add(priv)
        await db.commit()
        tok = create_access_token(str(officer.id), officer.role.value)
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1"
        ) as c:
            h = {"Authorization": f"Bearer {tok}"}

            ok = await c.post(f"/admin/jobs/{public.id}/publish", headers=h)
            assert ok.status_code == 200, ok.text
            assert ok.json()["channel_message_id"] == "777"

            no = await c.post(f"/admin/jobs/{priv.id}/publish", headers=h)
            assert no.status_code == 409, no.text

            absent = await c.post(f"/admin/jobs/{uuid.uuid4()}/publish", headers=h)
            assert absent.status_code == 404

        assert len(rec.calls) == 1, "yopiq vakansiya uchun ham post ketdi"
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_student_cannot_publish(monkeypatch) -> None:
    """Talaba publish qila olmaydi (`JOB_WRITE` yo'q)."""
    import httpx

    from app.core.security import create_access_token
    from main import app

    rec = _Recorder()
    monkeypatch.setattr(job_channel_service.notifications, "send_message", rec)

    async with AsyncSessionLocal() as db:
        tag, officer, job = await _build(db)
        st_user = User(corporate_email=f"m21.s.{tag}@turin.uz", email_verified=True)
        db.add(st_user)
        await db.commit()
        tok = create_access_token(str(st_user.id), st_user.role.value)
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1"
        ) as c:
            r = await c.post(
                f"/admin/jobs/{job.id}/publish",
                headers={"Authorization": f"Bearer {tok}"},
            )
        assert r.status_code == 403
        assert not rec.calls
    finally:
        await _purge(tag)


# ── 4. Tuzilmaviy qo'riqchi ──────────────────────────────────────────────

def test_channel_fields_absent_from_student_schema() -> None:
    """Kanal maydonlari TALABA sxemasida bo'lmasligi kerak.

    Talaba lentasida ular hech qanday ma'no bermaydi, lekin `JobOut` ga
    tushib qolsa yopiq vakansiya haqida ham signal berardi (bo'sh maydon
    "joylanmagan" degan ma'noni ko'rsatadi).
    """
    from app.schemas.job import JobOut, JobStaffOut

    assert "channel_message_id" not in JobOut.model_fields
    assert "channel_message_id" in JobStaffOut.model_fields
