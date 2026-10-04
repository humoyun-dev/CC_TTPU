"""Xodimlar bilan ishlash — ro'yxat, ish yuklamasi, hisob boshqaruvi (0025).

    docker compose exec -T api python -m pytest -q tests/test_m47.py

Vakolatlar: ro'yxatni rahbar (`STAFF_TASK_ASSIGN`) va texnik admin
(`USER_ADMIN`) ko'radi; hisobni FAQAT texnik admin boshqaradi; ishni boshqa
xodimga o'tkazish FAQAT rahbarda (qaror R).
"""
from __future__ import annotations

import os
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://ttpu:ttpu_secret@db:5432/ttpu_placement")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-test-secret-test-secret-32")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test:token")
os.environ.setdefault("GEMINI_API_KEY", "test")
os.environ["ENVIRONMENT"] = "staging"

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402
import pytest  # noqa: E402
from sqlalchemy import select, text, update  # noqa: E402

from _helpers import program_id  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.models.enums import UserRole  # noqa: E402
from app.models.user import User  # noqa: E402


@pytest.fixture(autouse=True)
async def _dispose():
    yield
    from app.core import tokens
    from app.core.database import engine

    await engine.dispose()
    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None


def _client() -> httpx.AsyncClient:
    from main import app

    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test/api/v1"
    )


def _h(user: User) -> dict:
    from app.core.security import create_access_token

    tok = create_access_token(str(user.id), user.role.value, token_version=user.token_version)
    return {"Authorization": f"Bearer {tok}"}


async def _staff(tag: str, *roles: UserRole) -> list[User]:
    """Teglangan xodimlar — `m47-<n>-<tag>` login bilan."""
    async with AsyncSessionLocal() as db:
        users = [
            User(
                username=f"m47-{i}-{tag}", corporate_email=f"m47.{i}.{tag}@turin.uz",
                full_name=f"Sinov Xodim {i}", email_verified=True, role=role,
            )
            for i, role in enumerate(roles)
        ]
        db.add_all(users)
        await db.commit()
        for u in users:
            await db.refresh(u)
        return users


async def _purge(tag: str) -> None:
    async with AsyncSessionLocal() as db:
        u = "SELECT id FROM users WHERE username LIKE :p OR corporate_email LIKE :p"
        st = f"SELECT id FROM students WHERE user_id IN ({u})"
        for q in (
            f"DELETE FROM status_events WHERE entity_id IN (SELECT id FROM employment_requests WHERE student_id IN ({st}))",
            f"DELETE FROM employment_requests WHERE student_id IN ({st})",
            f"DELETE FROM student_documents WHERE student_id IN ({st})",
            f"DELETE FROM applications WHERE student_id IN ({st})",
            "DELETE FROM jobs WHERE title LIKE :p",
            "DELETE FROM companies WHERE name LIKE :p",
            f"DELETE FROM employment_surveys WHERE student_id IN ({st})",
            f"DELETE FROM students WHERE user_id IN ({u})",
            f"DELETE FROM notification_outbox WHERE recipient_user_id IN ({u})",
            "DELETE FROM users WHERE username LIKE :p OR corporate_email LIKE :p",
        ):
            await db.execute(text(q), {"p": f"%{tag}%"})
        await db.commit()


# ── Vakolatlar matritsasi ─────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_permission_matrix() -> None:
    tag = uuid.uuid4().hex[:8]
    officer, head, sup = await _staff(
        tag, UserRole.PLACEMENT_OFFICER, UserRole.DEPARTMENT_HEAD, UserRole.SUPER_ADMIN
    )
    body = {"username": f"m47-new-{tag}", "full_name": "Yangi Xodim", "role": "PLACEMENT_OFFICER"}
    try:
        async with _client() as c:
            assert (await c.get("/admin/staff", headers=_h(officer))).status_code == 403
            assert (await c.get(f"/admin/staff?q={tag}", headers=_h(head))).status_code == 200
            assert (await c.get(f"/admin/staff?q={tag}", headers=_h(sup))).status_code == 200
            # Rahbar ro'yxatni ko'radi, lekin hisob YARATMAYDI.
            assert (await c.post("/admin/staff", json=body, headers=_h(head))).status_code == 403
            assert (
                await c.patch(f"/admin/staff/{officer.id}", json={"full_name": "X"}, headers=_h(head))
            ).status_code == 403
            for action in ("reset-password", "reset-2fa", "logout"):
                r = await c.post(f"/admin/staff/{officer.id}/{action}", headers=_h(head))
                assert r.status_code == 403, action
            # Texnik admin yaratadi, lekin ishni TAQSIMLAMAYDI (qaror R).
            assert (await c.post("/admin/staff", json=body, headers=_h(sup))).status_code == 201
            r = await c.post(
                f"/admin/staff/{officer.id}/reassign", json={"to_user_id": str(head.id)},
                headers=_h(sup),
            )
            assert r.status_code == 403
    finally:
        await _purge(tag)


