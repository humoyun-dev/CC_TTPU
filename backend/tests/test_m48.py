"""Rahbar tasdig'i (migratsiya 0025) — ariza yopish va ro'yxatni taqdim etish.

    docker compose exec -T api python -m pytest -q tests/test_m48.py

Koordinatorning yuqori ta'sirli amali (`APPROVALS_REQUIRED`) darhol
bajarilmaydi: `PENDING` so'rov bo'lib turadi va bo'lim rahbari tasdiqlagan
paytda AYNAN muzlatilgan ko'rinishda, so'rovchi nomidan bajariladi.

`conftest` eski testlar uchun sozlamani o'chiradi — bu yerda har test o'zi
yoqadi (`_on`).
"""
from __future__ import annotations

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

import pytest  # noqa: E402
from sqlalchemy import select, text  # noqa: E402

from _helpers import program_id  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.core.security import create_access_token  # noqa: E402
from app.models.application import Application  # noqa: E402
from app.models.approval import Approval  # noqa: E402
from app.models.enums import (  # noqa: E402
    CandidacyStatus,
    EmploymentStatus,
    ListStatus,
    RequestStatus,
    RequestType,
    UserRole,
)
from app.models.event import NotificationOutbox, StatusEvent  # noqa: E402
from app.models.placement import CandidateList, CandidateListMember, EmploymentRequest  # noqa: E402
from app.models.user import User  # noqa: E402
from app.schemas.student import StudentOnboarding  # noqa: E402
from app.services import consent_service, student_service  # noqa: E402


@pytest.fixture(autouse=True)
async def _dispose():
    yield
    from app.core import tokens
    from app.core.database import engine

    await engine.dispose()
    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None


def _m16():
    """`test_m16` dunyosi: officer + rozilik bergan talaba + korxona + ro'yxat."""
    from tests import test_m16

    return test_m16


def _on(monkeypatch) -> None:
    monkeypatch.setattr(settings, "APPROVALS_REQUIRED", "REQUEST_CLOSURE,LIST_SHARE")


def _auth(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(str(user.id), user.role.value)}"}


async def _staff(tag: str, role: UserRole, name: str) -> tuple[User, dict[str, str]]:
    async with AsyncSessionLocal() as db:
        u = User(
            corporate_email=f"m48.{name}.{tag}@turin.uz", email_verified=True,
            role=role, full_name=f"M48 {name}",
        )
        db.add(u)
        await db.commit()
        return u, _auth(u)


async def _world(tag: str, *, shareable: bool = False):
    """m16 dunyosi + bo'lim rahbari + talabaning yuborilgan arizasi.

    `shareable=True` — ro'yxat hali taqdim etilmagan (READY), nomzod esa
    rozilik bergan (CONSENTED): ya'ni `share` ishlashi kerak.
    """
    w = await _m16()._world(tag)
    w.head, w.head_headers = await _staff(tag, UserRole.DEPARTMENT_HEAD, "h")
    async with AsyncSessionLocal() as db:
        st = (await db.execute(text("SELECT user_id FROM students WHERE id = :i"), {"i": w.student_id})).scalar_one()
        req = EmploymentRequest(
            student_id=w.student_id, type=RequestType.JOB, status=RequestStatus.SUBMITTED,
            created_by=st, submitted_at=datetime.now(UTC), interests="Backend",
        )
        db.add(req)
        if shareable:
            clist = await db.get(CandidateList, w.list_id)
            clist.status, clist.shared_at = ListStatus.READY, None
            cand = (await db.execute(select(Application).where(Application.job_id == w.job_id))).scalar_one()
            cand.candidacy_status, cand.shared_at = CandidacyStatus.CONSENTED, None
        await db.commit()
        w.request_id = req.id
    return w


async def _second_member(w, tag: str) -> uuid.UUID:
    """Ro'yxatga rozilik bergan IKKINCHI talaba."""
    async with AsyncSessionLocal() as db:
        su = User(corporate_email=f"m48.s2.{tag}@turin.uz", email_verified=True)
        db.add(su)
        await db.flush()
        student = await student_service.onboard(
            db, su,
            StudentOnboarding(
                student_id_number=f"M48B{tag}", first_name="Bobur", last_name="Karimov",
                program_id=await program_id(db), current_gpa=3.4, graduation_year=2027,
                employment_status=EmploymentStatus.SEEKING,
            ),
        )
        cand = Application(job_id=w.job_id, student_id=student.id, candidacy_status=CandidacyStatus.CONSENTED)
        db.add(cand)
        await db.flush()
        db.add(CandidateListMember(
            candidate_list_id=w.list_id, student_id=student.id, candidacy_id=cand.id, added_by=w.officer_id,
        ))
        await consent_service.grant(db, student.id, company_id=w.company_id, job_id=w.job_id, channel="web")
        await db.commit()
        return student.id


