"""Ochiq operatsion qarzlar yopildi (2026-09-20).

    docker compose run --rm api pytest -q tests/test_m22.py

Uch qarz:
  1. tezlikni cheklash — korxona havolasi bo'yicha cheksiz so'rov;
  2. eskalatsiya — kechikkan xodim vazifasi haqida XABAR;
  3. `PLATFORM` kanali — reja §9 talabi bilan qaror S ning kelishtirilishi.
"""
from __future__ import annotations

import os
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://ttpu:ttpu_secret@db:5432/ttpu_placement")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-test-secret-test-secret-32")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test:token")
os.environ.setdefault("GEMINI_API_KEY", "test")
os.environ["ENVIRONMENT"] = "staging"

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.core import ratelimit, tokens  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.models.enums import (  # noqa: E402
    NotificationChannel,
    OutboxStatus,
    UserLanguage,
    UserRole,
)
from app.models.event import NotificationOutbox  # noqa: E402
from app.models.user import User  # noqa: E402
from app.services import notification_service, outbox_service  # noqa: E402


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


# ── 1. Tezlikni cheklash ──────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_rate_limit_counts_and_blocks() -> None:
    """Limitdan keyin `False`. Oyna BIRINCHI urinishda o'rnatiladi.

    `expire` har urinishda chaqirilsa oyna cheksiz uzayib, chegara hech
    qachon tiklanmasdi — shuning uchun faqat `n == 1` da.
    """
    key = uuid.uuid4().hex
    try:
        for i in range(3):
            assert await ratelimit.hit("t22", key, limit=3, window_seconds=60), i
        assert not await ratelimit.hit("t22", key, limit=3, window_seconds=60)

        ttl = await tokens.client().ttl(f"rl:t22:{key}")
        assert 0 < ttl <= 60, f"oyna o'rnatilmadi: ttl={ttl}"
    finally:
        await tokens.client().delete(f"rl:t22:{key}")


@pytest.mark.asyncio
async def test_rate_limit_fails_open_when_redis_is_down(monkeypatch) -> None:
    """Redis ishlamasa O'TKAZADI (fail-open) — lekin JIM emas.

    Cheklov xavfsizlik nazorati emas, suiiste'molni sekinlashtirish
    vositasi. Redis hiqichoq tutgani uchun korxonani ro'yxatdan mahrum
    qilish zarari kattaroq.
    """
    def _boom():
        raise RuntimeError("redis yo'q")

    monkeypatch.setattr(ratelimit, "client", _boom)
    assert await ratelimit.hit("t22", "x", limit=1, window_seconds=60)


@pytest.mark.asyncio
async def test_employer_router_rate_limit_is_router_level() -> None:
    """Cheklov ROUTER darajasida bo'lishi kerak.

    Endpoint'ga qo'yilsa, keyin qo'shilgan yangi yo'l uni unutib himoyasiz
    qolardi. Tekshiruv dizayn qarorini qulflaydi.
    """
    from app.api.v1.endpoints import employer

    names = {d.dependency.__name__ for d in employer.router.dependencies}
    assert "_rate_limit" in names, "cheklov router darajasida emas"


@pytest.mark.asyncio
async def test_employer_endpoint_returns_429_with_retry_after(monkeypatch) -> None:
    """HTTP: limit oshsa 429 + `Retry-After`.

    Korxona qachon qayta urinishini BILISHI kerak — aks holda u markazga
    telefon qiladi.
    """
    import httpx

    from main import app

    monkeypatch.setattr(settings, "EMPLOYER_RATE_LIMIT", 1)
    key = "z" * 40
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1"
        ) as c:
            # Birinchi so'rov cheklovdan o'tadi (havola yo'q -> 404).
            first = await c.get(f"/employer/{key}")
            assert first.status_code == 404
            second = await c.get(f"/employer/{key}")
        assert second.status_code == 429
        assert second.headers.get("Retry-After") == str(
            settings.EMPLOYER_RATE_WINDOW_SECONDS
        )
    finally:
        await tokens.client().delete(f"rl:employer_token:{key[:12]}")


