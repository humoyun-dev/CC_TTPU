"""Bosqich 7 — avtomatik kuzatuv (reja §11).

    docker compose run --rm api pytest -q tests/test_m18.py

Reja §11 qabul mezoni: "vaqtni boshqaruvchi testlar orqali javobsizlik,
eski callback, parallel worker va terminal holatdan keyingi xabarlar
tekshirilgan."

Shu to'rttasi shu yerda. VAQT ARGUMENT bilan uzatiladi (`now=`), soat
o'zgartirilmaydi: `sleep` bilan kutish testni sekin va noaniq qilardi, vaqtni
monkeypatch qilish esa butun jarayonga ta'sir qilardi.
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
from sqlalchemy import select, text  # noqa: E402

from _helpers import program_id  # noqa: E402
from app.core import tokens  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.models.application import Application  # noqa: E402
from app.models.company import Company  # noqa: E402
from app.models.enums import (  # noqa: E402
    CandidacyStatus,
    EmploymentStatus,
    FollowUpStage,
    UserRole,
)
from app.models.job import Job  # noqa: E402
from app.models.placement import FollowUpTask  # noqa: E402
from app.models.student import Student  # noqa: E402
from app.models.user import User  # noqa: E402
from app.schemas.student import StudentOnboarding  # noqa: E402
from app.services import candidacy_service, followup_service, student_service  # noqa: E402


@pytest.fixture(autouse=True)
async def _dispose():
    yield
    from app.core.database import engine

    await engine.dispose()
    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None


class W:
    pass


async def _world(tag: str, *, telegram: bool = True) -> W:
    """Taqdim etilgan nomzodlik — kuzatuv boshlanishiga tayyor."""
    w = W()
    w.tag = tag
    async with AsyncSessionLocal() as db:
        officer = User(
            corporate_email=f"m18.o.{tag}@turin.uz", email_verified=True,
            username=f"m18off{tag}", role=UserRole.PLACEMENT_OFFICER,
        )
        su = User(
            corporate_email=f"m18.s.{tag}@turin.uz", email_verified=True,
            telegram_id=(9_800_000 + int(tag, 16) % 10_000) if telegram else None,
        )
        db.add_all([officer, su])
        await db.flush()
        pid = await program_id(db)
        student = await student_service.onboard(
            db, su,
            StudentOnboarding(
                student_id_number=f"M18{tag}", first_name="Ozod", last_name="Rasulov",
                program_id=pid, current_gpa=3.4, graduation_year=2027,
                employment_status=EmploymentStatus.SEEKING,
            ),
        )
        company = Company(name=f"M18 Korxona {tag}", created_by=officer.id)
        db.add(company)
        await db.flush()
        job = Job(
            created_by=officer.id, owner_id=officer.id, company_id=company.id,
            company_name=company.name, title=f"M18 muhandis {tag}",
            target_program_id=pid, description="t",
        )
        db.add(job)
        await db.flush()
        cand = Application(
            job_id=job.id, student_id=student.id,
            candidacy_status=CandidacyStatus.SHARED,
            shared_at=datetime.now(UTC),
        )
        db.add(cand)
        await db.commit()
        w.officer_id = officer.id
        w.user_id = su.id
        w.student_id = student.id
        w.company_id = company.id
        w.candidacy_id = cand.id
    return w


async def _purge(tag: str) -> None:
    async with AsyncSessionLocal() as db:
        for stmt in (
            "DELETE FROM notification_outbox WHERE recipient_user_id IN"
            " (SELECT id FROM users WHERE corporate_email LIKE :u)",
            "DELETE FROM followup_tasks WHERE candidacy_id IN"
            " (SELECT id FROM applications WHERE job_id IN"
            "  (SELECT id FROM jobs WHERE title LIKE :p))",
            "DELETE FROM status_events WHERE entity_id IN"
            " (SELECT id FROM applications WHERE job_id IN"
            "  (SELECT id FROM jobs WHERE title LIKE :p))",
            "DELETE FROM applications WHERE job_id IN"
            " (SELECT id FROM jobs WHERE title LIKE :p)",
            "DELETE FROM jobs WHERE title LIKE :p",
            "DELETE FROM employment_surveys WHERE student_id IN"
            " (SELECT id FROM students WHERE student_id_number LIKE :s)",
            "DELETE FROM students WHERE student_id_number LIKE :s",
            "DELETE FROM audit_log WHERE actor_email LIKE :u",
            "DELETE FROM notification_outbox WHERE recipient_user_id IN (SELECT id FROM users WHERE corporate_email LIKE :u)",
            "DELETE FROM users WHERE corporate_email LIKE :u",
            "DELETE FROM companies WHERE name LIKE :p",
        ):
            await db.execute(
                text(stmt), {"p": f"%{tag}", "s": f"%{tag}", "u": f"%{tag}@turin.uz"}
            )
        await db.commit()


async def _tasks(candidacy_id) -> list[FollowUpTask]:
    async with AsyncSessionLocal() as db:
        return list(
            (
                await db.execute(
                    select(FollowUpTask)
                    .where(FollowUpTask.candidacy_id == candidacy_id)
                    .order_by(FollowUpTask.created_at)
                )
            ).scalars()
        )


async def _outbox(user_id) -> list[tuple[str, str, list]]:
    async with AsyncSessionLocal() as db:
        rows = (
            await db.execute(
                text(
                    "SELECT template_key, dedup_key, buttons FROM notification_outbox"
                    " WHERE recipient_user_id = :u"
                    # Reestr xabari (0016) kuzatuv oqimiga tegishli emas.
                    " AND template_key <> 'notify.registry_unverified'"
                    " ORDER BY created_at"
                ),
                {"u": str(user_id)},
            )
        ).all()
    return [(r[0], r[1], r[2]) for r in rows]


# ── Boshlash va navbat ────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_start_is_idempotent_and_schedules_first_question() -> None:
    """Birinchi savol intervalga ko'ra rejalashtiriladi; takroriy chaqiruv
    IKKINCHI vazifa yaratmaydi (`uq_followup_candidacy_stage`)."""
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        now = datetime.now(UTC)
        async with AsyncSessionLocal() as db:
            cand = await db.get(Application, w.candidacy_id)
            t1 = await followup_service.start_for_candidacy(db, cand, now=now)
            t2 = await followup_service.start_for_candidacy(db, cand, now=now)
            await db.commit()
            assert t1.id == t2.id, "takroriy chaqiruv yangi vazifa yaratdi"
        tasks = await _tasks(w.candidacy_id)
        assert len(tasks) == 1
        assert tasks[0].stage is FollowUpStage.CONTACT
        assert tasks[0].attempt == 0
        # Birinchi interval — sozlamadan (standart 2 kun)
        days = settings.followup_intervals[0]
        assert abs((tasks[0].next_send_at - (now + timedelta(days=days))).total_seconds()) < 5
        # Hali savol YUBORILMAGAN
        assert await _outbox(w.user_id) == []
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_question_carries_company_and_position_and_buttons() -> None:
    """Reja §11: har xabarda korxona va lavozim; tugma bilan (bir martalik)."""
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        now = datetime.now(UTC)
        async with AsyncSessionLocal() as db:
            cand = await db.get(Application, w.candidacy_id)
            task = await followup_service.start_for_candidacy(db, cand, now=now)
            await db.commit()
            task_id = task.id

        # Muddati kelgan payt
        due = now + timedelta(days=settings.followup_intervals[0], minutes=1)
        async with AsyncSessionLocal() as db:
            rows = await followup_service.due_tasks(db, now=due)
            assert len(rows) == 1 and rows[0].id == task_id
            assert await followup_service.send_question(db, rows[0], now=due)
            await db.commit()

        ob = await _outbox(w.user_id)
        assert len(ob) == 1, ob
        key, dedup, buttons = ob[0]
        assert key == "followup.ask_contact"
        assert dedup == f"followup:{task_id}:1"
        # Ikki tugma, ikkisi ham TOKENLI
        assert len(buttons) == 2
        assert all("fu:" in b["callback_data"] for b in buttons)

        async with AsyncSessionLocal() as db:
            payload = (
                await db.execute(
                    text("SELECT payload FROM notification_outbox WHERE dedup_key = :d"),
                    {"d": dedup},
                )
            ).scalar_one()
        assert tag in payload["company"], payload
        assert tag in payload["position"], payload

        tasks = await _tasks(w.candidacy_id)
        assert tasks[0].attempt == 1
        assert tasks[0].question_token is not None
    finally:
        await _purge(tag)


# ── Qabul mezoni 1: JAVOBSIZLIK ───────────────────────────────────────────

@pytest.mark.asyncio
async def test_no_answer_retries_then_flags_staff() -> None:
    """Javob kelmasa qayta so'raladi; urinishlar tugagach XODIMGA o'tadi.

    `last_answer is None` — "javob yo'q", `False` — "yo'q" javobi. Bu test
    birinchisini tekshiradi: hech qanday javob kelmagan.
    """
    from app.workers.followup_tasks import _tick_once

    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        now = datetime.now(UTC)
        async with AsyncSessionLocal() as db:
            cand = await db.get(Application, w.candidacy_id)
            await followup_service.start_for_candidacy(db, cand, now=now)
            await db.commit()

        intervals = settings.followup_intervals
        moment = now
        # Har tikda bitta savol ketadi (javob kelmaydi).
        #
        # DIQQAT: `_tick_once` BUTUN jadval bo'yicha ishlaydi, shuning uchun
        # uning AGREGAT sonlari (`sent`, `flagged`) boshqa testlarning
        # ma'lumotiga bog'liq. Tekshiruv O'Z vazifasining holati bo'yicha —
        # bu izolyatsiyaga bog'liq bo'lmagan yagona to'g'ri usul.
        for i, days in enumerate(intervals, start=1):
            moment = moment + timedelta(days=days, minutes=1)
            await _tick_once(now=moment)
            tasks = await _tasks(w.candidacy_id)
            assert tasks[0].attempt == i, (i, tasks[0].attempt)
            assert tasks[0].last_answer is None, "javobsizlik «yo'q» deb yozildi"
            assert tasks[0].flagged_for_staff is False

        # Urinishlar tugadi -> keyingi tikda XODIMGA
        moment = moment + timedelta(days=30)
        await _tick_once(now=moment)
        tasks = await _tasks(w.candidacy_id)
        t = tasks[0]
        assert t.flagged_for_staff is True
        assert t.assigned_to == w.officer_id, "mas'ul biriktirilmadi"
        assert t.due_at is not None
        assert "javob kelmadi" in (t.flag_reason or "")
        # Token bekor qilingan: xodim qo'lga olgandan keyin eski tugma
        # bosqichni o'zgartirmasligi kerak
        assert t.question_token is None
        assert t.next_send_at is None

        # Xabarlar soni = urinishlar soni (har biri alohida dedup_key)
        assert len(await _outbox(w.user_id)) == len(intervals)
    finally:
        await _purge(tag)


# ── Qabul mezoni 2: ESKI CALLBACK ─────────────────────────────────────────

@pytest.mark.asyncio
async def test_old_callback_does_not_change_the_stage() -> None:
    """Reja §11: "Eski tugma yangi bosqichni o'zgartirmasin".

    Ikkinchi savol yuborilgach birinchi token BEKOR bo'ladi. Eski tugma
    bosilsa 404 va bosqich O'ZGARMAYDI.
    """
    from fastapi import HTTPException

    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        now = datetime.now(UTC)
        async with AsyncSessionLocal() as db:
            cand = await db.get(Application, w.candidacy_id)
            task = await followup_service.start_for_candidacy(db, cand, now=now)
            await db.commit()
            task_id = task.id

        # 1-savol
        due1 = now + timedelta(days=settings.followup_intervals[0], minutes=1)
        async with AsyncSessionLocal() as db:
            t = await db.get(FollowUpTask, task_id)
            await followup_service.send_question(db, t, now=due1)
            await db.commit()
            old_token = t.question_token

        # 2-savol — token ALMASHADI
        due2 = due1 + timedelta(days=settings.followup_intervals[1], minutes=1)
        async with AsyncSessionLocal() as db:
            t = await db.get(FollowUpTask, task_id)
            await followup_service.send_question(db, t, now=due2)
            await db.commit()
            new_token = t.question_token
        assert old_token != new_token

        # ESKI tugma
        async with AsyncSessionLocal() as db:
            student = await db.get(Student, w.student_id)
            user = await db.get(User, w.user_id)
            with pytest.raises(HTTPException) as exc:
                await followup_service.answer(
                    db, token=old_token, yes=True, student=student,
                    user=user, channel="bot",
                )
            assert exc.value.status_code == 404

        tasks = await _tasks(w.candidacy_id)
        assert tasks[0].last_answer is None, "eski tugma javobni yozdi"
        assert len(tasks) == 1, "eski tugma keyingi bosqichni yaratdi"

        # YANGI tugma ishlaydi
        async with AsyncSessionLocal() as db:
            student = await db.get(Student, w.student_id)
            user = await db.get(User, w.user_id)
            await followup_service.answer(
                db, token=new_token, yes=True, student=student, user=user, channel="bot"
            )
            await db.commit()
        tasks = await _tasks(w.candidacy_id)
        assert tasks[0].last_answer is True
        # Token ISHLATILDI — qayta bosilsa topilmaydi
        assert tasks[0].question_token is None
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_another_student_cannot_answer() -> None:
    """Egalik tekshiruvi: boshqa talaba tokenni bilса ham javob bera olmaydi."""
    from fastapi import HTTPException

    tag = uuid.uuid4().hex[:8]
    other = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        w2 = await _world(other)
        now = datetime.now(UTC)
        async with AsyncSessionLocal() as db:
            cand = await db.get(Application, w.candidacy_id)
            task = await followup_service.start_for_candidacy(db, cand, now=now)
            await db.commit()
            task_id = task.id
        due = now + timedelta(days=settings.followup_intervals[0], minutes=1)
        async with AsyncSessionLocal() as db:
            t = await db.get(FollowUpTask, task_id)
            await followup_service.send_question(db, t, now=due)
            await db.commit()
            token = t.question_token

        async with AsyncSessionLocal() as db:
            intruder = await db.get(Student, w2.student_id)
            iuser = await db.get(User, w2.user_id)
            with pytest.raises(HTTPException) as exc:
                await followup_service.answer(
                    db, token=token, yes=True, student=intruder,
                    user=iuser, channel="web",
                )
            assert exc.value.status_code == 404
        tasks = await _tasks(w.candidacy_id)
        assert tasks[0].last_answer is None
    finally:
        await _purge(tag)
        await _purge(other)


# ── Qabul mezoni 3: PARALLEL WORKER ───────────────────────────────────────

@pytest.mark.asyncio
async def test_parallel_workers_do_not_send_twice() -> None:
    """`FOR UPDATE SKIP LOCKED`: ikkinchi worker qulflangan vazifani
    O'TKAZIB YUBORADI va xuddi shu savolni ikkinchi marta yubormaydi."""
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        now = datetime.now(UTC)
        async with AsyncSessionLocal() as db:
            cand = await db.get(Application, w.candidacy_id)
            await followup_service.start_for_candidacy(db, cand, now=now)
            await db.commit()
        due = now + timedelta(days=settings.followup_intervals[0], minutes=1)

        # Birinchi "worker" qatorni qulflaydi va TRANZAKSIYANI OCHIQ TUTADI
        db1 = AsyncSessionLocal()
        rows1 = await followup_service.due_tasks(db1, now=due)
        assert len(rows1) == 1

        # Ikkinchi "worker" — xuddi shu paytda
        async with AsyncSessionLocal() as db2:
            rows2 = await followup_service.due_tasks(db2, now=due)
            assert rows2 == [], "ikkinchi worker qulflangan vazifani oldi"

        await followup_service.send_question(db1, rows1[0], now=due)
        await db1.commit()
        await db1.close()

        # Bitta xabar
        assert len(await _outbox(w.user_id)) == 1
    finally:
        await _purge(tag)


