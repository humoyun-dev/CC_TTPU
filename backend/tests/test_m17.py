"""Bosqich 8 — hisobotlar va eksport (reja §12).

    docker compose run --rm api pytest -q tests/test_m17.py

Reja §12 qabul mezoni:
  - "o'n nomzoddan ikki talaba ish boshlagan namunada natija ikki";
  - "bir talabani ikki ro'yxatga qo'shish noyob talaba sonini oshirmaydi";
  - "eksport dashboard bilan mos".

Shu uchtasi va yana uchta jim xato sinovdan o'tadi: bo'sh denominator,
o'tkazib yuborilgan bosqichning "bo'lgan" deb sanalishi, va eksportda
ruxsatning UI'dan farq qilishi.
"""
from __future__ import annotations

import os
import sys
import uuid
from datetime import UTC, date, datetime, timedelta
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
from app.core import tokens  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.core.security import create_access_token  # noqa: E402
from app.models.application import Application  # noqa: E402
from app.models.company import Company  # noqa: E402
from app.models.enums import (  # noqa: E402
    CandidacyStatus,
    EmploymentStatus,
    ListStatus,
    SurveySource,
    UserRole,
)
from app.models.event import StatusEvent  # noqa: E402
from app.models.job import Job  # noqa: E402
from app.models.placement import (  # noqa: E402
    CandidateList,
    CandidateListMember,
    EmploymentSurvey,
)
from app.models.user import User  # noqa: E402
from app.schemas.student import StudentOnboarding  # noqa: E402
from app.services import report_service, student_service  # noqa: E402


@pytest.fixture(autouse=True)
async def _dispose():
    yield
    from app.core.database import engine

    await engine.dispose()
    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None


# ── Namuna: 10 nomzod, 2 tasi ishni boshlagan ─────────────────────────────

# (nomzod indeksi -> yetgan bosqichlar). 8-nomzod SUHBATSIZ taklif oldi —
# o'tkazib yuborilgan bosqich "bo'lgan" deb sanalmasligini tekshiradi.
# Hisobot testlari uchun XOS tarixiy oyna. Boshqa testlar "bugun" atrofida
# ma'lumot yaratadi, hisobotlar esa butun jadvalni sanaydi — shuning uchun
# oyna ajratilgan.
SAMPLE_INVITED = datetime(2024, 3, 10, 9, 0, tzinfo=UTC)
SAMPLE_STARTED = date(2024, 3, 25)
SAMPLE_FROM = str(date(2024, 3, 1))
SAMPLE_TO = str(date(2024, 3, 31))

_STAGES = {
    0: ["CONSENTED", "SHARED", "INTERVIEW", "OFFERED", "STARTED"],
    1: ["CONSENTED", "SHARED", "INTERVIEW", "OFFERED", "STARTED"],
    2: ["CONSENTED", "SHARED", "INTERVIEW", "OFFERED"],
    3: ["CONSENTED", "SHARED", "INTERVIEW"],
    4: ["CONSENTED", "SHARED", "INTERVIEW"],
    5: ["CONSENTED", "SHARED"],
    6: ["CONSENTED", "SHARED", "OFFERED"],   # SUHBAT O'TKAZIB YUBORILGAN
    7: ["CONSENTED"],
    8: ["DECLINED"],
    9: [],                                    # javob bermagan
}