@pytest.mark.asyncio
async def test_retry_after_survives_the_html_error_page(monkeypatch) -> None:
    """BRAUZER uchun HTML xato sahifasida ham `Retry-After` QOLADI.

    TASHQI TEKSHIRUVDA TOPILGAN: HTML handleri o'z sarlavhalarini
    tayinlab, asl javobnikini TASHLAB YUBORARDI. Yuqoridagi test buni
    tutmagan — u `Accept: text/html` yubormaydi, ya'ni JSON yo'lidan
    o'tadi. Korxona xodimi esa aynan BRAUZERDAN keladi: u "keyinroq
    urinib ko'ring" matnini olib, QACHON ekanini bilmasdi.

    Xavfsizlik sarlavhalari USTUN qolishi ham tekshiriladi: HTML sahifa
    keshlanmasligi va indekslanmasligi kerak.
    """
    import httpx

    from main import app

    monkeypatch.setattr(settings, "EMPLOYER_RATE_LIMIT", 1)
    key = "y" * 40
    h = {"Accept": "text/html,application/xhtml+xml"}
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1"
        ) as c:
            first = await c.get(f"/employer/{key}", headers=h)
            assert first.status_code == 404
            second = await c.get(f"/employer/{key}", headers=h)
        assert second.status_code == 429
        assert second.headers["content-type"].startswith("text/html")
        assert second.headers.get("Retry-After") == str(
            settings.EMPLOYER_RATE_WINDOW_SECONDS
        ), "HTML sahifada `Retry-After` yo'qoldi"
        assert second.headers.get("Cache-Control") == "no-store"
        assert second.headers.get("X-Robots-Tag") == "noindex, nofollow"
    finally:
        await tokens.client().delete(f"rl:employer_token:{key[:12]}")


def test_html_error_handler_keeps_headers_when_translating() -> None:
    """`@kalit` tarjimasi paytida xato QAYTA QURILADI — sarlavhalar bilan.

    Tarjima shoxida `StarletteHTTPException` yangidan yasaladi. `headers`
    uzatilmasa har qanday sarlavha (kelajakdagi `Retry-After`, `Location`)
    JIMGINA yo'qolardi — bu yo'l hozir 429 bermaydi, lekin qoida
    qulflangani ma'qul.
    """
    import inspect

    import main

    src = inspect.getsource(main.employer_html_errors)
    assert "headers=exc.headers" in src, (
        "tarjima shoxida `headers` ko'chirilmayapti"
    )
    assert "**(exc.headers or {})" in src, (
        "HTML javobi asl sarlavhalarni ko'chirmayapti"
    )


# ── 2. Kechikkan vazifa eskalatsiyasi ─────────────────────────────────────

