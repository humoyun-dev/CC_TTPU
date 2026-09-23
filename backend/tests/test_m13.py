"""Bosqich 3 — tashqi AI'ga yuborish siyosati (reja §9).

    docker compose run --rm api pytest -q tests/test_m13.py

Siyosat: tashqi modelga vakansiya MAZMUNI ketadi, ATRIBUTSIYA ketmaydi.

Nega kerak edi: talaba tomoni allaqachon niqoblangan (`mask_student_profile` +
anon token), vakansiya tomoni esa UCHALA yo'ldan ham korxona nomini va to'liq
tavsifni o'z holicha yuborardi — embedding, LLM saralash va skill-gap.

Bu testlar korxona nomining KETMAGANINI tekshiradi, lekin shu bilan birga
mazmun QOLGANINI ham: faqat "nom yo'q" deb tekshirsak, hammasini bo'sh satrga
almashtirgan regressiya ham o'tib ketardi.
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
from sqlalchemy import text  # noqa: E402

from _helpers import program_id  # noqa: E402
from app.ai_pipeline.pii_masker import COMPANY_PLACEHOLDER, mask_company  # noqa: E402
from app.ai_pipeline.schemas import CandidateMatchResult  # noqa: E402
from app.core import tokens  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.models.enums import EmploymentStatus, UserRole, Visibility  # noqa: E402
from app.models.job import Job  # noqa: E402
from app.models.user import User  # noqa: E402
from app.schemas.job import JobCreate  # noqa: E402
from app.schemas.student import StudentOnboarding  # noqa: E402
from app.services import assistant_service, job_service, student_service  # noqa: E402

# Bu nom testda "sizmasligi kerak" belgisi — tasodifan boshqa matnda uchramaydi.
COMPANY = "Maxfiy Korxona Holding"
# Tavsifda korxona nomi BOSHQA registrda va BIR bo'shliq bilan yozilgan;
# korxona yozuvida esa ikkita bo'shliq bor. Ikkalasi ham tutilishi kerak.
DESCRIPTION = (
    "maxfiy  korxona holding uchun Python va PostgreSQL bo'yicha muhandis kerak. "
    "Aloqa: hr@maxfiy.uz, +998901112233."
)


@pytest.fixture(autouse=True)
async def _reset_loop_bound_singletons():
    yield
    from app.core.database import engine

    await engine.dispose()
    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None


class _Recorder:
    """Provayder o'rniga — tashqariga KETGAN hamma matnni yozib oladi.

    `test_m3._RecordingProvider` faqat `candidate_context` ni yozadi, ya'ni
    korxona sizishini u tutmaydi — shuning uchun alohida qayd qiluvchi.
    """

    def __init__(self) -> None:
        self.sent: list[str] = []

    async def embed_text(self, text: str) -> list[float]:
        self.sent.append(text)
        return [0.01] * settings.EMBEDDING_DIM

    async def chat(self, *, messages, system=None, language="uz", temperature=None) -> str:
        self.sent.extend(m.content for m in messages)
        if system:
            self.sent.append(system)
        return "yo'l xaritasi"

    async def score_candidate(self, *, job_context, candidate_context, language="uz"):
        self.sent.append(repr(job_context))
        self.sent.append(repr(candidate_context))
        return CandidateMatchResult(semantic_score=70.0, reasoning="mos")

    @property
    def blob(self) -> str:
        return "\n".join(self.sent)


async def _purge(tag: str) -> None:
    async with AsyncSessionLocal() as db:
        await db.execute(
            text(
                "DELETE FROM applications WHERE job_id IN"
                " (SELECT id FROM jobs WHERE title LIKE :p)"
            ),
            {"p": f"%{tag}"},
        )
        await db.execute(text("DELETE FROM jobs WHERE title LIKE :p"), {"p": f"%{tag}"})
        for stmt in (
            "DELETE FROM employment_surveys WHERE student_id IN"
            " (SELECT id FROM students WHERE user_id IN"
            "  (SELECT id FROM users WHERE corporate_email LIKE :p))",
            "DELETE FROM student_skills WHERE student_id IN"
            " (SELECT id FROM students WHERE user_id IN"
            "  (SELECT id FROM users WHERE corporate_email LIKE :p))",
            "DELETE FROM students WHERE user_id IN"
            " (SELECT id FROM users WHERE corporate_email LIKE :p)",
            "DELETE FROM notification_outbox WHERE recipient_user_id IN (SELECT id FROM users WHERE corporate_email LIKE :p)",
            "DELETE FROM users WHERE corporate_email LIKE :p",
        ):
            await db.execute(text(stmt), {"p": f"%{tag}@turin.uz"})
        await db.commit()


def _assert_no_attribution(blob: str) -> None:
    """Korxona nomi hech qanday shaklda chiqmasligi kerak."""
    low = blob.lower()
    assert "maxfiy" not in low, "korxona nomi tashqi AI'ga ketdi"
    assert "holding" not in low, "korxona nomining bo'lagi tashqi AI'ga ketdi"
    assert "hr@maxfiy.uz" not in low, "aloqa pochtasi ketdi"
    assert "+998901112233" not in blob, "aloqa telefoni ketdi"


def _assert_content_survived(blob: str) -> None:
    """Mazmun QOLISHI kerak — aks holda niqob moslashtirishni o'ldiradi."""
    assert "Python" in blob
    assert "PostgreSQL" in blob
    assert COMPANY_PLACEHOLDER in blob or "muhandis" in blob