# ── Qabul mezoni 4: TERMINAL HOLATDAN KEYIN ───────────────────────────────

@pytest.mark.asyncio
async def test_terminal_status_stops_followups() -> None:
    """Nomzodlik yakunlansa qolgan vazifalar TO'XTAYDI (reja §11).

    Aks holda rad etilgan nomzoddan "ishni boshladingizmi?" deb so'rab
    turardi.
    """
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        now = datetime.now(UTC)
        async with AsyncSessionLocal() as db:
            cand = await db.get(Application, w.candidacy_id)
            await followup_service.start_for_candidacy(db, cand, now=now)
            await db.commit()

        # Korxona rad etdi
        async with AsyncSessionLocal() as db:
            officer = await db.get(User, w.officer_id)
            cand = await candidacy_service.get_or_404(db, w.candidacy_id)
            await candidacy_service.record_outcome(
                db, officer, cand,
                new_status=CandidacyStatus.REJECTED,
                reason_code="POSITION_FILLED",
                reason="Korxona boshqa nomzodni tanladi",
            )
            await db.commit()

        tasks = await _tasks(w.candidacy_id)
        assert tasks[0].stopped_at is not None, "kuzatuv to'xtatilmadi"
        assert "yakunlandi" in (tasks[0].stop_reason or "")
        assert tasks[0].question_token is None

        # Keyingi tikda SHU talabaga hech narsa yuborilmaydi.
        # Tik agregati emas, MENING qabul qiluvchimning navbati tekshiriladi:
        # tik butun jadval bo'yicha ishlaydi va boshqa testlar ma'lumoti
        # sonlarni buzardi.
        from app.workers.followup_tasks import _tick_once

        await _tick_once(now=now + timedelta(days=60))
        assert await _outbox(w.user_id) == [], "yakunlangan nomzodga savol ketdi"
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_send_question_refuses_after_terminal() -> None:
    """Vazifa to'xtatilmagan bo'lsa ham, terminal holatda savol ketmaydi.

    Ikki qatlamli himoya: `record_outcome` vazifani to'xtatadi, lekin
    to'xtatish biror sabab bilan bo'lmasa `send_question` o'zi ham rad etadi.
    """
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        now = datetime.now(UTC)
        async with AsyncSessionLocal() as db:
            cand = await db.get(Application, w.candidacy_id)
            task = await followup_service.start_for_candidacy(db, cand, now=now)
            await db.commit()
            task_id = task.id

        # Holatni TO'G'RIDAN-TO'G'RI o'zgartiramiz (to'xtatish ilgagini chetlab)
        async with AsyncSessionLocal() as db:
            await db.execute(
                text(
                    "UPDATE applications SET candidacy_status = 'WITHDRAWN',"
                    " status_reason = 'test' WHERE id = :i"
                ),
                {"i": str(w.candidacy_id)},
            )
            await db.commit()

        async with AsyncSessionLocal() as db:
            t = await db.get(FollowUpTask, task_id)
            ok = await followup_service.send_question(
                db, t, now=now + timedelta(days=10)
            )
            await db.commit()
        assert ok is False, "terminal holatda savol yuborildi"
        assert await _outbox(w.user_id) == []
        tasks = await _tasks(w.candidacy_id)
        assert tasks[0].stopped_at is not None
    finally:
        await _purge(tag)


