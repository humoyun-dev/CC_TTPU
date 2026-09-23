"""Bosqich 6 — korxona havolasi (reja §10).

    docker compose run --rm api pytest -q tests/test_m16.py

Reja §10 qabul mezoni: "expired/revoked link, boshqa ro'yxat hujjati,
roziligi bekor qilingan nomzod va tasdiqlanmagan faylga kirish bloklanadi".

Havola — PAROLSIZ kirish kaliti, lekin TEKSHIRUVSIZ emas. Har amal to'rt
narsani qaytadan tekshiradi: havola, a'zolik, taqdim etish holati va JORIY
rozilik. Shu testlar har bir tekshiruvni alohida qulflaydi.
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
from sqlalchemy import select, text  # noqa: E402

from _helpers import program_id  # noqa: E402
from app.core import tokens  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.core.security import create_access_token  # noqa: E402
from app.models.application import Application  # noqa: E402
from app.models.company import Company, EmployerAccessLink  # noqa: E402
from app.models.document import StudentDocument  # noqa: E402
from app.models.enums import (  # noqa: E402
    CandidacyStatus,
    DocStatus,
    DocType,
    EmploymentStatus,
    ListStatus,
    UserRole,
)
from app.models.job import Job  # noqa: E402
from app.models.placement import CandidateList, CandidateListMember  # noqa: E402
from app.models.student import Student, StudentSkill  # noqa: E402
from app.models.user import User  # noqa: E402
from app.schemas.student import StudentOnboarding  # noqa: E402
from app.services import consent_service, student_service  # noqa: E402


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


async def _world(tag: str, *, doc_verified: bool = True, doc_consented: bool = True) -> W:
    """Taqdim etilgan ro'yxat + rozilik bergan nomzod + hujjat."""
    w = W()
    w.tag = tag
    async with AsyncSessionLocal() as db:
        officer = User(
            corporate_email=f"m16.o.{tag}@turin.uz", email_verified=True,
            role=UserRole.PLACEMENT_OFFICER,
        )
        su = User(corporate_email=f"m16.s.{tag}@turin.uz", email_verified=True)
        db.add_all([officer, su])
        await db.flush()
        pid = await program_id(db)
        student = await student_service.onboard(
            db, su,
            StudentOnboarding(
                student_id_number=f"M16{tag}", first_name="Sevinch", last_name="Aliyeva",
                program_id=pid, current_gpa=3.6, graduation_year=2027,
                employment_status=EmploymentStatus.SEEKING,
            ),
        )
        db.add(
            StudentSkill(
                student_id=student.id, skill_name="Python",
                proficiency_level="ADVANCED", is_verified=True,
            )
        )
        company = Company(name=f"M16 Korxona {tag}", created_by=officer.id)
        db.add(company)
        await db.flush()
        job = Job(
            created_by=officer.id, company_id=company.id, company_name=company.name,
            title=f"M16 muhandis {tag}", target_program_id=pid, description="tavsif",
        )
        db.add(job)
        await db.flush()
        cand = Application(
            job_id=job.id, student_id=student.id,
            candidacy_status=CandidacyStatus.SHARED, shared_at=datetime.now(UTC),
        )
        db.add(cand)
        await db.flush()

        doc = StudentDocument(
            student_id=student.id, doc_type=DocType.RESUME_CV,
            file_path=f"stu/{tag}/cv.pdf", file_hash="0" * 64,
            content_type="application/pdf",
            status=DocStatus.AI_VERIFIED if doc_verified else DocStatus.NEEDS_REVIEW,
            verified_by=officer.id if doc_verified else None,
        )
        db.add(doc)
        await db.flush()

        clist = CandidateList(
            company_id=company.id, job_id=job.id, title=f"M16 ro'yxat {tag}",
            status=ListStatus.SHARED, shared_at=datetime.now(UTC),
            owner_id=officer.id, created_by=officer.id,
        )
        db.add(clist)
        await db.flush()
        db.add(
            CandidateListMember(
                candidate_list_id=clist.id, student_id=student.id,
                candidacy_id=cand.id, added_by=officer.id,
            )
        )
        await consent_service.grant(
            db, student.id, company_id=company.id, job_id=job.id, channel="web",
            allowed_document_ids=[str(doc.id)] if doc_consented else [],
        )
        await db.commit()

        w.officer_id = officer.id
        w.student_id = student.id
        w.company_id = company.id
        w.job_id = job.id
        w.list_id = clist.id
        w.doc_id = doc.id
        w.headers = {
            "Authorization": f"Bearer {create_access_token(str(officer.id), officer.role.value)}"
        }
    return w


