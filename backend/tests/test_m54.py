"""Biznes mantiq nuqsonlari — tashqi audit topilmalari (2026-10-05).

    docker compose exec -T api python -m pytest -q tests/test_m54.py

Har test bitta TASDIQLANGAN nuqsonni qulflaydi: ariza vaqtlari va yopilish
izlari, ro'yxatni qayta ulashish, joylashish manbai, yakunlangan nomzodlikning
suhbatlari, ketgan xodimning ishi va bitirgan talabaning bitiruv yili.
Dunyo — `test_m48` niki (m16 dunyosi + rahbar + yuborilgan ariza).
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

import httpx  # noqa: E402
import pytest  # noqa: E402
from fastapi import HTTPException  # noqa: E402
from sqlalchemy import select, text  # noqa: E402

from _helpers import verified  # noqa: E402
from app.core import academic  # noqa: E402
from app.core.academic import TZ  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.models.application import Application, Interview  # noqa: E402
from app.models.enums import (  # noqa: E402
    CandidacyStatus as CS,
    FollowUpStage,
    RequestStatus,
    RequestType,
    SurveySource,
    UserRole,
)
from app.models.placement import EmploymentRequest, FollowUpTask  # noqa: E402
from app.models.student import Student  # noqa: E402
from app.models.user import User  # noqa: E402
from app.schemas.request import RequestStaffReplyIn, RequestSubmitIn  # noqa: E402
from app.schemas.staff import StaffUpdateIn  # noqa: E402
from app.services import (  # noqa: E402
    candidacy_service,
    candidate_list_service,
    followup_service,
    request_service,
    staff_service,
)


@pytest.fixture(autouse=True)
async def _dispose():
    yield
    from app.core import tokens
    from app.core.database import engine

    await engine.dispose()
    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None


def _client():
    from main import app

    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1")


def _m48():
    from tests import test_m48

    return test_m48


async def _world(tag: str, **kw):
    return await _m48()._world(tag, **kw)


async def _purge(tag: str) -> None:
    await _m48()._purge(tag)


async def _cand(db, w) -> Application:
    return (await db.execute(select(Application).where(Application.job_id == w.job_id))).scalar_one()


async def _scalar(sql: str, **params):
    async with AsyncSessionLocal() as db:
        return (await db.execute(text(sql), params)).scalar_one()


# ── 1. Qayta yuborish birinchi yuborilish vaqtini saqlaydi ─────────────────

@pytest.mark.asyncio
async def test_resubmit_from_needs_info_keeps_first_submitted_at() -> None:
    """Hisobotlar arizani `submitted_at` bo'yicha davrga ajratadi va ko'rib
    chiqish vaqtini shundan o'lchaydi — qayta yuborish uni surmasligi kerak."""
    tag = uuid.uuid4().hex[:8]
    first = datetime.now(UTC) - timedelta(days=10)
    try:
        w = await _world(tag)
        async with AsyncSessionLocal() as db:
            req = await db.get(EmploymentRequest, w.request_id)
            req.status, req.submitted_at = RequestStatus.NEEDS_INFO, first
            student = await verified(db, await db.get(Student, w.student_id))
            user = await db.get(User, student.user_id)
            await request_service.submit(
                db, student, RequestSubmitIn(type=RequestType.JOB, interests="Backend, Python"),
                actor=user, source="web",
            )
            await db.commit()
        async with AsyncSessionLocal() as db:
            req = await db.get(EmploymentRequest, w.request_id)
            assert req.status is RequestStatus.SUBMITTED
            assert req.submitted_at == first
    finally:
        await _purge(tag)


# ── 2. Yopilgan arizani tahrirlash yopilish izini buzmaydi ─────────────────