# ── Yaratish + parol o'rnatish havolasi ───────────────────────────────────

@pytest.mark.asyncio
async def test_create_returns_admin_setup_link_that_sets_password() -> None:
    from app.core.security import verify_password

    tag = uuid.uuid4().hex[:8]
    (sup,) = await _staff(tag, UserRole.SUPER_ADMIN)
    try:
        async with _client() as c:
            r = await c.post(
                "/admin/staff",
                json={
                    "username": f"M47-Ofis-{tag}", "full_name": "  Dilnoza Rahimova ",
                    "corporate_email": f"M47.Ofis.{tag}@turin.uz", "role": "DEPARTMENT_HEAD",
                },
                headers=_h(sup),
            )
            assert r.status_code == 201, r.text
            data = r.json()
            assert data["user"]["username"] == f"m47-ofis-{tag}"  # normallashtirilgan
            assert data["user"]["full_name"] == "Dilnoza Rahimova"
            assert data["user"]["corporate_email"] == f"m47.ofis.{tag}@turin.uz"
            assert data["user"]["role"] == "DEPARTMENT_HEAD"
            assert data["user"]["totp_enabled"] is False
            link = data["setup_link"]
            # ADMIN ilovasi (talaba portali emas) — `/admin/#/set-password`.
            assert "/admin/#/set-password?token=" in link
            token = parse_qs(urlsplit(link.replace("#/", "")).query)["token"][0]

            new_pw = uuid.uuid4().hex  # literal parol sir skanerini yiqitardi
            r = await c.post("/auth/set-password", json={"token": token, "new_password": new_pw})
            assert r.status_code == 200, r.text
            # Havola BIR MARTALIK.
            r = await c.post("/auth/set-password", json={"token": token, "new_password": uuid.uuid4().hex})
            assert r.status_code == 400

        async with AsyncSessionLocal() as db:
            u = (await db.execute(select(User).where(User.username == f"m47-ofis-{tag}"))).scalar_one()
            assert u.email_verified is True and u.is_active is True
            assert u.language.value == "UZ"
            assert verify_password(new_pw, u.password_hash)
            # Audit — havola/token jurnalga TUSHMAYDI.
            rows = (await db.execute(text(
                "SELECT action, meta::text FROM audit_log WHERE target_id = :t"
            ), {"t": str(u.id)})).all()
            assert any(a == "staff.create" for a, _ in rows)
            assert all(token not in m for _, m in rows)
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_duplicate_or_invalid_username_rejected() -> None:
    tag = uuid.uuid4().hex[:8]
    sup, officer = await _staff(tag, UserRole.SUPER_ADMIN, UserRole.PLACEMENT_OFFICER)
    try:
        async with _client() as c:
            dup = {"username": officer.username.upper(), "full_name": "Takror", "role": "PLACEMENT_OFFICER"}
            r = await c.post("/admin/staff", json=dup, headers=_h(sup))
            assert r.status_code == 409, r.text
            dup_mail = {
                "username": f"m47-boshqa-{tag}", "full_name": "Takror",
                "corporate_email": officer.corporate_email, "role": "PLACEMENT_OFFICER",
            }
            assert (await c.post("/admin/staff", json=dup_mail, headers=_h(sup))).status_code == 409
            bad = {"username": "ad min", "full_name": "X", "role": "PLACEMENT_OFFICER"}
            assert (await c.post("/admin/staff", json=bad, headers=_h(sup))).status_code == 422
            # Talaba bu yerda yaratilmaydi.
            stud = {"username": f"m47-st-{tag}", "full_name": "X", "role": "STUDENT"}
            assert (await c.post("/admin/staff", json=stud, headers=_h(sup))).status_code == 422
    finally:
        await _purge(tag)


