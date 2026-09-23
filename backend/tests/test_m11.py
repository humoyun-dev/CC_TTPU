"""Bosqich 2 QABUL testlari (reja §6 qabul mezonlari + spec §4.3 qarorlari).

    docker compose run --rm api pytest -q tests/test_m11.py

Reja §6 uchta mezon beradi — uchalasi ham shu yerda:
  1. talaba botda boshlangan qoralamani web'da davom ettiradi
  2. ikki marta submit dublikat yaratmaydi
  3. boshqa talabaning arizasi ko'rinmaydi

Qolganlari — jim ishdan chiqishlarga qarshi qo'riqchilar: ichki izohning
sizib chiqmasligi, `closed_at` ning unutilmasligi, outbox dublikati,
o'tkazib yuborilgan savolning qayta so'ralmasligi.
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
from fastapi import HTTPException  # noqa: E402
from sqlalchemy import select, text  # noqa: E402

from _helpers import program_id, verified  # noqa: E402
from app.core import tokens  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.models.enums import (  # noqa: E402
    EmploymentStatus,
    RequestStatus,
    RequestType,
    UserRole,
)
from app.models.event import NotificationOutbox  # noqa: E402
from app.models.placement import EmploymentRequest  # noqa: E402
from app.models.student import Student  # noqa: E402
from app.models.user import User  # noqa: E402
from app.schemas.request import RequestStaffReplyIn, RequestSubmitIn  # noqa: E402
from app.schemas.student import StudentOnboarding  # noqa: E402
from app.services import request_service, student_service  # noqa: E402


@pytest.fixture(autouse=True)
async def _reset_loop_bound_singletons():
    yield
    from app.core.database import engine

    await engine.dispose()
    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None


async def _make_student(db, tag: str, suffix: str = "") -> Student:
    user = User(corporate_email=f"m11.{suffix}{tag}@turin.uz", email_verified=True)
    db.add(user)
    await db.flush()
    return await verified(db, await student_service.onboard(
        db,
        user,
        StudentOnboarding(
            student_id_number=f"M11{suffix.upper()}{tag}",
            first_name="Talaba",
            last_name=suffix or "Bir",
            program_id=await program_id(db),
            current_gpa=3.3,
            graduation_year=2027,
            employment_status=EmploymentStatus.SEEKING,
        ),
    ))


async def _make_officer(db, tag: str, role: UserRole = UserRole.PLACEMENT_OFFICER) -> User:
    user = User(
        corporate_email=f"m11.of.{role.value.lower()}.{tag}@turin.uz",
        email_verified=True,
        role=role,
    )
    db.add(user)
    await db.flush()
    return user


async def _purge(tag: str) -> None:
    """Testdan keyin tozalash — RESTRICT sababli tartib muhim."""
    async with AsyncSessionLocal() as db:
        await db.execute(
            text(
                "DELETE FROM notification_outbox WHERE recipient_user_id IN"
                " (SELECT id FROM users WHERE corporate_email LIKE :p)"
            ),
            {"p": f"%{tag}@turin.uz"},
        )
        await db.execute(
            text(
                "DELETE FROM status_events WHERE entity_id IN"
                " (SELECT id FROM employment_requests WHERE student_id IN"
                "  (SELECT id FROM students WHERE user_id IN"
                "   (SELECT id FROM users WHERE corporate_email LIKE :p)))"
            ),
            {"p": f"%{tag}@turin.uz"},
        )
        for stmt in (
            "DELETE FROM employment_requests WHERE student_id IN"
            " (SELECT id FROM students WHERE user_id IN"
            "  (SELECT id FROM users WHERE corporate_email LIKE :p))",
            "DELETE FROM employment_surveys WHERE student_id IN"
            " (SELECT id FROM students WHERE user_id IN"
            "  (SELECT id FROM users WHERE corporate_email LIKE :p))",
            "DELETE FROM students WHERE user_id IN"
            " (SELECT id FROM users WHERE corporate_email LIKE :p)",
            "DELETE FROM notification_outbox WHERE recipient_user_id IN (SELECT id FROM users WHERE corporate_email LIKE :p)",
            "DELETE FROM users WHERE corporate_email LIKE :p",
        ):
            await db.execute(text(stmt), {"p": f"%{tag}@turin.uz"})
        await db.commit()


# ── Mezon 1: bot qoralamasi web'da davom etadi ──────────────────────────────

@pytest.mark.asyncio
async def test_bot_draft_continues_on_web() -> None:
    """Reja §6: "talaba botda boshlangan qoralamani web'da davom ettiradi".

    Ikkala kanal ham `get_or_create_draft` ni chaqiradi — natija BITTA qator
    bo'lishi va botda yozilgan javob web'da KO'RINISHI kerak.
    """
    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            student = await _make_student(db, tag)
            await db.commit()

            # BOT: qoralama ochadi va bitta javob yozadi
            bot_draft = await request_service.get_or_create_draft(
                db, student, RequestType.JOB, created_by=student.user_id
            )
            await request_service.save_draft(
                db, bot_draft, {"interests": "Python, FastAPI"}
            )
            await db.commit()

            # WEB: o'sha turni ochadi
            web_draft = await request_service.get_or_create_draft(
                db, student, RequestType.JOB, created_by=student.user_id
            )
            assert web_draft.id == bot_draft.id, "web YANGI qoralama yaratdi"
            assert web_draft.draft_data["interests"] == "Python, FastAPI"

            # DB'da bitta qator
            n = (
                await db.execute(
                    text("SELECT count(*) FROM employment_requests WHERE student_id = :s"),
                    {"s": student.id},
                )
            ).scalar_one()
            assert n == 1
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_draft_patch_actually_persists() -> None:
    """Qoralamaga yozish COMMITDAN KEYIN ham o'qiladi.

    SQLAlchemy JSONB ustunining ICHKI o'zgarishini kuzatmaydi: `draft_data["x"]
    = 1` UPDATE ham yaratmaydi. Xato ham, log ham chiqmaydi — ma'lumot jimgina
    yo'qoladi. Shu sababli servis yangi lug'at tayinlaydi va bu test aynan
    commitdan keyin o'qiydi.
    """
    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            student = await _make_student(db, tag)
            draft = await request_service.get_or_create_draft(
                db, student, RequestType.INTERNSHIP, created_by=student.user_id
            )
            await request_service.save_draft(db, draft, {"interests": "QA"})
            await db.commit()
            rid, sid = draft.id, student.id

        # YANGI sessiya — keshdan emas, DB'dan
        async with AsyncSessionLocal() as db:
            row = (
                await db.execute(
                    select(EmploymentRequest).where(EmploymentRequest.id == rid)
                )
            ).scalar_one()
            assert row.draft_data == {"interests": "QA"}, row.draft_data

            # Ikkinchi patch QO'SHILADI, almashtirmaydi
            await request_service.save_draft(db, row, {"note": "izoh"})
            await db.commit()

        async with AsyncSessionLocal() as db:
            row = (
                await db.execute(
                    select(EmploymentRequest).where(EmploymentRequest.id == rid)
                )
            ).scalar_one()
            assert row.draft_data == {"interests": "QA", "note": "izoh"}
            assert row.student_id == sid
    finally:
        await _purge(tag)


def test_skipped_field_is_not_asked_again() -> None:
    """O'tkazib yuborilgan savol qayta so'ralmaydi.

    "So'ralganmi" = KALIT BORMI. Agar bo'sh qiymat "javob berilmagan" deb
    sanalsa, ixtiyoriy maydonni o'tkazib yuborgan bot BIR SAVOLDA AYLANIB
    qolardi.
    """
    nf = request_service.next_field
    assert nf({}) == "interests"
    assert nf({"interests": "x"}) == "preferred_region_id"
    # Bo'sh qiymat = "so'raldi va o'tkazib yuborildi"
    assert nf({"interests": "x", "preferred_region_id": ""}) == "work_mode"
    full = dict.fromkeys(request_service.DRAFT_FIELDS, "")
    full["interests"] = "x"
    assert nf(full) is None
    # Majburiylik ALOHIDA tekshiriladi
    assert request_service.missing_required({"interests": ""}) == ["interests"]
    assert request_service.missing_required(full) == []


# ── Mezon 2: ikki marta submit dublikat yaratmaydi ──────────────────────────

@pytest.mark.asyncio
async def test_double_submit_creates_one_request_and_one_outbox_row() -> None:
    """Reja §6: "ikki marta submit dublikat yaratmaydi".

    Ikki narsa tekshiriladi: ariza qatori BITTA va outbox qatori ham BITTA —
    takroriy amal yangi ICHKI HODISA yaratmasligi kerak (reja §9).
    """
    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            student = await _make_student(db, tag)
            user = await db.get(User, student.user_id)
            await db.commit()

            payload = RequestSubmitIn(type=RequestType.JOB, interests="Backend")
            first = await request_service.submit(
                db, student, payload, actor=user, source="bot"
            )
            await db.commit()
            second = await request_service.submit(
                db, student, payload, actor=user, source="web"
            )
            await db.commit()

            assert second.id == first.id, "ikkinchi submit YANGI ariza yaratdi"
            assert second.status is RequestStatus.SUBMITTED

            n_req = (
                await db.execute(
                    text("SELECT count(*) FROM employment_requests WHERE student_id = :s"),
                    {"s": student.id},
                )
            ).scalar_one()
            assert n_req == 1, f"arizalar soni {n_req}"

            # Ro'yxatdan o'tish paytidagi reestr xabari (0016) SANALMAYDI: u
            # shu oqimga tegishli emas va sinov talabasi reestrda bo'lmagani
            # uchun HAR testda chiqadi.
            outbox = list(
                (
                    await db.execute(
                        select(NotificationOutbox).where(
                            NotificationOutbox.recipient_user_id == user.id,
                            NotificationOutbox.template_key != "notify.registry_unverified",
                        )
                    )
                ).scalars()
            )
            assert len(outbox) == 1, [o.dedup_key for o in outbox]
            assert outbox[0].template_key == "notify.request_submitted"

            # Holat hodisasi ham BITTA
            n_ev = (
                await db.execute(
                    text("SELECT count(*) FROM status_events WHERE entity_id = :e"),
                    {"e": first.id},
                )
            ).scalar_one()
            assert n_ev == 1
    finally:
        await _purge(tag)


# ── Mezon 3: boshqa talabaning arizasi ko'rinmaydi ─────────────────────────

@pytest.mark.asyncio
async def test_other_students_request_is_404_not_403() -> None:
    """Reja §14 (IDOR): boshqa talabaning arizasiga murojaat 404 beradi.

    403 "bunday ariza BOR, lekin sizniki emas" degan ma'lumotni oshkor qiladi —
    ID'lar ustidan yurib, tizimda qancha ariza borligini bilish mumkin bo'lardi.
    404 hech narsa aytmaydi.
    """
    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            a = await _make_student(db, tag, "a")
            b = await _make_student(db, tag, "b")
            user_a = await db.get(User, a.user_id)
            await db.commit()

            req_a = await request_service.submit(
                db, a, RequestSubmitIn(type=RequestType.JOB, interests="A"),
                actor=user_a, source="web",
            )
            await db.commit()

            # O'zinikini ko'radi
            mine = await request_service.get_for_student(db, a, req_a.id)
            assert mine.id == req_a.id

            # Boshqasinikini — 404
            with pytest.raises(HTTPException) as exc:
                await request_service.get_for_student(db, b, req_a.id)
            assert exc.value.status_code == 404, "403 mavjudligini oshkor qiladi"

            # Ro'yxatda ham ko'rinmaydi
            assert await request_service.list_mine(db, b) == []
    finally:
        await _purge(tag)


# ── Ichki izoh sizib chiqmasligi ───────────────────────────────────────────

def test_internal_fields_are_absent_from_student_schema() -> None:
    """Talaba sxemasida ichki maydonlar BO'LMASLIGI kerak (reja §6).

    Tuzilmaviy qo'riqchi: `RequestOut` xodim sxemasidan meros OLMAYDI, ya'ni
    modelga qo'shilgan yangi ichki maydon avtomatik talabaga chiqib ketmaydi.
    Bu test `FORBIDDEN_FOR_STUDENT` ro'yxatini majburlaydi.
    """
    from app.schemas.request import FORBIDDEN_FOR_STUDENT, RequestOut, RequestStaffOut

    student_fields = set(RequestOut.model_fields)
    leaked = student_fields & FORBIDDEN_FOR_STUDENT
    assert not leaked, f"talaba sxemasiga ichki maydon chiqib ketdi: {leaked}"

    # Xodim sxemasida esa ular BOR — aks holda ro'yxat ma'nosiz bo'lardi
    staff_fields = set(RequestStaffOut.model_fields)
    assert "internal_notes" in staff_fields
    assert "assigned_to" in staff_fields
    # Ikkalasi ham bir-biridan meros olmasligi
    assert not issubclass(RequestOut, RequestStaffOut)
    assert not issubclass(RequestStaffOut, RequestOut)


@pytest.mark.asyncio
async def test_internal_notes_never_reach_outbox_payload() -> None:
    """Ichki izoh bildirishnoma payload'iga ham tushmasligi kerak.

    Outbox qatori talabaga yetkaziladi, ya'ni u ham chiqish yo'li.
    """
    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            student = await _make_student(db, tag)
            user = await db.get(User, student.user_id)
            officer = await _make_officer(db, tag)
            await db.commit()

            req = await request_service.submit(
                db, student, RequestSubmitIn(type=RequestType.JOB, interests="X"),
                actor=user, source="web",
            )
            await db.commit()

            await request_service.staff_review(
                db, req,
                RequestStaffReplyIn(
                    status=RequestStatus.NEEDS_INFO,
                    staff_reply="Diplomni yuklang",
                    internal_notes="MAXFIY: talaba bilan telefonda gaplashildi",
                ),
                actor=officer,
            )
            await db.commit()

            rows = list(
                (
                    await db.execute(
                        select(NotificationOutbox).where(
                            NotificationOutbox.recipient_user_id == user.id
                        )
                    )
                ).scalars()
            )
            assert rows, "bildirishnoma navbatga qo'yilmadi"
            for row in rows:
                blob = str(row.payload)
                assert "MAXFIY" not in blob
                assert "telefonda" not in blob
                # Xodimning TASHQI javobi ham payload'ga qo'yilmaydi: matn
                # tarjima kalitidan quriladi, talaba javobni tizimda ko'radi.
                assert "Diplomni" not in blob
    finally:
        await _purge(tag)


# ── Yopish: status + sabab + vaqt BIRGA ────────────────────────────────────

@pytest.mark.asyncio
async def test_close_sets_reason_and_timestamp_together() -> None:
    """`closed_at` unutilsa ariza hisobotlarda abadiy "yopilmagan" bo'lib
    sanalardi — DB CHECK `closed_at` ni TALAB QILMAYDI."""
    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            student = await _make_student(db, tag)
            user = await db.get(User, student.user_id)
            officer = await _make_officer(db, tag)
            await db.commit()

            req = await request_service.submit(
                db, student, RequestSubmitIn(type=RequestType.JOB, interests="X"),
                actor=user, source="web",
            )
            await db.commit()

            # Sababsiz yopish RAD ETILADI
            with pytest.raises(HTTPException) as exc:
                await request_service.close(
                    db, req, reason="   ", actor=officer, source="web"
                )
            assert exc.value.status_code == 422
            await db.rollback()

        async with AsyncSessionLocal() as db:
            req = await request_service.get_or_404(db, req.id)
            officer = await db.get(User, officer.id)
            await request_service.close(
                db, req, reason="Talaba ish topdi", actor=officer, source="web"
            )
            await db.commit()

            assert req.status is RequestStatus.CLOSED
            assert req.closure_reason == "Talaba ish topdi"
            assert req.closed_at is not None, "closed_at unutildi"
            # Kalit bo'shatiladi — aks holda talaba shu turda yangi ariza
            # yubora olmasdi (kalit butun jadval bo'yicha UNIQUE).
            assert req.idempotency_key is None

        # Yopilgandan keyin YANGI ariza ochiladi
        async with AsyncSessionLocal() as db:
            student = (
                await db.execute(select(Student).where(Student.id == student.id))
            ).scalar_one()
            fresh = await request_service.get_or_create_draft(
                db, student, RequestType.JOB, created_by=student.user_id
            )
            await db.commit()
            assert fresh.id != req.id
            assert fresh.status is RequestStatus.DRAFT
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_status_event_requires_reason_for_terminal_status() -> None:
    """Terminal holatga SABABSIZ o'tish `ValueError` beradi.

    Bu DB CHECK'dan oldingi qatlam: CHECK faqat `employment_requests` ni
    qoplaydi, yordamchi esa barcha obyekt turlarini.
    """
    from app.core import audit

    async with AsyncSessionLocal() as db:
        with pytest.raises(ValueError, match="sabab"):
            audit.status_event(
                db, entity_type="application", entity_id=uuid.uuid4(),
                old_status="SHARED", new_status="REJECTED", source="web",
            )
        # Sabab bilan — o'tadi
        ev = audit.status_event(
            db, entity_type="application", entity_id=uuid.uuid4(),
            old_status="SHARED", new_status="REJECTED", source="web",
            reason="Korxona rad etdi",
        )
        assert ev.reason == "Korxona rad etdi"
        await db.rollback()


# ── Xodim navbati va vakolatlar ────────────────────────────────────────────

@pytest.mark.asyncio
async def test_staff_queue_excludes_drafts_and_claim_forces_self() -> None:
    """Qoralamalar navbatda CHIQMAYDI (hali yuborilmagan, talabaning shaxsiy ishi).

    `claim` esa `assigned_to` ni MAJBURAN chaqiruvchiga qo'yadi — mijoz yuborgan
    qiymat ishlatilmaydi (qaror R).
    """
    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            drafter = await _make_student(db, tag, "d")
            sender = await _make_student(db, tag, "s")
            sender_user = await db.get(User, sender.user_id)
            officer = await _make_officer(db, tag)
            await db.commit()

            # Faqat qoralama
            await request_service.get_or_create_draft(
                db, drafter, RequestType.JOB, created_by=drafter.user_id
            )
            # Yuborilgan ariza
            sent = await request_service.submit(
                db, sender, RequestSubmitIn(type=RequestType.JOB, interests="Y"),
                actor=sender_user, source="web",
            )
            await db.commit()

            queue = await request_service.staff_queue(db)
            ids = {r.id for r in queue}
            assert sent.id in ids
            assert all(r.status is not RequestStatus.DRAFT for r in queue)

            claimed = await request_service.assign_to_self(db, sent, officer=officer)
            await db.commit()
            assert claimed.assigned_to == officer.id

            # `mine` filtri ishlaydi
            mine = await request_service.staff_queue(db, assigned_to=officer.id)
            assert {r.id for r in mine} == {sent.id}
    finally:
        await _purge(tag)


def test_permission_matrix_separates_claim_from_assign() -> None:
    """Qaror R: officer o'ziga oladi, boshqaga tayinlash rahbarda.

    Aks holda navbatni ko'radigan officer undan ariza ola bilmasdi — va bu
    "matritsani jimgina kengaytirish" bilan hal qilinardi.
    """
    from app.core.permissions import Perm, has_perm

    assert has_perm(UserRole.PLACEMENT_OFFICER, Perm.REQUEST_REVIEW)
    assert not has_perm(UserRole.PLACEMENT_OFFICER, Perm.STAFF_TASK_ASSIGN)
    assert has_perm(UserRole.DEPARTMENT_HEAD, Perm.STAFF_TASK_ASSIGN)
    assert not has_perm(UserRole.SUPER_ADMIN, Perm.REQUEST_REVIEW)


# ── Outbox: navbat va ishchi ───────────────────────────────────────────────

def test_outbox_drain_task_is_registered_with_beat() -> None:
    """Task ro'yxatda va beat jadvalida bo'lishi SHART.

    Ro'yxatda bo'lmasa `.delay()` brokerga ketadi, lekin uni hech kim
    bajarmaydi va XATO ham chiqmaydi. Beat bo'lmasa navbat jimgina
    to'planaveradi.
    """
    from app.workers import notification_tasks  # noqa: F401 — ro'yxatga qo'shadi
    from app.workers.celery_app import celery_app

    name = "app.workers.notification_tasks.drain_outbox"
    assert name in celery_app.tasks, sorted(celery_app.tasks)
    schedule = celery_app.conf.beat_schedule
    assert any(v["task"] == name for v in schedule.values()), schedule


@pytest.mark.asyncio
async def test_duplicate_dedup_key_does_not_abort_caller_transaction() -> None:
    """Takroriy `dedup_key` CHAQIRUVCHINING tranzaksiyasini buzmasligi kerak.

    Oddiy INSERT `IntegrityError` berib butun tranzaksiyani bekor qilardi —
    ya'ni takroriy bildirishnoma talabaning ARIZASINI ham yo'q qilib yuborardi.
    Xabar ikkinchi marta kerak emas, ariza kerak.
    """
    from app.models.enums import NotificationChannel, UserLanguage
    from app.services import outbox_service

    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            user = User(corporate_email=f"m11.ob.{tag}@turin.uz", email_verified=True)
            db.add(user)
            await db.flush()
            key = f"dup:{tag}"
            for _ in range(3):
                await outbox_service.enqueue(
                    db, channel=NotificationChannel.EMAIL, recipient_user_id=user.id,
                    template_key="notify.request_submitted", dedup_key=key,
                    language=UserLanguage.UZ,
                )
            # Tranzaksiya TIRIK: shu yerda ham yozamiz
            user.username = f"u{tag}"[:50]
            await db.commit()

            n = (
                await db.execute(
                    text("SELECT count(*) FROM notification_outbox WHERE dedup_key = :k"),
                    {"k": key},
                )
            ).scalar_one()
            assert n == 1
            assert (await db.get(User, user.id)).username == f"u{tag}"[:50]
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_drain_does_not_mark_sent_when_template_key_is_missing() -> None:
    """Tarjima kaliti topilmasa qator `SENT` BO'LMASLIGI kerak.

    `t()` kalit topilmasa KALITNING O'ZINI qaytaradi va u formatlanadi ham
    (kalitda `{}` yo'q). Ya'ni talaba "notify.xyz" degan matn olib, qator
    yopilib ketardi — jimgina noto'g'ri yetkazish.
    """
    from app.models.enums import NotificationChannel, OutboxStatus, UserLanguage
    from app.services import outbox_service
    from app.workers.notification_tasks import _drain_once

    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            user = User(
                corporate_email=f"m11.bad.{tag}@turin.uz", email_verified=True,
                telegram_id=9_500_000 + (int(tag, 16) % 10_000),
            )
            db.add(user)
            await db.flush()
            await outbox_service.enqueue(
                db, channel=NotificationChannel.EMAIL, recipient_user_id=user.id,
                template_key=f"notify.mavjud_emas_{tag}", dedup_key=f"bad:{tag}",
                language=UserLanguage.UZ,
            )
            await db.commit()
            uid = user.id

        await _drain_once()

        async with AsyncSessionLocal() as db:
            row = (
                await db.execute(
                    select(NotificationOutbox).where(
                        NotificationOutbox.recipient_user_id == uid
                    )
                )
            ).scalar_one()
            assert row.status is not OutboxStatus.SENT, "yo'q kalit SENT qilindi"
            assert "tarjima kaliti" in (row.last_error or "")
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_platform_channel_is_skipped_not_retried_forever() -> None:
    """Qaror S: `PLATFORM` uchun o'quvchi yo'q — qator `SKIPPED` bo'ladi.

    Yuborishga urinilsa, u har tikda qayta urinib `FAILED` ga aylanardi va
    buni hech kim ko'rmasdi.
    """
    from app.models.enums import NotificationChannel, OutboxStatus, UserLanguage
    from app.services import outbox_service
    from app.workers.notification_tasks import _drain_once

    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            user = User(corporate_email=f"m11.pl.{tag}@turin.uz", email_verified=True)
            db.add(user)
            await db.flush()
            await outbox_service.enqueue(
                db, channel=NotificationChannel.PLATFORM, recipient_user_id=user.id,
                template_key="notify.request_submitted", dedup_key=f"pl:{tag}",
                language=UserLanguage.UZ,
            )
            await db.commit()
            uid = user.id

        await _drain_once()

        async with AsyncSessionLocal() as db:
            row = (
                await db.execute(
                    select(NotificationOutbox).where(
                        NotificationOutbox.recipient_user_id == uid
                    )
                )
            ).scalar_one()
            assert row.status is OutboxStatus.SKIPPED
            assert row.attempts == 0, "yuborishga urinildi"
    finally:
        await _purge(tag)
