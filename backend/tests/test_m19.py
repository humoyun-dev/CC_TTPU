"""Bosqich 9 — AI va operatsion mustahkamlash (reja §13).

    docker compose run --rm api pytest -q tests/test_m19.py

To'rtta bo'shliq yopiladi:
  1. SESSIYA BEKOR QILISH — parol o'zgartirilganda eski token ISHLARDI;
  2. CV'dan chiqarilgan aloqa ma'lumotlari keraksiz SAQLANARDI;
  3. karyera chatiga boshqa talaba/xodim ma'lumoti sizmasligi (testi yo'q edi);
  4. muvaffaqiyatsiz xabarlar va kechikkan vazifalar KO'RINMASDI.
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
import jwt as pyjwt  # noqa: E402
import pytest  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.core import tokens  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.core.security import (  # noqa: E402
    create_access_token,
    hash_password,
    revoke_sessions,
)
from app.models.enums import (  # noqa: E402
    NotificationChannel,
    UserLanguage,
    UserRole,
)
from app.models.user import User  # noqa: E402
from app.services import outbox_service  # noqa: E402


@pytest.fixture(autouse=True)
async def _dispose():
    yield
    from app.core.database import engine

    await engine.dispose()
    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None


def _client():
    from main import app

    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1"
    )


async def _purge(tag: str) -> None:
    async with AsyncSessionLocal() as db:
        for stmt in (
            "DELETE FROM notification_outbox WHERE recipient_user_id IN"
            " (SELECT id FROM users WHERE corporate_email LIKE :u)",
            "DELETE FROM student_documents WHERE student_id IN"
            " (SELECT id FROM students WHERE user_id IN"
            "  (SELECT id FROM users WHERE corporate_email LIKE :u))",
            "DELETE FROM employment_surveys WHERE student_id IN"
            " (SELECT id FROM students WHERE user_id IN"
            "  (SELECT id FROM users WHERE corporate_email LIKE :u))",
            "DELETE FROM students WHERE user_id IN"
            " (SELECT id FROM users WHERE corporate_email LIKE :u)",
            "DELETE FROM audit_log WHERE actor_email LIKE :u",
            "DELETE FROM notification_outbox WHERE recipient_user_id IN (SELECT id FROM users WHERE corporate_email LIKE :u)",
            "DELETE FROM users WHERE corporate_email LIKE :u",
        ):
            await db.execute(text(stmt), {"u": f"%{tag}@turin.uz"})
        await db.commit()


# ── 1. Sessiya bekor qilish (reja §13) ────────────────────────────────────

async def _user_with_password(tag: str, pw: str = "Parol-12345") -> tuple[uuid.UUID, str]:
    async with AsyncSessionLocal() as db:
        u = User(
            corporate_email=f"m19.{tag}@turin.uz", email_verified=True,
            username=f"m19{tag}", password_hash=hash_password(pw),
            role=UserRole.PLACEMENT_OFFICER,
        )
        db.add(u)
        await db.commit()
        return u.id, create_access_token(
            str(u.id), u.role.value, token_version=u.token_version
        )


@pytest.mark.asyncio
async def test_token_carries_version_claim() -> None:
    """Token `tv` da'vosini olib yuradi — busiz tekshirishning imkoni yo'q."""
    tag = uuid.uuid4().hex[:8]
    try:
        _, token = await _user_with_password(tag)
        payload = pyjwt.decode(
            token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM]
        )
        assert "tv" in payload, payload
        assert payload["tv"] == 0
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_password_change_kills_old_tokens() -> None:
    """Reja §13: parol o'zgartirilgach ESKI token ISHLAMASLIGI kerak.

    Falokat sahnasi: telefon o'g'irlandi, talaba parolni o'zgartirdi va
    "endi xavfsiz" deb o'yladi. Ilgari o'g'ri qo'lidagi token bilan
    profil, hujjat va rozilik oqimiga kirishда davom etardi.
    """
    tag = uuid.uuid4().hex[:8]
    try:
        _, old_token = await _user_with_password(tag)
        h_old = {"Authorization": f"Bearer {old_token}"}
        async with _client() as c:
            # Eski token ISHLAYDI
            assert (await c.get("/auth/me", headers=h_old)).status_code == 200

            r = await c.post(
                "/auth/password", headers=h_old,
                json={"current_password": "Parol-12345", "new_password": "Yangi-54321"},
            )
            assert r.status_code == 200, r.text

            # ESKI token endi YARAMAYDI
            r = await c.get("/auth/me", headers=h_old)
            assert r.status_code == 401, f"eski token hali ishlayapti: {r.status_code}"
            assert "bekor" in r.json()["detail"].lower()

            # Yangi parol bilan kirish -> YANGI token ishlaydi
            r = await c.post(
                "/auth/login",
                json={"identifier": f"m19{tag}", "password": "Yangi-54321"},
            )
            assert r.status_code == 200, r.text
            new_token = r.json()["access_token"]
            assert new_token != old_token
            assert (
                await c.get("/auth/me", headers={"Authorization": f"Bearer {new_token}"})
            ).status_code == 200
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_revoke_sessions_helper_increments_version() -> None:
    """Versiya oshgach AVVAL berilgan token yaroqsiz bo'ladi."""
    tag = uuid.uuid4().hex[:8]
    try:
        uid, token = await _user_with_password(tag)
        async with AsyncSessionLocal() as db:
            u = await db.get(User, uid)
            revoke_sessions(u)
            await db.commit()
            assert u.token_version == 1
        async with _client() as c:
            r = await c.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
            assert r.status_code == 401
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_forged_future_version_is_rejected() -> None:
    """Kelajakdan kelgan versiya HAM yaroqsiz.

    `<` bilan solishtirsak, qo'lda yasalgan katta `tv` bilan token abadiy
    amal qilardi. Tekshiruv `!=` bilan.
    """
    tag = uuid.uuid4().hex[:8]
    try:
        uid, _ = await _user_with_password(tag)
        forged = create_access_token(
            str(uid), UserRole.PLACEMENT_OFFICER.value, token_version=999
        )
        async with _client() as c:
            r = await c.get("/auth/me", headers={"Authorization": f"Bearer {forged}"})
            assert r.status_code == 401, "kelajak versiyasi qabul qilindi"
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_legacy_token_without_tv_still_works_at_version_zero() -> None:
    """0009 dan OLDIN berilgan tokenlar (`tv` yo'q) versiya 0 da ishlaydi.

    Aks holda migratsiya barcha foydalanuvchini bir vaqtda tashqariga
    chiqarib yuborardi.
    """
    tag = uuid.uuid4().hex[:8]
    try:
        uid, _ = await _user_with_password(tag)
        now = datetime.now(UTC)
        legacy = pyjwt.encode(
            {
                "sub": str(uid),
                "role": UserRole.PLACEMENT_OFFICER.value,
                "iat": now,
                "exp": now + timedelta(minutes=30),
            },
            settings.JWT_SECRET_KEY,
            algorithm=settings.JWT_ALGORITHM,
        )
        async with _client() as c:
            r = await c.get("/auth/me", headers={"Authorization": f"Bearer {legacy}"})
            assert r.status_code == 200, r.text
    finally:
        await _purge(tag)