@pytest.mark.asyncio
async def test_overdue_task_escalates_to_assignee_once() -> None:
    """Kechikkan vazifa EGASIGA xabar yuboradi — va faqat BIR MARTA.

    Ilgari kechikkan vazifa faqat navbatda ko'rinardi: kimdir o'zi qarab
    ko'rmaguncha hech narsa bo'lmasdi. Takroriy eslatma ATAYLAB yo'q —
    har tikda yangi xabar bo'lsa xodim ularni o'qishni to'xtatadi.
    """
    from _helpers import program_id
    from app.models.application import Application
    from app.models.enums import CandidacyStatus, EmploymentStatus, FollowUpStage
    from app.models.job import Job
    from app.models.placement import FollowUpTask
    from app.schemas.student import StudentOnboarding
    from app.services import student_service
    from app.workers import followup_tasks

    tag = uuid.uuid4().hex[:8]
    async with AsyncSessionLocal() as db:
        officer = User(
            corporate_email=f"m22.o.{tag}@turin.uz", email_verified=True,
            role=UserRole.PLACEMENT_OFFICER, telegram_id=9_910_000 + int(tag, 16) % 9_000,
        )
        st_user = User(corporate_email=f"m22.s.{tag}@turin.uz", email_verified=True)
        db.add_all([officer, st_user])
        await db.flush()
        student = await student_service.onboard(
            db, st_user,
            StudentOnboarding(
                student_id_number=f"M22{tag}", first_name="A", last_name="B",
                program_id=await program_id(db), current_gpa=3.0,
                graduation_year=2027, employment_status=EmploymentStatus.SEEKING,
            ),
        )
        job = Job(
            created_by=officer.id, owner_id=officer.id, company_name=f"M22 {tag}",
            title=f"Ish-{tag}", target_program_id=await program_id(db),
            description="tavsif",
        )
        db.add(job)
        await db.flush()
        cand = Application(
            student_id=student.id, job_id=job.id,
            candidacy_status=CandidacyStatus.SHARED,
            # `ck_applications_shared_needs_time`: SHARED vaqtsiz bo'lmaydi.
            shared_at=datetime.now(UTC),
        )
        db.add(cand)
        await db.flush()
        task = FollowUpTask(
            candidacy_id=cand.id, stage=FollowUpStage.CONTACT,
            flagged_for_staff=True, assigned_to=officer.id,
            due_at=datetime.now(UTC) - timedelta(days=1),
            flag_reason="3 marta so'raldi, javob kelmadi",
        )
        db.add(task)
        await db.commit()
        oid, task_id = officer.id, task.id

    try:
        res = await followup_tasks._escalate_overdue(datetime.now(UTC))
        assert res["escalated"] >= 1

        async with AsyncSessionLocal() as db:
            rows = (
                await db.execute(
                    text(
                        "SELECT template_key, channel, dedup_key FROM"
                        " notification_outbox WHERE recipient_user_id = :u"
                    ),
                    {"u": str(oid)},
                )
            ).all()
        assert len(rows) == 1, f"{len(rows)} xabar yozildi"
        assert rows[0][0] == "notify.followup_overdue"
        # Telegram bog'langan -> TELEGRAM kanali.
        assert rows[0][1] == "TELEGRAM"
        assert rows[0][2] == f"followup_overdue:{task_id}:{oid}"

        # IKKINCHI tik yangi xabar YARATMAYDI (dedup_key).
        await followup_tasks._escalate_overdue(datetime.now(UTC))
        async with AsyncSessionLocal() as db:
            n = (
                await db.execute(
                    text(
                        "SELECT count(*) FROM notification_outbox"
                        " WHERE recipient_user_id = :u"
                    ),
                    {"u": str(oid)},
                )
            ).scalar_one()
        assert n == 1, "takroriy eslatma yozildi"
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(
                text("DELETE FROM followup_tasks WHERE candidacy_id IN"
                     " (SELECT id FROM applications WHERE job_id IN"
                     " (SELECT id FROM jobs WHERE company_name LIKE :p))"),
                {"p": f"M22 {tag}%"},
            )
            await db.execute(
                text("DELETE FROM applications WHERE job_id IN"
                     " (SELECT id FROM jobs WHERE company_name LIKE :p)"),
                {"p": f"M22 {tag}%"},
            )
            await db.execute(
                text("DELETE FROM jobs WHERE company_name LIKE :p"),
                {"p": f"M22 {tag}%"},
            )
            await db.execute(
                text("DELETE FROM employment_surveys WHERE student_id IN"
                     " (SELECT id FROM students WHERE user_id IN"
                     " (SELECT id FROM users WHERE corporate_email LIKE :u))"),
                {"u": f"%{tag}@turin.uz"},
            )
            await db.execute(
                text("DELETE FROM student_skills WHERE student_id IN"
                     " (SELECT id FROM students WHERE user_id IN"
                     " (SELECT id FROM users WHERE corporate_email LIKE :u))"),
                {"u": f"%{tag}@turin.uz"},
            )
            await db.execute(
                text("DELETE FROM students WHERE user_id IN"
                     " (SELECT id FROM users WHERE corporate_email LIKE :u)"),
                {"u": f"%{tag}@turin.uz"},
            )
            await db.commit()
        await _purge(tag)