# ── O'zini o'zgartirish va oxirgi texnik admin ────────────────────────────

@pytest.mark.asyncio
async def test_admin_cannot_deactivate_or_demote_self() -> None:
    tag = uuid.uuid4().hex[:8]
    (sup,) = await _staff(tag, UserRole.SUPER_ADMIN)
    try:
        async with _client() as c:
            r = await c.patch(f"/admin/staff/{sup.id}", json={"is_active": False}, headers=_h(sup))
            assert r.status_code == 409, r.text
            r = await c.patch(
                f"/admin/staff/{sup.id}", json={"role": "DEPARTMENT_HEAD"}, headers=_h(sup)
            )
            assert r.status_code == 409
            # Ismini o'zi tuzata oladi.
            r = await c.patch(f"/admin/staff/{sup.id}", json={"full_name": "Yangi Ism"}, headers=_h(sup))
            assert r.status_code == 200 and r.json()["full_name"] == "Yangi Ism"
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_last_active_super_admin_is_protected() -> None:
    """HTTP orqali bu holatga yetib bo'lmaydi (o'zini o'zgartirish taqiqlangan,
    `USER_ADMIN` faqat texnik adminda). Qo'riqchi matritsa kengaysa ham
    ishlashi kerak — shuning uchun servis darajasida, tranzaksiya ichida."""
    from fastapi import HTTPException

    from app.schemas.staff import StaffUpdateIn
    from app.services import staff_service

    tag = uuid.uuid4().hex[:8]
    async with AsyncSessionLocal() as db:
        target = User(username=f"m47-sa-{tag}", role=UserRole.SUPER_ADMIN, email_verified=True)
        actor = User(username=f"m47-ac-{tag}", role=UserRole.DEPARTMENT_HEAD, email_verified=True)
        db.add_all([target, actor])
        await db.flush()
        await db.execute(
            update(User)
            .where(User.role == UserRole.SUPER_ADMIN, User.id != target.id)
            .values(is_active=False)
        )
        for change in ({"is_active": False}, {"role": "PLACEMENT_OFFICER"}):
            with pytest.raises(HTTPException) as e:
                await staff_service.update(db, target, StaffUpdateIn(**change), actor=actor)
            assert e.value.status_code == 409, change
        await db.rollback()


