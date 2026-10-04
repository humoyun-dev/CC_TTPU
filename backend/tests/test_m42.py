"""Ish joyi sonlari ro'yxat bilan ZID bo'lmasin (critique P0, 2026-09-29).

    docker compose exec -T api python -m pytest -q tests/test_m42.py

Topilgan nuqson: bir necha blokda `jami = len(rows)` edi — ro'yxat `_LIMIT`
bilan kesilgani uchun son ham 10 da to'xtardi. "Egasiz navbat" va "Hujjat
tekshiruvi" esa faqat SON qaytarardi: ish joyida to'q sariq "23" turardi,
ostida esa "navbatda ish yo'q". Koordinator bir vaqtda "ish bor" va "ish
yo'q" degan ikki xabar olardi.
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

import pytest  # noqa: E402
from sqlalchemy import text  # noqa: E402

from _helpers import program_id, verified  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.models.document import StudentDocument  # noqa: E402
from app.models.enums import (  # noqa: E402
    DocStatus,
    DocType,
    EmploymentStatus,
    RequestStatus,
    RequestType,
    UserRole,
)
from app.models.placement import EmploymentRequest  # noqa: E402
from app.models.user import User  # noqa: E402
from app.schemas.student import StudentOnboarding  # noqa: E402
from app.services import student_service, workbench_service  # noqa: E402


@pytest.fixture(autouse=True)
async def _dispose():
    """Har test o'z event loop'ida — global engine va Redis mijozi eskisiga
    bog'lanib qolmasin (test_m10 bilan bir xil naqsh; bu fayl HTTP ham chaqiradi)."""
    yield
    from app.core import tokens
    from app.core.database import engine

    await engine.dispose()
    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None


@pytest.mark.asyncio
async def test_workbench_counts_are_full_and_count_only_queues_have_rows(monkeypatch) -> None:
    # Ro'yxat 1 ta elementga kesiladi — son esa kesilmasligi kerak.
    monkeypatch.setattr(workbench_service, "_LIMIT", 1)
    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            officer = User(
                corporate_email=f"m42.o.{tag}@turin.uz", email_verified=True,
                role=UserRole.PLACEMENT_OFFICER,
            )
            su = User(corporate_email=f"m42.s.{tag}@turin.uz", email_verified=True)
            db.add_all([officer, su])
            await db.flush()
            st = await verified(db, await student_service.onboard(
                db, su,
                StudentOnboarding(
                    student_id_number=f"M42{tag}", first_name="Aziza", last_name="Karimova",
                    program_id=await program_id(db), current_gpa=3.4,
                    graduation_year=2027, employment_status=EmploymentStatus.SEEKING,
                ),
            ))
            now = datetime.now(UTC)
            # Bitta talabada har TUR bo'yicha bitta ochiq ariza bo'la oladi.
            reqs = [
                EmploymentRequest(
                    student_id=st.id, type=rt, status=RequestStatus.SUBMITTED,
                    submitted_at=now,
                )
                for rt in (RequestType.JOB, RequestType.INTERNSHIP)
            ]
            db.add_all(reqs)
            for i in range(2):
                db.add(StudentDocument(
                    student_id=st.id, doc_type=DocType.RESUME_CV,
                    file_path=f"m42/{tag}/{i}.pdf", file_hash=f"{tag}{i}".ljust(64, "0"),
                    status=DocStatus.NEEDS_REVIEW,
                ))
            await db.commit()
            officer_id, req_ids = officer.id, [r.id for r in reqs]

        async with AsyncSessionLocal() as db:
            wb = await workbench_service.workbench(db, officer_id)
        for blok in ("egasiz_navbat", "hujjatlar"):
            # Boshqa testlar qoldig'i bo'lishi mumkin — shuning uchun >=.
            assert wb[blok]["jami"] >= 2, f"{blok}: son ro'yxat bilan kesildi"
            assert len(wb[blok]["elementlar"]) == 1, f"{blok}: elementlar qaytmadi"
            item = wb[blok]["elementlar"][0]
            # `talaba_id` — ish joyi qatori shu talabaning sahifasiga olib boradi.
            assert item["talaba"] and item["talaba_id"] and item["qadam"]

        # Ikkala ariza menga, muddati O'TGAN — son va kechikkan TO'LIQ.
        async with AsyncSessionLocal() as db:
            for rid in req_ids:
                r = await db.get(EmploymentRequest, rid)
                r.assigned_to = officer_id
                r.due_at = now - timedelta(days=1)
            await db.commit()
        async with AsyncSessionLocal() as db:
            wb = await workbench_service.workbench(db, officer_id)
        mine = wb["arizalarim"]
        assert mine["jami"] == 2
        assert mine["kechikkan"] == 2, "kechikkanlar faqat ko'rsatilgan qatordan sanaldi"
        assert len(mine["elementlar"]) == 1
        assert wb["kechikkan"] == 2, "umumiy kechikkan son faqat MENIKI bo'lishi kerak"
    finally:
        of_students = (
            "student_id IN (SELECT id FROM students WHERE user_id IN"
            " (SELECT id FROM users WHERE corporate_email LIKE :u))"
        )
        async with AsyncSessionLocal() as db:
            for q in (
                f"DELETE FROM employment_requests WHERE {of_students}",
                f"DELETE FROM student_documents WHERE {of_students}",
                f"DELETE FROM employment_surveys WHERE {of_students}",
                "DELETE FROM students WHERE user_id IN (SELECT id FROM users"
                " WHERE corporate_email LIKE :u)",
                "DELETE FROM notification_outbox WHERE recipient_user_id IN"
                " (SELECT id FROM users WHERE corporate_email LIKE :u)",
                "DELETE FROM users WHERE corporate_email LIKE :u",
            ):
                await db.execute(text(q), {"u": f"%{tag}@turin.uz"})
            await db.commit()


