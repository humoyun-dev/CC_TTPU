"""Tashqi kod tekshiruvida topilgan nuqsonlar (main @ 8eb9aa1).

    docker compose run --rm api pytest -q tests/test_m27.py

Nginx konfiguratsiyasi `scripts/check-nginx-logs.mjs` da tekshiriladi
(konteyner repo ildizini ko'rmaydi).

Rozilik doirasi (#1) `tests/test_m14.py` da sinaladi — u yerda korxona,
vakansiya va dosye uchun tayyor yordamchilar bor.
"""
from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://ttpu:ttpu_secret@db:5432/ttpu_placement")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-test-secret-test-secret-32")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test:token")
os.environ.setdefault("GEMINI_API_KEY", "test")
os.environ["ENVIRONMENT"] = "staging"

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from app.core import tokens  # noqa: E402


@pytest.fixture(autouse=True)
async def _dispose():
    """Har testdan keyin loopga bog'langan yagonalarni yopadi.

    Boshqa test fayllaridagi bilan bir xil: `pytest-asyncio` har testga
    YANGI hodisa halqasi beradi, eski engine esa yopilgan halqaga
    bog'lanib qoladi va keyingi test `attached to a different loop` bilan
    yiqiladi (aynan shu fayl ustida uchradi).
    """
    yield
    from app.core.database import engine

    await engine.dispose()
    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None

# ── Topilma #2: korxona tokeni loglarga tushmasligi kerak ─────────────────

def _uvicorn_record(path: str) -> logging.LogRecord:
    """Uvicorn access logi yozadigan yozuvning AYNAN shakli.

    Uvicorn xabarni formatlashdan oldin yozadi: `record.args` beshlik
    (mijoz, metod, yo'l, HTTP versiyasi, status). Filtr shu uchinchi
    elementni tahrirlaydi — test ham xuddi shu shaklni beradi.
    """
    return logging.LogRecord(
        name="uvicorn.access", level=logging.INFO, pathname=__file__, lineno=1,
        msg='%s - "%s %s HTTP/%s" %d',
        args=("127.0.0.1:1", "GET", path, "1.1", 200),
        exc_info=None,
    )


@pytest.mark.parametrize(
    ("path", "expect"),
    [
        ("/api/v1/employer/SEKRET123", "/api/v1/employer/***"),
        (
            "/api/v1/employer/SEKRET123/candidates/abc/documents/def",
            "/api/v1/employer/***/candidates/abc/documents/def",
        ),
        ("/api/v1/employer/SEKRET123?lang=uz", "/api/v1/employer/***?lang=uz"),
    ],
)
def test_uvicorn_access_log_masks_employer_token(path: str, expect: str) -> None:
    """Token `***` ga almashadi, yo'lning qolgani saqlanadi.

    TASHQI TEKSHIRUVDA TOPILGAN: token PAROLSIZ kirish kaliti va u to'liq
    holda access logga yozilardi. Log fayli devops, jurnal yig'gich va
    zaxira nusxalar orqali kengroq o'qiladi — ya'ni havola "abadiy" oshkor
    bo'lib qolardi.
    """
    from main import _MaskEmployerToken

    rec = _uvicorn_record(path)
    assert _MaskEmployerToken().filter(rec) is True
    assert rec.args[2] == expect
    assert "SEKRET123" not in (rec.getMessage())


def test_uvicorn_filter_leaves_other_paths_alone() -> None:
    """Boshqa yo'llar TEGILMAYDI — diagnostika qobiliyati yo'qolmasin."""
    from main import _MaskEmployerToken

    rec = _uvicorn_record("/api/v1/jobs?q=python")
    _MaskEmployerToken().filter(rec)
    assert rec.args[2] == "/api/v1/jobs?q=python"


def test_filter_is_attached_to_uvicorn_access_logger() -> None:
    """Filtr LOGGERGA ULANGAN bo'lishi kerak — aks holda kod o'lik.

    `main` importi paytida ulanadi; bu test o'sha ulanishni qulflaydi.
    """
    import main
    from main import _MaskEmployerToken

    assert main is not None
    attached = logging.getLogger("uvicorn.access").filters
    assert any(isinstance(f, _MaskEmployerToken) for f in attached), (
        "uvicorn.access loggeriga maskalash filtri ulanmagan"
    )


# ── Topilma #3: ariza holati o'tishlari serverda majburlanmasdi ──────────