async def _purge(tag: str) -> None:
    async with AsyncSessionLocal() as db:
        for stmt in (
            "DELETE FROM employer_access_logs WHERE access_link_id IN"
            " (SELECT id FROM employer_access_links WHERE candidate_list_id IN"
            "  (SELECT id FROM candidate_lists WHERE title LIKE :p))",
            "DELETE FROM employer_access_links WHERE candidate_list_id IN"
            " (SELECT id FROM candidate_lists WHERE title LIKE :p)",
            "DELETE FROM notification_outbox WHERE recipient_user_id IN"
            " (SELECT id FROM users WHERE corporate_email LIKE :u)",
            "DELETE FROM candidate_list_members WHERE candidate_list_id IN"
            " (SELECT id FROM candidate_lists WHERE title LIKE :p)",
            "DELETE FROM candidate_lists WHERE title LIKE :p",
            "DELETE FROM consent_records WHERE student_id IN"
            " (SELECT id FROM students WHERE student_id_number LIKE :s)",
            "DELETE FROM student_documents WHERE student_id IN"
            " (SELECT id FROM students WHERE student_id_number LIKE :s)",
            "DELETE FROM status_events WHERE entity_id IN"
            " (SELECT id FROM applications WHERE job_id IN"
            "  (SELECT id FROM jobs WHERE title LIKE :j))",
            # `followup_tasks` -> `applications` bog'lami RESTRICT (reja §5):
            # kuzatuv tarixi nomzodlik bilan birga o'chib ketmasligi kerak.
            # Shuning uchun a'zolar nomzodlikdan OLDIN o'chiriladi.
            "DELETE FROM followup_tasks WHERE candidacy_id IN"
            " (SELECT id FROM applications WHERE job_id IN"
            "  (SELECT id FROM jobs WHERE title LIKE :j))",
            "DELETE FROM applications WHERE job_id IN"
            " (SELECT id FROM jobs WHERE title LIKE :j)",
            "DELETE FROM jobs WHERE title LIKE :j",
            "DELETE FROM student_skills WHERE student_id IN"
            " (SELECT id FROM students WHERE student_id_number LIKE :s)",
            "DELETE FROM employment_surveys WHERE student_id IN"
            " (SELECT id FROM students WHERE student_id_number LIKE :s)",
            "DELETE FROM students WHERE student_id_number LIKE :s",
            "DELETE FROM audit_log WHERE actor_email LIKE :u",
            "DELETE FROM notification_outbox WHERE recipient_user_id IN (SELECT id FROM users WHERE corporate_email LIKE :u)",
            "DELETE FROM users WHERE corporate_email LIKE :u",
            "DELETE FROM companies WHERE name LIKE :c",
        ):
            await db.execute(
                text(stmt),
                {
                    "p": f"%{tag}", "j": f"%{tag}", "s": f"%{tag}",
                    "u": f"%{tag}@turin.uz", "c": f"%{tag}",
                },
            )
        await db.commit()


def _client():
    from main import app

    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1"
    )


async def _issue(c, w) -> str:
    r = await c.post(f"/lists/{w.list_id}/links", headers=w.headers, json={})
    assert r.status_code == 201, r.text
    return r.json()["token"]


async def _logs(link_id) -> list[tuple[str, str]]:
    async with AsyncSessionLocal() as db:
        rows = (
            await db.execute(
                text(
                    "SELECT action::text, outcome FROM employer_access_logs"
                    " WHERE access_link_id = :i ORDER BY created_at"
                ),
                {"i": str(link_id)},
            )
        ).all()
    return [(r[0], r[1]) for r in rows]