@pytest.mark.asyncio
async def test_error_without_explicit_language_follows_accept_language() -> None:
    """Tilsiz `t()` UI tilida javob beradi (E2E sinovi, 2026-09-30).

    Topilgan nuqson: rus tilidagi admin panel noto'g'ri parolga "Login yoki
    parol noto'g'ri." (o'zbekcha) oldi — backend `Accept-Language` ni
    e'tiborsiz qoldirardi. Bot va Celery'da (so'rovsiz) til avvalgidek standart.
    """
    import httpx

    from app.core.i18n import t
    from main import app

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test/api/v1"
    ) as c:
        # Parol tasodifiy: literal qiymatni sir skaneri (GitGuardian) parol deb yiqitardi.
        body = {"identifier": f"yoq_{uuid.uuid4().hex[:8]}", "password": uuid.uuid4().hex}
        ru = await c.post("/auth/login", json=body, headers={"Accept-Language": "ru"})
        en = await c.post("/auth/login", json=body, headers={"Accept-Language": "en-US,en;q=0.9"})
        uz = await c.post("/auth/login", json=body)
    assert ru.status_code == 401 and ru.json()["detail"] == t("auth.credentials_invalid", "RU")
    assert en.json()["detail"] == t("auth.credentials_invalid", "EN")
    assert uz.json()["detail"] == t("auth.credentials_invalid", "UZ")
    # So'rovdan tashqarida — standart til.
    assert t("auth.credentials_invalid") == t("auth.credentials_invalid", "UZ")


@pytest.mark.asyncio
async def test_ai_verified_document_waits_for_staff_until_reviewed() -> None:
    """AI tasdiqlagan hujjat xodim navbatiga TUSHADI (E2E sinovi, 2026-09-30).

    Topilgan nuqson: navbat faqat `NEEDS_REVIEW` edi, `is_shareable` esa
    xodim tasdig'ini talab qiladi — AI ishonch bilan tasdiqlagan CV hech
    qachon korxonaga ochilmasdi (oqim boshi berk).
    """
    from app.models.enums import DocStatus as DS
    from app.schemas.document import DocumentReviewIn
    from app.services import document_service

    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            officer = User(
                corporate_email=f"m42.d.{tag}@turin.uz", email_verified=True,
                role=UserRole.PLACEMENT_OFFICER,
            )
            su = User(corporate_email=f"m42.e.{tag}@turin.uz", email_verified=True)
            db.add_all([officer, su])
            await db.flush()
            st = await verified(db, await student_service.onboard(
                db, su,
                StudentOnboarding(
                    student_id_number=f"M42D{tag}", first_name="Nodira", last_name="Aliyeva",
                    program_id=await program_id(db), current_gpa=3.1,
                    graduation_year=2027, employment_status=EmploymentStatus.SEEKING,
                ),
            ))
            doc = StudentDocument(
                student_id=st.id, doc_type=DocType.RESUME_CV,
                file_path=f"m42/{tag}/cv.pdf", file_hash=f"d{tag}".ljust(64, "0"),
                status=DS.AI_VERIFIED,
            )
            db.add(doc)
            await db.commit()
            doc_id, officer_id = doc.id, officer.id
            assert not doc.is_shareable

        async with AsyncSessionLocal() as db:
            queue = {r.id for r in await document_service.review_queue(db, limit=500)}
            wb = await workbench_service.workbench(db, officer_id)
        assert doc_id in queue, "AI tasdiqlagan hujjat xodim navbatida yo'q"
        assert str(doc_id) in {e["id"] for e in wb["hujjatlar"]["elementlar"]} or (
            wb["hujjatlar"]["jami"] > len(wb["hujjatlar"]["elementlar"])
        )

        async with AsyncSessionLocal() as db:
            officer = await db.get(User, officer_id)
            reviewed = await document_service.apply_review(
                db, officer, doc_id, DocumentReviewIn(status=DS.AI_VERIFIED, review_notes="ok")
            )
            assert reviewed.is_shareable
        async with AsyncSessionLocal() as db:
            queue = {r.id for r in await document_service.review_queue(db, limit=500)}
        assert doc_id not in queue, "xodim tasdiqlagandan keyin ham navbatda"
    finally:
        of_students = (
            "student_id IN (SELECT id FROM students WHERE user_id IN"
            " (SELECT id FROM users WHERE corporate_email LIKE :u))"
        )
        async with AsyncSessionLocal() as db:
            for q in (
                f"DELETE FROM student_documents WHERE {of_students}",
                f"DELETE FROM employment_surveys WHERE {of_students}",
                "DELETE FROM students WHERE user_id IN (SELECT id FROM users"
                " WHERE corporate_email LIKE :u)",
                "DELETE FROM notification_outbox WHERE recipient_user_id IN"
                " (SELECT id FROM users WHERE corporate_email LIKE :u)",
                "DELETE FROM audit_log WHERE actor_id IN (SELECT id FROM users"
                " WHERE corporate_email LIKE :u)",
                "DELETE FROM users WHERE corporate_email LIKE :u",
            ):
                await db.execute(text(q), {"u": f"%{tag}@turin.uz"})
            await db.commit()