async def _revoke(student_id) -> None:
    async with AsyncSessionLocal() as db:
        await db.execute(
            text("UPDATE consent_records SET revoked_at = now() WHERE student_id = :s"), {"s": student_id}
        )
        await db.commit()


async def _purge(tag: str) -> None:
    async with AsyncSessionLocal() as db:
        users = "SELECT id FROM users WHERE corporate_email LIKE :u"
        students = "SELECT id FROM students WHERE student_id_number LIKE :s"
        for stmt in (
            # Rahbarlarga ketgan xabarlar (seed rahbarlari ham oladi) — kalit bo'yicha.
            "DELETE FROM notification_outbox WHERE dedup_key LIKE 'approval:%' AND split_part(dedup_key, ':', 2)"
            f" IN (SELECT id::text FROM approvals WHERE requested_by IN ({users}))",
            f"DELETE FROM approvals WHERE requested_by IN ({users})",
            "DELETE FROM status_events WHERE entity_id IN"
            f" (SELECT id FROM employment_requests WHERE student_id IN ({students}))",
            "DELETE FROM status_events WHERE entity_id IN"
            " (SELECT id FROM candidate_lists WHERE title LIKE :p)",
            f"DELETE FROM employment_requests WHERE student_id IN ({students})",
        ):
            await db.execute(text(stmt), {"u": f"%{tag}@turin.uz", "s": f"%{tag}", "p": f"%{tag}"})
        await db.commit()
    await _m16()._purge(tag)


async def _approval(approval_id) -> Approval:
    async with AsyncSessionLocal() as db:
        return await db.get(Approval, uuid.UUID(str(approval_id)))


async def _outbox(user_id, template: str) -> list[NotificationOutbox]:
    async with AsyncSessionLocal() as db:
        return list((await db.execute(
            select(NotificationOutbox).where(
                NotificationOutbox.recipient_user_id == user_id,
                NotificationOutbox.template_key == template,
            )
        )).scalars())


def _close(reason: str = "Talaba boshqa joyda ishga kirdi") -> dict:
    return {"status": "CLOSED", "closure_reason": reason, "staff_reply": "Omad tilaymiz!"}


# ── Sozlama o'chiq: avvalgidek darhol ─────────────────────────────────────

@pytest.mark.asyncio
async def test_setting_off_acts_directly() -> None:
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag, shareable=True)
        async with _m16()._client() as c:
            r = await c.post(f"/admin/requests/{w.request_id}/review", headers=w.headers, json=_close())
            assert r.status_code == 200, r.text
            assert r.json()["status"] == "CLOSED"
            assert r.json()["pending_approval"] is None
            r = await c.post(f"/lists/{w.list_id}/share", headers=w.headers)
            assert r.status_code == 200, r.text
            assert r.json() == {"shared": 1, "blocked": []}, "javob shakli o'zgardi"
    finally:
        await _purge(tag)


# ── Ariza yopish: so'rov -> rahbar tasdig'i -> muzlatilgan sabab bilan yopiladi ──

@pytest.mark.asyncio
async def test_closure_waits_for_head_and_runs_frozen_payload(monkeypatch) -> None:
    _on(monkeypatch)
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        async with _m16()._client() as c:
            r = await c.post(f"/admin/requests/{w.request_id}/review", headers=w.headers, json=_close())
            assert r.status_code == 200, r.text
            body = r.json()
            assert body["status"] == "SUBMITTED", "tasdiqsiz yopilib qoldi"
            pa = body["pending_approval"]
            assert pa and pa["kind"] == "REQUEST_CLOSURE" and pa["status"] == "PENDING"

            # Takroriy urinish — o'sha so'rov, yangisi emas.
            r = await c.post(
                f"/admin/requests/{w.request_id}/review", headers=w.headers, json=_close("Boshqa sabab")
            )
            assert r.json()["pending_approval"]["id"] == pa["id"]
            # Navbatda ham ko'rinadi (koordinator tugmani o'chiradi).
            r = await c.get("/admin/requests", headers=w.headers, params={"limit": 200})
            row = next(x for x in r.json() if x["id"] == str(w.request_id))
            assert row["pending_approval"]["id"] == pa["id"]

            # Rahbar navbatida — qaror uchun yetarli kontekst bilan.
            r = await c.get("/admin/approvals", headers=w.head_headers, params={"status": "PENDING"})
            assert r.status_code == 200, r.text
            item = next(x for x in r.json() if x["id"] == pa["id"])
            assert item["payload"]["reason"] == "Talaba boshqa joyda ishga kirdi"
            assert item["payload"]["staff_reply"] == "Omad tilaymiz!"
            assert item["requester_name"]
            assert item["target"]["student_name"] == "Sevinch Aliyeva"
            assert item["target"]["student_id_number"] == f"M16{tag}"
            assert item["target"]["request_type"] == "JOB"
            assert item["target"]["request_status"] == "SUBMITTED"
            r = await c.get("/admin/approvals/summary", headers=w.head_headers)
            assert r.json()["pending"] >= 1
            r = await c.get("/admin/approvals/summary", headers=w.headers)
            assert r.json() == {"pending": 1}

            assert await _outbox(w.head.id, "notify.approval_requested"), "rahbarga xabar ketmadi"

            r = await c.post(f"/admin/approvals/{pa['id']}/approve", headers=w.head_headers, json={})
            assert r.status_code == 200, r.text
            assert r.json()["status"] == "APPROVED"
            r = await c.get(f"/admin/requests/{w.request_id}", headers=w.headers)
            assert r.json()["status"] == "CLOSED"
            assert r.json()["closure_reason"] == "Talaba boshqa joyda ishga kirdi"
            assert r.json()["staff_reply"] == "Omad tilaymiz!"
            assert r.json()["pending_approval"] is None

        a = await _approval(pa["id"])
        assert a.decided_by == w.head.id and a.decided_at is not None
        async with AsyncSessionLocal() as db:
            ev = (await db.execute(select(StatusEvent).where(
                StatusEvent.entity_id == w.request_id, StatusEvent.new_status == "CLOSED"
            ))).scalar_one()
        assert ev.actor_id == w.officer_id, "yopish so'rovchi nomidan bajarilmadi"
        out = await _outbox(w.officer_id, "notify.approval_approved")
        assert out and out[0].channel.value == "PLATFORM"
    finally:
        await _purge(tag)