# ── Sessiyalar ────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_role_change_and_deactivation_revoke_sessions() -> None:
    tag = uuid.uuid4().hex[:8]
    sup, officer, other = await _staff(
        tag, UserRole.SUPER_ADMIN, UserRole.PLACEMENT_OFFICER, UserRole.PLACEMENT_OFFICER
    )
    old = _h(officer)
    try:
        async with _client() as c:
            assert (await c.get("/auth/me", headers=old)).status_code == 200
            r = await c.patch(
                f"/admin/staff/{officer.id}", json={"role": "DEPARTMENT_HEAD"}, headers=_h(sup)
            )
            assert r.status_code == 200, r.text
            assert r.json()["role"] == "DEPARTMENT_HEAD"
            # Eski JWT eski rolni olib yuradi — darhol yaroqsiz.
            assert (await c.get("/auth/me", headers=old)).status_code == 401

            r = await c.patch(f"/admin/staff/{other.id}", json={"is_active": False}, headers=_h(sup))
            assert r.status_code == 200 and r.json()["is_active"] is False
            r = await c.post(f"/admin/staff/{sup.id}/logout", headers=_h(sup))
            assert r.status_code == 200
        async with AsyncSessionLocal() as db:
            tv = dict((await db.execute(
                select(User.id, User.token_version).where(User.id.in_([other.id, sup.id]))
            )).all())
            assert tv[other.id] == other.token_version + 1
            assert tv[sup.id] == sup.token_version + 1
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_reset_2fa_and_password_link() -> None:
    tag = uuid.uuid4().hex[:8]
    sup, officer = await _staff(tag, UserRole.SUPER_ADMIN, UserRole.PLACEMENT_OFFICER)
    async with AsyncSessionLocal() as db:
        await db.execute(
            update(User).where(User.id == officer.id).values(
                totp_secret="shifrlangan", totp_enabled_at=datetime.now(UTC),
                totp_last_step=123, recovery_codes=["xesh1", "xesh2"],
            )
        )
        await db.commit()
    try:
        async with _client() as c:
            r = await c.get(f"/admin/staff?q={tag}", headers=_h(sup))
            row = next(x for x in r.json() if x["id"] == str(officer.id))
            assert row["totp_enabled"] is True

            r = await c.post(f"/admin/staff/{officer.id}/reset-2fa", headers=_h(sup))
            assert r.status_code == 200, r.text
            assert r.json()["totp_enabled"] is False

            r = await c.post(f"/admin/staff/{officer.id}/reset-password", headers=_h(sup))
            assert r.status_code == 200
            assert "/admin/#/set-password?token=" in r.json()["setup_link"]
        async with AsyncSessionLocal() as db:
            u = (await db.execute(select(User).where(User.id == officer.id))).scalar_one()
            assert u.totp_secret is None and u.totp_enabled_at is None
            assert u.totp_last_step is None and u.recovery_codes == []
            assert u.token_version == officer.token_version + 1
    finally:
        await _purge(tag)


# ── Ish yuklamasi va ishni o'tkazish ──────────────────────────────────────

async def _world(tag: str):
    """Koordinator A ning ishi: 2 ochiq (1 muddati o'tgan), 1 qoralama,
    2 yopilgan (biri 30 kundan eski), 2 hujjat, 2 natija (biri eski)."""
    from app.models.application import Application
    from app.models.company import Company
    from app.models.document import StudentDocument
    from app.models.enums import (
        CandidacyStatus, DocStatus, DocType, EmploymentStatus, JobStatus,
        RequestStatus, RequestType, Visibility,
    )
    from app.models.job import Job
    from app.models.placement import EmploymentRequest
    from app.schemas.student import StudentOnboarding
    from app.services import student_service

    a, b, head, sup = await _staff(
        tag, UserRole.PLACEMENT_OFFICER, UserRole.PLACEMENT_OFFICER,
        UserRole.DEPARTMENT_HEAD, UserRole.SUPER_ADMIN,
    )
    now = datetime.now(UTC)
    async with AsyncSessionLocal() as db:
        su = User(corporate_email=f"m47.s.{tag}@turin.uz", email_verified=True)
        db.add(su)
        await db.flush()
        st = await student_service.onboard(db, su, StudentOnboarding(
            student_id_number=f"M47{tag}", first_name="Aziz", last_name="Karimov",
            program_id=await program_id(db), current_gpa=3.4, graduation_year=2027,
            employment_status=EmploymentStatus.SEEKING,
        ))

        def req(rtype, status, **kw):
            return EmploymentRequest(
                student_id=st.id, type=rtype, status=status, assigned_to=a.id,
                submitted_at=now - timedelta(days=50), **kw,
            )

        db.add_all([
            req(RequestType.JOB, RequestStatus.SUBMITTED, due_at=now - timedelta(days=1)),
            req(RequestType.INTERNSHIP, RequestStatus.IN_REVIEW, due_at=now + timedelta(days=3)),
            req(RequestType.TRAINEESHIP, RequestStatus.DRAFT, due_at=now - timedelta(days=5)),
            req(RequestType.JOB, RequestStatus.CLOSED, closure_reason="ish topdi",
                closed_at=now - timedelta(days=2)),
            req(RequestType.JOB, RequestStatus.CLOSED, closure_reason="eski",
                closed_at=now - timedelta(days=40)),
        ])
        for days in (1, 45):
            db.add(StudentDocument(
                student_id=st.id, doc_type=DocType.RESUME_CV, file_path=f"m47/{tag}/{days}",
                file_hash="0" * 64, status=DocStatus.NEEDS_REVIEW, verified_by=a.id,
                reviewed_at=now - timedelta(days=days),
            ))
        co = Company(name=f"M47 korxona {tag}", created_by=a.id)
        db.add(co)
        await db.flush()
        for days in (5, 60):
            job = Job(
                created_by=a.id, company_id=co.id, company_name=co.name,
                title=f"M47 vakansiya {days} {tag}", description="tavsif",
                target_program_id=await program_id(db),
                visibility=Visibility.PUBLIC, status=JobStatus.ACTIVE,
            )
            db.add(job)
            await db.flush()
            db.add(Application(
                job_id=job.id, student_id=st.id, candidacy_status=CandidacyStatus.REJECTED,
                status_reason="mos kelmadi", outcome_source="STAFF", outcome_recorded_by=a.id,
                outcome_recorded_at=now - timedelta(days=days),
            ))
        await db.commit()
    return a, b, head, sup