async def _purge_requests(tag: str) -> None:
    from app.core.database import AsyncSessionLocal
    from sqlalchemy import text

    async with AsyncSessionLocal() as db:
        for q in (
            "DELETE FROM status_events WHERE entity_id IN (SELECT id FROM"
            " employment_requests WHERE student_id IN (SELECT id FROM students"
            " WHERE user_id IN (SELECT id FROM users WHERE corporate_email LIKE :u)))",
            "DELETE FROM employment_requests WHERE student_id IN (SELECT id FROM"
            " students WHERE user_id IN (SELECT id FROM users WHERE"
            " corporate_email LIKE :u))",
            "DELETE FROM notification_outbox WHERE recipient_user_id IN"
            " (SELECT id FROM users WHERE corporate_email LIKE :u)",
            "DELETE FROM audit_log WHERE actor_id IN (SELECT id FROM users"
            " WHERE corporate_email LIKE :u)",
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


async def _submitted_request(tag: str):
    """Yuborilgan ariza + uni yuborgan foydalanuvchi. `(user_id, request_id)`."""
    from _helpers import program_id, verified
    from app.core.database import AsyncSessionLocal
    from app.models.enums import EmploymentStatus, RequestType
    from app.models.user import User
    from app.schemas.request import RequestSubmitIn
    from app.schemas.student import StudentOnboarding
    from app.services import request_service, student_service

    async with AsyncSessionLocal() as db:
        u = User(corporate_email=f"m27.{tag}@turin.uz", email_verified=True)
        db.add(u)
        await db.flush()
        st = await verified(db, await student_service.onboard(
            db, u,
            StudentOnboarding(
                student_id_number=f"M27{tag}", first_name="A", last_name="B",
                program_id=await program_id(db), current_gpa=3.0,
                graduation_year=2027, employment_status=EmploymentStatus.SEEKING,
            ),
        ))
        req = await request_service.submit(
            db, st,
            RequestSubmitIn(type=RequestType.INTERNSHIP, interests="CAD"),
            actor=u, source="web",
        )
        await db.commit()
        return u.id, req.id


async def _review(uid, rid, **kw):
    """Xodim ko'rib chiqishini yangi sessiyada bajaradi."""
    from app.core.database import AsyncSessionLocal
    from app.models.user import User
    from app.schemas.request import RequestStaffReplyIn
    from app.services import request_service

    async with AsyncSessionLocal() as db:
        r = await request_service.get_or_404(db, rid)
        out = await request_service.staff_review(
            db, r, RequestStaffReplyIn(**kw), actor=await db.get(User, uid)
        )
        await db.commit()
        return out


@pytest.mark.asyncio
async def test_closed_request_cannot_jump_to_eligible_pool() -> None:
    """Yopilgan arizani to'g'ridan-to'g'ri navbatga OLIB BO'LMAYDI.

    TASHQI TEKSHIRUVDA TOPILGAN: `staff_review` payloaddagi holatni
    TEKSHIRMASDAN qo'yardi. Yagona ruxsat etilgan yo'l — `IN_REVIEW`
    (qayta ko'rib chiqish).
    """
    from fastapi import HTTPException

    from app.models.enums import RequestStatus

    tag = __import__("uuid").uuid4().hex[:8]
    try:
        uid, rid = await _submitted_request(tag)
        await _review(uid, rid, status=RequestStatus.CLOSED, closure_reason="tamom")

        with pytest.raises(HTTPException) as e:
            await _review(uid, rid, status=RequestStatus.ELIGIBLE_POOL)
        assert e.value.status_code == 409
        assert "CLOSED" in str(e.value.detail)
    finally:
        await _purge_requests(tag)


@pytest.mark.asyncio
async def test_reopening_a_closed_request_clears_closure_marks() -> None:
    """Qayta ochishda `closed_at` va `closure_reason` TOZALANADI.

    TASHQI TEKSHIRUVDA TOPILGAN: `CLOSED -> IN_REVIEW` da eski qiymatlar
    qolardi — hisobot arizani "yopilgan" deb sanardi, navbat esa "ochiq"
    deb ko'rsatardi. Bir ariza ikki xil haqiqatga ega bo'lardi.
    """
    from app.models.enums import RequestStatus

    tag = __import__("uuid").uuid4().hex[:8]
    try:
        uid, rid = await _submitted_request(tag)
        closed = await _review(
            uid, rid, status=RequestStatus.CLOSED, closure_reason="noto'g'ri yopildi"
        )
        assert closed.closed_at is not None
        assert closed.closure_reason == "noto'g'ri yopildi"

        reopened = await _review(uid, rid, status=RequestStatus.IN_REVIEW)
        assert reopened.status is RequestStatus.IN_REVIEW
        assert reopened.closed_at is None, "yopilish vaqti qoldi"
        assert reopened.closure_reason is None, "yopilish sababi qoldi"
    finally:
        await _purge_requests(tag)


@pytest.mark.asyncio
async def test_reopen_is_refused_when_another_open_request_exists() -> None:
    """Shu turda ochiq ariza bo'lsa, eskisini qayta ochish 409 beradi.

    `uq_active_request_per_student_type` (WHERE status <> 'CLOSED') bir
    talabada bir tur bo'yicha BITTA ochiq arizaga ruxsat beradi. Tekshiruvsiz
    qayta ochish indeksni buzib 500 berardi.
    """
    from fastapi import HTTPException

    from app.core.database import AsyncSessionLocal
    from app.models.enums import RequestStatus, RequestType
    from app.models.user import User
    from app.schemas.request import RequestSubmitIn
    from app.services import request_service

    tag = __import__("uuid").uuid4().hex[:8]
    try:
        uid, rid = await _submitted_request(tag)
        await _review(uid, rid, status=RequestStatus.CLOSED, closure_reason="tamom")

        # Talaba shu turda YANGI ariza yuboradi.
        async with AsyncSessionLocal() as db:
            u = await db.get(User, uid)
            st = await request_service.get_or_404(db, rid)
            student = st.student
            await request_service.submit(
                db, student,
                RequestSubmitIn(type=RequestType.INTERNSHIP, interests="yangi"),
                actor=u, source="web",
            )
            await db.commit()

        with pytest.raises(HTTPException) as e:
            await _review(uid, rid, status=RequestStatus.IN_REVIEW)
        assert e.value.status_code == 409
        assert "ochiq ariza" in str(e.value.detail)
    finally:
        await _purge_requests(tag)


@pytest.mark.asyncio
async def test_staff_cannot_review_a_draft() -> None:
    """Yuborilmagan qoralamaga xodim TEGINMAYDI.

    Qoralama `staff_queue` da ko'rinmaydi, lekin `request_id` ni bilgan
    xodim uni to'g'ridan-to'g'ri `ELIGIBLE_POOL` ga o'tkaza olardi — talaba
    hech narsa yubormagan bo'lsa ham.
    """
    from fastapi import HTTPException

    from _helpers import program_id, verified
    from app.core.database import AsyncSessionLocal
    from app.models.enums import EmploymentStatus, RequestStatus, RequestType
    from app.models.user import User
    from app.schemas.student import StudentOnboarding
    from app.services import request_service, student_service

    tag = __import__("uuid").uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            u = User(corporate_email=f"m27.{tag}@turin.uz", email_verified=True)
            db.add(u)
            await db.flush()
            st = await verified(db, await student_service.onboard(
                db, u,
                StudentOnboarding(
                    student_id_number=f"M27{tag}", first_name="A", last_name="B",
                    program_id=await program_id(db), current_gpa=3.0,
                    graduation_year=2027, employment_status=EmploymentStatus.SEEKING,
                ),
            ))
            draft = await request_service.get_or_create_draft(
                db, st, RequestType.INTERNSHIP, created_by=u.id
            )
            await db.commit()
            uid, rid = u.id, draft.id

        with pytest.raises(HTTPException) as e:
            await _review(uid, rid, status=RequestStatus.ELIGIBLE_POOL)
        assert e.value.status_code == 409
        assert "DRAFT" in str(e.value.detail)
    finally:
        await _purge_requests(tag)


# ── Funksional bo'shliq: talaba QAYSI hujjatini ulashishini o'zi tanlaydi ─

async def _invited_world(tag: str):
    """Talaba + xodim tasdiqlagan hujjat + JAVOB KUTILAYOTGAN taklif."""
    from datetime import UTC, datetime

    from _helpers import program_id, verified
    from app.core.database import AsyncSessionLocal
    from app.models.application import Application
    from app.models.company import Company
    from app.models.document import StudentDocument
    from app.models.enums import (
        CandidacyStatus,
        DocStatus,
        DocType,
        EmploymentStatus,
        UserRole,
    )
    from app.models.job import Job
    from app.models.user import User
    from app.schemas.student import StudentOnboarding
    from app.services import student_service

    async with AsyncSessionLocal() as db:
        officer = User(
            corporate_email=f"m27.o.{tag}@turin.uz", email_verified=True,
            role=UserRole.PLACEMENT_OFFICER,
        )
        su = User(corporate_email=f"m27.{tag}@turin.uz", email_verified=True)
        db.add_all([officer, su])
        await db.flush()
        student = await verified(db, await student_service.onboard(
            db, su,
            StudentOnboarding(
                student_id_number=f"M27D{tag}", first_name="A", last_name="B",
                program_id=await program_id(db), current_gpa=3.2,
                graduation_year=2027, employment_status=EmploymentStatus.SEEKING,
            ),
        ))
        company = Company(name=f"M27 korxona {tag}", created_by=officer.id)
        db.add(company)
        await db.flush()
        job = Job(
            created_by=officer.id, company_id=company.id, company_name=company.name,
            title=f"M27 muhandis {tag}", description="tavsif",
            target_program_id=await program_id(db),
        )
        db.add(job)
        await db.flush()
        cand = Application(
            job_id=job.id, student_id=student.id,
            candidacy_status=CandidacyStatus.INVITED,
            invited_at=datetime.now(UTC),
        )
        # Xodim TASDIQLAGAN hujjat — faqat shunisi ulashiladi (qaror I).
        ok_doc = StudentDocument(
            student_id=student.id, doc_type=DocType.RESUME_CV,
            file_path=f"stu/{tag}/cv.pdf", file_hash="0" * 64,
            content_type="application/pdf",
            status=DocStatus.AI_VERIFIED, verified_by=officer.id,
        )
        # AI tasdiqlagan, lekin XODIM ko'rmagan — ulashib BO'LMAYDI.
        ai_only = StudentDocument(
            student_id=student.id, doc_type=DocType.LANGUAGE_CERTIFICATE,
            file_path=f"stu/{tag}/ielts.pdf", file_hash="1" * 64,
            content_type="application/pdf",
            status=DocStatus.AI_VERIFIED, verified_by=None,
        )
        db.add_all([cand, ok_doc, ai_only])
        await db.commit()
        return {
            "student_id": student.id, "candidacy_id": cand.id,
            "ok_doc": ok_doc.id, "ai_only": ai_only.id, "user_id": su.id,
        }


async def _purge_docs(tag: str) -> None:
    from app.core.database import AsyncSessionLocal
    from sqlalchemy import text

    async with AsyncSessionLocal() as db:
        for q in (
            "DELETE FROM status_events WHERE entity_id IN (SELECT id FROM applications"
            " WHERE job_id IN (SELECT id FROM jobs WHERE title LIKE :p))",
            "DELETE FROM applications WHERE job_id IN (SELECT id FROM jobs"
            " WHERE title LIKE :p)",
            # Rozilik qatori VAKANSIYAGA havola qiladi (FK) — u vakansiyadan
            # OLDIN o'chiriladi, aks holda `IntegrityError`.
            "DELETE FROM consent_records WHERE student_id IN (SELECT id FROM students"
            " WHERE user_id IN (SELECT id FROM users WHERE corporate_email LIKE :u))",
            "DELETE FROM jobs WHERE title LIKE :p",
            "DELETE FROM student_documents WHERE student_id IN (SELECT id FROM students"
            " WHERE user_id IN (SELECT id FROM users WHERE corporate_email LIKE :u))",
            "DELETE FROM companies WHERE name LIKE :p",
        ):
            await db.execute(text(q), {"p": f"%{tag}", "u": f"%{tag}@turin.uz"})
        await db.commit()
    await _purge_requests(tag)


@pytest.mark.asyncio
async def test_student_chooses_which_documents_to_share() -> None:
    """Rozilikda tanlangan hujjat `allowed_document_ids` ga TUSHADI.

    FUNKSIONAL BO'SHLIQ (tashqi tekshiruv): `allowed_document_ids` ustuni
    bor, korxona yo'li uni tekshiradi, korxona ko'rinishida "hujjatlar"
    bo'limi ham bor — lekin bu ro'yxatni HECH KIM to'ldirmasdi. Ya'ni
    hujjat ulashish yo'li butunlay o'lik edi va bo'lim hamisha bo'sh
    chiqardi.
    """
    from sqlalchemy import text

    from app.core.database import AsyncSessionLocal
    from app.models.enums import CandidacyStatus
    from app.services import candidate_list_service, student_service

    tag = __import__("uuid").uuid4().hex[:8]
    try:
        w = await _invited_world(tag)
        async with AsyncSessionLocal() as db:
            student = await student_service.get_by_user(db, w["user_id"])
            cand = await candidate_list_service.student_respond(
                db, student, w["candidacy_id"], accept=True, channel="bot",
                document_ids=[w["ok_doc"]],
            )
            await db.commit()
            assert cand.candidacy_status is CandidacyStatus.CONSENTED

        async with AsyncSessionLocal() as db:
            row = (
                await db.execute(
                    text(
                        "SELECT allowed_document_ids::text FROM consent_records"
                        " WHERE student_id = :s AND revoked_at IS NULL"
                    ),
                    {"s": str(w["student_id"])},
                )
            ).one()
        assert str(w["ok_doc"]) in row[0], f"tanlangan hujjat yozilmadi: {row[0]}"
        assert str(w["ai_only"]) not in row[0], "tanlanmagan hujjat ham yozildi"
    finally:
        await _purge_docs(tag)


@pytest.mark.asyncio
async def test_unverified_document_cannot_be_shared() -> None:
    """Xodim TASDIQLAMAGAN hujjatni tanlash 422 beradi.

    Jimgina tashlab ketilmaydi: talaba "tanladim" deb o'ylab, korxona esa
    hech narsa ko'rmasdi — va rozilik dalilida ham noto'g'ri yozilardi.
    """
    from fastapi import HTTPException

    from app.core.database import AsyncSessionLocal
    from app.services import candidate_list_service, student_service

    tag = __import__("uuid").uuid4().hex[:8]
    try:
        w = await _invited_world(tag)
        async with AsyncSessionLocal() as db:
            student = await student_service.get_by_user(db, w["user_id"])
            with pytest.raises(HTTPException) as e:
                await candidate_list_service.student_respond(
                    db, student, w["candidacy_id"], accept=True, channel="bot",
                    document_ids=[w["ai_only"]],
                )
            assert e.value.status_code == 422
            assert "tasdiqlagan" in str(e.value.detail)
    finally:
        await _purge_docs(tag)


@pytest.mark.asyncio
async def test_foreign_document_cannot_be_shared() -> None:
    """Boshqa talabaning hujjat ID'si bilan rozilik berib bo'lmaydi."""
    from fastapi import HTTPException

    from app.core.database import AsyncSessionLocal
    from app.services import candidate_list_service, student_service

    tag = __import__("uuid").uuid4().hex[:8]
    other = __import__("uuid").uuid4().hex[:8]
    try:
        w = await _invited_world(tag)
        o = await _invited_world(other)
        async with AsyncSessionLocal() as db:
            student = await student_service.get_by_user(db, w["user_id"])
            with pytest.raises(HTTPException) as e:
                await candidate_list_service.student_respond(
                    db, student, w["candidacy_id"], accept=True, channel="bot",
                    document_ids=[o["ok_doc"]],
                )
            assert e.value.status_code == 422
    finally:
        await _purge_docs(tag)
        await _purge_docs(other)


@pytest.mark.asyncio
async def test_staff_request_detail_lists_student_documents() -> None:
    """Xodim ARIZA ekranida talabaning hujjatlarini ko'radi.

    FUNKSIONAL BO'SHLIQ (tashqi tekshiruv): xodim arizani ko'rib
    chiqayotganda CV'ni UMUMAN ko'rmasdi — hujjat alohida tekshiruv
    navbatida yotardi va ariza ekranida unga havola yo'q edi. Xodim
    "qiziqishlar" matniga qarab qaror qabul qilishga majbur bo'lardi.

    Navbat javobida (`GET /admin/requests`) hujjatlar BO'SH bo'lishi ham
    tekshiriladi: har qator uchun presigned havola yasash navbatni
    sekinlashtirardi va ularning deyarli hammasi bosilmasdi.
    """
    import httpx

    from app.core.database import AsyncSessionLocal
    from app.core.security import create_access_token
    from app.models.enums import RequestType, UserRole
    from app.models.user import User
    from app.schemas.request import RequestSubmitIn
    from app.services import request_service, student_service
    from main import app

    tag = __import__("uuid").uuid4().hex[:8]
    try:
        w = await _invited_world(tag)
        async with AsyncSessionLocal() as db:
            student = await student_service.get_by_user(db, w["user_id"])
            user = await db.get(User, w["user_id"])
            req = await request_service.submit(
                db, student,
                RequestSubmitIn(type=RequestType.JOB, interests="CAD"),
                actor=user, source="web",
            )
            await db.commit()
            request_id = req.id

        officer_id = None
        async with AsyncSessionLocal() as db:
            from sqlalchemy import select

            officer_id = (
                await db.execute(
                    select(User.id).where(
                        User.corporate_email == f"m27.o.{tag}@turin.uz"
                    )
                )
            ).scalar_one()
        oh = {
            "Authorization": "Bearer "
            + create_access_token(str(officer_id), UserRole.PLACEMENT_OFFICER.value)
        }
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1"
        ) as c:
            detail = await c.get(f"/admin/requests/{request_id}", headers=oh)
            assert detail.status_code == 200, detail.text
            ids = {d["id"] for d in detail.json()["documents"]}
            assert str(w["ok_doc"]) in ids, "tasdiqlangan hujjat ko'rinmadi"
            assert str(w["ai_only"]) in ids, "tasdiqlanmagan hujjat ham ko'rinishi kerak"
            flags = {d["id"]: d["is_shareable"] for d in detail.json()["documents"]}
            assert flags[str(w["ok_doc"])] is True
            assert flags[str(w["ai_only"])] is False

            queue = await c.get("/admin/requests", headers=oh)
            assert queue.status_code == 200
            row = [x for x in queue.json() if x["id"] == str(request_id)][0]
            assert row["documents"] == [], "navbatda hujjatlar keraksiz yuklandi"
    finally:
        await _purge_docs(tag)


