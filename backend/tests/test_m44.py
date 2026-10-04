"""To'liq o'qish topilmalari — 2-bosqich: xavfsizlik va xizmatlar (2026-10-04).

    docker compose exec -T api python -m pytest -q tests/test_m44.py

Har test kodda TASDIQLANGAN bitta nuqsonni qo'riqlaydi.
"""
from __future__ import annotations

import asyncio
import os
import secrets
import sys
import uuid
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
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.models.enums import UserRole, Visibility  # noqa: E402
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

    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


# ── S1: prod namunadagi sirlar bilan ishga tushmaydi ─────────────────────

def test_production_refuses_example_secrets() -> None:
    """`.env.example` dagi qiymatlar prod'da QABUL QILINMASIN.

    Bot tokeni — master kalit: u + istalgan `X-Telegram-Id` = o'sha
    foydalanuvchi. Namunadagi JWT kaliti bilan istalgan token soxtalanadi;
    MinIO kalitlari bilan (nginx `/student-documents/` ni ochadi) hujjatlar
    o'qiladi. Ilgari faqat DEBUG va SMTP tekshirilardi.
    """
    from app.core.config import Settings, _production_guard

    real = {
        "ENVIRONMENT": "production", "DEBUG": False, "SMTP_HOST": "smtp.turin.uz",
        "JWT_SECRET_KEY": secrets.token_urlsafe(48),
        "TELEGRAM_BOT_TOKEN": f"{secrets.randbelow(10**9) + 10**9}:{secrets.token_urlsafe(26)}",
        "MINIO_ACCESS_KEY": secrets.token_hex(10), "MINIO_SECRET_KEY": secrets.token_urlsafe(30),
    }
    _production_guard(Settings(**real))  # haqiqiy qiymatlar — o'tadi

    example = {
        "JWT_SECRET_KEY": "change-me-32-bytes-min-secret-key",
        "TELEGRAM_BOT_TOKEN": "0000000000:AA-your-bot-token",
        "MINIO_ACCESS_KEY": "ttpu_minio",
        "MINIO_SECRET_KEY": "ttpu_minio_secret",
    }
    for field, value in example.items():
        with pytest.raises(RuntimeError, match=field):
            _production_guard(Settings(**{**real, field: value}))
    with pytest.raises(RuntimeError, match="JWT_SECRET_KEY"):
        _production_guard(Settings(**{**real, "JWT_SECRET_KEY": "qisqa"}))
    # Staging'da tekshirilmaydi (CI va dev namunadagi qiymatlar bilan ishlaydi).
    _production_guard(Settings(**{**real, **example, "ENVIRONMENT": "staging"}))


# ── S4: kod urinishlari chegarasi parallel so'rovda ham ushlaydi ─────────

@pytest.mark.asyncio
async def test_code_attempt_limit_holds_under_parallel_burst() -> None:
    """Ilgari: avval o'qish, keyin solishtirish, keyin INCR — bir vaqtda
    yuborilgan 20 ta taxmin hammasi chegarani o'tib ketardi. Endi INCR
    birinchi: 5-urinishdan keyingi to'g'ri kod ham rad etiladi.
    """
    import redis.asyncio as aioredis

    from app.core import tokens
    from app.core.config import settings

    # BITTA ulanish: buyruqlar vazifalar boshlangan tartibda Redis'ga boradi —
    # ko'p ulanishda tartib TCP ulanish tezligiga bog'liq bo'lib test beqaror edi.
    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
    tokens._client_singleton = aioredis.Redis(
        connection_pool=aioredis.BlockingConnectionPool.from_url(
            settings.REDIS_URL, max_connections=1, decode_responses=True,
        )
    )
    subject = f"m44.{uuid.uuid4().hex}"
    code = await tokens.issue_code("m44", subject, ttl_seconds=120)
    assert code
    wrong = [f"{(int(code) + i) % 1_000_000:06d}" for i in range(1, 20)]
    results = await asyncio.gather(
        *(tokens.verify_code("m44", subject, c) for c in [*wrong, code])
    )
    try:
        assert results[-1] is False, "chegaradan keyingi to'g'ri kod qabul qilindi"
        assert not any(results[:-1])
    finally:
        await tokens.drop_code("m44", subject)


# ── S3: ASCII bo'lmagan token — 401, 500 emas ────────────────────────────