@pytest.mark.asyncio
async def test_workload_numbers_for_seeded_scenario() -> None:
    tag = uuid.uuid4().hex[:8]
    a, b, head, _ = await _world(tag)
    try:
        async with _client() as c:
            r = await c.get(f"/admin/staff?q={tag}", headers=_h(head))
            assert r.status_code == 200, r.text
            rows = {x["id"]: x for x in r.json()}
            assert rows[str(a.id)]["workload"] == {
                "open_assigned": 2, "overdue": 1, "closed_30d": 1,
                "documents_reviewed_30d": 1, "outcomes_30d": 1,
            }
            assert rows[str(b.id)]["workload"]["open_assigned"] == 0
            # Talaba bu ro'yxatda yo'q.
            assert all(x["role"] != "STUDENT" for x in r.json())
            # Filtrlar: rol va faollik.
            r = await c.get(f"/admin/staff?q={tag}&role=DEPARTMENT_HEAD", headers=_h(head))
            assert [x["id"] for x in r.json()] == [str(head.id)]
            r = await c.get(f"/admin/staff?q={tag}&active=false", headers=_h(head))
            assert r.json() == []
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_reassign_moves_only_open_requests() -> None:
    from app.models.enums import RequestStatus
    from app.models.placement import EmploymentRequest

    tag = uuid.uuid4().hex[:8]
    a, b, head, sup = await _world(tag)
    try:
        async with _client() as c:
            url = f"/admin/staff/{a.id}/reassign"
            # Arizani ko'ra olmaydigan xodimga — ish jimgina yo'qolardi.
            r = await c.post(url, json={"to_user_id": str(sup.id)}, headers=_h(head))
            assert r.status_code == 422, r.text
            r = await c.post(url, json={"to_user_id": str(a.id)}, headers=_h(head))
            assert r.status_code == 422
            r = await c.post(url, json={"to_user_id": str(uuid.uuid4())}, headers=_h(head))
            assert r.status_code == 404

            r = await c.post(url, json={"to_user_id": str(b.id)}, headers=_h(head))
            assert r.status_code == 200, r.text
            assert r.json() == {"moved": 2}
        async with AsyncSessionLocal() as db:
            rows = (await db.execute(
                select(EmploymentRequest.status, EmploymentRequest.assigned_to)
                .join(User, User.id == EmploymentRequest.assigned_to)
                .where(User.username.like(f"%{tag}%"))
            )).all()
            by_status: dict = {}
            for status, who in rows:
                by_status.setdefault(status, set()).add(who)
            assert by_status[RequestStatus.SUBMITTED] == {b.id}
            assert by_status[RequestStatus.IN_REVIEW] == {b.id}
            # Yopilgan va qoralama — tarix, o'tkazilmaydi.
            assert by_status[RequestStatus.CLOSED] == {a.id}
            assert by_status[RequestStatus.DRAFT] == {a.id}
            n = (await db.execute(text(
                "SELECT count(*) FROM audit_log WHERE action = 'staff.reassign' AND target_id = :t"
            ), {"t": str(a.id)})).scalar_one()
            assert n == 1
    finally:
        await _purge(tag)