# ── 2. CV aloqa ma'lumotlari SAQLANMAYDI (reja §13) ───────────────────────

@pytest.mark.asyncio
async def test_cv_contacts_are_not_persisted(monkeypatch) -> None:
    """CV'dan chiqarilgan email/telefon `ai_extracted_data` ga TUSHMAYDI.

    Ular butun kodda hech qayerda o'qilmaydi, lekin `DocumentOut` da
    chiqardi — ya'ni talabaning aloqa ma'lumoti rozilik doirasidan
    TASHQARIDA, JSONB ichida ikkinchi nusxa bo'lib yotardi.
    """
    from app.ai_pipeline.schemas import ResumeParseResult
    from app.models.document import StudentDocument
    from app.models.enums import DocType
    from app.schemas.student import StudentOnboarding
    from app.services import student_service
    from app.workers import verification_tasks as vt
    from _helpers import program_id

    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            su = User(corporate_email=f"m19.{tag}@turin.uz", email_verified=True)
            db.add(su)
            await db.flush()
            student = await student_service.onboard(
                db, su,
                StudentOnboarding(
                    student_id_number=f"M19{tag}", first_name="Laylo", last_name="Nazarova",
                    program_id=await program_id(db), current_gpa=3.3,
                    graduation_year=2027,
                    employment_status=__import__(
                        "app.models.enums", fromlist=["EmploymentStatus"]
                    ).EmploymentStatus.SEEKING,
                ),
            )
            doc = StudentDocument(
                student_id=student.id, doc_type=DocType.RESUME_CV,
                file_path=f"stu/{tag}/cv.pdf", file_hash="0" * 64,
                content_type="application/pdf",
            )
            db.add(doc)
            await db.commit()
            doc_id = doc.id

        class _Fake:
            async def parse_resume(self, **kw):
                return ResumeParseResult(
                    full_name="Laylo Nazarova",
                    emails=["laylo@gmail.com"],
                    phones=["+998901234567"],
                    skills=["Python", "SQL"],
                    ats_score=85.0,
                    summary="CV xulosasi",
                )

        monkeypatch.setattr(vt, "get_ai_provider", lambda: _Fake())
        monkeypatch.setattr(vt.storage, "get_document_bytes", lambda key: b"PDFBYTES")
        monkeypatch.setattr(vt.notifications, "notify_document_result", _anoop)

        await vt.run_verification(str(doc_id))

        async with AsyncSessionLocal() as db:
            row = await db.get(StudentDocument, doc_id)
            extracted = row.ai_extracted_data or {}
        # ALOQA MA'LUMOTLARI BO'SH
        assert extracted.get("emails") == [], extracted
        assert extracted.get("phones") == [], extracted
        blob = str(extracted)
        assert "laylo@gmail.com" not in blob, "pochta saqlandi"
        assert "+998901234567" not in blob, "telefon saqlandi"
        # Kerakli ma'lumot esa SAQLANDI
        assert "Python" in extracted.get("skills", [])
        assert extracted.get("ats_score") == 85.0
        async with AsyncSessionLocal() as db:
            # `db.get(Student).skills` lazy munosabat — async sessiyada
            # `MissingGreenlet`. To'g'ridan-to'g'ri so'rov aniqroq.
            names = [
                r[0]
                for r in (
                    await db.execute(
                        text(
                            "SELECT skill_name FROM student_skills WHERE student_id = :s"
                        ),
                        {"s": str(row.student_id)},
                    )
                ).all()
            ]
        assert "Python" in names, names
    finally:
        await _purge(tag)