# ── Token saqlanishi ───────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_raw_token_is_never_stored() -> None:
    """Bazada va auditda XOM TOKEN bo'lmasligi kerak (reja §10)."""
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        async with _client() as c:
            token = await _issue(c, w)
        assert len(token) >= 40, "token entropiyasi past"

        async with AsyncSessionLocal() as db:
            link = (
                await db.execute(
                    select(EmployerAccessLink).where(
                        EmployerAccessLink.candidate_list_id == w.list_id
                    )
                )
            ).scalar_one()
            assert link.token_hash != token
            assert len(link.token_hash) == 64, "SHA-256 xesh emas"
            assert link.token_prefix == token[:12]
            # Auditda ham xom token YO'Q
            rows = (
                await db.execute(
                    text("SELECT meta::text FROM audit_log WHERE action LIKE 'employer_link%'")
                )
            ).all()
        blob = " ".join(r[0] or "" for r in rows)
        assert token not in blob, "xom token auditga yozildi"

        # Xodim ro'yxati javobida ham xom token BO'LMASLIGI kerak: `LinkOut`
        # da faqat `token_prefix` bor. Tekshiruv ANIQ — "token" so'zini
        # qidirish `token_prefix` kalitiga ham mos kelib soxta ijobiy berardi.
        async with _client() as c:
            rows2 = (await c.get(f"/lists/{w.list_id}/links", headers=w.headers)).json()
        assert rows2, "havola ro'yxati bo'sh"
        assert "token" not in rows2[0], "javobda `token` maydoni paydo bo'ldi"
        assert rows2[0]["token_prefix"] == token[:12]
        assert token not in str(rows2), "xom token javobga sizdi"
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_link_only_for_shared_list() -> None:
    """Taqdim etilmagan ro'yxat uchun havola berilmaydi."""
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        async with AsyncSessionLocal() as db:
            clist = await db.get(CandidateList, w.list_id)
            clist.status = ListStatus.DRAFT
            await db.commit()
        async with _client() as c:
            r = await c.post(f"/lists/{w.list_id}/links", headers=w.headers, json={})
            assert r.status_code == 409, r.text
            assert "taqdim etilgan" in r.json()["detail"].lower()
    finally:
        await _purge(tag)


# ── Qabul mezoni 1-2: muddati o'tgan / bekor qilingan havola ──────────────

@pytest.mark.asyncio
async def test_expired_link_is_blocked_and_logged() -> None:
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        async with _client() as c:
            token = await _issue(c, w)
            # Muddatni o'tkazamiz
            async with AsyncSessionLocal() as db:
                link = (
                    await db.execute(
                        select(EmployerAccessLink).where(
                            EmployerAccessLink.candidate_list_id == w.list_id
                        )
                    )
                ).scalar_one()
                link.expires_at = datetime.now(UTC) - timedelta(minutes=1)
                await db.commit()
                link_id = link.id

            r = await c.get(f"/employer/{token}")
            assert r.status_code == 410, r.text
            assert "muddati" in r.json()["detail"].lower()

        # Bloklangan urinish JURNALGA yozilgan
        assert ("VIEW", "link_expired") in await _logs(link_id)
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_revoked_link_is_blocked_and_logged() -> None:
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        async with _client() as c:
            token = await _issue(c, w)
            links = (await c.get(f"/lists/{w.list_id}/links", headers=w.headers)).json()
            link_id = links[0]["id"]

            r = await c.post(f"/lists/links/{link_id}/revoke", headers=w.headers)
            assert r.status_code == 200, r.text
            assert r.json()["revoked_at"] is not None

            r = await c.get(f"/employer/{token}")
            assert r.status_code == 410
            assert "bekor" in r.json()["detail"].lower()
        assert ("VIEW", "link_revoked") in await _logs(link_id)
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_unknown_token_is_404() -> None:
    tag = uuid.uuid4().hex[:8]
    try:
        await _world(tag)
        async with _client() as c:
            r = await c.get("/employer/" + "x" * 43)
            assert r.status_code == 404
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_rotation_kills_the_old_link() -> None:
    """Rotatsiya: yangi havola ishlaydi, ESKISI darhol o'ladi."""
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        async with _client() as c:
            old = await _issue(c, w)
            links = (await c.get(f"/lists/{w.list_id}/links", headers=w.headers)).json()
            old_id = links[0]["id"]

            r = await c.post(f"/lists/links/{old_id}/rotate", headers=w.headers, json={})
            assert r.status_code == 200, r.text
            new = r.json()["token"]
            assert new != old
            assert r.json()["link"]["rotated_from_id"] == old_id

            assert (await c.get(f"/employer/{old}")).status_code == 410
            assert (await c.get(f"/employer/{new}")).status_code == 200
    finally:
        await _purge(tag)