# ── «Ha» javobi va bosqichlar ─────────────────────────────────────────────

@pytest.mark.asyncio
async def test_yes_advances_stage_and_records_status() -> None:
    """«Ha» keyingi bosqichni yaratadi va nomzodlik holatini yozadi.

    Manba — TALABA (`outcome_source="STUDENT"`): u o'zi aytdi, xodim
    tasdiqlamadi.
    """
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        now = datetime.now(UTC)
        async with AsyncSessionLocal() as db:
            cand = await db.get(Application, w.candidacy_id)
            task = await followup_service.start_for_candidacy(db, cand, now=now)
            await db.commit()
            task_id = task.id

        # CONTACT: «ha» -> INTERVIEW bosqichi yaratiladi, holat O'ZGARMAYDI
        # (aloqa biznes bosqichi emas)
        async with AsyncSessionLocal() as db:
            t = await db.get(FollowUpTask, task_id)
            await followup_service.send_question(db, t, now=now + timedelta(days=2))
            await db.commit()
            token = t.question_token
        async with AsyncSessionLocal() as db:
            student = await db.get(Student, w.student_id)
            user = await db.get(User, w.user_id)
            await followup_service.answer(
                db, token=token, yes=True, student=student, user=user, channel="bot"
            )
            await db.commit()

        tasks = await _tasks(w.candidacy_id)
        assert len(tasks) == 2, [t.stage.value for t in tasks]
        assert {t.stage for t in tasks} == {FollowUpStage.CONTACT, FollowUpStage.INTERVIEW}
        async with AsyncSessionLocal() as db:
            cand = await db.get(Application, w.candidacy_id)
            assert cand.candidacy_status is CandidacyStatus.SHARED, "aloqa holatni o'zgartirdi"

        # INTERVIEW: «ha» -> holat INTERVIEW, manba STUDENT
        iv = next(t for t in tasks if t.stage is FollowUpStage.INTERVIEW)
        async with AsyncSessionLocal() as db:
            t = await db.get(FollowUpTask, iv.id)
            await followup_service.send_question(db, t, now=now + timedelta(days=5))
            await db.commit()
            token = t.question_token
        async with AsyncSessionLocal() as db:
            student = await db.get(Student, w.student_id)
            user = await db.get(User, w.user_id)
            await followup_service.answer(
                db, token=token, yes=True, student=student, user=user, channel="bot"
            )
            await db.commit()
        async with AsyncSessionLocal() as db:
            cand = await db.get(Application, w.candidacy_id)
            assert cand.candidacy_status is CandidacyStatus.INTERVIEW
            assert cand.outcome_source == "STUDENT"
            assert cand.outcome_recorded_by == w.user_id, "aktor talaba bo'lishi kerak"
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_started_answer_creates_staff_task_not_status() -> None:
    """«Ishni boshladim» holatni O'ZGARTIRMAYDI — xodimga vazifa yaratadi.

    `STARTED` uchun korxona, lavozim va sana SHART (0007 CHECK, qaror AG) —
    talaba tugmasi ularni bera olmaydi.
    """
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        now = datetime.now(UTC)
        # To'g'ridan-to'g'ri START bosqichidagi vazifa
        async with AsyncSessionLocal() as db:
            db.add(
                FollowUpTask(
                    candidacy_id=w.candidacy_id, stage=FollowUpStage.START,
                    next_send_at=now,
                )
            )
            await db.commit()
        async with AsyncSessionLocal() as db:
            t = (
                await db.execute(
                    select(FollowUpTask).where(
                        FollowUpTask.candidacy_id == w.candidacy_id
                    )
                )
            ).scalar_one()
            await followup_service.send_question(db, t, now=now)
            await db.commit()
            token = t.question_token

        async with AsyncSessionLocal() as db:
            student = await db.get(Student, w.student_id)
            user = await db.get(User, w.user_id)
            await followup_service.answer(
                db, token=token, yes=True, student=student, user=user, channel="bot"
            )
            await db.commit()

        async with AsyncSessionLocal() as db:
            cand = await db.get(Application, w.candidacy_id)
        assert cand.candidacy_status is CandidacyStatus.SHARED, "holat avtomatik STARTED bo'ldi"
        assert cand.started_on is None

        tasks = await _tasks(w.candidacy_id)
        t = tasks[0]
        assert t.flagged_for_staff is True
        assert t.last_answer is True
        assert "korxona, lavozim va" in (t.flag_reason or ""), t.flag_reason
        assert t.assigned_to == w.officer_id
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_no_answer_is_distinct_from_no_reply() -> None:
    """«Yo'q» javobi — javobsizlikdan BOSHQA holat (reja §11)."""
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        now = datetime.now(UTC)
        async with AsyncSessionLocal() as db:
            cand = await db.get(Application, w.candidacy_id)
            task = await followup_service.start_for_candidacy(db, cand, now=now)
            await db.commit()
            task_id = task.id
        async with AsyncSessionLocal() as db:
            t = await db.get(FollowUpTask, task_id)
            await followup_service.send_question(db, t, now=now + timedelta(days=2))
            await db.commit()
            token = t.question_token
        async with AsyncSessionLocal() as db:
            student = await db.get(Student, w.student_id)
            user = await db.get(User, w.user_id)
            await followup_service.answer(
                db, token=token, yes=False, student=student, user=user, channel="web"
            )
            await db.commit()

        tasks = await _tasks(w.candidacy_id)
        t = tasks[0]
        assert t.last_answer is False, "«yo'q» javobi yozilmadi"
        assert t.last_answered_at is not None
        # Keyingi savol REJALASHTIRILGAN (bu javob, tugash emas)
        assert t.next_send_at is not None
        assert t.flagged_for_staff is False
        # Keyingi bosqich YARATILMAGAN
        assert len(tasks) == 1
    finally:
        await _purge(tag)