async def _anoop(*a, **kw):
    return None


# ── 3. Karyera chati izolyatsiyasi (reja §13) ─────────────────────────────

@pytest.mark.asyncio
async def test_career_chat_sends_no_database_context(monkeypatch) -> None:
    """Reja §13: "Karyera chatiga maxfiy xodim izohlari yoki boshqa
    talabalar ma'lumotlari chiqmasin."

    Server chatga HECH QANDAY DB ma'lumoti qo'shmaydi — kontekst faqat
    mijozdan keladi. Bu test shuni QULFLAYDI: kelajakda kimdir "foydali
    bo'lsin" deb profil yoki ichki izohni promptga qo'shsa, test yiqiladi.
    """
    from app.services import assistant_service

    sent: list[str] = []

    class _Rec:
        async def chat(self, *, messages, system=None, language="uz", temperature=None):
            sent.extend(m.content for m in messages)
            if system:
                sent.append(system)
            return "javob"

    monkeypatch.setattr(assistant_service, "get_ai_provider", lambda: _Rec())

    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            u = User(
                corporate_email=f"m19.{tag}@turin.uz", email_verified=True,
                role=UserRole.STUDENT,
            )
            db.add(u)
            await db.commit()
            uid = u.id
        async with AsyncSessionLocal() as db:
            user = await db.get(User, uid)
            from app.schemas.assistant import ChatTurn

            await assistant_service.chat(
                user, [ChatTurn(role="user", content="Qanday CV yozaman?")], "career"
            )
        blob = "\n".join(sent)
        # Mijoz yuborgan savol BOR
        assert "Qanday CV yozaman?" in blob
        # DB'dan HECH NARSA yo'q: ichki izoh, boshqa talaba, GPA, ariza
        for leak in ("internal_notes", "status_reason", "ai_reasoning", "student_id_number"):
            assert leak not in blob, f"{leak} promptga tushdi"
    finally:
        await _purge(tag)