# ── Qabul mezoni 3: roziligi bekor qilingan nomzod ────────────────────────

@pytest.mark.asyncio
async def test_revoked_consent_removes_candidate_from_view() -> None:
    """Rozilik bekor qilinsa nomzod ro'yxatdan TUSHADI (reja §10)."""
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        async with _client() as c:
            token = await _issue(c, w)

            r = await c.get(f"/employer/{token}")
            assert r.status_code == 200, r.text
            assert len(r.json()["candidates"]) == 1
            assert r.json()["candidates"][0]["name"] == "Sevinch Aliyeva"
            # Ogohlantirish MAJBURIY maydon (reja §10)
            assert "autentifikatsiya" in r.json()["disclaimer"].lower()

            async with AsyncSessionLocal() as db:
                consent = await consent_service.active_for(
                    db, w.student_id, company_id=w.company_id, job_id=w.job_id
                )
                await consent_service.revoke(db, consent)
                await db.commit()

            r = await c.get(f"/employer/{token}")
            assert r.status_code == 200
            assert r.json()["candidates"] == [], "rozilik bekor qilingan nomzod ko'rindi"
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_removed_member_is_invisible() -> None:
    """Ro'yxatdan olib tashlangan a'zo korxonaga ko'rinmaydi."""
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        async with _client() as c:
            token = await _issue(c, w)
            async with AsyncSessionLocal() as db:
                member = (
                    await db.execute(
                        select(CandidateListMember).where(
                            CandidateListMember.candidate_list_id == w.list_id
                        )
                    )
                ).scalar_one()
                member.removed_at = datetime.now(UTC)
                member.removal_reason = "test"
                await db.commit()
            r = await c.get(f"/employer/{token}")
            assert r.json()["candidates"] == []
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_internal_candidacy_is_invisible() -> None:
    """Taqdim etilmagan nomzodlik korxonaga KO'RINMAYDI.

    `CONSENTED` ham yetarli emas: rozilik berilgan, lekin xodim hali taqdim
    etmagan nomzod korxonaga ko'rinmasligi kerak — qaror xodimda.
    """
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        async with _client() as c:
            token = await _issue(c, w)
            async with AsyncSessionLocal() as db:
                cand = (
                    await db.execute(
                        select(Application).where(Application.student_id == w.student_id)
                    )
                ).scalar_one()
                cand.candidacy_status = CandidacyStatus.CONSENTED
                await db.commit()
            r = await c.get(f"/employer/{token}")
            assert r.json()["candidates"] == []
    finally:
        await _purge(tag)


# ── Qabul mezoni 4: hujjatlar ─────────────────────────────────────────────

