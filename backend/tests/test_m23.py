"""Brauzerda (haqiqiy foydalanuvchi sifatida) topilgan nuqsonlar.

    docker compose run --rm api pytest -q tests/test_m23.py

TOPILISH USULI: stack ko'tarilib, admin va talaba paneli brauzerda
qo'lda bosib chiqildi. Bu testlar o'sha yerda topilgan xatolarni
QULFLAYDI — ularning hech biri mavjud 250 testda tutilmagan edi.
"""
from __future__ import annotations

import asyncio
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

from _helpers import program_id, verified  # noqa: E402

from app.core import tokens  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.models.enums import EmploymentStatus, RequestType  # noqa: E402
from app.models.user import User  # noqa: E402
from app.schemas.student import StudentOnboarding  # noqa: E402
from app.services import request_service, student_service  # noqa: E402


@pytest.fixture(autouse=True)
async def _dispose():
    yield
    from app.core.database import engine

    await engine.dispose()
    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None


async def _make_student(tag: str):
    async with AsyncSessionLocal() as db:
        u = User(corporate_email=f"m23.{tag}@turin.uz", email_verified=True)
        db.add(u)
        await db.flush()
        st = await verified(db, await student_service.onboard(
            db, u,
            StudentOnboarding(
                student_id_number=f"M23{tag}", first_name="A", last_name="B",
                program_id=await program_id(db), current_gpa=3.0,
                graduation_year=2027, employment_status=EmploymentStatus.SEEKING,
            ),
        ))
        await db.commit()
        return u.id, st.id


async def _purge(tag: str) -> None:
    async with AsyncSessionLocal() as db:
        for q in (
            "DELETE FROM status_events WHERE entity_id IN"
            " (SELECT id FROM employment_requests WHERE student_id IN"
            " (SELECT id FROM students WHERE user_id IN"
            " (SELECT id FROM users WHERE corporate_email LIKE :u)))",
            "DELETE FROM employment_requests WHERE student_id IN"
            " (SELECT id FROM students WHERE user_id IN"
            " (SELECT id FROM users WHERE corporate_email LIKE :u))",
            "DELETE FROM notification_outbox WHERE recipient_user_id IN"
            " (SELECT id FROM users WHERE corporate_email LIKE :u)",
            "DELETE FROM employment_surveys WHERE student_id IN"
            " (SELECT id FROM students WHERE user_id IN"
            " (SELECT id FROM users WHERE corporate_email LIKE :u))",
            "DELETE FROM student_skills WHERE student_id IN"
            " (SELECT id FROM students WHERE user_id IN"
            " (SELECT id FROM users WHERE corporate_email LIKE :u))",
            "DELETE FROM students WHERE user_id IN"
            " (SELECT id FROM users WHERE corporate_email LIKE :u)",
            "DELETE FROM notification_outbox WHERE recipient_user_id IN (SELECT id FROM users WHERE corporate_email LIKE :u)",
            "DELETE FROM users WHERE corporate_email LIKE :u",
        ):
            await db.execute(text(q), {"u": f"%{tag}@turin.uz"})
        await db.commit()