@pytest.mark.asyncio
async def test_non_ascii_bearer_token_is_rejected_not_crashing() -> None:
    async with _client() as c:
        r = await c.get(
            "/api/v1/auth/me",
            headers={"Authorization": "Bearer tokén".encode("latin-1")},
        )
    assert r.status_code in (401, 403), r.status_code


# ── S7: yopiq vakansiya nomi audit jurnaliga yozilmaydi ──────────────────

@pytest.mark.asyncio
async def test_private_job_title_is_not_written_to_audit_log() -> None:
    """`AUDIT_READ` texnik adminda bor, `JOB_READ_PRIVATE` esa yo'q — yopiq
    vakansiya nomi va korxonasi audit orqali unga ko'rinardi."""
    from app.api.v1.endpoints.admin import create_job
    from app.models.audit import AuditLog
    from app.schemas.job import JobCreate

    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            officer = User(
                corporate_email=f"m44.o.{tag}@turin.uz", email_verified=True,
                role=UserRole.PLACEMENT_OFFICER,
            )
            db.add(officer)
            await db.flush()
            job = await create_job(JobCreate(
                company_name=f"Maxfiy Korxona {tag}", title=f"Yopiq lavozim {tag}",
                target_program_id=await program_id(db), description="Ichki tanlov",
                visibility=Visibility.PRIVATE,
            ), officer, db, None)
            await db.flush()
            meta = (await db.execute(
                select(AuditLog.meta).where(AuditLog.target_id == str(job.id))
            )).scalar_one()
            await db.rollback()
        blob = repr(meta)
        assert tag not in blob, f"yopiq vakansiya ma'lumoti auditda: {meta}"
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(text("DELETE FROM users WHERE corporate_email LIKE :u"), {"u": f"%{tag}@turin.uz"})
            await db.commit()


# ── S46: /health muhitni oshkor qilmaydi ─────────────────────────────────

@pytest.mark.asyncio
async def test_health_does_not_expose_environment() -> None:
    async with _client() as c:
        r = await c.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


# ── S44: Accept-Language q-og'irliklari ──────────────────────────────────

def test_accept_language_honours_q_weights() -> None:
    from app.core.i18n import normalize_lang
    from app.models.enums import UserLanguage as L

    assert normalize_lang("fr, ru;q=0.9") is L.RU, "qo'llab-quvvatlanmagan til birinchi"
    assert normalize_lang("uz;q=0.1, en;q=0.8") is L.EN
    assert normalize_lang("en-US,en;q=0.9") is L.EN
    assert normalize_lang("ru") is L.RU
    assert normalize_lang("de, fr") is L.UZ
    assert normalize_lang(None) is L.UZ
    # q=0 — "qabul qilinmaydi" (RFC 9110); Q katta harf va bo'shliqlar ham.
    assert normalize_lang("ru;q=0, fr") is L.UZ
    assert normalize_lang("en; Q=0.3, ru;q = 0.5") is L.RU


# ── S43: ORM metadata migratsiyalar bilan mos ────────────────────────────

def test_models_metadata_matches_migrations() -> None:
    """`alembic/env.py` faqat `app.models` ni import qiladi: `AIScoreCache`
    u yerda bo'lmasa autogenerate `ai_score_cache` ni O'CHIRISHNI taklif
    qilardi. `audit_log.ip` bazada VARCHAR(64) (0002)."""
    import app.models as m

    assert "ai_score_cache" in m.Base.metadata.tables
    assert m.AuditLog.__table__.c.ip.type.length == 64


# ── S6: ro'yxatdan o'tish vaqti mavjud pochtani oshkor qilmaydi ──────────

@pytest.mark.asyncio
async def test_register_hashes_even_for_existing_account(monkeypatch) -> None:
    """Mavjud hisob uchun javob parol xeshlanmasdan qaytardi — sekin xesh
    (argon2) yo'qligi pochta ro'yxatda borligini vaqt orqali oshkor qilardi."""
    from app.api.v1.endpoints import auth

    calls = []
    real = auth.hash_password
    monkeypatch.setattr(auth, "hash_password", lambda p: calls.append(1) or real(p))

    async def no_mail(*a, **kw):
        return None

    monkeypatch.setattr(auth.mailer, "send_verification", no_mail)
    tag = uuid.uuid4().hex[:8]
    email = f"m44.r.{tag}@turin.uz"
    try:
        async with AsyncSessionLocal() as db:
            db.add(User(corporate_email=email, email_verified=True))
            await db.commit()
        async with _client() as c:
            r = await c.post(
                "/api/v1/auth/register",
                json={"email": email, "password": secrets.token_urlsafe(16)},
            )
        assert r.status_code == 202, r.text
        assert calls, "mavjud hisob uchun xesh hisoblanmadi (vaqt farqi)"
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(text("DELETE FROM users WHERE corporate_email = :e"), {"e": email})
            await db.commit()