# ── 3. Ilova ichidagi bildirishnomalar (PLATFORM) ─────────────────────────

@pytest.mark.asyncio
async def test_undelivered_rows_are_visible_in_app() -> None:
    """YETKAZILMAGAN qatorlar ro'yxatda KO'RINADI.

    Eng muhim tekshiruv: faqat `SENT` ni ko'rsatsak, ro'yxat aynan kerak
    bo'lgan paytda (Telegram bog'lanmagan, pochta rad etgan) BO'SH
    bo'lardi.
    """
    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            u = User(corporate_email=f"m22.n.{tag}@turin.uz", email_verified=True)
            db.add(u)
            await db.flush()
            for i, st in enumerate(
                [OutboxStatus.SENT, OutboxStatus.SKIPPED, OutboxStatus.FAILED,
                 OutboxStatus.PENDING]
            ):
                row = NotificationOutbox(
                    channel=NotificationChannel.TELEGRAM, recipient_user_id=u.id,
                    template_key="notify.request_submitted",
                    dedup_key=f"m22n:{tag}:{i}", payload={"type": "JOB"},
                    language=UserLanguage.UZ, status=st,
                )
                db.add(row)
            await db.commit()
            uid = u.id

        async with AsyncSessionLocal() as db:
            user = await db.get(User, uid)
            rows = await notification_service.list_for(db, user)
            assert len(rows) == 4, "yetkazilmagan qatorlar tushib qoldi"
            assert {r["delivery_status"] for r in rows} == {
                OutboxStatus.SENT, OutboxStatus.SKIPPED,
                OutboxStatus.FAILED, OutboxStatus.PENDING,
            }
            # Matn RENDERLANGAN — xom kalit emas.
            assert all(r["text"] and "notify." not in r["text"] for r in rows)
            assert await notification_service.unread_count(db, user) == 4
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_mark_read_is_scoped_to_owner() -> None:
    """Boshqa odamning bildirishnomasini o'qilgan qilib bo'lmaydi (IDOR)."""
    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            a = User(corporate_email=f"m22.a.{tag}@turin.uz", email_verified=True)
            b = User(corporate_email=f"m22.b.{tag}@turin.uz", email_verified=True)
            db.add_all([a, b])
            await db.flush()
            row = NotificationOutbox(
                channel=NotificationChannel.PLATFORM, recipient_user_id=a.id,
                template_key="notify.request_submitted", dedup_key=f"m22idor:{tag}",
                payload={"type": "JOB"}, language=UserLanguage.UZ,
            )
            db.add(row)
            await db.commit()
            aid, bid, rid = a.id, b.id, row.id

        async with AsyncSessionLocal() as db:
            other = await db.get(User, bid)
            n = await notification_service.mark_read(db, other, ids=[rid])
            await db.commit()
        assert n == 0, "boshqa odamning qatori o'qilgan qilindi"

        async with AsyncSessionLocal() as db:
            owner = await db.get(User, aid)
            assert await notification_service.mark_read(db, owner, ids=[rid]) == 1
            await db.commit()
            assert await notification_service.unread_count(db, owner) == 0
            # Ikkinchi marta — 0 (allaqachon o'qilgan).
            assert await notification_service.mark_read(db, owner, ids=[rid]) == 0
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_platform_channel_is_not_sent_but_is_visible() -> None:
    """`PLATFORM` yuborilmaydi (`SENDABLE` da yo'q), lekin KO'RINADI.

    Reja §9 bilan qaror S ning kelishtirilishi shu: kanal tashqariga
    chiqmaydi, yetkazilishi esa ro'yxatda ko'rinishning O'ZI.
    """
    from app.workers import notification_tasks as nt

    assert NotificationChannel.PLATFORM not in outbox_service.SENDABLE

    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            u = User(
                corporate_email=f"m22.p.{tag}@turin.uz", email_verified=True,
                telegram_id=9_920_000 + int(tag, 16) % 9_000,
            )
            db.add(u)
            await db.flush()
            await outbox_service.enqueue(
                db, channel=NotificationChannel.PLATFORM, recipient_user_id=u.id,
                template_key="notify.request_submitted", dedup_key=f"m22p:{tag}",
                payload={"type": "JOB"}, language=UserLanguage.UZ,
            )
            await db.commit()
            uid = u.id

        # Kanal mavjud emas deb BELGILANADI — Telegram bog'langan bo'lsa ham.
        async with AsyncSessionLocal() as db:
            user = await db.get(User, uid)
            row = (
                await db.execute(
                    text(
                        "SELECT id FROM notification_outbox"
                        " WHERE recipient_user_id = :u"
                    ),
                    {"u": str(uid)},
                )
            ).scalar_one()
            obj = await db.get(NotificationOutbox, row)
            reason = nt._unavailable_channel(obj, user)
        assert reason is not None
        assert "ilovada" in reason, f"sabab noto'g'ri: {reason}"

        # Lekin ro'yxatda BOR.
        async with AsyncSessionLocal() as db:
            user = await db.get(User, uid)
            rows = await notification_service.list_for(db, user)
        assert len(rows) == 1
        assert rows[0]["channel"] is NotificationChannel.PLATFORM
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_render_is_shared_with_worker() -> None:
    """Render BITTA joyda: worker `outbox_service.render` ni chaqiradi.

    Ikki joyda alohida yozilsa vaqt o'tib ajralib ketardi — masalan
    `t()` ning kalit qaytarish xatti-harakati faqat bittasida
    qo'riqlanib, ikkinchisida foydalanuvchiga `notify.foo` ko'rinardi.
    """
    import inspect

    from app.workers import notification_tasks as nt

    assert "outbox_service.render(" in inspect.getsource(nt._deliver)
    assert outbox_service.render("notify.yoq_kalit", UserLanguage.UZ, None) is None
    assert outbox_service.render(
        "notify.request_submitted", UserLanguage.UZ, {"type": "JOB"}
    )