async def _sample(tag: str) -> dict:
    """10 nomzodlik + 2 ta ish boshlash + 1 talaba IKKI ro'yxatda."""
    async with AsyncSessionLocal() as db:
        officer = User(
            corporate_email=f"m17.o.{tag}@turin.uz", email_verified=True,
            username=f"m17off{tag}", role=UserRole.PLACEMENT_OFFICER,
        )
        # Sana oralig'i shu testga XOS: hisobotlar BUTUN jadval bo'yicha
        # sanaydi, ya'ni boshqa testlarning ma'lumoti "bugun" oynasiga
        # tushib sonlarni buzardi (bir necha bosqichda aynan shu bo'ldi).
        # Tarixiy oyna hech kimga tegishli emas.
        db.add(officer)
        await db.flush()
        pid = await program_id(db)
        company = Company(name=f"M17 Korxona {tag}", created_by=officer.id)
        db.add(company)
        await db.flush()
        job = Job(
            created_by=officer.id, company_id=company.id, company_name=company.name,
            title=f"M17 muhandis {tag}", target_program_id=pid, description="t",
            headcount=5,
            # `created_at` ANIQ belgilanadi: korxonalar hisoboti o'rinlarni
            # `jobs.created_at` bo'yicha sanaydi va avtomatik "bugun" qiymati
            # tarixiy oynadan tushib qolardi.
            created_at=SAMPLE_INVITED,
        )
        db.add(job)
        await db.flush()

        invited_at = SAMPLE_INVITED
        students, cands = [], []
        for i in range(10):
            su = User(corporate_email=f"m17.s{i}.{tag}@turin.uz", email_verified=True)
            db.add(su)
            await db.flush()
            st = await student_service.onboard(
                db, su,
                StudentOnboarding(
                    student_id_number=f"M17{i}{tag}", first_name=f"T{i}", last_name="X",
                    program_id=pid, current_gpa=3.0 + i / 10, graduation_year=2027,
                    course_year=3, employment_status=EmploymentStatus.SEEKING,
                ),
            )
            students.append(st)
            stages = _STAGES[i]
            final = stages[-1] if stages else "INVITED"
            cand = Application(
                job_id=job.id, student_id=st.id,
                candidacy_status=CandidacyStatus[final],
                invited_at=invited_at,
                shared_at=invited_at if "SHARED" in stages else None,
            )
            if final == "STARTED":
                # 0007 CHECK: STARTED uchun barcha maydon SHART
                cand.started_on = SAMPLE_STARTED
                cand.started_company_id = company.id
                cand.started_position = "Muhandis"
                cand.outcome_source = "STAFF"
                cand.outcome_recorded_by = officer.id
                cand.outcome_recorded_at = datetime.now(UTC)
            db.add(cand)
            await db.flush()
            cands.append(cand)

            prev = "INVITED"
            for s in stages:
                db.add(
                    StatusEvent(
                        entity_type="application", entity_id=cand.id,
                        old_status=prev, new_status=s, source="web",
                        reason="test" if s == "DECLINED" else None,
                    )
                )
                prev = s

            if final == "STARTED":
                # Markaz TASDIQLAGAN joylashish snapshot'i (reja §12)
                db.add(
                    EmploymentSurvey(
                        student_id=st.id, status=EmploymentStatus.EMPLOYED,
                        company_name=company.name, position="Muhandis",
                        source=SurveySource.PLACEMENT, recorded_by=officer.id,
                    )
                )
            elif i == 3:
                # Talabaning O'ZI bildirgan bandlik — TEKSHIRILMAGAN
                db.add(
                    EmploymentSurvey(
                        student_id=st.id, status=EmploymentStatus.EMPLOYED,
                        company_name="O'zi topgan MChJ", source=SurveySource.SURVEY,
                    )
                )

        # BIR talaba IKKI ro'yxatda — noyob sanoq oshmasligi kerak
        for n in (1, 2):
            cl = CandidateList(
                company_id=company.id, job_id=job.id, title=f"M17 ro'yxat {n} {tag}",
                status=ListStatus.SHARED, shared_at=invited_at,
                owner_id=officer.id, created_by=officer.id,
                # So'rovlar `candidate_lists.created_at`, a'zoliklar esa
                # `candidate_list_members.created_at` bo'yicha sanaladi.
                created_at=SAMPLE_INVITED,
            )
            db.add(cl)
            await db.flush()
            db.add(
                CandidateListMember(
                    candidate_list_id=cl.id, student_id=students[0].id,
                    candidacy_id=cands[0].id, added_by=officer.id,
                    created_at=SAMPLE_INVITED,
                )
            )
        await db.commit()
        return {
            "officer": officer.id,
            "headers": {
                "Authorization": f"Bearer {create_access_token(str(officer.id), officer.role.value)}"
            },
            "student0": students[0].id,
            "company": company.id,
        }