# ════════════════════════════ Xizmatlar ════════════════════════════════════

def _m16():
    """`test_m16` dunyosi: taqdim etilgan ro'yxat + rozilik bergan nomzod + CV."""
    from tests import test_m16

    return test_m16


# ── S16: yopilgan ro'yxatning korxona havolasi ishlamaydi ────────────────

@pytest.mark.asyncio
async def test_closed_list_link_stops_showing_candidates() -> None:
    """`close()` havolalarni bekor qilmasdi, `resolve` esa ro'yxat holatiga
    qaramasdi — yopilgan ro'yxatning havolasi muddati tugaguncha nomzodlarni
    (shaxsiy ma'lumot) ko'rsataverardi."""
    m16 = _m16()
    tag = uuid.uuid4().hex[:8]
    try:
        w = await m16._world(tag)
        async with m16._client() as c:
            token = await m16._issue(c, w)
            assert (await c.get(f"/employer/{token}")).status_code == 200
            r = await c.post(f"/lists/{w.list_id}/close", headers=w.headers, json={"reason": "Vakansiya yopildi"})
            assert r.status_code == 200, r.text
            r = await c.get(f"/employer/{token}")
        assert r.status_code == 410, r.status_code
    finally:
        await m16._purge(tag)


# ── S17 + S18: rozilikdagi hujjat tanlovi ────────────────────────────────

@pytest.mark.asyncio
async def test_employment_proof_is_not_selectable_for_employers() -> None:
    """`_shareable_ids` `is_shareable` bilan BIR XIL bo'lishi kerak: ish joyi
    tasdig'i korxonaga ulashilmaydi (0022)."""
    from app.models.document import StudentDocument
    from app.models.enums import DocStatus, DocType
    from app.services import candidate_list_service

    m16 = _m16()
    tag = uuid.uuid4().hex[:8]
    try:
        w = await m16._world(tag)
        async with AsyncSessionLocal() as db:
            proof = StudentDocument(
                student_id=w.student_id, doc_type=DocType.EMPLOYMENT_PROOF,
                file_path=f"stu/{tag}/proof.pdf", file_hash="1" * 64, content_type="application/pdf",
                status=DocStatus.AI_VERIFIED, verified_by=w.officer_id,
            )
            db.add(proof)
            await db.flush()
            assert not proof.is_shareable
            from fastapi import HTTPException

            with pytest.raises(HTTPException) as e:
                await candidate_list_service._shareable_ids(db, w.student_id, [proof.id])
            assert e.value.status_code == 422
            await db.rollback()
    finally:
        await m16._purge(tag)


@pytest.mark.asyncio
async def test_consent_regrant_keeps_newly_chosen_documents() -> None:
    """Kuchdagi rozilik bo'lsa `grant` uni qaytarib, YANGI tanlangan
    hujjatlarni tashlab yuborardi — talaba "tanladim" deydi, korxona ko'rmaydi."""
    from app.models.document import StudentDocument
    from app.models.enums import DocStatus, DocType
    from app.services import consent_service

    m16 = _m16()
    tag = uuid.uuid4().hex[:8]
    try:
        w = await m16._world(tag)
        async with AsyncSessionLocal() as db:
            cert = StudentDocument(
                student_id=w.student_id, doc_type=DocType.LANGUAGE_CERTIFICATE,
                file_path=f"stu/{tag}/ielts.pdf", file_hash="2" * 64, content_type="application/pdf",
                status=DocStatus.AI_VERIFIED, verified_by=w.officer_id,
            )
            db.add(cert)
            await db.flush()
            c = await consent_service.grant(
                db, w.student_id, company_id=w.company_id, job_id=w.job_id, channel="bot",
                allowed_document_ids=[str(cert.id)],
            )
            await db.commit()
            ids = set(c.allowed_document_ids)
        assert str(cert.id) in ids, "yangi tanlangan hujjat yo'qoldi"
        assert str(w.doc_id) in ids, "avval ruxsat berilgan hujjat ham qolishi kerak"
    finally:
        await m16._purge(tag)


