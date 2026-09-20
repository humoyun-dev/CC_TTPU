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
            "DELETE FROM users WHERE corporate_email LIKE :u",
        ):
            await db.execute(text(q), {"u": f"%{tag}@turin.uz"})
        await db.commit()


async def _submitted_request(tag: str):
    """Yuborilgan ariza + uni yuborgan foydalanuvchi. `(user_id, request_id)`."""
    from _helpers import program_id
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
        st = await student_service.onboard(
            db, u,
            StudentOnboarding(
                student_id_number=f"M27{tag}", first_name="A", last_name="B",
                program_id=await program_id(db), current_gpa=3.0,
                graduation_year=2027, employment_status=EmploymentStatus.SEEKING,
            ),
        )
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

    from _helpers import program_id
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
            st = await student_service.onboard(
                db, u,
                StudentOnboarding(
                    student_id_number=f"M27{tag}", first_name="A", last_name="B",
                    program_id=await program_id(db), current_gpa=3.0,
                    graduation_year=2027, employment_status=EmploymentStatus.SEEKING,
                ),
            )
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