async def _purge(tag: str) -> None:
    async with AsyncSessionLocal() as db:
        for stmt in (
            "DELETE FROM status_events WHERE entity_id IN"
            " (SELECT id FROM applications WHERE job_id IN"
            "  (SELECT id FROM jobs WHERE title LIKE :p))",
            "DELETE FROM candidate_list_members WHERE candidate_list_id IN"
            " (SELECT id FROM candidate_lists WHERE title LIKE :p)",
            "DELETE FROM candidate_lists WHERE title LIKE :p",
            # `followup_tasks` -> `applications` bog'lami RESTRICT (reja §5):
            # kuzatuv tarixi nomzodlik bilan birga o'chib ketmasligi kerak.
            # Shuning uchun a'zolar nomzodlikdan OLDIN o'chiriladi.
            "DELETE FROM followup_tasks WHERE candidacy_id IN"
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


def _client():
    from main import app

    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1"
    )


# ── Qabul mezoni 1: 10 nomzoddan 2 tasi ish boshlagan -> natija 2 ─────────

@pytest.mark.asyncio
async def test_funnel_counts_ten_invited_two_started() -> None:
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _sample(tag)
        async with _client() as c:
            r = await c.get(
                "/admin/reports/funnel",
                headers=w["headers"],
                params={"date_from": SAMPLE_FROM, "date_to": SAMPLE_TO},
            )
            assert r.status_code == 200, r.text
            d = r.json()
            stages = {s["stage"]: s["count"] for s in d["stages"]}
            assert stages["INVITED"] == 10, stages
            assert stages["STARTED"] == 2, "reja §12 qabul mezoni buzildi"
            # Kogortadan ish boshlaganlar — `unique-counts.start_events` (davrda
            # ish boshlash) bilan bir xil nom EMAS: ma'nosi boshqa.
            assert d["cohort_started"] == 2
            assert "start_events" not in d
            assert d["unique_students"] == 10
            assert d["candidacies"] == 10
            # Foiz kogorta bo'yicha: 2/10
            started = next(s for s in d["stages"] if s["stage"] == "STARTED")
            assert started["pct_of_invited"] == 20.0, started
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_skipped_stage_is_not_counted_as_reached() -> None:
    """SUHBATSIZ taklif olgan nomzod "suhbat bo'ldi" deb sanalmaydi.

    Joriy holatni tartib bo'yicha solishtirsak, `OFFERED` nomzod
    `INTERVIEW` dan "o'tgan" deb hisoblanardi va suhbat konversiyasi soxta
    o'sardi. Manba — `status_events`.
    """
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _sample(tag)
        async with _client() as c:
            d = (
                await c.get(
                    "/admin/reports/funnel",
                    headers=w["headers"],
                    params={"date_from": SAMPLE_FROM, "date_to": SAMPLE_TO},
                )
            ).json()
        stages = {s["stage"]: s["count"] for s in d["stages"]}
        # Namunada: 0,1,2,3,4 suhbatga yetgan (5 ta), 6-nomzod O'TKAZIB YUBORGAN
        assert stages["INTERVIEW"] == 5, stages
        # Taklif: 0,1,2 va 6 -> 4 ta
        assert stages["OFFERED"] == 4, stages
        assert stages["CONSENTED"] == 8, stages
        assert stages["DECLINED"] == 1, stages
        assert "status_events" in d["stage_source"]
    finally:
        await _purge(tag)


# ── Qabul mezoni 2: ikki ro'yxat noyob talabani oshirmaydi ────────────────

@pytest.mark.asyncio
async def test_two_lists_do_not_inflate_unique_students() -> None:
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _sample(tag)
        async with _client() as c:
            d = (
                await c.get(
                    "/admin/reports/unique-counts",
                    headers=w["headers"],
                    params={"date_from": SAMPLE_FROM, "date_to": SAMPLE_TO},
                )
            ).json()
        # Bir talaba IKKI ro'yxatda: a'zolik 2, NOYOB talaba 1
        assert d["list_memberships"] == 2, d
        assert d["unique_students_in_lists"] == 1, "noyob talaba soni oshdi"
        # Nomzodlik va talaba SONI bu namunada teng (har talabaga bitta
        # nomzodlik), lekin o'lchamlar ALOHIDA qaytadi
        assert d["candidacies"] == 10
        assert d["unique_students_invited"] == 10
        assert d["start_events"] == 2
        assert d["unique_students_started"] == 2
    finally:
        await _purge(tag)


# ── Qabul mezoni 3: eksport dashboard bilan mos ───────────────────────────