# ── S20 + S21: nomzodlik holati orqaga qaytmaydi / rozilik oqimi chetlanmaydi

@pytest.mark.asyncio
async def test_followup_yes_never_moves_candidacy_backwards() -> None:
    """OFFERED nomzodlik INTERVIEW savoliga "ha" desa holat INTERVIEW ga
    QAYTMASLIGI kerak (ilgari avtomatik sabab bilan orqaga yozilardi)."""
    from datetime import UTC, datetime

    from app.models.application import Application
    from app.models.enums import CandidacyStatus as CS
    from app.models.enums import FollowUpStage
    from app.models.placement import FollowUpTask
    from app.services import followup_service

    m16 = _m16()
    tag = uuid.uuid4().hex[:8]
    try:
        w = await m16._world(tag)
        async with AsyncSessionLocal() as db:
            cand = (await db.execute(select(Application).where(Application.job_id == w.job_id))).scalar_one()
            cand.candidacy_status = CS.OFFERED
            task = FollowUpTask(candidacy_id=cand.id, stage=FollowUpStage.INTERVIEW)
            db.add(task)
            await db.flush()
            await db.refresh(task, ["candidacy"])
            actor = await db.get(User, w.officer_id)
            await followup_service._on_yes(db, task, actor=actor, channel="bot", now=datetime.now(UTC))
            await db.flush()
            status = cand.candidacy_status
            await db.rollback()
        assert status is CS.OFFERED, f"holat orqaga qaytdi: {status}"
    finally:
        await m16._purge(tag)


@pytest.mark.asyncio
async def test_staff_outcome_cannot_bypass_consent_flow() -> None:
    """INVITED/CONSENTED/SHARED — taklif, rozilik va ulashish oqimining
    o'z holatlari; qo'lda qayd etish ularni (sabab bilan ham) qo'ymasin."""
    from fastapi import HTTPException

    from app.models.application import Application
    from app.models.enums import CandidacyStatus as CS
    from app.services import candidacy_service

    m16 = _m16()
    tag = uuid.uuid4().hex[:8]
    try:
        w = await m16._world(tag)
        async with AsyncSessionLocal() as db:
            cand = (await db.execute(select(Application).where(Application.job_id == w.job_id))).scalar_one()
            cand.candidacy_status = CS.INTERNAL
            officer = await db.get(User, w.officer_id)
            for target in (CS.INVITED, CS.CONSENTED, CS.SHARED):
                with pytest.raises(HTTPException) as e:
                    await candidacy_service.record_outcome(
                        db, officer, cand, new_status=target, reason="Korxona to'g'ridan-to'g'ri so'radi",
                    )
                assert e.value.status_code == 422, target
            await db.rollback()
    finally:
        await m16._purge(tag)


# ── S24: muddati o'tgan vakansiya va parallel ariza ──────────────────────

