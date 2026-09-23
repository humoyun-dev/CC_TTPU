"""Bosqich 3 — YOPIQ vakansiya sizmasligi (reja §7 qabul mezoni).

    docker compose run --rm api pytest -q tests/test_m12.py

Reja §7: "to'g'ridan-to'g'ri ID bilan so'rovda ham ruxsatsiz foydalanuvchi
yopiq vakansiyani o'qiy olmaydi".

Sanoq yopiq vakansiyaga olib boradigan 5 ta yo'lni topdi va hammasi bitta
ildizdan — `job_service.get_or_404` da ko'rinish filtri yo'q edi. Shu testlar
har bir yo'lni alohida qulflaydi, va eng muhimi — javob MATNI ham bir xil
bo'lishini tekshiradi: 404 va 403 farqi (yoki boshqacha matn) o'z-o'zidan
orakul.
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
from fastapi import HTTPException  # noqa: E402
from sqlalchemy import text  # noqa: E402

from _helpers import program_id, verified  # noqa: E402
from app.core import tokens  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.models.application import Application  # noqa: E402
from app.models.enums import (  # noqa: E402
    CandidacyStatus,
    EmploymentStatus,
    UserRole,
    Visibility,
)
from app.models.job import Job  # noqa: E402
from app.models.user import User  # noqa: E402
from app.schemas.student import StudentOnboarding  # noqa: E402
from app.services import job_service, student_service  # noqa: E402


@pytest.fixture(autouse=True)
async def _reset_loop_bound_singletons():
    yield
    from app.core.database import engine

    await engine.dispose()
    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None


class _World:
    """Bitta ommaviy va bitta yopiq vakansiya + talaba va xodim."""

    def __init__(self):
        self.tag = uuid.uuid4().hex[:8]


async def _build(db) -> tuple:
    tag = uuid.uuid4().hex[:8]
    student_user = User(corporate_email=f"m12.s.{tag}@turin.uz", email_verified=True)
    officer = User(
        corporate_email=f"m12.o.{tag}@turin.uz", email_verified=True,
        role=UserRole.PLACEMENT_OFFICER,
    )
    admin = User(
        corporate_email=f"m12.a.{tag}@turin.uz", email_verified=True,
        role=UserRole.SUPER_ADMIN,
    )
    db.add_all([student_user, officer, admin])
    await db.flush()
    student = await verified(db, await student_service.onboard(
        db,
        student_user,
        StudentOnboarding(
            student_id_number=f"M12{tag}", first_name="A", last_name="B",
            program_id=await program_id(db), current_gpa=3.0, graduation_year=2027,
            employment_status=EmploymentStatus.SEEKING,
        ),
    ))
    pid = await program_id(db)
    public = Job(
        created_by=officer.id, company_name=f"Pub {tag}", title=f"PUBLIC-{tag}",
        target_program_id=pid, description="ommaviy tavsif",
        visibility=Visibility.PUBLIC,
    )
    private = Job(
        created_by=officer.id, company_name=f"Priv {tag}", title=f"PRIVATE-{tag}",
        target_program_id=pid, description="MAXFIY tavsif va talablar",
        visibility=Visibility.PRIVATE,
    )
    db.add_all([public, private])
    await db.flush()
    await db.commit()
    return tag, student_user, officer, admin, student, public, private


async def _purge(tag: str) -> None:
    async with AsyncSessionLocal() as db:
        await db.execute(
            text(
                "DELETE FROM applications WHERE job_id IN"
                " (SELECT id FROM jobs WHERE company_name LIKE :p)"
            ),
            {"p": f"%{tag}"},
        )
        await db.execute(text("DELETE FROM jobs WHERE company_name LIKE :p"), {"p": f"%{tag}"})
        for stmt in (
            "DELETE FROM employment_surveys WHERE student_id IN"
            " (SELECT id FROM students WHERE user_id IN"
            "  (SELECT id FROM users WHERE corporate_email LIKE :p))",
            "DELETE FROM students WHERE user_id IN"
            " (SELECT id FROM users WHERE corporate_email LIKE :p)",
            "DELETE FROM notification_outbox WHERE recipient_user_id IN (SELECT id FROM users WHERE corporate_email LIKE :p)",
            "DELETE FROM users WHERE corporate_email LIKE :p",
        ):
            await db.execute(text(stmt), {"p": f"%{tag}@turin.uz"})
        await db.commit()


# ── Asosiy mezon: 404 va BIR XIL matn ──────────────────────────────────────

@pytest.mark.asyncio
async def test_private_job_is_indistinguishable_from_nonexistent() -> None:
    """Yopiq vakansiya va MAVJUD BO'LMAGAN ID bir xil javob berishi kerak.

    404 va 403 farqi (yoki boshqacha matn) hujumchiga "bunday vakansiya BOR,
    lekin sizga emas" deb aytadi — ID'lar ustidan yurib tizimda qancha
    vakansiya borligini bilib olardi.
    """
    async with AsyncSessionLocal() as db:
        tag, student_user, officer, admin, student, public, private = await _build(db)
    try:
        async with AsyncSessionLocal() as db:
            su = await db.get(User, student_user.id)

            # Yopiq vakansiya -> 404
            with pytest.raises(HTTPException) as private_exc:
                await job_service.get_or_404(
                    db, private.id, viewer=su, student=student
                )
            # Mavjud bo'lmagan ID -> 404
            with pytest.raises(HTTPException) as absent_exc:
                await job_service.get_or_404(
                    db, uuid.uuid4(), viewer=su, student=student
                )

            assert private_exc.value.status_code == absent_exc.value.status_code == 404
            assert private_exc.value.detail == absent_exc.value.detail, (
                "javob matni farq qildi — bu orakul"
            )

            # Ommaviy vakansiya esa ochiladi
            got = await job_service.get_or_404(db, public.id, viewer=su, student=student)
            assert got.id == public.id
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_officer_with_permission_reads_private_job() -> None:
    """`JOB_READ_PRIVATE` ruxsati bor xodim yopiq vakansiyani ko'radi."""
    async with AsyncSessionLocal() as db:
        tag, student_user, officer, admin, student, public, private = await _build(db)
    try:
        async with AsyncSessionLocal() as db:
            of = await db.get(User, officer.id)
            got = await job_service.get_or_404(db, private.id, viewer=of)
            assert got.id == private.id
            assert got.visibility is Visibility.PRIVATE

            # TEXNIK adminda bu ruxsat YO'Q (reja §5) — u ko'rmaydi
            ad = await db.get(User, admin.id)
            with pytest.raises(HTTPException) as exc:
                await job_service.get_or_404(db, private.id, viewer=ad)
            assert exc.value.status_code == 404
    finally:
        await _purge(tag)