@pytest.mark.asyncio
async def test_csv_export_matches_dashboard() -> None:
    """CSV sonlari JSON bilan AYNAN bir xil bo'lishi kerak.

    Eksport alohida SQL yozmaydi — xuddi shu servis funksiyasini chaqiradi.
    Ikkinchi so'rov yozilsa ikkisi jimgina bir-biridan uzoqlashardi.
    """
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _sample(tag)
        params = {"date_from": SAMPLE_FROM, "date_to": SAMPLE_TO}
        async with _client() as c:
            j = (
                await c.get("/admin/reports/funnel", headers=w["headers"], params=params)
            ).json()
            r = await c.get(
                "/admin/reports/funnel.csv", headers=w["headers"], params=params
            )
            assert r.status_code == 200, r.text
            assert r.headers["content-type"].startswith("text/csv")
            assert "attachment" in r.headers["content-disposition"]
            # BOM — busiz Excel o'zbek/kirill harflarini buzadi
            assert r.content.startswith(b"\xef\xbb\xbf")

        body = r.content.decode("utf-8-sig")
        lines = [
            ln for ln in body.splitlines()
            if ln.strip() and not ln.lstrip('"').startswith("#")
        ]
        header, *rows = lines
        assert header.split(",")[:2] == ["stage", "count"]
        csv_counts = {ln.split(",")[0]: int(ln.split(",")[1]) for ln in rows}
        json_counts = {s["stage"]: s["count"] for s in j["stages"]}
        assert csv_counts == json_counts, "CSV va dashboard farq qildi"
        # Sana maydoni va denominator IZOHI faylning o'zida
        assert "applications.invited_at" in body
        assert "# denominator" in body
        assert "# sana maydoni" in body
    finally:
        await _purge(tag)


# ── Bo'sh denominator ─────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_empty_denominator_returns_null_not_zero() -> None:
    """Nol denominatorli foiz `None` — 0 EMAS.

    0% deb ko'rsatish "konversiya nol" degan YOLG'ON o'qiladi; aslida
    o'lchash uchun ma'lumot yo'q.
    """
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _sample(tag)
        async with _client() as c:
            # Kelajakdagi oraliq — hech qanday hodisa yo'q
            d = (
                await c.get(
                    "/admin/reports/funnel",
                    headers=w["headers"],
                    params={"date_from": "2099-01-01", "date_to": "2099-01-02"},
                )
            ).json()
        assert d["candidacies"] == 0
        for s in d["stages"]:
            assert s["pct_of_invited"] is None, s
    finally:
        await _purge(tag)


def test_pct_helper_handles_zero() -> None:
    assert report_service._pct(2, 10) == 20.0
    assert report_service._pct(0, 10) == 0.0
    assert report_service._pct(0, 0) is None
    assert report_service._pct(5, 0) is None


# ── Manba ajratmasi (reja §12) ────────────────────────────────────────────

@pytest.mark.asyncio
async def test_students_report_splits_confirmed_and_self_reported() -> None:
    """Markaz tasdiqlagan joylashish va o'zi bildirgan bandlik ALOHIDA."""
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _sample(tag)
        async with _client() as c:
            d = (
                await c.get(
                    "/admin/reports/students",
                    headers=w["headers"],
                    params={"group_by": "course_year"},
                )
            ).json()
        assert d["group_by"] == "course_year"
        assert d["group_field"] == "students.cohort_year (joriy kurs, 5 = bitirgan)"
        assert d["date_field"] is None, "holat kesimida sana filtri bo'lmasligi kerak"
        row = next(r for r in d["rows"] if r["label"] == "3")
        # 2 ta markaz tasdiqlagan (STARTED) + 1 ta o'zi bildirgan
        assert row["employed_confirmed"] == 2, row
        assert row["employed_self_reported"] == 1, row
        assert row["employed"] == 3, row
        assert row["students"] >= 10
        assert row["employment_rate_pct"] is not None
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_companies_report_counts_seats_and_outcomes() -> None:
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _sample(tag)
        async with _client() as c:
            d = (
                await c.get(
                    "/admin/reports/companies", headers=w["headers"],
                    params={"date_from": SAMPLE_FROM, "date_to": SAMPLE_TO},
                )
            ).json()
        row = next(r for r in d["rows"] if tag in r["company"])
        assert row["requests"] == 2, row       # ikki ro'yxat = ikki so'rov
        assert row["seats"] == 5, row          # jobs.headcount
        # Namunada `shared_at` to'lgan nomzodliklar: 0..6 = 7 ta
        assert row["shared_candidacies"] == 7, row
        assert row["started_events"] == 2, row
        assert row["started_students"] == 2, row
        # Har ustun O'Z sanasi bo'yicha — javobda yozilgan
        assert isinstance(d["date_field"], dict)
        assert "solishtirilmaydi" in d["denominator"]
    finally:
        await _purge(tag)