# ── Bot: rozilik hujjat tanlovidan KEYIN yoziladi ────────────────────────

class _FakeMsg:
    def __init__(self):
        self.answers: list[str] = []
        self.markup_edits = 0
        self.last_markup = None
        # Haqiqiy `Message` da ikkalasi HAR DOIM bor (bo'lmasa `None`) —
        # `close_buttons` ularni o'qiydi.
        self.text = None
        self.reply_markup = None

    async def answer(self, text, reply_markup=None):
        self.answers.append(text)
        self.last_markup = reply_markup

    async def edit_reply_markup(self, reply_markup=None):
        self.markup_edits += 1
        self.last_markup = reply_markup


class _FakeCb:
    def __init__(self, data: str):
        self.data = data
        self.message = _FakeMsg()
        self.from_user = type("U", (), {"id": 123456})()
        self.answered = False

    async def answer(self, text=None, show_alert=False):
        self.answered = True
        self.alert = text


def _cb_data(markup) -> list[str]:
    return [b.callback_data for row in markup.inline_keyboard for b in row]


class _FakeState:
    def __init__(self):
        self._d: dict = {}

    async def get_data(self):
        return dict(self._d)

    async def update_data(self, **kw):
        self._d.update(kw)
        return dict(self._d)


@pytest.mark.asyncio
async def test_bot_consent_waits_for_document_choice(monkeypatch) -> None:
    """"Roziman" bosilganda rozilik DARHOL yozilmaydi.

    Avval hujjat tanlovi ko'rsatiladi va rozilik faqat "Tasdiqlash" dan
    keyin yoziladi — tanlangan hujjatlar BILAN. Ilgari rozilik tugma
    bosilishi bilan yozilar va hujjat ro'yxati hamisha bo'sh qolardi.

    ID'lar HAQIQIY UUID: qisqa soxta ID ("CAND1", "d1") Telegramning 64
    baytlik `callback_data` chegarasini yashirib qo'ygan edi (tashqi
    tekshiruv topilmasi). Hajmning o'zini `tests/test_m28.py` qo'riqlaydi.
    """
    import uuid as _uuid

    from app.bot import api_client
    from app.bot.handlers import actions

    cand_id = str(_uuid.uuid4())
    d1, d2 = str(_uuid.uuid4()), str(_uuid.uuid4())
    calls: list[dict] = []

    async def fake_docs(tg):
        return [
            {"id": d1, "doc_type": "RESUME_CV", "is_shareable": True},
            # Ulashib bo'lmaydigan hujjat tanlovda KO'RINMASLIGI kerak.
            {"id": d2, "doc_type": "LANGUAGE_CERTIFICATE", "is_shareable": False},
        ]

    async def fake_respond(tg, candidacy_id, accept, document_ids=None):
        calls.append(
            {"candidacy": candidacy_id, "accept": accept, "docs": document_ids}
        )
        return {}

    monkeypatch.setattr(api_client, "get_documents", fake_docs)
    monkeypatch.setattr(api_client, "respond_consent", fake_respond)

    state = _FakeState()
    cb = _FakeCb(f"cons:y:{cand_id}")
    await actions.consent_answer(cb, state)
    assert calls == [], "rozilik hujjat tanlovidan OLDIN yozildi"
    buttons = _cb_data(cb.message.last_markup)
    # Tanlovda FAQAT ulashsa bo'ladigan hujjat bor (bittasi + tasdiqlash).
    sid = buttons[-1].split(":", 1)[1]
    assert buttons == [f"cdoc:{sid}:0", f"cdok:{sid}"], buttons
    for b in buttons:
        assert len(b.encode()) <= 64, f"{len(b.encode())} bayt: {b}"

    # Hujjatni belgilaymiz va tasdiqlaymiz.
    await actions.consent_doc_toggle(_FakeCb(f"cdoc:{sid}:0"), state)
    await actions.consent_doc_confirm(_FakeCb(f"cdok:{sid}"), state)
    assert calls == [{"candidacy": cand_id, "accept": True, "docs": [d1]}]


