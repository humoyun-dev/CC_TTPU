"""Sig'im: og'ir ish SO'ROVDAN TASHQARIDA bajariladi.

    docker compose run --rm api pytest -q tests/test_m29.py

Reja: "bitta yaratish buyrug'i — tizim hammasini bajaradi, lekin O'SHA
PAYTDA emas". Yozish yo'li tez va tashqi xizmatga bog'liq bo'lmasligi
kerak, aks holda ommaviy kunda navbat o'sha yerda to'planadi.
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
from app.core import tokens  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.models.enums import EmploymentStatus  # noqa: E402
from app.models.student import Student  # noqa: E402
from app.models.user import User  # noqa: E402
from app.schemas.student import StudentOnboarding  # noqa: E402
from app.services import job_service, student_service  # noqa: E402


@pytest.fixture(autouse=True)
async def _dispose():
    yield
    from app.core.database import engine

    await engine.dispose()
    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None


async def _purge(tag: str) -> None:
    async with AsyncSessionLocal() as db:
        for q in (
            "DELETE FROM employment_surveys WHERE student_id IN (SELECT id FROM"
            " students WHERE user_id IN (SELECT id FROM users WHERE"
            " corporate_email LIKE :u))",
            "DELETE FROM students WHERE user_id IN (SELECT id FROM users WHERE"
            " corporate_email LIKE :u)",
            "DELETE FROM notification_outbox WHERE recipient_user_id IN (SELECT id FROM users WHERE corporate_email LIKE :u)",
            "DELETE FROM users WHERE corporate_email LIKE :u",
        ):
            await db.execute(text(q), {"u": f"%{tag}@turin.uz"})
        await db.commit()


async def _make_oldest(sid: uuid.UUID) -> None:
    """Qatorni navbat BOSHIGA qo'yadi: test bazasida boshqa eskirgan qatorlar
    bo'lishi mumkin, worker esa eng eskisidan boshlaydi."""
    async with AsyncSessionLocal() as db:
        await db.execute(
            text("UPDATE students SET embedding_stale_at = '2000-01-01' WHERE id = :i"),
            {"i": sid},
        )
        await db.commit()


async def _onboard(tag: str) -> uuid.UUID:
    async with AsyncSessionLocal() as db:
        u = User(corporate_email=f"m29.{tag}@turin.uz", email_verified=True)
        db.add(u)
        await db.flush()
        st = await student_service.onboard(
            db, u,
            StudentOnboarding(
                student_id_number=f"M29{tag}", first_name="A", last_name="B",
                program_id=await program_id(db), current_gpa=3.4,
                graduation_year=2027, employment_status=EmploymentStatus.SEEKING,
            ),
        )
        await db.commit()
        return st.id