@pytest.mark.asyncio
async def test_editing_closed_request_keeps_closed_at_and_history() -> None:
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        async with AsyncSessionLocal() as db:
            officer = await db.get(User, w.officer_id)
            req = await request_service.get_or_404(db, w.request_id)
            await request_service.close(db, req, reason="Ish topdi", actor=officer, source="web")
            await db.commit()
        closed_at = await _scalar("SELECT closed_at FROM employment_requests WHERE id = :i", i=w.request_id)

        async with AsyncSessionLocal() as db:
            officer = await db.get(User, w.officer_id)
            req = await request_service.get_or_404(db, w.request_id)
            # Sababni qayta yozish SHART EMAS — faqat javob yangilanadi.
            await request_service.staff_review(
                db, req, RequestStaffReplyIn(status=RequestStatus.CLOSED, staff_reply="Omad!"),
                actor=officer,
            )
            await db.commit()
        async with AsyncSessionLocal() as db:
            officer = await db.get(User, w.officer_id)
            req = await request_service.get_or_404(db, w.request_id)
            await request_service.staff_review(
                db, req,
                RequestStaffReplyIn(status=RequestStatus.CLOSED, closure_reason="Magistraturaga kirdi"),
                actor=officer,
            )
            await db.commit()

        async with AsyncSessionLocal() as db:
            req = await db.get(EmploymentRequest, w.request_id)
            assert req.status is RequestStatus.CLOSED
            assert req.closed_at == closed_at, "yopilish vaqti qayta yozildi"
            assert req.staff_reply == "Omad!"
            assert req.closure_reason == "Magistraturaga kirdi"
        n = await _scalar(
            "SELECT count(*) FROM status_events WHERE entity_id = :i AND new_status = 'CLOSED'",
            i=w.request_id,
        )
        assert n == 1, "CLOSED -> CLOSED hodisasi yozildi"
    finally:
        await _purge(tag)


# ── 7. Qayta ochilib yana yopilgan ariza — yangi xabar ─────────────────────

@pytest.mark.asyncio
async def test_second_closure_after_reopen_notifies_student_again() -> None:
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        async with AsyncSessionLocal() as db:
            officer = await db.get(User, w.officer_id)
            req = await request_service.get_or_404(db, w.request_id)
            await request_service.close(db, req, reason="Ish topdi", actor=officer, source="web")
            await request_service.staff_review(
                db, req, RequestStaffReplyIn(status=RequestStatus.IN_REVIEW), actor=officer
            )
            await request_service.close(db, req, reason="Yana ish topdi", actor=officer, source="web")
            await db.commit()
        n = await _scalar(
            "SELECT count(*) FROM notification_outbox WHERE template_key = 'notify.request_closed'"
            " AND recipient_user_id = (SELECT user_id FROM students WHERE id = :s)",
            s=w.student_id,
        )
        assert n == 2, f"{n} ta yopilish xabari"
    finally:
        await _purge(tag)


# ── 3. Ro'yxatni qayta ulashish ────────────────────────────────────────────

@pytest.mark.asyncio
async def test_reshare_stamps_new_members_with_their_own_time() -> None:
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag, shareable=True)
        async with AsyncSessionLocal() as db:
            officer = await db.get(User, w.officer_id)
            clist = await candidate_list_service.get_or_404(db, w.list_id)
            await candidate_list_service.share(db, officer, clist)
            await db.commit()
        first = datetime.now(UTC) - timedelta(days=3)
        async with AsyncSessionLocal() as db:
            await db.execute(
                text("UPDATE candidate_lists SET shared_at = :t WHERE id = :i"),
                {"t": first, "i": w.list_id},
            )
            await db.commit()
        second = await _m48()._second_member(w, tag)

        async with AsyncSessionLocal() as db:
            officer = await db.get(User, w.officer_id)
            clist = await candidate_list_service.get_or_404(db, w.list_id)
            res = await candidate_list_service.share(db, officer, clist)
            await db.commit()
        assert res["shared"] == 1

        assert await _scalar("SELECT shared_at FROM candidate_lists WHERE id = :i", i=w.list_id) == first
        cand_shared = await _scalar(
            "SELECT shared_at FROM applications WHERE student_id = :s AND job_id = :j",
            s=second, j=w.job_id,
        )
        # Ikkinchi a'zo BIRINCHI ulashish vaqtini olmaydi (u payt rozilik ham yo'q edi).
        assert cand_shared > first + timedelta(days=2)
        n = await _scalar(
            "SELECT count(*) FROM status_events WHERE entity_id = :i AND new_status = 'SHARED'",
            i=w.list_id,
        )
        assert n == 1, "SHARED -> SHARED ro'yxat hodisasi yozildi"
    finally:
        await _purge(tag)