def test_employer_page_shows_readable_document_and_tashkent_expiry() -> None:
    """Korxona sahifasi: hujjat nomi o'qiladigan, muddat TOSHKENT sanasi (E2E, 2026-09-30).

    Topilgan nuqsonlar: havola matni xom `RESUME_CV`, fayl `RESUME_CV.bin`
    bo'lib yuklanardi, muddat esa UTC sanasi — admin panelda 14.10, korxonada 13.10.
    """
    from datetime import datetime as dt

    from app.api.v1.endpoints.employer import _EXT, _doc_label, _local_date
    from app.models.enums import UserLanguage

    assert _doc_label("RESUME_CV", UserLanguage.EN) == "Resume (CV)"
    assert "RESUME_CV" not in _doc_label("RESUME_CV", UserLanguage.UZ)
    # 2026-10-13 19:30 UTC = 2026-10-14 00:30 Toshkent.
    moment = dt(2026, 10, 13, 19, 30, tzinfo=UTC)
    assert _local_date(moment, UserLanguage.UZ) == "14.10.2026"
    assert _local_date(moment, UserLanguage.EN) == "14/10/2026"
    assert _EXT["application/pdf"] == "pdf"


@pytest.mark.asyncio
async def test_next_steps_follow_ui_language_bot_keeps_profile_language() -> None:
    """"Keyingi qadamlar" UI tilida (E2E, 2026-09-30).

    Topilgan nuqson: rus tilidagi sahifada maslahatlar o'zbekcha chiqardi —
    matn profil tilidan (UZ) olinardi. Sarlavhasiz (bot) so'rovda profil tili qoladi.
    """
    import httpx

    from app.core.security import create_access_token
    from main import app

    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            su = User(corporate_email=f"m42.n.{tag}@turin.uz", email_verified=True)
            db.add(su)
            await db.flush()
            await student_service.onboard(
                db, su,
                StudentOnboarding(
                    student_id_number=f"M42N{tag}", first_name="Olim", last_name="Qosimov",
                    program_id=await program_id(db), current_gpa=3.0,
                    graduation_year=2027, employment_status=EmploymentStatus.SEEKING,
                ),
            )
            await db.commit()
            token = create_access_token(str(su.id), "STUDENT", token_version=su.token_version)

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test/api/v1"
        ) as c:
            h = {"Authorization": f"Bearer {token}"}
            ru = (await c.get("/students/me/next-steps", headers={**h, "Accept-Language": "ru"})).json()
            plain = (await c.get("/students/me/next-steps", headers=h)).json()
        import re

        cyr = re.compile(r"[А-Яа-яЁё]")
        assert ru["steps"] and all(cyr.search(s["title"]) for s in ru["steps"]), (
            "Accept-Language: ru bo'lsa ham maslahat o'zbekcha"
        )
        # Sarlavhasiz (bot) — profil tili (UZ): kirill yo'q.
        assert plain["steps"] and not any(cyr.search(s["title"]) for s in plain["steps"])
    finally:
        of_students = (
            "student_id IN (SELECT id FROM students WHERE user_id IN"
            " (SELECT id FROM users WHERE corporate_email LIKE :u))"
        )
        async with AsyncSessionLocal() as db:
            for q in (
                f"DELETE FROM employment_surveys WHERE {of_students}",
                "DELETE FROM students WHERE user_id IN (SELECT id FROM users"
                " WHERE corporate_email LIKE :u)",
                "DELETE FROM notification_outbox WHERE recipient_user_id IN"
                " (SELECT id FROM users WHERE corporate_email LIKE :u)",
                "DELETE FROM users WHERE corporate_email LIKE :u",
            ):
                await db.execute(text(q), {"u": f"%{tag}@turin.uz"})
            await db.commit()