@pytest.mark.asyncio
async def test_onboarding_defers_the_ai_call(monkeypatch) -> None:
    """Anketa saqlashda AI chaqirilmaydi — faqat NAVBATGA belgi qo'yiladi.

    Talaba anketani saqlaganda tashqi AI xizmati qancha javob bersa
    shuncha kutardi va o'sha vaqt davomida worker ham, DB ulanishi ham
    band turardi.
    """
    calls: list[str] = []

    class _Boom:
        async def embed_text(self, text_: str):
            calls.append(text_)
            raise AssertionError("so'rov ichida AI chaqirildi")

    monkeypatch.setattr(student_service, "get_ai_provider", lambda: _Boom())

    tag = uuid.uuid4().hex[:8]
    try:
        sid = await _onboard(tag)
        async with AsyncSessionLocal() as db:
            st = await db.get(Student, sid)
            assert st.embedding_stale_at is not None, "navbatga belgi qo'yilmadi"
            assert st.profile_embedding is None
        assert calls == []
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_worker_fills_the_queue(monkeypatch) -> None:
    """Worker navbatni bo'shatadi va belgini TOZALAYDI."""
    from app.workers import embedding_tasks

    vec = [0.01] * 768

    class _Fake:
        async def embed_text(self, text_: str):
            return list(vec)

    # IKKALA servis ham almashtiriladi: `_tick_once` talabalarni ham,
    # vakansiyalarni ham oladi. Faqat bittasi almashtirilsa test HAQIQIY
    # AI xizmatiga chiqib ketadi va tarmoq timeout'ida osilib qoladi
    # (aynan shunday bo'ldi — sinov 9 sekunddan 7 daqiqaga cho'zildi).
    monkeypatch.setattr(student_service, "get_ai_provider", lambda: _Fake())
    monkeypatch.setattr(job_service, "get_ai_provider", lambda: _Fake())

    tag = uuid.uuid4().hex[:8]
    try:
        sid = await _onboard(tag)
        await embedding_tasks._tick_once()
        async with AsyncSessionLocal() as db:
            st = await db.get(Student, sid)
            assert st.embedding_stale_at is None, "belgi tozalanmadi"
            assert st.profile_embedding is not None, "vektor yozilmadi"
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_failed_row_goes_to_the_back_of_the_queue(monkeypatch) -> None:
    """AI javob bermasa qator NAVBAT OXIRIGA suriladi, yo'qolmaydi.

    Belgi tozalansa vektor abadiy yo'q bo'lardi; belgi joyida qolsa
    zaharli qator har tikda birinchi bo'lib olinib, qolganlari hech
    qachon navbatga kelmasdi (starvation). Shuning uchun `now()` ga
    suriladi.
    """
    from app.workers import embedding_tasks

    class _Down:
        async def embed_text(self, text_: str):
            raise RuntimeError("AI xizmati javob bermadi")

    monkeypatch.setattr(student_service, "get_ai_provider", lambda: _Down())
    monkeypatch.setattr(job_service, "get_ai_provider", lambda: _Down())

    tag = uuid.uuid4().hex[:8]
    try:
        sid = await _onboard(tag)
        # Worker birinchi xatoda to'xtaydi — bizning qator BIRINCHI olinsin.
        await _make_oldest(sid)
        async with AsyncSessionLocal() as db:
            before = (await db.get(Student, sid)).embedding_stale_at

        done = await embedding_tasks._tick_once()
        assert done["failed"] >= 1

        async with AsyncSessionLocal() as db:
            st = await db.get(Student, sid)
            assert st.embedding_stale_at is not None, "navbatdan tushib qoldi"
            assert st.embedding_stale_at > before, "navbat oxiriga surilmadi"
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_drain_stops_at_the_first_failure(monkeypatch) -> None:
    """AI javob bermasa tik qolgan qatorlarga URILMAYDI.

    TOPILGAN (2026-10, prod): eski bazadan ko'chirilgan talabalar navbatga
    tushdi, bepul kvota ~10 daqiqada tugadi, worker esa har daqiqada 50
    talaba + 50 vakansiyaga urilib turdi. Rad javoblari ham ichki kunlik
    byudjetdan (`AI_DAILY_CALL_LIMIT`) yeydi — u tugasa chat va saralash
    ham to'xtardi.
    """
    from app.workers import embedding_tasks

    calls: list[str] = []

    class _Down:
        async def embed_text(self, text_: str):
            calls.append(text_)
            raise RuntimeError("429 RESOURCE_EXHAUSTED")

    monkeypatch.setattr(student_service, "get_ai_provider", lambda: _Down())
    monkeypatch.setattr(job_service, "get_ai_provider", lambda: _Fine())

    tags = [uuid.uuid4().hex[:8] for _ in range(2)]
    try:
        for t in tags:
            await _make_oldest(await _onboard(t))
        done = await embedding_tasks._tick_once()
        assert len(calls) == 1, f"birinchi xatodan keyin {len(calls)} marta urildi"
        assert done["failed"] == 1
    finally:
        for t in tags:
            await _purge(t)


class _Fine:
    async def embed_text(self, text_: str):
        return [0.01] * 768


@pytest.mark.asyncio
async def test_old_vector_survives_a_failed_refresh(monkeypatch) -> None:
    """Yangilash muvaffaqiyatsiz bo'lsa ESKI vektor saqlanadi.

    Aks holda bio tahrirlangan talaba AI uzilishi paytida pgvector
    saralashidan butunlay tushib qolardi.
    """
    from app.workers import embedding_tasks

    ok_vec = [0.02] * 768

    class _Fake:
        async def embed_text(self, text_: str):
            return list(ok_vec)

    class _Down:
        async def embed_text(self, text_: str):
            raise RuntimeError("uzilish")

    tag = uuid.uuid4().hex[:8]
    try:
        monkeypatch.setattr(student_service, "get_ai_provider", lambda: _Fake())
        monkeypatch.setattr(job_service, "get_ai_provider", lambda: _Fake())
        sid = await _onboard(tag)
        await embedding_tasks._tick_once()

        # Profil tahrirlanadi -> qayta navbatga; AI esa o'chgan.
        async with AsyncSessionLocal() as db:
            st = await db.get(Student, sid)
            student_service._refresh_embedding(st)
            await db.commit()
        monkeypatch.setattr(student_service, "get_ai_provider", lambda: _Down())
        monkeypatch.setattr(job_service, "get_ai_provider", lambda: _Down())
        await embedding_tasks._tick_once()

        async with AsyncSessionLocal() as db:
            st = await db.get(Student, sid)
            assert st.profile_embedding is not None, "eski vektor o'chirildi"
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_shortlist_builds_a_stale_vector_itself(monkeypatch) -> None:
    """Saralash vazifasi ESKIRGAN vektorni o'zi tayyorlaydi.

    Xodim vakansiyani yaratib DARHOL saralashni bosishi mumkin — o'sha
    payt worker hali yetib bormagan bo'ladi. Vektorsiz prefiltr GPA'ga
    tushadi, ya'ni saralash sifati JIMGINA pasayardi.

    Bu yer allaqachon FON vazifasi: AI chaqiruvi hech kimni kuttirmaydi.
    """
    from app.models.company import Company
    from app.models.enums import UserRole, Visibility
    from app.models.job import Job
    from app.schemas.job import JobCreate
    from app.services import job_service
    from app.workers import shortlisting_tasks

    built: list[str] = []

    class _Fake:
        async def embed_text(self, text_: str):
            built.append(text_)
            return [0.03] * 768

    monkeypatch.setattr(job_service, "get_ai_provider", lambda: _Fake())

    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            officer = User(
                corporate_email=f"m29.o.{tag}@turin.uz", email_verified=True,
                role=UserRole.PLACEMENT_OFFICER,
            )
            db.add(officer)
            await db.flush()
            co = Company(name=f"M29 korxona {tag}", created_by=officer.id)
            db.add(co)
            await db.flush()
            job = await job_service.create(
                db, officer,
                JobCreate(
                    company_id=co.id, company_name=co.name,
                    title=f"M29 vakansiya {tag}", description="tavsif",
                    target_program_id=await program_id(db),
                    visibility=Visibility.PRIVATE,
                ),
            )
            await db.commit()
            job_id = job.id
            assert job.embedding_stale_at is not None

        await shortlisting_tasks.run_shortlist(str(job_id), top_n=1)

        async with AsyncSessionLocal() as db:
            fresh = await db.get(Job, job_id)
            assert fresh.embedding_stale_at is None, "vektor tayyorlanmadi"
            assert fresh.job_embedding is not None
        assert built, "embed_text chaqirilmadi"
    finally:
        async with AsyncSessionLocal() as db:
            for q in (
                "DELETE FROM applications WHERE job_id IN (SELECT id FROM jobs"
                " WHERE title LIKE :p)",
                "DELETE FROM jobs WHERE title LIKE :p",
                "DELETE FROM companies WHERE name LIKE :p",
            ):
                await db.execute(text(q), {"p": f"%{tag}"})
            await db.commit()
        await _purge(tag)