@pytest.mark.asyncio
async def test_bot_doc_toggle_tells_the_student_when_state_is_gone() -> None:
    """Holat yo'qolsa tugma JIMGINA o'tkazib yuborilmaydi.

    Tugma endi tartib raqamini olib yuradi, ro'yxat esa FSM holatida
    (redis). Redis restart bo'lsa indeks hech narsani anglatmaydi —
    talaba tugmani bosaverib, hech narsa o'zgarmaganini ko'rardi.
    """
    from app.bot.handlers import actions

    cb = _FakeCb("cdoc:yoq_bunday_sid:0")
    await actions.consent_doc_toggle(cb, _FakeState())
    assert cb.answered, "talabaga hech narsa aytilmadi"
    assert cb.message.markup_edits == 0, "bo'sh holatda klaviatura qayta chizildi"


@pytest.mark.asyncio
async def test_bot_consent_skips_picker_without_documents(monkeypatch) -> None:
    """Ulashishga yaroqli hujjati yo'q talabaga qo'shimcha qadam YO'Q.

    Aks holda u bosadigan tugmasi bo'lmagan ekranni ko'rardi.
    """
    from app.bot import api_client
    from app.bot.handlers import actions

    calls: list[dict] = []

    async def fake_docs(tg):
        return [{"id": "d2", "doc_type": "RESUME_CV", "is_shareable": False}]

    async def fake_respond(tg, candidacy_id, accept, document_ids=None):
        calls.append({"accept": accept, "docs": document_ids})
        return {}

    monkeypatch.setattr(api_client, "get_documents", fake_docs)
    monkeypatch.setattr(api_client, "respond_consent", fake_respond)

    await actions.consent_answer(_FakeCb(f"cons:y:{__import__('uuid').uuid4()}"), _FakeState())
    assert calls == [{"accept": True, "docs": None}]