# ── 1. Embedding yo'li ─────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_job_embedding_text_carries_no_company(monkeypatch) -> None:
    """`embed_text` ga ketadigan matn korxona nomini OLIB CHIQMAYDI.

    Vakansiya HAQIQIY yo'l bo'ylab yaratiladi, so'ng vektor WORKER
    chaqiradigan funksiya bilan quriladi (`build_embedding`) — matn
    quruvchini alohida chaqirmaymiz, ya'ni ular orasidagi uzilish ham
    tutiladi.

    Vektor yaratishda HISOBLANMAYDI: AI chaqiruvi so'rov yo'lidan
    chiqarilgan (migratsiya 0013) va pastdagi test buni qulflaydi.
    """
    tag = uuid.uuid4().hex[:8]
    rec = _Recorder()
    monkeypatch.setattr(job_service, "get_ai_provider", lambda: rec)
    try:
        async with AsyncSessionLocal() as db:
            officer = User(
                corporate_email=f"m13.o.{tag}@turin.uz", email_verified=True,
                role=UserRole.PLACEMENT_OFFICER,
            )
            db.add(officer)
            await db.flush()
            job = await job_service.create(
                db, officer,
                JobCreate(
                    company_name=COMPANY, title=f"Muhandis {tag}",
                    target_program_id=await program_id(db), description=DESCRIPTION,
                    required_skills=["Python", "PostgreSQL"], min_gpa=3.0,
                    visibility=Visibility.PRIVATE,
                ),
            )
            await db.commit()
            await job_service.build_embedding(db, job)

        assert rec.sent, "embed_text umuman chaqirilmadi"
        _assert_no_attribution(rec.blob)
        _assert_content_survived(rec.blob)
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_create_does_not_call_ai_in_the_request(monkeypatch) -> None:
    """Vakansiya yaratish TASHQI AI XIZMATIGA chiqmaydi.

    Embedding tashqi xizmatga tarmoq chaqiruvi (odatda 200-800 ms). U
    yozish yo'lida qolsa: eng tez saqlash ham AI qancha javob bersa
    shuncha kutadi, kutayotgan so'rov worker'ni va DB ulanishini band
    qiladi, va AI rate-limit bersa buni FOYDALANUVCHI ko'radi — garchi
    vektor uning ishiga aloqador bo'lmasa ham.

    Endi yozish faqat BELGI qo'yadi, vektorni worker hisoblaydi.
    """
    tag = uuid.uuid4().hex[:8]
    rec = _Recorder()
    monkeypatch.setattr(job_service, "get_ai_provider", lambda: rec)
    try:
        async with AsyncSessionLocal() as db:
            officer = User(
                corporate_email=f"m13.o.{tag}@turin.uz", email_verified=True,
                role=UserRole.PLACEMENT_OFFICER,
            )
            db.add(officer)
            await db.flush()
            job = await job_service.create(
                db, officer,
                JobCreate(
                    company_name=COMPANY, title=f"Muhandis {tag}",
                    target_program_id=await program_id(db), description=DESCRIPTION,
                    visibility=Visibility.PRIVATE,
                ),
            )
            await db.commit()
            assert rec.sent == [], "yaratish paytida AI chaqirildi"
            assert job.embedding_stale_at is not None, "navbatga belgi qo'yilmadi"
    finally:
        await _purge(tag)