# ── Sanoq topgan har bir yo'l ──────────────────────────────────────────────

@pytest.mark.asyncio
async def test_student_cannot_apply_to_private_job() -> None:
    """Ariza yo'li yopiq vakansiyaga o'tmasligi kerak.

    Bu shunchaki qoida emas: `apply` `invited_at` yozadi, va yopiq vakansiyani
    ko'rish huquqi ham shunga tayanadi. Agar talaba yopiq vakansiyaga ariza
    topshirib o'ziga `invited_at` yozib olsa, u O'ZIGA KO'RISH HUQUQINI
    yaratib olardi.
    """
    async with AsyncSessionLocal() as db:
        tag, student_user, officer, admin, student, public, private = await _build(db)
    try:
        async with AsyncSessionLocal() as db:
            su = await db.get(User, student_user.id)
            st = await student_service.get_by_user(db, su.id)

            with pytest.raises(HTTPException) as exc:
                await job_service.apply(db, su, st, private.id)
            assert exc.value.status_code == 404, "yopiq vakansiyaga ariza o'tdi"
            await db.rollback()

            # Ariza qatori YARATILMAGAN — ya'ni ko'rish huquqi ham paydo bo'lmadi
            n = (
                await db.execute(
                    text("SELECT count(*) FROM applications WHERE job_id = :j"),
                    {"j": private.id},
                )
            ).scalar_one()
            assert n == 0

        # Ommaviy vakansiyaga esa o'tadi
        async with AsyncSessionLocal() as db:
            su = await db.get(User, student_user.id)
            st = await student_service.get_by_user(db, su.id)
            app = await job_service.apply(db, su, st, public.id)
            await db.commit()
            assert app.job_id == public.id
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_skill_gap_does_not_expose_private_job() -> None:
    """Skill-gap yo'li eng xavflisi edi: bitta UUID bilan yopiq vakansiyaning
    nomi, kompaniyasi, talablari va TO'LIQ TAVSIFI tashqi AI'ga yuborilib,
    javobda talabaga qaytarilardi. Hech qanday ruxsat tekshirilmasdi."""
    from app.services import assistant_service

    async with AsyncSessionLocal() as db:
        tag, student_user, officer, admin, student, public, private = await _build(db)
    try:
        async with AsyncSessionLocal() as db:
            su = await db.get(User, student_user.id)
            with pytest.raises(HTTPException) as exc:
                await assistant_service.skill_gap(db, su, private.id)
            assert exc.value.status_code == 404
            assert exc.value.detail == "Vakansiya topilmadi"
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_private_job_absent_from_student_feed() -> None:
    """Talaba lentasida yopiq vakansiya CHIQMAYDI — taklif qilingan bo'lsa ham.

    Taklif qilingan yopiq vakansiya talabaga ALOHIDA ko'rsatiladi, lentaga
    qo'shilmaydi (reja §7).
    """
    async with AsyncSessionLocal() as db:
        tag, student_user, officer, admin, student, public, private = await _build(db)
    try:
        async with AsyncSessionLocal() as db:
            # Xodim talabani yopiq vakansiyaga TAKLIF qiladi
            db.add(
                Application(
                    job_id=private.id, student_id=student.id,
                    candidacy_status=CandidacyStatus.INVITED,
                    invited_at=public.created_at,
                )
            )
            await db.commit()

            titles = {j.title for j in await job_service.list_active(db, limit=500)}
            assert f"PUBLIC-{tag}" in titles
            assert f"PRIVATE-{tag}" not in titles, "yopiq vakansiya lentaga chiqdi"

            # ...LEKIN taklif qilingani uchun uni ID bilan O'QIY OLADI (reja §7)
            su = await db.get(User, student_user.id)
            st = await student_service.get_by_user(db, su.id)
            got = await job_service.get_or_404(db, private.id, viewer=su, student=st)
            assert got.id == private.id
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_dossier_export_uses_the_shared_visibility_guard() -> None:
    """Eksport o'z `select(Job)` ini yozmasligi kerak.

    Ilgari `export.py` mustaqil so'rov ishlatardi va ko'rinish filtrini chetlab
    o'tardi — "yana bitta joyda yana bitta select" naqshi aynan shunga olib
    keladi.
    """
    import inspect

    from app.api.v1.endpoints import export

    src = inspect.getsource(export.generate_dossier)
    assert "visible_jobs" in src, "eksport umumiy ko'rinish qo'riqchisini ishlatmayapti"
    assert "select(Job).options" not in src, "eksportda mustaqil select(Job) qoldi"