# ── 4. Operatsion ko'rinish (reja §13) ────────────────────────────────────

@pytest.mark.asyncio
async def test_ops_health_surfaces_failed_messages() -> None:
    """`FAILED` va tiqilib qolgan qatorlar KO'RINADI.

    Ilgari ularni faqat worker logida ko'rish mumkin edi: xodim panelda
    "Rozilik so'raldi: 10 ta" deb ko'rib, bir hafta kutib, keyin
    "talabalar javob bermayapti" deb korxonaga aytardi.
    """
    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            head = (
                await db.execute(text("SELECT id, role::text FROM users WHERE username = 'rahbar'"))
            ).one()
            u = User(corporate_email=f"m19.{tag}@turin.uz", email_verified=True)
            db.add(u)
            await db.flush()
            await outbox_service.enqueue(
                db, channel=NotificationChannel.TELEGRAM, recipient_user_id=u.id,
                template_key="notify.request_submitted", dedup_key=f"m19a:{tag}",
                language=UserLanguage.UZ,
            )
            await outbox_service.enqueue(
                db, channel=NotificationChannel.EMAIL, recipient_user_id=u.id,
                template_key="notify.request_closed", dedup_key=f"m19b:{tag}",
                language=UserLanguage.UZ,
            )
            await db.flush()
            # Birinchisi FAILED, ikkinchisi NOANIQ
            await db.execute(
                text(
                    "UPDATE notification_outbox SET status='FAILED', attempts=6,"
                    " last_error='Telegram 401: Unauthorized' WHERE dedup_key = :d"
                ),
                {"d": f"m19a:{tag}"},
            )
            await db.execute(
                text(
                    "UPDATE notification_outbox SET last_error="
                    "'NOANIQ (timeout): xabar ketgan bo''lishi MUMKIN',"
                    " created_at = now() - interval '3 hours' WHERE dedup_key = :d"
                ),
                {"d": f"m19b:{tag}"},
            )
            await db.commit()
            h = {
                "Authorization": f"Bearer {create_access_token(str(head[0]), head[1])}"
            }

        async with _client() as c:
            r = await c.get("/admin/ops/health", headers=h)
            assert r.status_code == 200, r.text
            d = r.json()

        ob = d["outbox"]
        assert ob["by_status"].get("FAILED", 0) >= 1, ob
        # Uch soatdan beri PENDING — tiqilib qolgan
        assert ob["stuck_pending"] >= 1, ob
        assert ob["ambiguous_deliveries"] >= 1, ob
        errs = [e for e in ob["recent_errors"] if "Unauthorized" in (e["last_error"] or "")]
        assert errs, ob["recent_errors"]
        assert errs[0]["attempts"] == 6
        # PII YO'Q: qabul qiluvchi qaytarilmaydi
        assert "recipient_user_id" not in errs[0]
        # "SENT = o'qildi" degan noto'g'ri talqinning oldi olingan
        assert "read receipt" in ob["meaning"]
        assert d["needs_attention"] >= 1
        assert "followups" in d
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_ops_health_requires_audit_read() -> None:
    """Operatsion holat — `AUDIT_READ` ostida (rahbar + texnik admin)."""
    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            off = (
                await db.execute(text("SELECT id, role::text FROM users WHERE username = 'admin'"))
            ).one()
            u = User(
                corporate_email=f"m19.{tag}@turin.uz", email_verified=True,
                role=UserRole.STUDENT,
            )
            db.add(u)
            await db.commit()
            sh = {"Authorization": f"Bearer {create_access_token(str(u.id), u.role.value)}"}
            oh = {"Authorization": f"Bearer {create_access_token(str(off[0]), off[1])}"}
        async with _client() as c:
            assert (await c.get("/admin/ops/health", headers=sh)).status_code == 403
            # Officer'da `AUDIT_READ` YO'Q (qaror: audit rahbar va texnikda)
            assert (await c.get("/admin/ops/health", headers=oh)).status_code == 403
    finally:
        await _purge(tag)