# ── 2. LLM saralash yo'li ──────────────────────────────────────────────────

def test_shortlist_job_context_carries_no_company() -> None:
    """`_job_context` — bazasiz, sof funksiya."""
    from app.workers.shortlisting_tasks import _job_context

    job = Job(
        company_name=COMPANY, title=f"Muhandis {COMPANY}", description=DESCRIPTION,
        required_skills=["Python", "PostgreSQL"], preferred_skills=[], min_gpa=3.0,
        min_language_level=None,
    )
    ctx = _job_context(job, "Kompyuter injiniringi")

    assert ctx["company"] == COMPANY_PLACEHOLDER
    _assert_no_attribution(repr(ctx))
    _assert_content_survived(repr(ctx))
    # Ball uchun kerakli maydonlar joyida qolgan
    assert ctx["required_skills"] == ["Python", "PostgreSQL"]
    assert ctx["program"] == "Kompyuter injiniringi"
    assert ctx["min_gpa"] == 3.0


# ── 3. Skill-gap yo'li ─────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_skill_gap_prompt_carries_no_company(monkeypatch) -> None:
    """Talabaga ko'rinadigan OCHIQ vakansiya ham atributsiyasiz ketadi.

    Yo'l qo'riqchisi (Bosqich 3) yopiq vakansiyani to'sadi, lekin ochiq
    vakansiyaning korxona nomi shu promptda baribir tashqariga chiqardi —
    qo'riqchi buni qoplamaydi.
    """
    tag = uuid.uuid4().hex[:8]
    rec = _Recorder()
    monkeypatch.setattr(assistant_service, "get_ai_provider", lambda: rec)
    # Embedding chaqirig'i ham shu testda ketadi — tarmoqqa chiqmasin.
    monkeypatch.setattr(job_service, "get_ai_provider", lambda: _Recorder())
    monkeypatch.setattr(student_service, "get_ai_provider", lambda: _Recorder())
    try:
        async with AsyncSessionLocal() as db:
            officer = User(
                corporate_email=f"m13.o.{tag}@turin.uz", email_verified=True,
                role=UserRole.PLACEMENT_OFFICER,
            )
            su = User(corporate_email=f"m13.s.{tag}@turin.uz", email_verified=True)
            db.add_all([officer, su])
            await db.flush()
            await student_service.onboard(
                db, su,
                StudentOnboarding(
                    student_id_number=f"M13{tag}", first_name="A", last_name="B",
                    program_id=await program_id(db), current_gpa=3.5,
                    graduation_year=2027, employment_status=EmploymentStatus.SEEKING,
                ),
            )
            job = await job_service.create(
                db, officer,
                JobCreate(
                    company_name=COMPANY, title=f"Muhandis {tag}",
                    target_program_id=await program_id(db), description=DESCRIPTION,
                    required_skills=["Python", "PostgreSQL"], min_gpa=3.0,
                    visibility=Visibility.PUBLIC,
                ),
            )
            await db.commit()
            job_id = job.id
            user_id = su.id

        async with AsyncSessionLocal() as db:
            viewer = await db.get(User, user_id)
            out = await assistant_service.skill_gap(db, viewer, job_id)

        assert out.roadmap == "yo'l xaritasi"
        assert rec.sent, "chat umuman chaqirilmadi"
        _assert_no_attribution(rec.blob)
        _assert_content_survived(rec.blob)
    finally:
        await _purge(tag)


# ── 4. Niqobning chegaralari (ATAYLAB shunday) ─────────────────────────────

