"""Izohli saralash — endpointlar (reja 3-bosqich, migratsiya 0019).

    docker compose run --rm api pytest -q tests/test_m36.py

Qabul mezoni: "har tavsiyada mos kelgan talab, yetishmayotgan ma'lumot va
dalil ko'rinadi; AI mustaqil yakuniy rad javobi bermaydi".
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

import httpx  # noqa: E402
import pytest  # noqa: E402
from sqlalchemy import select, text  # noqa: E402

from _helpers import program_id, verified  # noqa: E402
from app.core import tokens  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.core.security import create_access_token  # noqa: E402
from app.models.application import Application  # noqa: E402
from app.models.document import StudentDocument  # noqa: E402
from app.models.enums import (  # noqa: E402
    CandidacyStatus,
    CEFRLevel,
    DocStatus,
    DocType,
    EmploymentStatus,
    JobStatus,
    UserRole,
    Visibility,
)
from app.models.job import Job  # noqa: E402
from app.models.student import StudentSkill  # noqa: E402
from app.models.user import User  # noqa: E402
from app.schemas.student import StudentOnboarding  # noqa: E402
from app.services import student_service  # noqa: E402

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
async def _dispose():
    yield
    from app.core.database import engine

    await engine.dispose()
    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None


def _h(user: User) -> dict:
    return {"Authorization": f"Bearer {create_access_token(str(user.id), user.role.value)}"}


def _client() -> httpx.AsyncClient:
    from main import app

    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1")


async def _world(tag: str) -> dict:
    """Vakansiya (Python + AutoCAD majburiy, B2 til), nomzod: AutoCAD sertifikati
    tasdiqlangan, Python CV'dan, til darajasi YO'Q."""
    async with AsyncSessionLocal() as db:
        officer = User(corporate_email=f"m36.o.{tag}@turin.uz", email_verified=True,
                       role=UserRole.PLACEMENT_OFFICER)
        head = User(corporate_email=f"m36.h.{tag}@turin.uz", email_verified=True,
                    role=UserRole.DEPARTMENT_HEAD)
        su = User(corporate_email=f"m36.s.{tag}@turin.uz", email_verified=True)
        other = User(corporate_email=f"m36.x.{tag}@turin.uz", email_verified=True)
        db.add_all([officer, head, su, other])
        await db.flush()
        pid = await program_id(db)
        st = await verified(db, await student_service.onboard(
            db, su, StudentOnboarding(
                student_id_number=f"M36{tag}", first_name="A", last_name="B",
                program_id=pid, current_gpa=3.5, graduation_year=2027,
                employment_status=EmploymentStatus.SEEKING,
            ),
        ))
        await student_service.onboard(
            db, other, StudentOnboarding(
                student_id_number=f"M36X{tag}", first_name="C", last_name="D",
                program_id=pid, current_gpa=3.1, graduation_year=2027,
                employment_status=EmploymentStatus.SEEKING,
            ),
        )
        cert = StudentDocument(
            student_id=st.id, doc_type=DocType.ENGINEERING_CERTIFICATE,
            file_path=f"m36/{tag}/cert.pdf", file_hash="a" * 64, status=DocStatus.AI_VERIFIED,
            ai_extracted_data={"certificate_type": "AutoCAD"}, ai_confidence_score=91,
        )
        cv = StudentDocument(
            student_id=st.id, doc_type=DocType.RESUME_CV, file_path=f"m36/{tag}/cv.pdf",
            file_hash="b" * 64, status=DocStatus.AI_VERIFIED, ai_extracted_data={"skills": []},
        )
        pending = StudentDocument(
            student_id=st.id, doc_type=DocType.LANGUAGE_CERTIFICATE,
            file_path=f"m36/{tag}/ielts.pdf", file_hash="c" * 64, status=DocStatus.NEEDS_REVIEW,
        )
        db.add_all([cert, cv, pending])
        await db.flush()
        db.add_all([
            StudentSkill(student_id=st.id, skill_name="AutoCAD", proficiency_level="—",
                         is_verified=True, source="CERTIFICATE", source_document_id=cert.id),
            StudentSkill(student_id=st.id, skill_name="Python", proficiency_level="—",
                         source="CV"),
        ])
        job = Job(
            created_by=officer.id, company_name=f"M36 korxona {tag}",
            title=f"M36 vakansiya {tag}", description="tavsif", target_program_id=pid,
            min_gpa=3.0, min_language_level=CEFRLevel.B2,
            required_skills=["Python", "AutoCAD"], preferred_skills=["SolidWorks"],
            visibility=Visibility.PUBLIC, status=JobStatus.ACTIVE,
        )
        db.add(job)
        await db.flush()
        app = Application(
            job_id=job.id, student_id=st.id, candidacy_status=CandidacyStatus.INTERNAL,
            match_score=70.0, ai_reasoning="AutoCAD bo'yicha kuchli",
            ai_shortlisted_at=datetime.now(UTC),
        )
        db.add(app)
        await db.commit()
        return {"officer": officer, "head": head, "student_user": su, "other_user": other,
                "job_id": job.id, "app_id": app.id, "cert_id": cert.id, "cv_id": cv.id,
                "pending_id": pending.id}


async def _purge(tag: str) -> None:
    async with AsyncSessionLocal() as db:
        for stmt in (
            "DELETE FROM audit_log WHERE actor_email LIKE :u OR actor_id IN"
            " (SELECT id FROM users WHERE corporate_email LIKE :u)",
            "DELETE FROM status_events WHERE entity_id IN (SELECT id FROM applications"
            " WHERE job_id IN (SELECT id FROM jobs WHERE title LIKE :t))",
            "DELETE FROM applications WHERE job_id IN (SELECT id FROM jobs WHERE title LIKE :t)",
            "DELETE FROM jobs WHERE title LIKE :t",
            "DELETE FROM employment_surveys WHERE student_id IN (SELECT id FROM students"
            " WHERE user_id IN (SELECT id FROM users WHERE corporate_email LIKE :u))",
            "DELETE FROM notification_outbox WHERE recipient_user_id IN"
            " (SELECT id FROM users WHERE corporate_email LIKE :u)",
            "DELETE FROM students WHERE user_id IN (SELECT id FROM users"
            " WHERE corporate_email LIKE :u)",
            "DELETE FROM users WHERE corporate_email LIKE :u",
        ):
            await db.execute(text(stmt), {"u": f"m36.%.{tag}@turin.uz", "t": f"M36 % {tag}"})
        await db.commit()


def _items(expl: dict) -> dict:
    return {it["key"]: it for it in (*expl["rules"], *expl["skills"])}


async def test_candidate_list_shows_requirements_evidence_and_missing_data() -> None:
    tag = uuid.uuid4().hex[:8]
    w = await _world(tag)
    try:
        async with _client() as c:
            r = await c.get(f"/admin/jobs/{w['job_id']}/candidates", headers=_h(w["officer"]))
            assert r.status_code == 200, r.text
            row = r.json()[0]
            items = _items(row["explanation"])

            autocad = items["skill:autocad"]
            assert autocad["status"] == "MET"
            assert autocad["evidence"][0]["type"] == "certificate"
            assert autocad["evidence"][0]["id"] == str(w["cert_id"])
            assert items["skill:python"]["status"] == "CLAIMED"      # CV'dan, tasdiqlanmagan
            assert items["skill:python"]["evidence"] == [{"type": "cv", "id": None,
                                                          "label": None, "url": None,
                                                          "checks": None}]
            # Til darajasi yo'q — "mos emas" EMAS, yetishmayotgan ma'lumot.
            assert items["rule:language"]["status"] == "UNKNOWN"
            assert "rule:language" in row["explanation"]["missing"]
            assert items["skill:solidworks"]["kind"] == "PREFERRED"
            assert row["ai_reasoning"] == "AutoCAD bo'yicha kuchli"
            assert row["explanation"]["verdict"] is None
    finally:
        await _purge(tag)


async def test_staff_override_is_recorded_and_ai_never_decides() -> None:
    tag = uuid.uuid4().hex[:8]
    w = await _world(tag)
    url = f"/admin/candidacies/{w['app_id']}"
    try:
        async with _client() as c:
            r = await c.post(f"{url}/assessment", headers=_h(w["officer"]),
                             json={"key": "skill:rust", "status": "MET", "note": "bor"})
            assert r.status_code == 422, "izohda yo'q kalit qabul qilindi"
            r = await c.post(f"{url}/assessment", headers=_h(w["head"]),
                             json={"key": "skill:python", "status": "MET", "note": "ko'rdim"})
            assert r.status_code == 403, "rahbar (faqat o'qish) baho tuzatdi"

            r = await c.post(f"{url}/assessment", headers=_h(w["officer"]), json={
                "key": "skill:python", "status": "MET", "note": "suhbatda kod yozdi"})
            assert r.status_code == 200, r.text
            python = _items(r.json())["skill:python"]
            assert python["status"] == "MET" and python["system_status"] == "CLAIMED"
            assert python["override"]["note"] == "suhbatda kod yozdi"

            r = await c.post(f"{url}/assessment", headers=_h(w["officer"]), json={
                "key": "verdict", "status": "NOT_SUITABLE", "note": "tajriba yetarli emas"})
            assert r.status_code == 200, r.text
            assert r.json()["verdict"]["status"] == "NOT_SUITABLE"

            # Xulosa BIZNES holatini o'zgartirmaydi — nomzodlik INTERNAL qoladi.
            async with AsyncSessionLocal() as db:
                app = (await db.execute(
                    select(Application).where(Application.id == w["app_id"]))).scalar_one()
            assert app.candidacy_status is CandidacyStatus.INTERNAL

            hist = await c.get(f"{url}/history", headers=_h(w["head"]))
            assert hist.status_code == 200, hist.text
            assert [(h["kind"], h["key"]) for h in hist.json()] == [
                ("assessment", "verdict"), ("assessment", "skill:python")]
    finally:
        await _purge(tag)


async def test_source_verification_is_a_separate_fourth_state() -> None:
    tag = uuid.uuid4().hex[:8]
    w = await _world(tag)
    try:
        async with _client() as c:
            h = _h(w["officer"])
            ref = {"reference": "IELTS TRF portali, 2026-09-24"}
            r = await c.post(f"/admin/documents/{w['cv_id']}/source-verify", json=ref, headers=h)
            assert r.status_code == 409, "CV manbadan tasdiqlandi"
            r = await c.post(f"/admin/documents/{w['pending_id']}/source-verify",
                             json=ref, headers=h)
            assert r.status_code == 409, "tasdiqlanmagan hujjat manbadan tasdiqlandi"
            r = await c.post(f"/admin/documents/{w['cert_id']}/source-verify",
                             json={"reference": ""}, headers=h)
            assert r.status_code == 422

            r = await c.post(f"/admin/documents/{w['cert_id']}/source-verify", json=ref, headers=h)
            assert r.status_code == 200, r.text
            checks = r.json()["checks"]
            assert checks == {"read": True, "suspicious": False, "staff_reviewed": False,
                              "source_verified": True}
    finally:
        await _purge(tag)


async def test_student_corrects_cv_skill_adds_project_and_catalog_normalizes() -> None:
    tag = uuid.uuid4().hex[:8]
    w = await _world(tag)
    try:
        async with _client() as c:
            me = (await c.get("/students/me", headers=_h(w["student_user"]))).json()
            python = next(s for s in me["skills"] if s["skill_name"] == "Python")
            assert python["source"] == "CV"

            # Boshqa talaba bu qatorni o'chira olmaydi.
            r = await c.delete(f"/students/me/skills/{python['id']}", headers=_h(w["other_user"]))
            assert r.status_code == 404
            r = await c.delete(f"/students/me/skills/{python['id']}",
                               headers=_h(w["student_user"]))
            assert r.status_code == 200, r.text
            assert "Python" not in [s["skill_name"] for s in r.json()["skills"]]

            r = await c.post("/students/me/projects", headers=_h(w["student_user"]), json={
                "title": "Telegram bot", "url": "https://git.example/bot",
                "skills": ["python3", "py"]})
            assert r.status_code == 201, r.text
            assert r.json()["projects"][0]["skills"] == ["Python"]    # katalog: bitta nom

            cand = (await c.get(f"/admin/jobs/{w['job_id']}/candidates",
                                headers=_h(w["officer"]))).json()[0]
            python_item = _items(cand["explanation"])["skill:python"]
            assert python_item["status"] == "CLAIMED"
            assert python_item["evidence"][0]["type"] == "project"

            r = await c.post("/students/me/skills", headers=_h(w["student_user"]),
                             json={"skill_name": "acad", "proficiency_level": "o'rta"})
            assert r.status_code == 409, "sinonim ('acad' = AutoCAD) takror qo'shildi"
    finally:
        await _purge(tag)


async def test_job_skills_are_normalized_and_deduplicated() -> None:
    tag = uuid.uuid4().hex[:8]
    w = await _world(tag)
    try:
        async with _client() as c:
            r = await c.patch(f"/admin/jobs/{w['job_id']}", headers=_h(w["officer"]), json={
                "required_skills": ["acad", "python3"],
                "preferred_skills": ["AutoCAD", "solid works", "Rust"]})
            assert r.status_code == 200, r.text
            body = r.json()
            assert body["required_skills"] == ["AutoCAD", "Python"]
            # Majburiyda bor AutoCAD afzallardan olib tashlandi; katalogda yo'q
            # "Rust" rad etilmadi.
            assert body["preferred_skills"] == ["SolidWorks", "Rust"]
    finally:
        await _purge(tag)