# ── Ro'yxatni taqdim etish ───────────────────────────────────────────────

@pytest.mark.asyncio
async def test_share_waits_for_head(monkeypatch) -> None:
    _on(monkeypatch)
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag, shareable=True)
        async with _m16()._client() as c:
            r = await c.post(f"/lists/{w.list_id}/share", headers=w.headers)
            assert r.status_code == 200, r.text
            assert r.json()["shared"] == 0 and r.json()["blocked"] == []
            pa = r.json()["pending_approval"]
            assert pa and pa["kind"] == "LIST_SHARE"
            r = await c.get(f"/lists/{w.list_id}", headers=w.headers)
            assert r.json()["status"] == "READY"
            assert r.json()["pending_approval"]["id"] == pa["id"]

            r = await c.get("/admin/approvals", headers=w.head_headers, params={"kind": "LIST_SHARE"})
            item = next(x for x in r.json() if x["id"] == pa["id"])
            assert item["target"]["title"] == f"M16 ro'yxat {tag}"
            assert item["target"]["company_name"] == f"M16 Korxona {tag}"
            assert item["target"]["job_title"] == f"M16 muhandis {tag}"
            assert item["target"]["member_count"] == 1
            assert item["target"]["consented_count"] == 1

            r = await c.post(f"/admin/approvals/{pa['id']}/approve", headers=w.head_headers, json={"note": "Mayli"})
            assert r.status_code == 200, r.text
            assert r.json()["payload"]["result"]["shared"] == 1
            r = await c.get(f"/lists/{w.list_id}", headers=w.headers)
            assert r.json()["status"] == "SHARED" and r.json()["pending_approval"] is None
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_revoked_consent_meanwhile_is_blocked_on_approval(monkeypatch) -> None:
    """Rozilik rahbar qaroridan OLDIN bekor qilinsa — o'sha a'zo taqdim
    etilmaydi (mavjud qoida), qolgani taqdim etiladi va qaror yoziladi."""
    _on(monkeypatch)
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag, shareable=True)
        second = await _second_member(w, tag)
        async with _m16()._client() as c:
            r = await c.post(f"/lists/{w.list_id}/share", headers=w.headers)
            pa = r.json()["pending_approval"]
            await _revoke(second)
            r = await c.post(f"/admin/approvals/{pa['id']}/approve", headers=w.head_headers, json={})
            assert r.status_code == 200, r.text
            assert r.json()["payload"]["result"] == {"shared": 1, "blocked": [str(second)]}
        assert (await _approval(pa["id"])).status == "APPROVED"
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_failing_action_leaves_approval_pending(monkeypatch) -> None:
    """Amal xato bersa (hech kimda rozilik qolmadi -> 409) — butun tranzaksiya
    bekor, so'rov PENDING qoladi: "tasdiqlandi, lekin bajarilmadi" holati yo'q."""
    _on(monkeypatch)
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag, shareable=True)
        async with _m16()._client() as c:
            r = await c.post(f"/lists/{w.list_id}/share", headers=w.headers)
            pa = r.json()["pending_approval"]
            await _revoke(w.student_id)
            r = await c.post(f"/admin/approvals/{pa['id']}/approve", headers=w.head_headers, json={})
            assert r.status_code == 409, r.text
        a = await _approval(pa["id"])
        assert a.status == "PENDING" and a.decided_at is None and a.decided_by is None
        assert not await _outbox(w.officer_id, "notify.approval_approved")
    finally:
        await _purge(tag)


