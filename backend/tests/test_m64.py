"""M64 — talabalar ro'yxati (faqat Excel, 9 ustun) va Arizalar bo'limi eksporti (qaror LN).

    docker compose exec -T api python -m pytest -q tests/test_m64.py
"""
from __future__ import annotations

import os
import sys
import uuid
from datetime import UTC, date, datetime
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://ttpu:ttpu_secret@db:5432/ttpu_placement")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-test-secret-test-secret-32")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test:token")
os.environ.setdefault("GEMINI_API_KEY", "test")
os.environ["ENVIRONMENT"] = "staging"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from sqlalchemy import select, text  # noqa: E402

from app.core.academic import TZ  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.models.catalog import CatalogItem  # noqa: E402
from app.models.enums import (  # noqa: E402
    CatalogItemType,
    EmploymentStatus,
    RequestStatus,
    RequestType,
    SurveySource,
    UserRole,
    WorkMode,
)
from app.models.placement import EmploymentRequest, EmploymentSurvey  # noqa: E402
from app.models.student import Student  # noqa: E402
from test_m41 import _ids, _profile, _purge  # noqa: E402
from test_m63 import XLSX, _cleanup, _client, _dispose, _sheet_rows, _staff  # noqa: E402,F401

STUDENT_HEAD_UZ = ["Talaba ID", "Ism", "Familiya", "Jins", "Yo'nalish", "Kurs", "Yosh", "Telefon", "Hudud"]


def _table(content: bytes, first_header: str) -> tuple[list, list[dict]]:
    """(sarlavha, [qator -> {sarlavha: qiymat}]) — sarlavhadan tepadagi izoh qatorlari tashlanadi."""
    rows = [r for r in _sheet_rows(content) if any(v is not None for v in r)]
    i = next(n for n, r in enumerate(rows) if r[0] == first_header)
    head = rows[i]
    return head, [dict(zip(head, r, strict=False)) for r in rows[i + 1:]]


def _age(born: date) -> int:
    today = datetime.now(TZ).date()
    return today.year - born.year - ((today.month, today.day) < (born.month, born.day))


async def _student(sid: str) -> Student:
    async with AsyncSessionLocal() as db:
        return (await db.execute(select(Student).where(Student.student_id_number == sid))).scalar_one()


# ── Talabalar ro'yxati ────────────────────────────────────────────────────

async def test_students_xlsx_has_exactly_the_requested_columns() -> None:
    tag, (tg, sid) = uuid.uuid4().hex[:8], _ids()
    try:
        officer = await _staff(UserRole.PLACEMENT_OFFICER, tag)
        async with _client() as c:
            await _profile(c, tg, sid)
            st = await _student(sid)
            r = await c.post("/admin/students/export.xlsx", headers=officer, json={"student_ids": [str(st.id)]})
            ru = await c.post("/admin/students/export.xlsx", headers={**officer, "Accept-Language": "ru"},
                              json={"student_ids": [str(st.id)]})
        assert r.status_code == 200 and r.headers["content-type"].startswith(XLSX)
        head, rows = _table(r.content, "Talaba ID")
        assert head == STUDENT_HEAD_UZ, "aynan so'ralgan ustunlar (+ jins), shu tartibda"
        assert len(rows) == 1
        row = rows[0]
        assert row["Talaba ID"] == sid and row["Ism"] == "Aziz" and row["Familiya"] == "Karimov"
        assert row["Jins"] == "Erkak" and row["Kurs"] == "2-kurs"
        assert row["Yosh"] == _age(date(2004, 3, 15)) and isinstance(row["Yosh"], int), "yosh — to'liq yil, son"
        assert row["Telefon"] == "+998901234567"
        ru_head, ru_rows = _table(ru.content, "ID студента")
        assert ru_rows[0]["Пол"] == "Мужской" and ru_rows[0]["Курс"] == "2 курс"
        assert len(ru_head) == 9
    finally:
        await _purge(tg)
        await _cleanup(tag)


async def test_students_xlsx_whole_list_follows_filters_and_is_audited() -> None:
    tag, (tg, sid) = uuid.uuid4().hex[:8], _ids()
    try:
        officer = await _staff(UserRole.PLACEMENT_OFFICER, tag)
        async with _client() as c:
            await _profile(c, tg, sid, course="2")
            mine = await c.get("/admin/students/export.xlsx", headers=officer, params={"q": sid})
            wrong_course = await c.get("/admin/students/export.xlsx", headers=officer,
                                       params={"q": sid, "course_year": 3})
            everyone = await c.get("/admin/students/export.xlsx", headers=officer)
            gone = await c.post("/admin/students/export.csv", headers=officer, json={"student_ids": []})
        assert mine.status_code == 200, mine.text
        _, rows = _table(mine.content, "Talaba ID")
        assert [r["Talaba ID"] for r in rows] == [sid], "qidiruv filtri qo'llandi"
        assert _table(wrong_course.content, "Talaba ID")[1] == [], "kurs filtri qo'llandi"
        assert sid in [r["Talaba ID"] for r in _table(everyone.content, "Talaba ID")[1]], "filtrsiz — hammasi"
        assert gone.status_code in (404, 405), "CSV eksport olib tashlandi (\"excel faqat\")"
        async with AsyncSessionLocal() as db:
            metas = (await db.execute(text(
                "SELECT meta FROM audit_log WHERE action='student.export' AND actor_id IN "
                "(SELECT id FROM users WHERE corporate_email LIKE :u)"), {"u": f"m63.%.{tag}@turin.uz"})).scalars().all()
        assert any(m.get("format") == "xlsx" and m.get("scope") == "all" for m in metas)
    finally:
        await _purge(tg)
        await _cleanup(tag)