# ── 4. Joylashish manbai — kim tasdiqlagani (qaror JZ) ─────────────────────

@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("source", "expected"),
    [("STUDENT", SurveySource.SURVEY), ("EMPLOYER", SurveySource.SURVEY), ("STAFF", SurveySource.PLACEMENT)],
)
async def test_started_snapshot_source_follows_outcome_source(source, expected) -> None:
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        async with AsyncSessionLocal() as db:
            officer = await db.get(User, w.officer_id)
            cand = await _cand(db, w)
            cand.candidacy_status = CS.OFFERED
            await candidacy_service.record_outcome(
                db, officer, cand, new_status=CS.STARTED, outcome_source=source,
                started_on=datetime.now(TZ).date() - timedelta(days=1),
                started_company_id=w.company_id, started_position="Dasturchi",
            )
            await db.commit()
            cid = cand.id
        got = await _scalar(
            "SELECT source FROM employment_surveys WHERE idempotency_key = :k", k=f"placement:{cid}"
        )
        assert got == expected.value
    finally:
        await _purge(tag)


# ── 5. Yakunlangan nomzodlikning suhbatlari bekor qilinadi ────────────────

@pytest.mark.asyncio
async def test_terminal_outcome_cancels_scheduled_interviews() -> None:
    tag = uuid.uuid4().hex[:8]
    now = datetime.now(UTC)
    try:
        w = await _world(tag)
        async with AsyncSessionLocal() as db:
            officer = await db.get(User, w.officer_id)
            cand = await _cand(db, w)
            db.add_all([
                Interview(application_id=cand.id, scheduled_at=now - timedelta(days=2),
                          format="ONLINE", status="DONE"),
                Interview(application_id=cand.id, scheduled_at=now + timedelta(days=2), format="ONLINE"),
            ])
            await db.flush()
            await candidacy_service.record_outcome(
                db, officer, cand, new_status=CS.REJECTED, reason="Tajriba yetmadi",
                reason_code="EXPERIENCE",
            )
            await db.commit()
            cid = cand.id
        async with AsyncSessionLocal() as db:
            statuses = (await db.execute(
                select(Interview.status).where(Interview.application_id == cid)
                .order_by(Interview.scheduled_at)
            )).scalars().all()
        assert statuses == ["DONE", "CANCELLED"]
    finally:
        await _purge(tag)


# ── 8. Sabab kodi bor, matn yo'q — 500 emas ───────────────────────────────

@pytest.mark.asyncio
async def test_terminal_outcome_without_free_text_is_not_500() -> None:
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        async with AsyncSessionLocal() as db:
            officer = await db.get(User, w.officer_id)
            cand = await _cand(db, w)
            # Na kod, na matn — tushunarli 422 (ilgari `ValueError` -> 500).
            with pytest.raises(HTTPException) as e:
                await candidacy_service.record_outcome(db, officer, cand, new_status=CS.CANCELLED)
            assert e.value.status_code == 422
            # Kod bor — kod sabab bo'ladi.
            await candidacy_service.record_outcome(
                db, officer, cand, new_status=CS.REJECTED, reason_code="SKILLS_GAP"
            )
            await db.commit()
            cid = cand.id
        assert await _scalar(
            "SELECT reason FROM status_events WHERE entity_id = :i AND new_status = 'REJECTED'", i=cid
        ) == "SKILLS_GAP"
    finally:
        await _purge(tag)


# ── 9. Orqaga o'tish yo'q ─────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_backward_moves_are_rejected_even_with_reason() -> None:
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        async with AsyncSessionLocal() as db:
            officer = await db.get(User, w.officer_id)
            cand = await _cand(db, w)
            # SHARED -> INTERNAL: keyin `request_consent` qayta taklif qilib
            # `invited_at` ni surardi (boshqa voronka kogortasi).
            with pytest.raises(HTTPException) as e:
                await candidacy_service.record_outcome(
                    db, officer, cand, new_status=CS.INTERNAL, reason="xato bosildi"
                )
            assert e.value.status_code in (409, 422)
            cand.candidacy_status = CS.OFFERED
            with pytest.raises(HTTPException) as e:
                await candidacy_service.record_outcome(
                    db, officer, cand, new_status=CS.INTERVIEW, reason="yana suhbat"
                )
            assert e.value.status_code in (409, 422)
            assert cand.candidacy_status is CS.OFFERED
            # Oldinga sakrash (sabab bilan) hamon mumkin.
            cand.candidacy_status = CS.SHARED
            await candidacy_service.record_outcome(
                db, officer, cand, new_status=CS.OFFERED, reason="korxona darhol taklif qildi"
            )
            assert cand.candidacy_status is CS.OFFERED
            await db.rollback()
    finally:
        await _purge(tag)