# ── Tuzilmaviy qo'riqchilar ────────────────────────────────────────────────

def test_visibility_is_absent_from_student_job_schema() -> None:
    """`JobOut` da `visibility` BO'LMASLIGI kerak.

    Bu sxema talaba lentasida ishlatiladi — maydon qo'shilsa, talaba o'ziga
    ko'rsatilgan vakansiya YOPIQ ekanini bilib olardi, bu ham ma'lumot.
    """
    from app.schemas.job import FORBIDDEN_FOR_STUDENT, JobOut, JobStaffOut

    leaked = set(JobOut.model_fields) & FORBIDDEN_FOR_STUDENT
    assert not leaked, f"talaba sxemasiga chiqib ketdi: {leaked}"
    assert "visibility" in JobStaffOut.model_fields
    # Meros OLMASLIGI: aks holda modelga qo'shilgan yangi maydon talabaga ham
    # chiqib ketardi.
    assert not issubclass(JobStaffOut, JobOut)
    assert not issubclass(JobOut, JobStaffOut)


def test_get_or_404_requires_viewer_keyword() -> None:
    """`viewer` kalit so'zli va STANDART QIYMATSIZ bo'lishi kerak.

    Uni tushirib qoldirgan kod `TypeError` bilan DARHOL yiqiladi — ko'rinish
    filtri jimgina chetlab o'tilmaydi. Bu tekshiruv dizayn qarorini qulflaydi.
    """
    import inspect

    sig = inspect.signature(job_service.get_or_404)
    viewer = sig.parameters["viewer"]
    assert viewer.kind is inspect.Parameter.KEYWORD_ONLY
    assert viewer.default is inspect.Parameter.empty, "viewer ga standart qiymat berilgan"