@pytest.mark.asyncio
async def test_apply_respects_deadline_and_double_tap() -> None:
    from datetime import datetime, timedelta

    from fastapi import HTTPException

    from app.core import academic
    from app.models.job import Job
    from app.models.student import Student
    from app.services import job_service

    m16 = _m16()
    tag = uuid.uuid4().hex[:8]
    try:
        w = await m16._world(tag)
        async with AsyncSessionLocal() as db:
            su = User(corporate_email=f"m16.s2.{tag}@turin.uz", email_verified=True)
            db.add(su)
            await db.flush()
            from _helpers import verified
            from app.models.enums import EmploymentStatus
            from app.schemas.student import StudentOnboarding
            from app.services import student_service

            st = await verified(db, await student_service.onboard(db, su, StudentOnboarding(
                student_id_number=f"M16B{tag}", first_name="Bekzod", last_name="Tursunov",
                program_id=await program_id(db), current_gpa=3.2, graduation_year=2027,
                employment_status=EmploymentStatus.SEEKING,
            )))
            job = await db.get(Job, w.job_id)
            job.deadline = datetime.now(academic.TZ).date() - timedelta(days=1)
            await db.commit()
            st_id, user_id = st.id, su.id

        async with AsyncSessionLocal() as db:
            student = await db.get(Student, st_id)
            viewer = await db.get(User, user_id)
            with pytest.raises(HTTPException) as e:
                await job_service.apply(db, viewer, student, w.job_id)
            assert e.value.status_code == 409, "muddati o'tgan vakansiyaga ariza qabul qilindi"

        async with AsyncSessionLocal() as db:
            job = await db.get(Job, w.job_id)
            job.deadline = None
            await db.commit()

        async def one():
            async with AsyncSessionLocal() as db:
                student = await db.get(Student, st_id)
                viewer = await db.get(User, user_id)
                try:
                    await job_service.apply(db, viewer, student, w.job_id)
                    await db.commit()
                    return 201
                except HTTPException as exc:
                    return exc.status_code

        codes = sorted(await asyncio.gather(one(), one()))
        assert codes == [201, 409], f"ikki bosish: {codes} (IntegrityError 500 bo'lmasin)"
    finally:
        async with AsyncSessionLocal() as db:
            for t_ in ("applications", "employment_surveys"):
                await db.execute(text(
                    f"DELETE FROM {t_} WHERE student_id IN (SELECT id FROM students WHERE student_id_number = :s)"
                ), {"s": f"M16B{tag}"})
            await db.execute(text("DELETE FROM students WHERE student_id_number = :s"), {"s": f"M16B{tag}"})
            await db.commit()
        await m16._purge(tag)


# ── S25: rad etilgan faylni qayta yuklash ────────────────────────────────

@pytest.mark.asyncio
async def test_reupload_after_rejection_creates_a_new_document(monkeypatch) -> None:
    """Dedup faqat xesh bo'yicha edi: RAD ETILGAN (yoki boshqa turdagi)
    hujjatning o'sha fayli qayta yuklansa eski qator qaytardi — talaba
    tuzatib qayta yuborolmasdi."""
    from app.models.enums import DocStatus, DocType
    from app.services import document_service

    monkeypatch.setattr(document_service.storage, "put_document", lambda *a, **kw: "stu/x.pdf")
    monkeypatch.setattr(document_service, "enqueue_verification", lambda *a, **kw: None, raising=False)
    pdf = b"%PDF-1.4\n" + uuid.uuid4().bytes * 8 + b"\n%%EOF"
    m16 = _m16()
    tag = uuid.uuid4().hex[:8]
    try:
        w = await m16._world(tag)
        async with AsyncSessionLocal() as db:
            first = await document_service.upload(
                db, w.student_id, doc_type=DocType.RESUME_CV, data=pdf,
                filename="cv.pdf", content_type="application/pdf",
            )
            first.status = DocStatus.REJECTED
            await db.commit()
            first_id = first.id
        async with AsyncSessionLocal() as db:
            again = await document_service.upload(
                db, w.student_id, doc_type=DocType.RESUME_CV, data=pdf,
                filename="cv.pdf", content_type="application/pdf",
            )
            await db.commit()
            assert again.id != first_id, "rad etilgan hujjat qaytarildi"
            same = await document_service.upload(
                db, w.student_id, doc_type=DocType.RESUME_CV, data=pdf,
                filename="cv.pdf", content_type="application/pdf",
            )
            assert same.id == again.id, "yaroqli dublikat idempotent qolishi kerak"
            await db.rollback()
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(text("DELETE FROM student_documents WHERE student_id = :s"), {"s": str(w.student_id)})
            await db.commit()
        await m16._purge(tag)


# ── S15: talaba ID shakli farqi dublikat yaratmaydi ──────────────────────