def test_embedding_budget_fits_the_celery_limit() -> None:
    """Vaqt budjeti BUTUN task uchun va Celery chegarasidan KICHIK.

    TOPILGAN (1-sprint qabul sinovi): budjet `_drain` ning HAR
    chaqiruviga qo'yilgandi, ular esa ikkita — talabalar va vakansiyalar.
    Eng yomon holatda 2 × 180 = 360 s, Celery `task_soft_time_limit` esa
    240 s: task `SoftTimeLimitExceeded` bilan O'LDIRILARDI va navbat
    hech qachon to'liq bo'shamasdi.

    Sinovda aynan shunday bo'ldi — AI kaliti yaroqsiz bo'lgani uchun har
    chaqiruv tarmoq timeout'igacha kutardi.
    """
    import inspect

    from app.workers import embedding_tasks
    from app.workers.celery_app import celery_app

    soft = celery_app.conf.task_soft_time_limit
    assert embedding_tasks._TIME_BUDGET_SECONDS < soft, (
        f"budjet {embedding_tasks._TIME_BUDGET_SECONDS}s >= chegara {soft}s"
    )
    # Deadline BIR MARTA hisoblanishi kerak: `_drain` uni PARAMETR sifatida
    # oladi, ichida yasamaydi.
    src = inspect.getsource(embedding_tasks._drain)
    assert "monotonic() + _TIME_BUDGET_SECONDS" not in src, (
        "`_drain` o'z deadline'ini yasayapti — bosqichlar budjetni bo'lishmaydi"
    )
    assert "deadline" in inspect.signature(embedding_tasks._drain).parameters


@pytest.mark.asyncio
async def test_abandoned_transaction_is_force_closed() -> None:
    """Tashlab ketilgan tranzaksiyani PostgreSQL O'ZI uzadi.

    SINOVDA SODIR BO'LDI: celery taski `SoftTimeLimitExceeded` bilan
    o'ldirildi va tranzaksiyasi ochiq qoldi. `SELECT ... FOR UPDATE`
    qulflari saqlanib qolgani uchun 42 DAQIQA butun tizim shu bitta
    qatorni kutdi — API ham, migratsiya ham.

    Bu test faqat SOZLAMA ulanganini tekshiradi (haqiqiy timeout'ni
    kutish testni bir daqiqaga cho'zardi). Qiymatning o'zi
    `DB_IDLE_TX_TIMEOUT_MS` da.
    """
    from sqlalchemy import text

    from app.core.config import settings

    async with AsyncSessionLocal() as db:
        got = (
            await db.execute(text("SHOW idle_in_transaction_session_timeout"))
        ).scalar_one()
        name = (await db.execute(text("SHOW application_name"))).scalar_one()

    assert got not in ("0", "0ms"), "tashlab ketilgan tranzaksiya cheksiz ushlab turadi"
    # PostgreSQL qiymatni o'zicha formatlaydi ("60000ms" -> "1min").
    assert settings.DB_IDLE_TX_TIMEOUT_MS > 0
    assert name.startswith("ttpu-"), "pg_stat_activity da jarayon nomi ko'rinmaydi"