@pytest.mark.asyncio
async def test_draft_race_recovery_does_not_500(monkeypatch) -> None:
    """PARALLEL qoralama ochish 500 BERMASLIGI kerak.

    BRAUZERDA TOPILGAN: `POST /requests/me/draft/{type}` ni 5 marta
    parallel yuborish UCHTA 500 qaytardi. Ishlab chiqarishda bu kutilgan
    holat, chunki:

      - React dev rejimi `useEffect` ni IKKI marta chaqiradi;
      - talaba turni tez almashtirsa yoki tugmani ikki marta bossa;
      - reja §6 talab qilgan "bot va web bir vaqtda" holati.

    `get_or_create_draft` da bu yo'l uchun `except IntegrityError`
    handleri BOR edi ("Mavjudini qaytaramiz, 500 emas"), lekin handler
    O'ZI yiqilardi: `await db.rollback()` sessiyadagi obyektlarni EXPIRE
    qiladi va keyingi `student.id` murojaati SINXRON lazy load bo'lib
    `MissingGreenlet` beradi.

    Ya'ni himoya YOZILGAN, lekin ISHLAMAGAN — va hech qanday test uni
    tekshirmagan (mavjud testlar qoralamani navbatma-navbat ochadi).

    TO'QNASHUV DETERMINISTIK QILINGAN: `asyncio.gather` bilan vazifalar
    `await` nuqtalarida navbatlashib ketadi va to'qnashuv YUZ BERMAYDI
    (shu sababli oddiy parallel test bu xatoni TUTMAYDI). Shuning uchun
    `_find_open` "hali hech narsa yo'q" deb javob beradigan qilib
    almashtiriladi — ya'ni A qatorni B yozib bo'lgandan KEYIN kiritishga
    urinadi. Bu aynan haqiqiy poyga natijasi.
    """
    tag = uuid.uuid4().hex[:8]
    user_id, student_id = await _make_student(tag)
    try:
        # B sessiyasi: qoralamani YARATADI va commit qiladi.
        async with AsyncSessionLocal() as db_b:
            student_b = await student_service.get_by_user(db_b, user_id)
            first = await request_service.get_or_create_draft(
                db_b, student_b, RequestType.TRAINEESHIP, created_by=user_id
            )
            first_id = first.id
            await db_b.commit()

        # A sessiyasi: "oldin qaraganida hech narsa yo'q edi".
        async def _blind(*a, **kw):
            return None

        monkeypatch.setattr(request_service, "_find_open", _blind)

        async with AsyncSessionLocal() as db_a:
            student_a = await student_service.get_by_user(db_a, user_id)
            again = await request_service.get_or_create_draft(
                db_a, student_a, RequestType.TRAINEESHIP, created_by=user_id
            )
            # Handler MAVJUDINI qaytarishi kerak, yangi yaratmasligi.
            assert again.id == first_id, "boshqa qoralama qaytdi"
            await db_a.commit()

        async with AsyncSessionLocal() as db:
            n = (
                await db.execute(
                    text(
                        "SELECT count(*) FROM employment_requests"
                        " WHERE student_id = :s AND type = 'TRAINEESHIP'"
                    ),
                    {"s": str(student_id)},
                )
            ).scalar_one()
        assert n == 1, f"bazada {n} qator — dublikat yaratildi"
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_parallel_draft_requests_all_succeed() -> None:
    """Haqiqiy parallel so'rovlar: hammasi 2xx va BITTA qoralama.

    Yuqoridagi test kod yo'lini deterministik tekshiradi; bu esa
    haqiqiy holatni — bir nechta so'rov bir vaqtda kelishini.
    """
    tag = uuid.uuid4().hex[:8]
    user_id, student_id = await _make_student(tag)
    try:
        async def one():
            async with AsyncSessionLocal() as db:
                student = await student_service.get_by_user(db, user_id)
                req = await request_service.get_or_create_draft(
                    db, student, RequestType.JOB, created_by=user_id
                )
                await db.commit()
                return req.id

        results = await asyncio.gather(
            *(one() for _ in range(5)), return_exceptions=True
        )
        errors = [r for r in results if isinstance(r, BaseException)]
        assert not errors, f"parallel qoralama xato berdi: {errors[:2]}"
        ids = {r for r in results if not isinstance(r, BaseException)}
        assert len(ids) == 1, f"{len(ids)} xil qoralama yaratildi"
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_request_endpoints_serialize_after_write() -> None:
    """YOZUVDAN KEYIN javob SERIALIZATSIYA bo'lishi kerak (HTTP darajasi).

    BRAUZERDA TOPILGAN: `POST /requests/me` 500 qaytardi. Sabab —
    `updated_at` da `onupdate=func.now()`: UPDATE dan keyin SQLAlchemy
    uni EXPIRED deb belgilaydi va FastAPI javobni `RequestOut` ga
    o'girayotganda SINXRON SELECT qilinadi -> `MissingGreenlet` -> 500.

    NEGA MAVJUD TESTLAR TUTMAGAN: ular servisni TO'G'RIDAN-TO'G'RI
    chaqiradi va atributni async kontekstda o'qiydi — lazy load muvaffaqiyatli
    ishlaydi. Xato faqat HTTP orqali, serializatsiya bosqichida chiqadi.
    Shuning uchun bu test AYNIQSA HTTP orqali ishlaydi.

    Bir xil kasallik `request_service` ning BESH yozuv yo'lida bor edi
    (`save_draft`, `submit`, `close`, `staff_review`, `assign_to_self`) —
    ya'ni butun ariza funksiyasi, talaba ham, xodim ham.
    """
    import httpx

    from app.core.security import create_access_token
    from app.models.enums import UserRole
    from main import app

    tag = uuid.uuid4().hex[:8]
    user_id, _ = await _make_student(tag)
    async with AsyncSessionLocal() as db:
        officer = User(
            corporate_email=f"m23.o.{tag}@turin.uz", email_verified=True,
            role=UserRole.PLACEMENT_OFFICER,
        )
        db.add(officer)
        await db.commit()
        s_tok = create_access_token(str(user_id), "STUDENT")
        o_tok = create_access_token(str(officer.id), officer.role.value)

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1"
        ) as c:
            sh = {"Authorization": f"Bearer {s_tok}"}
            oh = {"Authorization": f"Bearer {o_tok}"}

            # 1. Qoralama ochish (INSERT — bu ishlardi)
            d = await c.post("/requests/me/draft/JOB", headers=sh)
            assert d.status_code == 200, d.text

            # 2. Qoralamaga yozish (UPDATE — 500 berardi)
            draft_id = d.json()["request_id"]
            pd = await c.patch(
                f"/requests/me/draft/{draft_id}",
                json={"interests": "Dasturlash"},
                headers=sh,
            )
            assert pd.status_code == 200, f"draft PATCH: {pd.status_code} {pd.text[:200]}"

            # 3. Yuborish (UPDATE — brauzerda 500 bergan AYNAN shu)
            sub = await c.post(
                "/requests/me",
                json={"type": "JOB", "interests": "Dasturlash", "note": "izoh"},
                headers=sh,
            )
            assert sub.status_code == 201, f"submit: {sub.status_code} {sub.text[:300]}"
            rid = sub.json()["id"]
            assert sub.json()["status"] == "SUBMITTED"
            # `updated_at` javobda BO'LISHI kerak — aynan shu maydon yiqitardi.
            assert sub.json()["updated_at"]

            # 4. Takroriy yuborish DUBLIKAT yaratmaydi (reja §6) va 500 ham emas
            again = await c.post(
                "/requests/me",
                json={"type": "JOB", "interests": "Dasturlash"},
                headers=sh,
            )
            assert again.status_code == 201, again.text
            assert again.json()["id"] == rid

            # 5. Xodim: o'ziga olish (UPDATE)
            cl = await c.post(f"/admin/requests/{rid}/claim", headers=oh)
            assert cl.status_code == 200, f"claim: {cl.status_code} {cl.text[:200]}"

            # 6. Xodim: javob berish (UPDATE)
            rv = await c.post(
                f"/admin/requests/{rid}/review",
                json={"status": "ELIGIBLE_POOL", "staff_reply": "Navbatga olindi"},
                headers=oh,
            )
            assert rv.status_code == 200, f"review: {rv.status_code} {rv.text[:300]}"
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(
                text("DELETE FROM audit_log WHERE actor_id IN"
                     " (SELECT id FROM users WHERE corporate_email LIKE :u)"),
                {"u": f"%{tag}@turin.uz"},
            )
            await db.commit()
        await _purge(tag)