@pytest.mark.asyncio
async def test_bot_decline_never_asks_for_documents(monkeypatch) -> None:
    """Rad etishda hujjat so'ralmaydi — mantiqsiz va vaqt oladi."""
    from app.bot import api_client
    from app.bot.handlers import actions

    calls: list[dict] = []

    async def boom(tg):
        raise AssertionError("rad etishda hujjat ro'yxati so'raldi")

    async def fake_respond(tg, candidacy_id, accept, document_ids=None):
        calls.append({"accept": accept})
        return {}

    monkeypatch.setattr(api_client, "get_documents", boom)
    monkeypatch.setattr(api_client, "respond_consent", fake_respond)

    await actions.consent_answer(_FakeCb(f"cons:n:{__import__('uuid').uuid4()}"), _FakeState())
    assert calls == [{"accept": False}]


# ── Tashqi tekshiruv, 2-aylanma: bo'shatilgan maydon saqlanishi ──────────

@pytest.mark.asyncio
async def test_cleared_draft_field_is_really_cleared() -> None:
    """Qoralamadagi qiymatni BO'SHATIB saqlash mumkin.

    TASHQI TEKSHIRUVDA TOPILGAN: frontend bo'sh maydonlarni so'rovdan
    chiqarib tashlardi, server esa `patch` ni mavjud qoralama bilan
    QO'SHADI — natijada o'chirilgan izoh bazada qolar va sahifa qayta
    ochilganda yana chiqardi.

    Server tomoni bo'sh satrni ALLAQACHON to'g'ri saqlaydi (bot "o'tkazib
    yuborish" tugmasi ham shuni yuboradi); bu test o'sha shartnomani
    qulflaydi, frontend endi shunga amal qiladi.
    """
    from app.core.database import AsyncSessionLocal
    from app.models.enums import RequestType
    from app.services import request_service, student_service

    tag = __import__("uuid").uuid4().hex[:8]
    try:
        w = await _invited_world(tag)
        async with AsyncSessionLocal() as db:
            student = await student_service.get_by_user(db, w["user_id"])
            draft = await request_service.get_or_create_draft(
                db, student, RequestType.JOB, created_by=w["user_id"]
            )
            draft = await request_service.save_draft(db, draft, {"note": "eski izoh"})
            assert draft.draft_data["note"] == "eski izoh"

            draft = await request_service.save_draft(db, draft, {"note": ""})
            await db.commit()
            assert draft.draft_data["note"] == "", "bo'shatish saqlanmadi"
    finally:
        await _purge_docs(tag)