@pytest.mark.asyncio
async def test_consented_verified_document_opens(monkeypatch) -> None:
    """Rozilikda sanab o'tilgan va XODIM tasdiqlagan hujjat ochiladi."""
    from app.core import storage

    tag = uuid.uuid4().hex[:8]
    monkeypatch.setattr(storage, "get_document_bytes", lambda key: b"%PDF-FAKE")
    try:
        w = await _world(tag)
        async with _client() as c:
            token = await _issue(c, w)
            r = await c.get(f"/employer/{token}")
            docs = r.json()["candidates"][0]["documents"]
            assert len(docs) == 1, docs

            r = await c.get(
                f"/employer/{token}/candidates/{w.student_id}/documents/{w.doc_id}"
            )
            assert r.status_code == 200, r.text
            assert r.content == b"%PDF-FAKE"
            # Keshlanmasin: rozilik bekor qilinsa keyingi so'rov to'xtashi kerak
            assert r.headers["cache-control"] == "no-store"
            assert "attachment" in r.headers["content-disposition"]
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_document_without_consent_is_blocked() -> None:
    """Rozilikda YO'Q hujjat ochilmaydi — birinchi relizda CV roziliksiz ochilmaydi."""
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag, doc_consented=False)
        async with _client() as c:
            token = await _issue(c, w)
            r = await c.get(f"/employer/{token}")
            assert r.json()["candidates"][0]["documents"] == []

            r = await c.get(
                f"/employer/{token}/candidates/{w.student_id}/documents/{w.doc_id}"
            )
            assert r.status_code == 404
            links_ = (await c.get(f"/lists/{w.list_id}/links", headers=w.headers)).json()
        assert ("DOWNLOAD", "document_not_in_consent") in await _logs(links_[0]["id"])
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_unverified_document_is_blocked() -> None:
    """Xodim tasdiqlamagan fayl ochilmaydi (reja §10 qabul mezoni).

    `AI_VERIFIED` o'zi yetarli emas: AI avtomatik tasdiqlaganda `verified_by`
    bo'sh qoladi. Qaror I — korxonaga faqat xodim tasdiqlagan ma'lumot.
    """
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag, doc_verified=False)
        async with _client() as c:
            token = await _issue(c, w)
            r = await c.get(f"/employer/{token}")
            # Ro'yxatda ham chiqmaydi
            assert r.json()["candidates"][0]["documents"] == []
            r = await c.get(
                f"/employer/{token}/candidates/{w.student_id}/documents/{w.doc_id}"
            )
            assert r.status_code == 404
            links_ = (await c.get(f"/lists/{w.list_id}/links", headers=w.headers)).json()
        got = await _logs(links_[0]["id"])
        assert ("DOWNLOAD", "document_not_staff_verified") in got, got
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_document_id_substitution_is_blocked() -> None:
    """Reja §10: "document ID almashtirish bilan boshqa hujjat ochilmasin".

    BOSHQA talabaning hujjati, rozilikka yozilgan bo'lsa ham, ochilmaydi:
    hujjat AYNAN shu talabaga tegishli bo'lishi tekshiriladi.
    """
    tag = uuid.uuid4().hex[:8]
    other = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        w2 = await _world(other)
        # w2 ning hujjat ID'sini w ning rozilikiga YOZAMIZ (eng yomon holat)
        async with AsyncSessionLocal() as db:
            consent = await consent_service.active_for(
                db, w.student_id, company_id=w.company_id, job_id=w.job_id
            )
            consent.allowed_document_ids = [str(w.doc_id), str(w2.doc_id)]
            await db.commit()

        async with _client() as c:
            token = await _issue(c, w)
            r = await c.get(
                f"/employer/{token}/candidates/{w.student_id}/documents/{w2.doc_id}"
            )
            assert r.status_code == 404, "boshqa talabaning hujjati ochildi"
            links_ = (await c.get(f"/lists/{w.list_id}/links", headers=w.headers)).json()
        got = await _logs(links_[0]["id"])
        assert ("DOWNLOAD", "document_belongs_to_another_student") in got, got
    finally:
        await _purge(tag)
        await _purge(other)