@pytest.mark.asyncio
async def test_student_id_variants_cannot_create_duplicate_accounts() -> None:
    """`BA16008`, `ba-16008` — reestr uchun BITTA talaba (`normalize_id`),
    dublikat tekshiruvi esa xom satrni solishtirardi: bitta reestr qatori
    bir necha hisobni tasdiqlab berardi."""
    from fastapi import HTTPException

    from app.models.enums import EmploymentStatus
    from app.schemas.student import StudentOnboarding
    from app.services import student_service

    tag = uuid.uuid4().hex[:6].upper()
    sid = f"M44{tag}"
    try:
        async with AsyncSessionLocal() as db:
            pid = await program_id(db)
            for i, variant in enumerate((sid, f"m44-{tag.lower()}")):
                u = User(corporate_email=f"m44.d{i}.{tag.lower()}@turin.uz", email_verified=True)
                db.add(u)
                await db.flush()
                data = StudentOnboarding(
                    student_id_number=variant, first_name="Jasur", last_name="Olimov",
                    program_id=pid, current_gpa=3.0, graduation_year=2027,
                    employment_status=EmploymentStatus.SEEKING,
                )
                if i == 0:
                    first = await student_service.onboard(db, u, data)
                else:
                    with pytest.raises(HTTPException) as e:
                        await student_service.onboard(db, u, data)
                    assert e.value.status_code == 409, "ID shakli farqi dublikat hisob yaratdi"
            # Bazada ALLAQACHON ikki shakl bo'lsa (tuzatishdan oldingi
            # ma'lumot) — uchinchi urinish 409, `MultipleResultsFound` 500 emas.
            u2 = User(corporate_email=f"m44.d2.{tag.lower()}@turin.uz", email_verified=True)
            db.add(u2)
            await db.flush()
            second = await student_service.onboard(db, u2, StudentOnboarding(
                student_id_number=f"M44Z{tag}", first_name="Jasur", last_name="Olimov",
                program_id=pid, current_gpa=3.0, graduation_year=2027,
                employment_status=EmploymentStatus.SEEKING,
            ))
            second.student_id_number = f"m44-{tag.lower()}"
            await db.flush()
            assert first.id != second.id
            u3 = User(corporate_email=f"m44.d3.{tag.lower()}@turin.uz", email_verified=True)
            db.add(u3)
            await db.flush()
            with pytest.raises(HTTPException) as e:
                await student_service.onboard(db, u3, StudentOnboarding(
                    student_id_number=f"M44-{tag}", first_name="Jasur", last_name="Olimov",
                    program_id=pid, current_gpa=3.0, graduation_year=2027,
                    employment_status=EmploymentStatus.SEEKING,
                ))
            assert e.value.status_code == 409
            await db.rollback()
    finally:
        pass


# ── S31: hisobot sanalari Toshkent kuni bo'yicha ─────────────────────────

def test_report_date_range_uses_tashkent_day() -> None:
    """Toshkentda 02:00 dagi hodisa (UTC bo'yicha kechagi kun) shu kunning
    hisobotiga tushishi kerak — qaror IN: "bugun" = Asia/Tashkent."""
    from datetime import UTC, date, datetime

    from app.services.report_service import _range

    start, end = _range(date(2026, 10, 4), date(2026, 10, 4))
    event = datetime(2026, 10, 3, 21, 0, tzinfo=UTC)  # = 2026-10-04 02:00 Toshkent
    assert start <= event < end, (start, end)
    late = datetime(2026, 10, 4, 20, 0, tzinfo=UTC)   # = 2026-10-05 01:00 Toshkent
    assert not (start <= late < end)


# ── S26: servis chaqiruvchining tranzaksiyasini o'chirmaydi ──────────────

@pytest.mark.asyncio
async def test_survey_race_does_not_wipe_caller_transaction(monkeypatch) -> None:
    """Poyga yo'lida `db.rollback()` CHAQIRUVCHINING yozuvlarini ham bekor
    qilardi (masalan anketa yakunidagi `completed_at`). Savepoint yetarli."""
    from app.models.enums import EmploymentStatus
    from app.schemas.student import StudentOnboarding
    from app.schemas.survey import SurveyIn
    from app.services import student_service, survey_service

    tag = uuid.uuid4().hex[:8]
    key = f"m44:{tag}"
    try:
        async with AsyncSessionLocal() as db:
            u = User(corporate_email=f"m44.v.{tag}@turin.uz", email_verified=True)
            db.add(u)
            await db.flush()
            st = await student_service.onboard(db, u, StudentOnboarding(
                student_id_number=f"M44V{tag}", first_name="Malika", last_name="Sobirova",
                program_id=await program_id(db), current_gpa=3.1, graduation_year=2027,
                employment_status=EmploymentStatus.SEEKING,
            ))
            await survey_service.record(db, st.id, SurveyIn(status=EmploymentStatus.SEEKING, idempotency_key=key))
            await db.commit()
            st_id = st.id

        real = survey_service._by_idempotency_key
        calls = {"n": 0}

        async def first_miss(db, k):
            calls["n"] += 1
            return None if calls["n"] == 1 else await real(db, k)

        monkeypatch.setattr(survey_service, "_by_idempotency_key", first_miss)
        async with AsyncSessionLocal() as db:
            marker = User(corporate_email=f"m44.vm.{tag}@turin.uz", email_verified=True)
            db.add(marker)  # chaqiruvchining o'z yozuvi
            await db.flush()
            got = await survey_service.record(db, st_id, SurveyIn(status=EmploymentStatus.SEEKING, idempotency_key=key))
            assert got.idempotency_key == key
            await db.commit()
        async with AsyncSessionLocal() as db:
            kept = (await db.execute(
                select(User.id).where(User.corporate_email == f"m44.vm.{tag}@turin.uz")
            )).scalar_one_or_none()
        assert kept is not None, "servis chaqiruvchining yozuvini rollback qildi"
    finally:
        async with AsyncSessionLocal() as db:
            u = f"%.{tag}@turin.uz"
            await db.execute(text(
                "DELETE FROM employment_surveys WHERE student_id IN (SELECT id FROM students WHERE user_id IN"
                " (SELECT id FROM users WHERE corporate_email LIKE :u))"
            ), {"u": u})
            await db.execute(text(
                "DELETE FROM students WHERE user_id IN (SELECT id FROM users WHERE corporate_email LIKE :u)"
            ), {"u": u})
            await db.execute(text("DELETE FROM users WHERE corporate_email LIKE :u"), {"u": u})
            await db.commit()