# ── Xodim navbati ─────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_staff_can_resolve_task_with_note() -> None:
    """Xodim vazifani yopadi; IZOH majburiy."""
    from fastapi import HTTPException

    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        now = datetime.now(UTC)
        async with AsyncSessionLocal() as db:
            cand = await db.get(Application, w.candidacy_id)
            task = await followup_service.start_for_candidacy(db, cand, now=now)
            await followup_service.flag_for_staff(db, task, reason="test", now=now)
            await db.commit()
            task_id = task.id

        async with AsyncSessionLocal() as db:
            officer = await db.get(User, w.officer_id)
            t = await db.get(FollowUpTask, task_id)
            with pytest.raises(HTTPException) as exc:
                await followup_service.resolve_staff_task(db, t, officer, note="  ")
            assert exc.value.status_code == 422
            await followup_service.resolve_staff_task(
                db, t, officer, note="Korxona bilan telefonda gaplashdim"
            )
            await db.commit()

        tasks = await _tasks(w.candidacy_id)
        assert tasks[0].stopped_at is not None
        assert "telefonda" in tasks[0].stop_reason

        async with AsyncSessionLocal() as db:
            rows = await followup_service.staff_queue(db)
        assert all(r.candidacy_id != w.candidacy_id for r in rows), "yopilgan vazifa navbatda"
    finally:
        await _purge(tag)


def test_intervals_fall_back_on_broken_config(monkeypatch) -> None:
    """Buzuq sozlama BO'SH ro'yxatga tushmaydi — standartga qaytadi.

    Bo'sh ro'yxat jim nosozlik berardi: `_delay` indeks xatosi bilan
    yiqilardi yoki kuzatuv umuman yurmasdi va buni hech kim sezmasdi.
    """
    monkeypatch.setattr(settings, "FOLLOWUP_INTERVALS_DAYS", "")
    assert settings.followup_intervals == [2, 5, 7]
    monkeypatch.setattr(settings, "FOLLOWUP_INTERVALS_DAYS", "a,b")
    assert settings.followup_intervals == [2, 5, 7]
    monkeypatch.setattr(settings, "FOLLOWUP_INTERVALS_DAYS", "1, 3 ,10")
    assert settings.followup_intervals == [1, 3, 10]