@pytest.mark.asyncio
async def test_http_notifications_path() -> None:
    """HTTP: ro'yxat, o'qilmagan soni, o'qilgan deb belgilash."""
    import httpx

    from app.core.security import create_access_token
    from main import app

    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            u = User(corporate_email=f"m22.h.{tag}@turin.uz", email_verified=True)
            db.add(u)
            await db.flush()
            await outbox_service.enqueue(
                db, channel=NotificationChannel.PLATFORM, recipient_user_id=u.id,
                template_key="notify.request_submitted", dedup_key=f"m22h:{tag}",
                payload={"type": "JOB"}, language=UserLanguage.UZ,
            )
            await db.commit()
            tok = create_access_token(str(u.id), u.role.value)

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1"
        ) as c:
            h = {"Authorization": f"Bearer {tok}"}

            lst = await c.get("/notifications", headers=h)
            assert lst.status_code == 200, lst.text
            body = lst.json()
            assert len(body) == 1
            assert body[0]["read"] is False
            # `template_key` va `payload` CHIQMASLIGI kerak.
            assert "template_key" not in body[0]
            assert "payload" not in body[0]

            cnt = await c.get("/notifications/unread-count", headers=h)
            assert cnt.json()["unread"] == 1

            # `ids` bo'sh -> HAMMASI.
            mk = await c.post("/notifications/read", json={}, headers=h)
            assert mk.status_code == 200, mk.text
            assert mk.json()["marked"] == 1

            cnt2 = await c.get("/notifications/unread-count", headers=h)
            assert cnt2.json()["unread"] == 0

            only = await c.get("/notifications?unread_only=true", headers=h)
            assert only.json() == []
    finally:
        await _purge(tag)