# ── Arizalar bo'limi ──────────────────────────────────────────────────────

async def test_requests_xlsx_has_student_request_and_survey_in_one_row() -> None:
    tag, (tg, sid) = uuid.uuid4().hex[:8], _ids()
    try:
        officer = await _staff(UserRole.PLACEMENT_OFFICER, tag)
        async with _client() as c:
            await _profile(c, tg, sid)
            st = await _student(sid)
            async with AsyncSessionLocal() as db:
                region = (await db.execute(
                    select(CatalogItem).where(CatalogItem.type == CatalogItemType.REGION).limit(1)
                )).scalar_one_or_none()
                if region is not None:
                    (await db.get(Student, st.id)).region_id = region.id
                now = datetime.now(UTC)
                db.add_all([
                    EmploymentRequest(
                        student_id=st.id, type=RequestType.INTERNSHIP, status=RequestStatus.IN_REVIEW,
                        interests="Python, ma'lumotlar tahlili", work_mode=WorkMode.REMOTE,
                        available_from=date(2026, 12, 1), note="Dekabrdan boshlay olaman",
                        staff_reply="Hujjatlaringizni yuboring", internal_notes="Ichki: qo'ng'iroq qilindi",
                        submitted_at=now,
                    ),
                    EmploymentRequest(student_id=st.id, type=RequestType.JOB, status=RequestStatus.DRAFT),
                    EmploymentSurvey(
                        student_id=st.id, status=EmploymentStatus.SEEKING, company_name="Acme LLC",
                        position="Analitik", source=SurveySource.REGISTRATION,
                        answers={"wants_help": True, "share_with_employers": False,
                                 "other_note": "Harbiy xizmatdan keyin", "suggestion": "Ko'proq amaliyot"},
                    ),
                ])
                await db.commit()
            r = await c.get("/admin/requests/export.xlsx", headers=officer, params={"q": sid})
            closed = await c.get("/admin/requests/export.xlsx", headers=officer, params={"q": sid, "status": "CLOSED"})
            ru = await c.get("/admin/requests/export.xlsx", headers={**officer, "Accept-Language": "ru"},
                             params={"q": sid})
        assert r.status_code == 200, r.text
        assert r.headers["content-type"].startswith(XLSX)
        head, rows = _table(r.content, "Talaba ID")
        assert len(rows) == 1, "bitta ariza = bitta qator; qoralama chiqmaydi"
        row = rows[0]
        # talaba
        assert row["Talaba ID"] == sid and row["Ism"] == "Aziz" and row["Familiya"] == "Karimov"
        assert row["Yosh"] == _age(date(2004, 3, 15)) and row["Telefon"] == "+998901234567"
        assert row["Kurs"] == "2-kurs" and row["Jins"] == "Erkak"
        if region is not None:
            assert row["Hudud"] == region.name_uz
        # ariza
        assert row["Ariza turi"] == "Amaliyot" and row["Ariza holati"] == "Ko'rib chiqilmoqda"
        assert row["Qiziqishlar"] == "Python, ma'lumotlar tahlili" and row["Ishlash shakli"] == "Masofaviy"
        assert row["Izoh"] == "Dekabrdan boshlay olaman" and row["Xodim javobi"] == "Hujjatlaringizni yuboring"
        assert row["Ichki izoh"] == "Ichki: qo'ng'iroq qilindi", "xodim eksportida ichki izoh bor"
        # anketa
        assert row["Bandlik holati"] == "Ish izlayapti" and row["Ish joyi"] == "Acme LLC"
        assert row["Lavozim"] == "Analitik" and row["Yordam so'ragan"] == "Ha"
        assert row["Ish beruvchilarga ulashish"] == "Yo'q" and row["Taklif"] == "Ko'proq amaliyot"
        assert _table(closed.content, "Talaba ID")[1] == [], "holat filtri qo'llandi"
        assert _table(ru.content, "ID студента")[1][0]["Тип заявки"] == "Практика"
        async with AsyncSessionLocal() as db:
            metas = (await db.execute(text(
                "SELECT meta FROM audit_log WHERE action='request.export' AND actor_id IN "
                "(SELECT id FROM users WHERE corporate_email LIKE :u)"), {"u": f"m63.%.{tag}@turin.uz"})).scalars().all()
        assert metas and metas[0].get("count") == 1
    finally:
        await _purge(tg)
        await _cleanup(tag)


async def test_requests_export_needs_the_same_permission_as_the_queue() -> None:
    tag = uuid.uuid4().hex[:8]
    try:
        async with _client() as c:
            queue = await c.get("/admin/requests", headers=await _staff(UserRole.SUPER_ADMIN, tag))
            export = await c.get("/admin/requests/export.xlsx", headers=await _staff(UserRole.SUPER_ADMIN, tag + "x"))
            anon = await c.get("/admin/requests/export.xlsx")
        assert export.status_code == queue.status_code == 403
        assert anon.status_code in (401, 403)
    finally:
        await _cleanup(tag)
        await _cleanup(tag + "x")