# ── Rad etish, bekor qilish, ruxsatlar ───────────────────────────────────

@pytest.mark.asyncio
async def test_reject_needs_note_and_keeps_target(monkeypatch) -> None:
    _on(monkeypatch)
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        async with _m16()._client() as c:
            r = await c.post(f"/admin/requests/{w.request_id}/review", headers=w.headers, json=_close())
            aid = r.json()["pending_approval"]["id"]
            for bad in ({}, {"note": "   "}):
                r = await c.post(f"/admin/approvals/{aid}/reject", headers=w.head_headers, json=bad)
                assert r.status_code == 422, (bad, r.text)
            r = await c.post(
                f"/admin/approvals/{aid}/reject", headers=w.head_headers,
                json={"note": "Avval talaba bilan gaplashing"},
            )
            assert r.status_code == 200, r.text
            assert r.json()["status"] == "REJECTED"
            assert r.json()["decision_note"] == "Avval talaba bilan gaplashing"
            r = await c.get(f"/admin/requests/{w.request_id}", headers=w.headers)
            assert r.json()["status"] == "SUBMITTED" and r.json()["pending_approval"] is None
            # Qaror qabul qilingan — qayta qaror 409.
            r = await c.post(f"/admin/approvals/{aid}/approve", headers=w.head_headers, json={})
            assert r.status_code == 409, r.text
        out = await _outbox(w.officer_id, "notify.approval_rejected")
        assert out and out[0].payload["note"] == "Avval talaba bilan gaplashing"
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_officer_cannot_decide(monkeypatch) -> None:
    _on(monkeypatch)
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        async with _m16()._client() as c:
            r = await c.post(f"/admin/requests/{w.request_id}/review", headers=w.headers, json=_close())
            aid = r.json()["pending_approval"]["id"]
            r = await c.post(f"/admin/approvals/{aid}/approve", headers=w.headers, json={})
            assert r.status_code == 403, r.text
            r = await c.post(f"/admin/approvals/{aid}/reject", headers=w.headers, json={"note": "o'zim"})
            assert r.status_code == 403, r.text
        assert (await _approval(aid)).status == "PENDING"
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_cancel_by_requester_only_and_scoped_listing(monkeypatch) -> None:
    _on(monkeypatch)
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        other, other_headers = await _staff(tag, UserRole.PLACEMENT_OFFICER, "o2")
        async with _m16()._client() as c:
            r = await c.post(f"/admin/requests/{w.request_id}/review", headers=w.headers, json=_close())
            aid = r.json()["pending_approval"]["id"]
            # Boshqa koordinator so'rovni ko'rmaydi va qaytarib ololmaydi.
            r = await c.get("/admin/approvals", headers=other_headers)
            assert r.status_code == 200 and all(x["id"] != aid for x in r.json())
            r = await c.post(f"/admin/approvals/{aid}/cancel", headers=other_headers)
            assert r.status_code == 403, r.text
            r = await c.post(f"/admin/approvals/{aid}/cancel", headers=w.head_headers)
            assert r.status_code == 403, r.text
            r = await c.post(f"/admin/approvals/{aid}/cancel", headers=w.headers)
            assert r.status_code == 200, r.text
            assert r.json()["status"] == "CANCELLED"
            # Endi yangi urinish YANGI so'rov ochadi.
            r = await c.post(f"/admin/requests/{w.request_id}/review", headers=w.headers, json=_close())
            assert r.json()["pending_approval"]["id"] != aid
            r = await c.get("/admin/approvals", headers=w.headers, params={"status": "CANCELLED"})
            assert [x["id"] for x in r.json()] == [aid]
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_non_staff_closures_skip_the_gate(monkeypatch) -> None:
    """Talabaning o'zi yoki tizim yopishi (`request_service.close` to'g'ridan-
    to'g'ri) rahbar tasdig'iga tushmaydi — darvoza faqat xodim endpointida."""
    from app.services import request_service

    _on(monkeypatch)
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        async with AsyncSessionLocal() as db:
            req = await request_service.get_or_404(db, w.request_id)
            student_user = await db.get(User, req.created_by)
            await request_service.close(db, req, reason="Talaba o'zi qaytarib oldi", actor=student_user, source="bot")
            await db.commit()
        async with AsyncSessionLocal() as db:
            assert (await db.get(EmploymentRequest, w.request_id)).status is RequestStatus.CLOSED
            n = (await db.execute(text("SELECT count(*) FROM approvals WHERE target_id = :t"), {"t": w.request_id})).scalar_one()
        assert n == 0
    finally:
        await _purge(tag)