# ── 4. Ko'zdan kechirishda topilgan nuqsonlar (2026-09-20) ────────────────

@pytest.mark.asyncio
async def test_escalation_survives_outbox_cleanup() -> None:
    """ENG MUHIM: outbox TOZALANSA ham eslatma QAYTA ketmaydi.

    Ilgari "xabar ketdimi?" savoliga javob faqat outbox qatorining
    `dedup_key` ida edi. Outbox — NAVBAT, arxiv emas: jadval cheksiz
    o'sadi va bir kun tozalash kerak bo'ladi. Tozalash kunida esa barcha
    eski kechikkan vazifa qayta eskalatsiya qilib, bir necha yuz xabar
    bir tikda ketardi.

    Endi holat `followup_tasks.escalated_at` da (0012).
    """
    from _helpers import program_id
    from app.models.application import Application
    from app.models.enums import CandidacyStatus, EmploymentStatus, FollowUpStage
    from app.models.job import Job
    from app.models.placement import FollowUpTask
    from app.schemas.student import StudentOnboarding
    from app.services import student_service
    from app.workers import followup_tasks

    tag = uuid.uuid4().hex[:8]
    async with AsyncSessionLocal() as db:
        officer = User(
            corporate_email=f"m22.e.{tag}@turin.uz", email_verified=True,
            role=UserRole.PLACEMENT_OFFICER,
        )
        st_user = User(corporate_email=f"m22.es.{tag}@turin.uz", email_verified=True)
        db.add_all([officer, st_user])
        await db.flush()
        student = await student_service.onboard(
            db, st_user,
            StudentOnboarding(
                student_id_number=f"M22E{tag}", first_name="A", last_name="B",
                program_id=await program_id(db), current_gpa=3.0,
                graduation_year=2027, employment_status=EmploymentStatus.SEEKING,
            ),
        )
        job = Job(
            created_by=officer.id, owner_id=officer.id, company_name=f"M22E {tag}",
            title=f"Ish-{tag}", target_program_id=await program_id(db),
            description="tavsif",
        )
        db.add(job)
        await db.flush()
        cand = Application(
            student_id=student.id, job_id=job.id,
            candidacy_status=CandidacyStatus.SHARED, shared_at=datetime.now(UTC),
        )
        db.add(cand)
        await db.flush()
        task = FollowUpTask(
            candidacy_id=cand.id, stage=FollowUpStage.CONTACT,
            flagged_for_staff=True, assigned_to=officer.id,
            due_at=datetime.now(UTC) - timedelta(days=1),
            flag_reason="javob kelmadi",
        )
        db.add(task)
        await db.commit()
        oid, task_id = officer.id, task.id

    try:
        await followup_tasks._escalate_overdue(datetime.now(UTC))

        async with AsyncSessionLocal() as db:
            t = await db.get(FollowUpTask, task_id)
            assert t.escalated_at is not None, "`escalated_at` yozilmadi"

        # OUTBOX TOZALANDI (retention) — eskalatsiya xotirasi yo'qolmasligi kerak.
        async with AsyncSessionLocal() as db:
            await db.execute(
                text("DELETE FROM notification_outbox WHERE recipient_user_id = :u"),
                {"u": str(oid)},
            )
            await db.commit()

        res = await followup_tasks._escalate_overdue(datetime.now(UTC))
        assert res["escalated"] == 0, "outbox tozalangach eslatma QAYTA ketdi"

        async with AsyncSessionLocal() as db:
            n = (
                await db.execute(
                    text("SELECT count(*) FROM notification_outbox"
                         " WHERE recipient_user_id = :u"),
                    {"u": str(oid)},
                )
            ).scalar_one()
        assert n == 0, "takroriy xabar yozildi"

        # QAYTA belgilansa (yangi sabab) eskalatsiya YANGILANADI.
        from app.services import followup_service

        async with AsyncSessionLocal() as db:
            t = await db.get(FollowUpTask, task_id)
            await followup_service.flag_for_staff(db, t, reason="qayta belgilandi")
            await db.commit()
            assert t.escalated_at is None, "qayta belgilanganda tozalanmadi"
    finally:
        async with AsyncSessionLocal() as db:
            for q in (
                "DELETE FROM followup_tasks WHERE candidacy_id IN"
                " (SELECT id FROM applications WHERE job_id IN"
                " (SELECT id FROM jobs WHERE company_name LIKE :p))",
                "DELETE FROM applications WHERE job_id IN"
                " (SELECT id FROM jobs WHERE company_name LIKE :p)",
                "DELETE FROM jobs WHERE company_name LIKE :p",
            ):
                await db.execute(text(q), {"p": f"M22E {tag}%"})
            for q in (
                "DELETE FROM employment_surveys WHERE student_id IN"
                " (SELECT id FROM students WHERE user_id IN"
                " (SELECT id FROM users WHERE corporate_email LIKE :u))",
                "DELETE FROM student_skills WHERE student_id IN"
                " (SELECT id FROM students WHERE user_id IN"
                " (SELECT id FROM users WHERE corporate_email LIKE :u))",
                "DELETE FROM students WHERE user_id IN"
                " (SELECT id FROM users WHERE corporate_email LIKE :u)",
            ):
                await db.execute(text(q), {"u": f"%{tag}@turin.uz"})
            await db.commit()
        await _purge(tag)