@pytest.mark.asyncio
async def test_other_list_candidate_is_blocked() -> None:
    """Boshqa ro'yxatdagi nomzodga shu havola bilan murojaat qilinmaydi."""
    tag = uuid.uuid4().hex[:8]
    other = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        w2 = await _world(other)
        async with _client() as c:
            token = await _issue(c, w)
            r = await c.get(
                f"/employer/{token}/candidates/{w2.student_id}/documents/{w2.doc_id}"
            )
            assert r.status_code == 404
            links_ = (await c.get(f"/lists/{w.list_id}/links", headers=w.headers)).json()
        assert ("DOWNLOAD", "not_a_member") in await _logs(links_[0]["id"])
    finally:
        await _purge(tag)
        await _purge(other)


# ── Qiziqish bildirish ────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_interest_is_recorded_and_notifies_owner() -> None:
    """Qiziqish HOLATNI o'zgartirmaydi, lekin xodimga xabar navbatga qo'yiladi."""
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        async with _client() as c:
            token = await _issue(c, w)
            r = await c.post(
                f"/employer/{token}/candidates/{w.student_id}/interest",
                json={"note": "Suhbatga chaqirmoqchimiz"},
            )
            assert r.status_code == 200, r.text
            assert r.json()["recorded"] is True

            # Nomzodlik holati O'ZGARMAGAN — qaror xodimda (reja §9)
            async with AsyncSessionLocal() as db:
                cand = (
                    await db.execute(
                        select(Application).where(Application.student_id == w.student_id)
                    )
                ).scalar_one()
                assert cand.candidacy_status is CandidacyStatus.SHARED

                rows = (
                    await db.execute(
                        text(
                            "SELECT template_key, dedup_key FROM notification_outbox"
                            " WHERE recipient_user_id = :u"
                        ),
                        {"u": str(w.officer_id)},
                    )
                ).all()
            assert [r[0] for r in rows] == ["notify.employer_interest"], rows

            # Takroriy qiziqish YANGI xabar yaratmaydi
            await c.post(
                f"/employer/{token}/candidates/{w.student_id}/interest", json={}
            )
            async with AsyncSessionLocal() as db:
                n = (
                    await db.execute(
                        text(
                            "SELECT count(*) FROM notification_outbox"
                            " WHERE recipient_user_id = :u"
                        ),
                        {"u": str(w.officer_id)},
                    )
                ).scalar_one()
            assert n == 1, f"takroriy qiziqish {n} xabar yaratdi"
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_active_link_limit() -> None:
    """Faol havolalar soni cheklangan — aks holda rotatsiyaning ma'nosi yo'q."""
    from app.core.config import settings

    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        async with _client() as c:
            for _ in range(settings.EMPLOYER_LINK_MAX_ACTIVE):
                assert (
                    await c.post(f"/lists/{w.list_id}/links", headers=w.headers, json={})
                ).status_code == 201
            r = await c.post(f"/lists/{w.list_id}/links", headers=w.headers, json={})
            assert r.status_code == 409, r.text
            assert "faol havola" in r.json()["detail"].lower()
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_student_cannot_manage_links() -> None:
    """Havola boshqaruvi `LIST_SHARE` ruxsatida — talaba kira olmaydi."""
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        async with AsyncSessionLocal() as db:
            st = await db.get(Student, w.student_id)
            su = await db.get(User, st.user_id)
            sh = {"Authorization": f"Bearer {create_access_token(str(su.id), su.role.value)}"}
        async with _client() as c:
            assert (
                await c.post(f"/lists/{w.list_id}/links", headers=sh, json={})
            ).status_code == 403
            assert (
                await c.get(f"/lists/{w.list_id}/links", headers=sh)
            ).status_code == 403
    finally:
        await _purge(tag)


# ── Korxona sahifasi (HTML) ───────────────────────────────────────────────