# ── 10. Rahbar yopilgan/qoralama arizani biriktira olmaydi ────────────────

@pytest.mark.asyncio
async def test_head_cannot_assign_closed_or_draft_request() -> None:
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        for status, extra in (
            ("CLOSED", ", closure_reason = 'ish topdi', closed_at = now()"),
            ("DRAFT", ", closure_reason = NULL, closed_at = NULL"),
        ):
            async with AsyncSessionLocal() as db:
                await db.execute(
                    text(f"UPDATE employment_requests SET status = :s{extra} WHERE id = :i"),
                    {"s": status, "i": w.request_id},
                )
                await db.commit()
            async with _client() as c:
                r = await c.post(
                    f"/admin/requests/{w.request_id}/assign",
                    json={"assigned_to": str(w.officer_id)}, headers=w.head_headers,
                )
            assert r.status_code == 409, (status, r.text)
        assert await _scalar(
            "SELECT assigned_to FROM employment_requests WHERE id = :i", i=w.request_id
        ) is None
        # Ochiq ariza — biriktiriladi (ilgari javob yig'ishda MissingGreenlet -> 500).
        async with AsyncSessionLocal() as db:
            await db.execute(
                text("UPDATE employment_requests SET status = 'SUBMITTED' WHERE id = :i"),
                {"i": w.request_id},
            )
            await db.commit()
        async with _client() as c:
            r = await c.post(
                f"/admin/requests/{w.request_id}/assign",
                json={"assigned_to": str(w.officer_id)}, headers=w.head_headers,
            )
        assert r.status_code == 200, r.text
        assert r.json()["assigned_to"] == str(w.officer_id)
    finally:
        await _purge(tag)


# ── 6. Ketgan xodimning ishi navbatga qaytadi ─────────────────────────────

async def _assigned_work(w) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID, uuid.UUID]:
    """Koordinatorga: ochiq ariza, yopilgan ariza, ochiq va to'xtatilgan vazifa."""
    now = datetime.now(UTC)
    async with AsyncSessionLocal() as db:
        req = await db.get(EmploymentRequest, w.request_id)
        req.assigned_to = w.officer_id
        closed = EmploymentRequest(
            student_id=w.student_id, type=RequestType.INTERNSHIP, status=RequestStatus.CLOSED,
            closure_reason="eski", closed_at=now, submitted_at=now, assigned_to=w.officer_id,
        )
        cand = await _cand(db, w)
        task = FollowUpTask(
            candidacy_id=cand.id, stage=FollowUpStage.CONTACT, flagged_for_staff=True,
            assigned_to=w.officer_id, due_at=now - timedelta(days=1), escalated_at=now,
            flag_reason="javob kelmadi",
        )
        stopped = FollowUpTask(
            candidacy_id=cand.id, stage=FollowUpStage.INTERVIEW, flagged_for_staff=True,
            assigned_to=w.officer_id, stopped_at=now, stop_reason="xodim yopdi",
        )
        db.add_all([closed, task, stopped])
        await db.commit()
        return req.id, closed.id, task.id, stopped.id


