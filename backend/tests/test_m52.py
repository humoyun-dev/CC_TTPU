"""Arizalar qamrovi — bosh sahifa analitikasi (egasi, 2026-10-05).

    docker compose exec -T api python -m pytest -q tests/test_m52.py

Namuna — "So'rovnoma tahlili" ekrani: jami talabalar (dekanat reestri),
ishtirok etganlar va qamrov, kurslar kesimida, yo'nalishlar bo'yicha
batafsil, AI xulosa. Bu yerda "ishtirok" — o'quv yilida ariza yuborgan
talaba. Testlar uzoq o'tmishdagi o'quv yilida (2001) yuradi: bazadagi
boshqa ma'lumot sonlarga aralashmaydi.
"""
from __future__ import annotations

import os
import sys
import uuid
from datetime import datetime
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://ttpu:ttpu_secret@db:5432/ttpu_placement")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-test-secret-test-secret-32")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test:token")
os.environ.setdefault("GEMINI_API_KEY", "test")
os.environ["ENVIRONMENT"] = "staging"

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402
import pytest  # noqa: E402
from sqlalchemy import text  # noqa: E402

from _helpers import program_id  # noqa: E402
from app.core.academic import TZ  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.core.security import create_access_token  # noqa: E402
from app.models.enums import EmploymentStatus, RequestStatus, RequestType, UserRole  # noqa: E402
from app.models.placement import EmploymentRequest  # noqa: E402
from app.models.registry import StudentRegistryEntry  # noqa: E402
from app.models.user import User  # noqa: E402
from app.schemas.student import StudentOnboarding  # noqa: E402
from app.services import student_service  # noqa: E402

YEAR = 2001          # o'quv yili 2001/02
COHORT = 2000        # 2001/02 da — 2-kurs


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


async def _world(tag: str) -> dict:
    """Koordinator, reestrda 3 ta 1-kurs (hozir import qilingan), 2001/02 o'quv
    yilida 3 talaba: A — ariza yuborgan (2-kurs), B — faqat qoralama,
    G — bitirgan (cohort 1990), ariza yuborgan."""
    async with AsyncSessionLocal() as db:
        officer = User(
            corporate_email=f"m52.o.{tag}@turin.uz", email_verified=True,
            role=UserRole.PLACEMENT_OFFICER, full_name="M52 Koordinator",
        )
        db.add(officer)
        batch = uuid.uuid4()
        for i in range(3):
            db.add(StudentRegistryEntry(
                student_id_number=f"M52R{i}{tag}", full_name="Reestr Talaba",
                course_year=1, source_sheet="m52", source_file="m52.xlsx", import_batch=batch,
            ))
        pid = await program_id(db)
        ids = []
        for n, status, cohort in (
            ("A", RequestStatus.SUBMITTED, COHORT),
            ("B", RequestStatus.DRAFT, COHORT),
            ("G", RequestStatus.SUBMITTED, 1990),
        ):
            u = User(corporate_email=f"m52.{n}.{tag}@turin.uz", email_verified=True)
            db.add(u)
            await db.flush()
            st = await student_service.onboard(
                db, u,
                StudentOnboarding(
                    student_id_number=f"M52{n}{tag}", first_name="Aziza", last_name="Rahimova",
                    program_id=pid, current_gpa=3.5, graduation_year=2004,
                    employment_status=EmploymentStatus.SEEKING,
                ),
            )
            st.cohort_year = cohort
            db.add(EmploymentRequest(
                student_id=st.id, type=RequestType.JOB, status=status, created_by=u.id,
                submitted_at=(
                    datetime(YEAR, 10, 1, tzinfo=TZ) if status != RequestStatus.DRAFT else None
                ),
                interests="Backend dasturlash. Men Aziza Rahimova, telefonim +998 90 123 45 67",
            ))
            ids.append(st.id)
        await db.commit()
        return {
            "headers": {
                "Authorization": f"Bearer {create_access_token(str(officer.id), officer.role.value)}"
            },
            "officer_id": officer.id,
            "program_id": pid,
        }