# ── 5. Uchta mezon ALOHIDA (reja §13) ─────────────────────────────────────

@pytest.mark.asyncio
async def test_three_criteria_are_recorded_separately(monkeypatch) -> None:
    """Ism mos kelmagan hujjatda ham ATS/haqiqiylik KO'RINADI.

    Reja §13: "ATS sifati, shaxsga tegishlilik va sertifikat haqiqiyligini
    alohida mezon qil." Ilgari natija bitta status + bitta sabab matniga
    yig'ilardi va tekshiruvchi qolgan ikki mezonni ko'rmasdi.
    """
    from app.ai_pipeline.schemas import DocumentVerificationResult
    from app.models.document import StudentDocument
    from app.models.enums import DocType, EmploymentStatus
    from app.schemas.student import StudentOnboarding
    from app.services import student_service
    from app.workers import verification_tasks as vt
    from _helpers import program_id

    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            su = User(corporate_email=f"m19.{tag}@turin.uz", email_verified=True)
            db.add(su)
            await db.flush()
            student = await student_service.onboard(
                db, su,
                StudentOnboarding(
                    student_id_number=f"M19C{tag}", first_name="Bekzod",
                    last_name="Tursunov", program_id=await program_id(db),
                    current_gpa=3.1, graduation_year=2027,
                    employment_status=EmploymentStatus.SEEKING,
                ),
            )
            doc = StudentDocument(
                student_id=student.id, doc_type=DocType.LANGUAGE_CERTIFICATE,
                file_path=f"stu/{tag}/ielts.pdf", file_hash="1" * 64,
                content_type="application/pdf",
            )
            db.add(doc)
            await db.commit()
            doc_id = doc.id

        class _Fake:
            async def verify_document(self, **kw):
                return DocumentVerificationResult(
                    certificate_type="IELTS",
                    # BOSHQA odamning ismi -> shaxsga tegishlilik FALSE
                    extracted_name="Sardor Qodirov",
                    score_or_grade="7.0",
                    is_visually_tampered=False,
                    confidence_score=92.0,
                )

        monkeypatch.setattr(vt, "get_ai_provider", lambda: _Fake())
        monkeypatch.setattr(vt.storage, "get_document_bytes", lambda key: b"PDF")
        monkeypatch.setattr(vt.notifications, "notify_document_result", _anoop)

        await vt.run_verification(str(doc_id))

        async with AsyncSessionLocal() as db:
            row = await db.get(StudentDocument, doc_id)
            crit = row.criteria
            status = row.status

        # Ism mos kelmadi -> qo'lda ko'rib chiqish (avtomatik RAD ETILMAYDI)
        assert status.value == "NEEDS_REVIEW", status
        # UCHALA mezon ko'rinadi
        assert crit["person_match"] is False, crit
        assert crit["authenticity"]["tampered"] is False, crit
        assert crit["confidence"] == 92.0, crit
        # ATS sertifikatga tegishli emas -> `None`, 0 EMAS
        assert crit["ats_score"] is None, crit
    finally:
        await _purge(tag)


def test_cv_criteria_does_not_claim_person_mismatch() -> None:
    """CV'da `person_match` — `None` ("tekshirilmadi"), `False` EMAS.

    CV'ni talabaning o'zi yuklaydi va undagi ism har xil yozilishi mumkin.
    `False` yozsak hisobotda "shaxsga tegishli emas" degan YOLG'ON signal
    bo'lardi.
    """
    from app.ai_pipeline.schemas import ResumeParseResult
    from app.workers.verification_tasks import _cv_criteria

    crit = _cv_criteria(ResumeParseResult(skills=["Python"]), 77.5)
    assert crit["person_match"] is None
    assert crit["ats_score"] == 77.5
    assert crit["authenticity"]["tampered"] is False