# ── S29 + S47: ariza holatlari ───────────────────────────────────────────

@pytest.mark.asyncio
async def test_registration_help_request_reuses_open_web_draft() -> None:
    """Talabaning web'da ochiq JOB qoralamasi bo'lsa, anketa yakunidagi
    yordam arizasi qismli UNIQUE indeksni buzib 500 berardi."""
    from app.models.enums import EmploymentStatus, RequestStatus, RequestType
    from app.models.placement import EmploymentRequest
    from app.schemas.student import StudentOnboarding
    from app.services import registration_service, request_service, student_service

    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            u = User(corporate_email=f"m44.h.{tag}@turin.uz", email_verified=True)
            db.add(u)
            await db.flush()
            st = await student_service.onboard(db, u, StudentOnboarding(
                student_id_number=f"M44H{tag}", first_name="Dilshod", last_name="Rasulov",
                program_id=await program_id(db), current_gpa=3.0, graduation_year=2027,
                employment_status=EmploymentStatus.SEEKING,
            ))
            draft = await request_service.get_or_create_draft(db, st, RequestType.JOB, created_by=u.id)
            draft_id = draft.id
            await registration_service._open_help_request(db, u, st)
            await db.flush()
            rows = (await db.execute(
                select(EmploymentRequest).where(
                    EmploymentRequest.student_id == st.id, EmploymentRequest.status != RequestStatus.CLOSED,
                )
            )).scalars().all()
            assert [r.id for r in rows] == [draft_id]
            assert rows[0].status is RequestStatus.SUBMITTED, "qoralama xodim navbatiga chiqmadi"
            await db.rollback()
    finally:
        pass


@pytest.mark.asyncio
async def test_staff_cannot_claim_closed_or_draft_request() -> None:
    from fastapi import HTTPException

    from app.models.enums import EmploymentStatus, RequestStatus, RequestType
    from app.schemas.student import StudentOnboarding
    from app.services import request_service, student_service

    tag = uuid.uuid4().hex[:8]
    async with AsyncSessionLocal() as db:
        officer = User(corporate_email=f"m44.c.{tag}@turin.uz", email_verified=True, role=UserRole.PLACEMENT_OFFICER)
        u = User(corporate_email=f"m44.cs.{tag}@turin.uz", email_verified=True)
        db.add_all([officer, u])
        await db.flush()
        st = await student_service.onboard(db, u, StudentOnboarding(
            student_id_number=f"M44C{tag}", first_name="Nilufar", last_name="Qodirova",
            program_id=await program_id(db), current_gpa=3.0, graduation_year=2027,
            employment_status=EmploymentStatus.SEEKING,
        ))
        req = await request_service.get_or_create_draft(db, st, RequestType.JOB, created_by=u.id)
        for status in (RequestStatus.DRAFT, RequestStatus.CLOSED):
            req.status = status
            with pytest.raises(HTTPException) as e:
                await request_service.assign_to_self(db, req, officer=officer)
            assert e.value.status_code == 409, status
        await db.rollback()