async def _purge(tag: str) -> None:
    async with AsyncSessionLocal() as db:
        students = "SELECT id FROM students WHERE student_id_number LIKE :s"
        for stmt in (
            "DELETE FROM audit_log WHERE actor_id IN (SELECT id FROM users WHERE corporate_email LIKE :u)",
            "DELETE FROM notification_outbox WHERE recipient_user_id IN"
            " (SELECT id FROM users WHERE corporate_email LIKE :u)",
            f"DELETE FROM employment_requests WHERE student_id IN ({students})",
            f"DELETE FROM employment_surveys WHERE student_id IN ({students})",
            "DELETE FROM students WHERE student_id_number LIKE :s",
            "DELETE FROM users WHERE corporate_email LIKE :u",
            "DELETE FROM student_registry WHERE student_id_number LIKE :s",
        ):
            await db.execute(text(stmt), {"u": f"m52.%.{tag}@turin.uz", "s": f"M52%{tag}"})
        await db.commit()


@pytest.mark.asyncio
async def test_coverage_by_course_counts_submitted_requests_only() -> None:
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        async with _client() as c:
            r = await c.get("/admin/reports/requests-coverage", headers=w["headers"], params={"year": YEAR})
            now_y = r.json()["current_year"]
            # Reestr kursi import o'quv yiliga nisbatan: bu yil 1-kurs, keyingi yil 2-kurs.
            with_rows = [
                {x["course"]: x["total"] for x in (await c.get(
                    "/admin/reports/requests-coverage", headers=w["headers"], params={"year": y},
                )).json()["courses"]}
                for y in (now_y, now_y + 1)
            ]
            async with AsyncSessionLocal() as db:
                await db.execute(text("DELETE FROM student_registry WHERE student_id_number LIKE :s"),
                                 {"s": f"M52R%{tag}"})
                await db.commit()
            without = [
                {x["course"]: x["total"] for x in (await c.get(
                    "/admin/reports/requests-coverage", headers=w["headers"], params={"year": y},
                )).json()["courses"]}
                for y in (now_y, now_y + 1)
            ]
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["year"] == YEAR and YEAR in body["years"]
        course = {row["course"]: row for row in body["courses"]}
        # Faqat YUBORILGAN ariza sanaladi; kurs — o'sha o'quv yili bo'yicha.
        assert course[2]["applicants"] == 1 and course[2]["requests"] == 1, course[2]
        assert course[2]["by_type"] == {"JOB": 1}
        assert course[1]["applicants"] == 0
        assert course[5]["applicants"] == 1 and course[5]["total"] is None
        # Jami — dekanat reestri, tanlangan yilga surilgan kurs bilan.
        assert with_rows[0][1] - without[0][1] == 3
        assert with_rows[1][2] - without[1][2] == 3 and with_rows[1][1] == without[1][1]
        # Umumiy qamrov bitirganlarsiz: maxrajda ular yo'q.
        assert body["kpi"]["applicants"] == 2 and body["kpi"]["applicants_students"] == 1
        # Batafsil: yo'nalish kesimi.
        prog = [p for p in course[2]["programmes"] if p["applicants"]]
        assert len(prog) == 1 and prog[0]["requests"] == 1, course[2]["programmes"]
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_insight_sends_scrubbed_text_and_is_audited(_no_external_ai, monkeypatch) -> None:
    seen: list[str] = []

    async def chat(*, messages, system=None, language="uz", temperature=None):
        seen.append(" ".join(m.content for m in messages) + (system or ""))
        return '{"summary": "Talabalar backendga qiziqadi", "themes": [{"title": "Backend", "count": 1}],' \
               ' "recommendations": ["Backend vakansiyalarini ko\'paytirish"]}'

    monkeypatch.setattr(_no_external_ai, "chat", chat)
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag)
        async with _client() as c:
            r = await c.post("/admin/reports/requests-insight", headers=w["headers"], params={"year": YEAR})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["sample_size"] == 2  # A va G (qoralama B sanalmaydi)
        assert body["summary"] == "Talabalar backendga qiziqadi"
        assert body["themes"] == [{"title": "Backend", "count": 1}]
        # Telefon raqami AI'ga ketmaydi; ism-familiya umuman yuborilmaydi.
        assert seen and "123 45 67" not in seen[0] and "Rahimova" not in seen[0]
        async with AsyncSessionLocal() as db:
            actions = (await db.execute(text(
                "SELECT action FROM audit_log WHERE actor_id = :u"
            ), {"u": str(w["officer_id"])})).scalars().all()
        assert "report.insight" in actions
    finally:
        await _purge(tag)