# ── Ruxsat: eksport UI bilan BIR XIL ──────────────────────────────────────

@pytest.mark.asyncio
async def test_export_uses_same_permission_as_dashboard() -> None:
    """Talaba ham dashboardni, ham CSV'ni OLA OLMAYDI (reja §12)."""
    tag = uuid.uuid4().hex[:8]
    try:
        await _sample(tag)
        async with AsyncSessionLocal() as db:
            su = (
                await db.execute(
                    text(
                        "SELECT id, role FROM users WHERE corporate_email LIKE :u"
                        " AND role = 'STUDENT' LIMIT 1"
                    ),
                    {"u": f"%{tag}@turin.uz"},
                )
            ).one()
        sh = {"Authorization": f"Bearer {create_access_token(str(su[0]), su[1])}"}
        async with _client() as c:
            for path in (
                "/admin/reports/funnel",
                "/admin/reports/funnel.csv",
                "/admin/reports/students",
                "/admin/reports/companies.csv",
            ):
                r = await c.get(path, headers=sh)
                assert r.status_code == 403, f"{path}: {r.status_code}"
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_unknown_csv_report_is_404_with_list() -> None:
    """Noma'lum hisobot nomi — 404 va MAVJUDLARI ro'yxati bilan."""
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _sample(tag)
        async with _client() as c:
            r = await c.get("/admin/reports/mavjudemas.csv", headers=w["headers"])
            assert r.status_code == 404
            assert "funnel" in r.json()["detail"]
    finally:
        await _purge(tag)


# ── Sana filtri semantikasi ───────────────────────────────────────────────

@pytest.mark.asyncio
async def test_date_to_is_inclusive() -> None:
    """`date_to` KIRADI: bugungi hodisa "bugun" hisobotida ko'rinishi kerak.

    `<=` bilan solishtirilsa kunning 00:00 dan keyingi hammasi tushib
    qolardi va "bugungi" hisobot bo'sh chiqardi.
    """
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _sample(tag)
        async with _client() as c:
            # Ish boshlash sanasi — KECHA
            same_day = str(SAMPLE_STARTED)
            d = (
                await c.get(
                    "/admin/reports/unique-counts",
                    headers=w["headers"],
                    params={"date_from": same_day, "date_to": same_day},
                )
            ).json()
        assert d["start_events"] == 2, d
    finally:
        await _purge(tag)


# ── Arizalar va xodimlar hisoboti ─────────────────────────────────────────
#
# Bu ikki hisobot boshida testsiz qolgan edi va smoke testda SQL xatosi
# chiqdi: `coalesce(a, b, '—')` SELECT va GROUP BY da ikki marta yozilganda
# asyncpg har birini alohida bind parametr qiladi, PostgreSQL esa ularni
# boshqa ifoda deb ko'rib "must appear in the GROUP BY clause" beradi.
# Endi ikkalasi ham chaqiriladi — regressiya to'ri shu.