@pytest.mark.asyncio
async def test_html_page_escapes_user_text() -> None:
    """Talaba ismi va korxona nomi — FOYDALANUVCHI KIRITGAN matn.

    Shablon qo'lda yozilgan (Jinja2 yo'q), ya'ni `html.escape` YAGONA himoya.
    Bu test aynan shu himoyani qulflaydi: xodim korxona nomiga `<script>`
    yozsa yoki talaba ismida `"` bo'lsa, sahifa buzilmasligi kerak.
    """
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        async with AsyncSessionLocal() as db:
            st = await db.get(Student, w.student_id)
            st.first_name = '<script>alert("x")</script>'
            st.last_name = "O'g'li & Co"
            co = await db.get(Company, w.company_id)
            co.name = f'<img src=x onerror=alert(1)> {tag}'
            await db.commit()

        async with _client() as c:
            token = await _issue(c, w)
            r = await c.get(f"/employer/{token}", headers={"Accept": "text/html"})
            assert r.status_code == 200, r.text
            assert r.headers["content-type"].startswith("text/html")
            body = r.text
            # Xom teg YO'Q
            assert "<script>alert" not in body
            assert "<img src=x" not in body
            # Escape qilingan shakl BOR — ya'ni matn tushib qolmagan
            assert "&lt;script&gt;" in body
            assert "&amp; Co" in body
            # PII keshlanmasin va indekslanmasin
            assert r.headers["cache-control"] == "no-store"
            assert "noindex" in r.headers["x-robots-tag"]
            # Ogohlantirish sahifada KO'RINADI
            assert "autentifikatsiya" in body.lower()
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_json_is_default_for_api_clients() -> None:
    """`Accept: */*` (curl, testlar) — JSON. HTML faqat brauzer so'raganda."""
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        async with _client() as c:
            token = await _issue(c, w)
            r = await c.get(f"/employer/{token}")
            assert r.headers["content-type"].startswith("application/json")
            assert "candidates" in r.json()
    finally:
        await _purge(tag)


# ── Tashqi tekshiruv topilmasi #5: chiqarib, qayta qo'shilgan a'zo ────────

@pytest.mark.asyncio
async def test_removed_then_readded_member_still_works() -> None:
    """Ro'yxatdan chiqarilib QAYTA qo'shilgan talaba korxona yo'lini buzmaydi.

    TASHQI TEKSHIRUVDA TOPILGAN: olib tashlash DELETE emas (`removed_at`
    qo'yiladi — reja §8: tarixni saqla), ya'ni qayta qo'shilgan talabada
    (ro'yxat, talaba) juftligi bo'yicha IKKI qator bo'ladi. A'zolik
    so'rovida `removed_at IS NULL` filtri yo'q edi va `scalar_one_or_none()`
    `MultipleResultsFound` bilan portlardi — korxonaning nomzod yo'llari
    (hujjat, qiziqish) 500 qaytarardi.

    `uq_list_member_active` indeksi buni to'xtatmaydi: u ikki FAOL qatorni
    taqiqlaydi, "olib tashlangan + faol" juftligi esa QONUNIY.
    """
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        async with _client() as c:
            token = await _issue(c, w)
            async with AsyncSessionLocal() as db:
                old = (
                    await db.execute(
                        select(CandidateListMember).where(
                            CandidateListMember.candidate_list_id == w.list_id
                        )
                    )
                ).scalar_one()
                old.removed_at = datetime.now(UTC)
                old.removal_reason = "test: chiqarildi"
                await db.flush()
                # Qayta qo'shish: ro'yxat TAQDIM ETILGAN bo'lgani uchun
                # `add_member` 409 beradi, shuning uchun qator to'g'ridan-
                # to'g'ri yoziladi — baza darajasida bu MUMKIN holat.
                db.add(
                    CandidateListMember(
                        candidate_list_id=w.list_id,
                        student_id=w.student_id,
                        candidacy_id=old.candidacy_id,
                        added_by=w.officer_id,
                    )
                )
                await db.commit()

            view = await c.get(f"/employer/{token}")
            assert view.status_code == 200, view.text
            assert len(view.json()["candidates"]) == 1, "nomzod ikki marta chiqdi"

            r = await c.post(
                f"/employer/{token}/candidates/{w.student_id}/interest",
                json={"note": "Qayta qo'shilgandan keyin ham ishlashi kerak"},
            )
            assert r.status_code == 200, r.text
            assert r.json()["recorded"] is True
    finally:
        await _purge(tag)