@pytest.mark.asyncio
@pytest.mark.parametrize("change", [{"is_active": False}, {"role": "SUPER_ADMIN"}])
async def test_losing_staff_returns_open_work_to_queue(change) -> None:
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        admin, _ = await _m48()._staff(tag, UserRole.SUPER_ADMIN, "adm")
        open_id, closed_id, task_id, stopped_id = await _assigned_work(w)
        async with AsyncSessionLocal() as db:
            target = await db.get(User, w.officer_id)
            await staff_service.update(
                db, target, StaffUpdateIn(**change), actor=await db.get(User, admin.id)
            )
            await db.commit()
        async with AsyncSessionLocal() as db:
            assert (await db.get(EmploymentRequest, open_id)).assigned_to is None
            # Yopilgan — tarix: mas'ul o'zgarmaydi (hisobot krediti).
            assert (await db.get(EmploymentRequest, closed_id)).assigned_to == w.officer_id
            task = await db.get(FollowUpTask, task_id)
            assert task.assigned_to is None
            # Egasiz kechikkan vazifa rahbarlarga qayta eskalatsiya qilinsin.
            assert task.escalated_at is None
            assert (await db.get(FollowUpTask, stopped_id)).assigned_to == w.officer_id
        assert await _scalar(
            "SELECT count(*) FROM audit_log WHERE action = 'staff.unassign' AND target_id = :t",
            t=str(w.officer_id),
        ) == 1
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_reassign_moves_open_followup_tasks_too() -> None:
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        b, _ = await _m48()._staff(tag, UserRole.PLACEMENT_OFFICER, "b")
        open_id, _, task_id, stopped_id = await _assigned_work(w)
        async with AsyncSessionLocal() as db:
            moved = await staff_service.reassign(
                db, await db.get(User, w.officer_id), b.id, actor=await db.get(User, w.head.id)
            )
            await db.commit()
        assert moved == 1  # arizalar soni (UI: "{n} ta ariza o'tkazildi")
        async with AsyncSessionLocal() as db:
            assert (await db.get(EmploymentRequest, open_id)).assigned_to == b.id
            assert (await db.get(FollowUpTask, task_id)).assigned_to == b.id
            assert (await db.get(FollowUpTask, stopped_id)).assigned_to == w.officer_id
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_inactive_owner_is_treated_as_no_owner() -> None:
    from app.workers import followup_tasks

    tag = uuid.uuid4().hex[:8]
    task_id = None
    try:
        w = await _world(tag)
        async with AsyncSessionLocal() as db:
            officer = await db.get(User, w.officer_id)
            officer.is_active = False
            cand = await _cand(db, w)
            task = FollowUpTask(
                candidacy_id=cand.id, stage=FollowUpStage.CONTACT, flagged_for_staff=True,
                assigned_to=officer.id, due_at=datetime.now(UTC) - timedelta(days=1),
                flag_reason="javob kelmadi",
            )
            fresh = FollowUpTask(candidacy_id=cand.id, stage=FollowUpStage.INTERVIEW)
            db.add_all([task, fresh])
            await db.commit()
            task_id, fresh_id = task.id, fresh.id

        # Yangi belgilangan vazifa faol bo'lmagan vakansiya egasiga tushmaydi.
        async with AsyncSessionLocal() as db:
            fresh = await db.get(FollowUpTask, fresh_id)
            await followup_service.flag_for_staff(db, fresh, reason="javob kelmadi")
            await db.commit()
            assert fresh.assigned_to is None

        await followup_tasks._escalate_overdue(datetime.now(UTC))
        async with AsyncSessionLocal() as db:
            to = set((await db.execute(
                text("SELECT recipient_user_id FROM notification_outbox WHERE dedup_key LIKE :d"),
                {"d": f"followup_overdue:{task_id}:%"},
            )).scalars())
        assert w.officer_id not in to
        assert w.head.id in to
    finally:
        if task_id is not None:
            async with AsyncSessionLocal() as db:
                await db.execute(
                    text("DELETE FROM notification_outbox WHERE dedup_key LIKE :d"),
                    {"d": f"followup_overdue:{task_id}:%"},
                )
                await db.commit()
        await _purge(tag)


# ── 11. Kurs "bitirgan" ga to'g'rilansa ───────────────────────────────────

@pytest.mark.asyncio
async def test_course_corrected_to_graduated_drops_future_graduation_year() -> None:
    from app.services.registration_service import _apply_course

    st = Student()
    _apply_course(st, "1")
    assert st.graduation_year == academic.academic_year() + academic.PROGRAM_YEARS
    _apply_course(st, "GRADUATED")
    assert st.graduation_year is None
    # Haqiqiy (o'tgan) bitiruv yili o'chirilmaydi.
    st.graduation_year = 2020
    _apply_course(st, "GRADUATED")
    assert st.graduation_year == 2020