def test_job_audit_meta_records_field_names_not_values() -> None:
    """Vakansiya auditiga QIYMAT yozilmasligi kerak.

    `AUDIT_READ` = {HEAD, SUPER_ADMIN}, `JOB_READ_PRIVATE` = {OFFICER, HEAD} —
    ya'ni TEXNIK ADMIN yopiq vakansiya mazmunini audit jurnalidan o'qiy olardi
    va buni hech qanday vakansiya endpointidagi filtr to'xtatmasdi.
    """
    import inspect

    from app.api.v1.endpoints import admin as admin_mod

    src = inspect.getsource(admin_mod.update_job)
    assert 'meta={"fields"' in src, "auditga maydon nomlari emas, qiymatlar yoziladi"
    assert "mode=\"json\"" not in src, "payload qiymatlari auditga tushmoqda"


# ── HTTP darajasi: javob bayt-baytiga bir xil bo'lishi ─────────────────────

@pytest.mark.asyncio
async def test_http_responses_are_byte_identical_for_private_and_absent() -> None:
    """Eng muhim tekshiruv: HTTP javoblari FARQ QILMASLIGI kerak.

    Servis qatlamidagi testlar `detail` ni solishtiradi, lekin talaba HTTP
    javobini ko'radi — status kodi, matn va hatto sarlavhalar. Shu sababli
    tekshiruv AYNI o'sha darajada.
    """
    import httpx

    from app.core.security import create_access_token
    from main import app

    async with AsyncSessionLocal() as db:
        tag, student_user, officer, admin, student, public, private = await _build(db)
        s_tok = create_access_token(str(student_user.id), student_user.role.value)
        o_tok = create_access_token(str(officer.id), officer.role.value)

    def h(tok: str) -> dict:
        return {"Authorization": f"Bearer {tok}"}

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1"
        ) as c:
            absent = uuid.uuid4()

            # 1. Ariza yo'li
            r_priv = await c.post(f"/jobs/{private.id}/apply", headers=h(s_tok))
            r_none = await c.post(f"/jobs/{absent}/apply", headers=h(s_tok))
            assert r_priv.status_code == r_none.status_code == 404
            assert r_priv.json() == r_none.json(), "ariza yo'lida javoblar farq qildi"

            # 2. Skill-gap yo'li
            g_priv = await c.post(
                "/assistant/skill-gap", json={"job_id": str(private.id)}, headers=h(s_tok)
            )
            g_none = await c.post(
                "/assistant/skill-gap", json={"job_id": str(absent)}, headers=h(s_tok)
            )
            assert g_priv.status_code == g_none.status_code == 404
            assert g_priv.json() == g_none.json(), "skill-gap yo'lida javoblar farq qildi"

            # 3. Talaba lentasi: yopiq CHIQMAYDI, `visibility` maydoni ham YO'Q
            feed = await c.get("/jobs?limit=200", headers=h(s_tok))
            assert feed.status_code == 200
            rows = feed.json()
            titles = {j["title"] for j in rows}
            assert f"PUBLIC-{tag}" in titles
            assert f"PRIVATE-{tag}" not in titles
            for row in rows:
                assert "visibility" not in row, "talaba javobida visibility bor"

            # 4. Xodim ro'yxati: yopiq KO'RINADI
            staff = await c.get("/admin/jobs?limit=200", headers=h(o_tok))
            assert staff.status_code == 200
            staff_titles = {j["title"] for j in staff.json()}
            assert f"PRIVATE-{tag}" in staff_titles, "xodim yopiq vakansiyani ko'rmadi"
            assert all("visibility" in j for j in staff.json())
    finally:
        await _purge(tag)