async def _requests_sample(tag: str) -> dict:
    from app.models.enums import RequestStatus, RequestType
    from app.models.placement import EmploymentRequest

    async with AsyncSessionLocal() as db:
        officer = User(
            corporate_email=f"m17r.o.{tag}@turin.uz", email_verified=True,
            username=f"m17r{tag}", role=UserRole.PLACEMENT_OFFICER,
        )
        db.add(officer)
        await db.flush()
        pid = await program_id(db)
        # `submitted_at` — TARIXIY oynada (sana filtri shu bo'yicha), lekin
        # `due_at` HAQIQIY vaqtga nisbatan: "kechikkan" hisobi `now()` bilan
        # solishtiriladi. Ikkisini aralashtirsak tarixiy `due_at` hammasini
        # kechikkan qilib qo'yardi va test har safar boshqa natija berardi.
        real_now = datetime.now(UTC)
        now = SAMPLE_INVITED
        for i in range(4):
            su = User(corporate_email=f"m17r.s{i}.{tag}@turin.uz", email_verified=True)
            db.add(su)
            await db.flush()
            st = await student_service.onboard(
                db, su,
                StudentOnboarding(
                    student_id_number=f"M17R{i}{tag}", first_name=f"R{i}", last_name="Y",
                    program_id=pid, current_gpa=3.2, graduation_year=2027,
                    employment_status=EmploymentStatus.SEEKING,
                ),
            )
            # 0,1 — biriktirilgan; 2 — biriktirilgan va kechikkan; 3 — EGASIZ
            assigned = officer.id if i < 3 else None
            db.add(
                EmploymentRequest(
                    student_id=st.id, type=RequestType.JOB,
                    status=RequestStatus.CLOSED if i == 0 else RequestStatus.SUBMITTED,
                    submitted_at=now - timedelta(days=3),
                    closed_at=now - timedelta(days=1) if i == 0 else None,
                    # `ck_requests_closed_needs_reason` (0005): yopilgan
                    # arizada sabab MAJBURIY.
                    closure_reason="Talaba ish topdi" if i == 0 else None,
                    due_at=(
                        real_now - timedelta(days=1)
                        if i == 2
                        else real_now + timedelta(days=30)
                    ),
                    assigned_to=assigned,
                    idempotency_key=f"m17r:{tag}:{i}",
                )
            )
        await db.commit()
        return {
            "headers": {
                "Authorization": f"Bearer {create_access_token(str(officer.id), officer.role.value)}"
            },
            "username": officer.username,
        }


async def _purge_requests(tag: str) -> None:
    async with AsyncSessionLocal() as db:
        for stmt in (
            "DELETE FROM employment_requests WHERE student_id IN"
            " (SELECT id FROM students WHERE student_id_number LIKE :s)",
            "DELETE FROM employment_surveys WHERE student_id IN"
            " (SELECT id FROM students WHERE student_id_number LIKE :s)",
            "DELETE FROM students WHERE student_id_number LIKE :s",
            "DELETE FROM notification_outbox WHERE recipient_user_id IN (SELECT id FROM users WHERE corporate_email LIKE :u)",
            "DELETE FROM users WHERE corporate_email LIKE :u",
        ):
            await db.execute(text(stmt), {"s": f"%{tag}", "u": f"%{tag}@turin.uz"})
        await db.commit()


@pytest.mark.asyncio
async def test_requests_report_groups_and_counts_unassigned() -> None:
    """Egasiz ariza ALOHIDA ko'rinadi — jimgina yo'qolmasligi kerak."""
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _requests_sample(tag)
        async with _client() as c:
            r = await c.get(
                "/admin/reports/requests",
                headers=w["headers"],
                params={"date_from": SAMPLE_FROM, "date_to": SAMPLE_TO},
            )
            assert r.status_code == 200, r.text
            d = r.json()
        assert d["total"] >= 4
        assert d["by_status"].get("SUBMITTED", 0) >= 3
        assert d["by_status"].get("CLOSED", 0) >= 1
        # Egasiz ariza — "—" kaliti ostida
        assert d["by_assignee"].get("—", 0) >= 1, d["by_assignee"]
        assert d["by_assignee"].get(w["username"], 0) == 3, d["by_assignee"]
        assert d["unassigned"] >= 1
        assert d["overdue_open"] >= 1
        assert d["avg_review_hours"] is not None
        assert "employment_requests.submitted_at" in d["date_field"]
    finally:
        await _purge_requests(tag)


@pytest.mark.asyncio
async def test_staff_report_counts_completion_and_overdue() -> None:
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _requests_sample(tag)
        async with _client() as c:
            d = (
                await c.get(
                    "/admin/reports/staff",
                    headers=w["headers"],
                    params={"date_from": SAMPLE_FROM, "date_to": SAMPLE_TO},
                )
            ).json()
        row = next(r for r in d["rows"] if r["staff"] == w["username"])
        assert row["assigned"] == 3, row
        assert row["closed"] == 1, row
        assert row["open"] == 2, row
        assert row["overdue_open"] == 1, row
        assert row["completion_pct"] == 33.3, row
        assert row["avg_close_hours"] is not None
        # Biriktirish PAYTI saqlanmasligi — chegara javobda yozilgan
        assert "biriktirish" in d["caveat"].lower()
    finally:
        await _purge_requests(tag)