@pytest.mark.asyncio
async def test_submit_keeps_explicitly_emptied_field_empty() -> None:
    """ATAYLAB bo'shatilgan maydon qoralamadan QAYTA TIKLANMAYDI.

    `_resolve_fields` ilgari `payload.X or draft.get(X)` qilardi, ya'ni
    bo'sh qiymat "yuborilmagan" bilan bir xil sanalardi. Talaba izohni
    o'chirib yuborsa ham, arizada eski izoh paydo bo'lardi.

    Bot yo'li (maydon UMUMAN yuborilmagan) esa qoralamadan olishda davom
    etadi — pastdagi test shuni tekshiradi.
    """
    from app.core.database import AsyncSessionLocal
    from app.models.enums import RequestType
    from app.models.user import User
    from app.schemas.request import RequestSubmitIn
    from app.services import request_service, student_service

    tag = __import__("uuid").uuid4().hex[:8]
    try:
        w = await _invited_world(tag)
        async with AsyncSessionLocal() as db:
            student = await student_service.get_by_user(db, w["user_id"])
            user = await db.get(User, w["user_id"])
            draft = await request_service.get_or_create_draft(
                db, student, RequestType.JOB, created_by=w["user_id"]
            )
            await request_service.save_draft(
                db, draft, {"interests": "CAD", "note": "eski izoh"}
            )
            await db.commit()

        async with AsyncSessionLocal() as db:
            student = await student_service.get_by_user(db, w["user_id"])
            user = await db.get(User, w["user_id"])
            req = await request_service.submit(
                db, student,
                # `note=None` ATAYLAB yuborilgan (web formasi shunday qiladi)
                RequestSubmitIn(type=RequestType.JOB, interests="CAD", note=None),
                actor=user, source="web",
            )
            await db.commit()
            assert req.note is None, f"o'chirilgan izoh qaytib keldi: {req.note!r}"
    finally:
        await _purge_docs(tag)