def test_mask_company_edge_cases() -> None:
    assert mask_company("EPAM Systems da ish", "EPAM  Systems") == f"{COMPANY_PLACEHOLDER} da ish"
    assert mask_company("epam systems da ish", "EPAM Systems") == f"{COMPANY_PLACEHOLDER} da ish"
    # Qisqa nomga TEGILMAYDI — "Uz" boshqa so'z ichida uchraydi
    assert mask_company("Uzbekistonda ishlash", "Uz") == "Uzbekistonda ishlash"
    assert mask_company("", "EPAM") == ""
    assert mask_company("matn", None) == "matn"
    # Regex metabelgilari nom ichida bo'lsa yiqilmaydi
    assert mask_company("C++ Group da ish", "C++ Group") == f"{COMPANY_PLACEHOLDER} da ish"


def test_mask_company_does_not_scrub_partial_tokens() -> None:
    """Bo'lakli evristika ATAYLAB yo'q — chegara shu yerda qulflangan.

    "Data Group" korxonasining tavsifidan `data` so'zini ham qirqsak, embedding
    aynan eng muhim kasbiy atamasini yo'qotardi. Kimdir "yaxshilash" niyatida
    bo'lakli qirqishni qo'shsa, bu test yiqiladi va u avval shu savolga javob
    berishi kerak: moslashtirish sifati qancha pasayadi?
    """
    got = mask_company("Data Group izlaydi: data engineer, data pipeline", "Data Group")
    assert got == f"{COMPANY_PLACEHOLDER} izlaydi: data engineer, data pipeline"
    assert "data engineer" in got


# ── 5. Ruxsat ERISHILADIGANLIGI (UI/backend mosligi) ───────────────────────

@pytest.mark.asyncio
async def test_head_can_reach_request_queue_and_catalog() -> None:
    """Matritsa huquq berган bo'lsa, u UI orqali ERISHILADIGAN bo'lishi kerak.

    Ikki teshik shu testda qulflanadi:

    1. `DEPARTMENT_HEAD` da `STAFF_TASK_ASSIGN` bor (qaror R), lekin navbat
       `REQUEST_REVIEW` bilan qo'riqlanardi — rahbar tayinlay olardi, lekin
       tayinlash uchun ariza ID'sini QAYDAN olishini bilmasdi.
    2. `DEPARTMENT_HEAD` da `CATALOG_WRITE` bor, lekin admin qobig'i rollarni
       qo'lda sanab faqat officer/admin ni kiritardi — ya'ni katalogni
       to'ldirishi kerak bo'lgan odam tizimga kira olmasdi.

    `/auth/me` ruxsatlar ro'yxatini qaytarishi ham shu yerda tekshiriladi:
    UI matritsani takrorlamasligi uchun shu ro'yxatga tayanadi.
    """
    import httpx

    from app.core.security import create_access_token
    from main import app

    tag = uuid.uuid4().hex[:8]
    async with AsyncSessionLocal() as db:
        head = User(
            corporate_email=f"m13.h.{tag}@turin.uz", email_verified=True,
            role=UserRole.DEPARTMENT_HEAD,
        )
        student_user = User(corporate_email=f"m13.st.{tag}@turin.uz", email_verified=True)
        db.add_all([head, student_user])
        await db.flush()
        await db.commit()
        h_tok = create_access_token(str(head.id), head.role.value)
        s_tok = create_access_token(str(student_user.id), student_user.role.value)
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1"
        ) as c:
            hh = {"Authorization": f"Bearer {h_tok}"}

            me = await c.get("/auth/me", headers=hh)
            assert me.status_code == 200
            perms = me.json()["permissions"]
            assert "STAFF_TASK_ASSIGN" in perms
            assert "CATALOG_WRITE" in perms
            # Rahbar vakansiya YOZMAYDI — ro'yxat huquq bermagan narsani ham
            # qaytarib qo'ymasligi kerak.
            assert "JOB_WRITE" not in perms

            # 1-teshik: navbat
            q = await c.get("/admin/requests", headers=hh)
            assert q.status_code == 200, "rahbar arizalar navbatini ko'rmadi"

            # 2-teshik: katalog boshqaruvi
            cat = await c.get("/catalog/PROGRAM", headers=hh)
            assert cat.status_code == 200, "rahbar katalogni boshqara olmadi"

            # Talabada ro'yxat BO'SH — xodim UI'si uni kiritmaydi
            sm = await c.get("/auth/me", headers={"Authorization": f"Bearer {s_tok}"})
            assert sm.json()["permissions"] == []
            # va navbat unga yopiq
            sq = await c.get("/admin/requests", headers={"Authorization": f"Bearer {s_tok}"})
            assert sq.status_code == 403
    finally:
        await _purge(tag)