@pytest.mark.asyncio
async def test_escalation_is_batched_and_per_row_committed() -> None:
    """Partiya chegarasi va qator-ba-qator commit — dizayn qulfi.

    Chegara `escalated_at` bilan XAVFSIZ: belgilangan qator keyingi
    so'rovga tushmaydi, ya'ni starvation yo'q. Ustunsiz chegara
    qo'ysak, allaqachon eskalatsiya qilingan qatorlar birinchi N
    o'rinni abadiy egallab, keyingilari hech qachon navbatga kelmasdi.
    """
    import inspect

    from app.workers import followup_tasks

    src = inspect.getsource(followup_tasks._escalate_overdue)
    assert "_ESCALATE_BATCH" in src, "partiya chegarasi yo'q"
    assert "escalated_at.is_(None)" in src, "belgilangan qator qayta olinadi"
    assert "skip_locked=True" in src, "parallel worker bir qatorni ikki marta oladi"
    # Commit HALQA ICHIDA: bitta xato boshqalarning natijasini bekor qilmasin.
    body = src[src.index("for _ in range"):]
    assert "await db.commit()" in body


@pytest.mark.asyncio
async def test_ops_health_reports_stuck_escalation() -> None:
    """`ops/health` eskalatsiya KETMAGANINI ko'rsatishi kerak.

    Bu son o'sib borsa beat o'chgan yoki tik xato bilan tushayotgan,
    ya'ni xodimlar eslatma OLMAYAPTI — va buni boshqa hech narsa
    aytmaydi. `due_but_not_sent` bilan bir xil naqsh: `STUCK_AFTER`
    bilan, aks holda bir tik oynasi ichidagi normal kechikish shovqin
    bo'lardi.
    """
    from app.services import ops_service

    async with AsyncSessionLocal() as db:
        health = await ops_service.followup_health(db)
    assert "escalation_stuck" in health
    # `needs_attention` ga kiritilgan bo'lishi kerak — aks holda panel
    # "hammasi joyida" deb ko'rsatib turardi.
    assert health["needs_attention"] >= health["escalation_stuck"]