@pytest.mark.asyncio
async def test_submit_without_field_still_uses_the_draft() -> None:
    """Maydon UMUMAN yuborilmasa — qoralamadan olinadi (BOT yo'li).

    Bot anketani bosqichma-bosqich to'ldirib, yuborishda qisman payload
    beradi. Yuqoridagi tuzatish bu xatti-harakatni BUZMASLIGI kerak.
    """
    from app.core.database import AsyncSessionLocal
    from app.models.enums import RequestType
    from app.models.user import User
    from app.schemas.request import RequestSubmitIn
    from app.services import request_service, student_service

    tag = __import__("uuid").uuid4().hex[:8]
    try:
        w = await _invited_world(tag)
        async with AsyncSessionLocal() as db:
            student = await student_service.get_by_user(db, w["user_id"])
            draft = await request_service.get_or_create_draft(
                db, student, RequestType.JOB, created_by=w["user_id"]
            )
            await request_service.save_draft(
                db, draft, {"interests": "CAD", "note": "botdagi izoh"}
            )
            await db.commit()

        async with AsyncSessionLocal() as db:
            student = await student_service.get_by_user(db, w["user_id"])
            user = await db.get(User, w["user_id"])
            req = await request_service.submit(
                db, student,
                RequestSubmitIn(type=RequestType.JOB),  # `note` YO'Q
                actor=user, source="bot",
            )
            await db.commit()
            assert req.note == "botdagi izoh", "qoralamadan olinmadi"
            assert req.interests == "CAD"
    finally:
        await _purge_docs(tag)


# ── Tashqi tekshiruv, 3-aylanma: ikki taklif tanlovi aralashmasin ────────

async def _open_picker(actions, state, cand_id: str, docs: list[dict]) -> str:
    """Taklif uchun hujjat tanlovini ochadi va sessiya tokenini qaytaradi."""
    cb = _FakeCb(f"cons:y:{cand_id}")
    await actions.consent_answer(cb, state)
    return _cb_data(cb.message.last_markup)[-1].split(":", 1)[1]