# ── 6. Taklif qilingan yopiq vakansiya — HTTP yo'li ────────────────────────

@pytest.mark.asyncio
async def test_invited_student_can_read_private_job_over_http() -> None:
    """Servis qatlamidagi ruxsat HTTP orqali ERISHILADIGAN bo'lishi kerak.

    `visible_jobs()` taklif qilingan talabaga yopiq vakansiyani o'qishga ruxsat
    beradi va buni `test_m12` servis darajasida tekshiradi — lekin
    `GET /jobs/{id}` yo'li YO'Q edi, ya'ni ruxsat amalda o'lik edi: talaba
    "arizalarim"da taklifni ko'rardi-yu, talablarni bila olmasdi.

    Shu bilan birga TAKLIF QILINMAGAN talaba uchun javob mavjud bo'lmagan ID
    bilan bir xil qolishi ham tekshiriladi.
    """
    import httpx

    from app.core.security import create_access_token
    from app.models.application import Application
    from app.models.enums import CandidacyStatus
    from main import app

    tag = uuid.uuid4().hex[:8]
    async with AsyncSessionLocal() as db:
        officer = User(
            corporate_email=f"m13.o.{tag}@turin.uz", email_verified=True,
            role=UserRole.PLACEMENT_OFFICER,
        )
        invited_user = User(corporate_email=f"m13.in.{tag}@turin.uz", email_verified=True)
        other_user = User(corporate_email=f"m13.ot.{tag}@turin.uz", email_verified=True)
        db.add_all([officer, invited_user, other_user])
        await db.flush()
        pid = await program_id(db)
        invited = await student_service.onboard(
            db, invited_user,
            StudentOnboarding(
                student_id_number=f"M13A{tag}", first_name="A", last_name="B",
                program_id=pid, current_gpa=3.5, graduation_year=2027,
                employment_status=EmploymentStatus.SEEKING,
            ),
        )
        await student_service.onboard(
            db, other_user,
            StudentOnboarding(
                student_id_number=f"M13B{tag}", first_name="C", last_name="D",
                program_id=pid, current_gpa=3.5, graduation_year=2027,
                employment_status=EmploymentStatus.SEEKING,
            ),
        )
        private = Job(
            created_by=officer.id, company_name=f"Priv {tag}", title=f"Muhandis {tag}",
            target_program_id=pid, description="Yopiq vakansiya talablari",
            visibility=Visibility.PRIVATE,
        )
        db.add(private)
        await db.flush()
        from datetime import UTC, datetime

        db.add(
            Application(
                job_id=private.id, student_id=invited.id,
                candidacy_status=CandidacyStatus.INVITED, invited_at=datetime.now(UTC),
            )
        )
        await db.commit()
        job_id = private.id
        in_tok = create_access_token(str(invited_user.id), invited_user.role.value)
        ot_tok = create_access_token(str(other_user.id), other_user.role.value)
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1"
        ) as c:
            # Taklif qilingan talaba — KO'RADI
            r = await c.get(f"/jobs/{job_id}", headers={"Authorization": f"Bearer {in_tok}"})
            assert r.status_code == 200, "taklif qilingan talaba yopiq vakansiyani ko'rmadi"
            body = r.json()
            assert body["title"] == f"Muhandis {tag}"
            assert "Yopiq vakansiya talablari" in body["description"]
            # `visibility` maydoni CHIQMAYDI — aks holda yopiqligi oshkor bo'lardi
            assert "visibility" not in body

            # Taklif qilinmagan talaba — mavjud bo'lmagan ID bilan BIR XIL javob
            oh = {"Authorization": f"Bearer {ot_tok}"}
            denied = await c.get(f"/jobs/{job_id}", headers=oh)
            absent = await c.get(f"/jobs/{uuid.uuid4()}", headers=oh)
            assert denied.status_code == absent.status_code == 404
            assert denied.json() == absent.json(), "javoblar farq qildi — orakul"
    finally:
        await _purge(tag)