@pytest.mark.asyncio
async def test_two_invitations_do_not_share_the_document_choice(monkeypatch) -> None:
    """B taklifi uchun tanlangan hujjat A taklifiga KETMAYDI.

    TASHQI TEKSHIRUVDA TOPILGAN: talaba A taklifini, keyin B taklifini
    ochadi; B uchun hujjat tanlab, ekranni yuqoriga surib A xabaridagi
    "Tasdiqlash" ni bossa, B uchun tanlangan hujjatlar A KORXONASIGA
    ulashilardi — talaba hech qachon rozi bo'lmagan tashkilotga.

    Sababi: nomzodlik tugmadan, hujjatlar esa UMUMIY holatdan olinardi va
    ularning bir taklifga tegishliligi tekshirilmasdi. Endi har
    klaviatura o'z SESSIYA TOKENIGA ega va eski xabardagi tugma mos
    kelmaydi.
    """
    import uuid as _uuid

    from app.bot import api_client
    from app.bot.handlers import actions

    cand_a, cand_b = str(_uuid.uuid4()), str(_uuid.uuid4())
    doc = str(_uuid.uuid4())
    calls: list[dict] = []

    async def fake_docs(tg):
        return [{"id": doc, "doc_type": "RESUME_CV", "is_shareable": True}]

    async def fake_respond(tg, candidacy_id, accept, document_ids=None):
        calls.append({"candidacy": candidacy_id, "docs": document_ids})
        return {}

    monkeypatch.setattr(api_client, "get_documents", fake_docs)
    monkeypatch.setattr(api_client, "respond_consent", fake_respond)

    state = _FakeState()
    sid_a = await _open_picker(actions, state, cand_a, [doc])
    sid_b = await _open_picker(actions, state, cand_b, [doc])
    assert sid_a != sid_b, "ikki klaviatura bitta sessiya tokenini oldi"

    # B uchun hujjat tanlanadi.
    await actions.consent_doc_toggle(_FakeCb(f"cdoc:{sid_b}:0"), state)

    # A xabaridagi ESKI "Tasdiqlash" bosiladi.
    stale = _FakeCb(f"cdok:{sid_a}")
    await actions.consent_doc_confirm(stale, state)
    assert calls == [], "eskirgan tugma rozilik yozdi"
    assert stale.answered, "talabaga hech narsa aytilmadi"

    # B ning o'z tugmasi esa ishlaydi — va AYNAN B ga yozadi.
    await actions.consent_doc_confirm(_FakeCb(f"cdok:{sid_b}"), state)
    assert calls == [{"candidacy": cand_b, "docs": [doc]}]


@pytest.mark.asyncio
async def test_stale_toggle_does_not_touch_the_active_choice(monkeypatch) -> None:
    """Eski xabardagi belgilash YANGI taklifning tanlovini o'zgartirmaydi.

    Aks holda eski xabar yangi taklifning hujjatlari bilan qayta
    chizilar va talaba qaysi taklifga qaraётganini bilmay qolardi.
    """
    import uuid as _uuid

    from app.bot import api_client
    from app.bot.handlers import actions

    doc = str(_uuid.uuid4())

    async def fake_docs(tg):
        return [{"id": doc, "doc_type": "RESUME_CV", "is_shareable": True}]

    async def fake_respond(tg, candidacy_id, accept, document_ids=None):
        return {}

    monkeypatch.setattr(api_client, "get_documents", fake_docs)
    monkeypatch.setattr(api_client, "respond_consent", fake_respond)

    state = _FakeState()
    sid_a = await _open_picker(actions, state, str(_uuid.uuid4()), [doc])
    sid_b = await _open_picker(actions, state, str(_uuid.uuid4()), [doc])

    stale = _FakeCb(f"cdoc:{sid_a}:0")
    await actions.consent_doc_toggle(stale, state)
    assert stale.message.markup_edits == 0, "eski xabar qayta chizildi"
    assert (await state.get_data()).get("consent_pick") == [], (
        "eski tugma yangi taklifning tanlovini o'zgartirdi"
    )
    # Yangi sessiya buzilmagan.
    fresh = _FakeCb(f"cdoc:{sid_b}:0")
    await actions.consent_doc_toggle(fresh, state)
    assert (await state.get_data()).get("consent_pick") == [doc]


@pytest.mark.asyncio
async def test_confirm_without_session_does_not_grant_consent(monkeypatch) -> None:
    """Holat yo'qolgan bo'lsa tasdiqlash rozilik YOZMAYDI.

    Ilgari bo'sh holatda ham rozilik ketaverardi (hujjatsiz): talaba
    tasdiqlaganini o'ylab, aslida hech qaysi hujjat ulashilmasdi.

    `respond_consent` ATAYLAB portlaydi: shunda "chaqirilmadi" tekshiruvi
    tarmoq xatosi tufayli TASODIFAN o'tib ketmaydi (birinchi yozgan
    variantim aynan shu sababdan yolg'on yashil bergan edi).
    """
    from app.bot import api_client
    from app.bot.handlers import actions

    async def boom(*a, **kw):
        raise AssertionError("sessiyasiz tasdiqlash rozilik yubordi")

    monkeypatch.setattr(api_client, "respond_consent", boom)

    cb = _FakeCb("cdok:yoq_bunday_sid")
    await actions.consent_doc_confirm(cb, _FakeState())
    assert cb.answered, "talabaga hech narsa aytilmadi"
    assert cb.message.answers == [], "bo'sh holatda rozilik xabari chiqdi"
    assert cb.message.markup_edits == 0
