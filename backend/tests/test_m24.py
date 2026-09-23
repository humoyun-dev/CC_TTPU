"""Tuzatish rejasi (`docs/tuzatish-rejasi.md`) bandlari.

    docker compose run --rm api pytest -q tests/test_m24.py

Bandlar brauzer sinovi hisobotidan keladi. Har test o'sha bandning
raqamini izohda aytadi.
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

from _helpers import program_id, verified  # noqa: E402

from app.core import tokens  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.models.enums import (  # noqa: E402
    EmploymentStatus,
    RequestType,
    UserLanguage,
)
from app.models.user import User  # noqa: E402
from app.schemas.student import StudentOnboarding  # noqa: E402
from app.services import outbox_service, student_service  # noqa: E402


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
            "DELETE FROM applications WHERE student_id IN"
            " (SELECT id FROM students WHERE user_id IN"
            " (SELECT id FROM users WHERE corporate_email LIKE :u))",
            "DELETE FROM jobs WHERE company_name LIKE :p",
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
            await db.execute(text(q), {"u": f"%{tag}@turin.uz", "p": f"M24 {tag}%"})
        await db.commit()


# ── §1. Bildirishnomadagi xom enum ────────────────────────────────────────

def test_payload_i18n_key_is_translated() -> None:
    """`@kalit` payload qiymati O'QUVCHI tilida tarjima qilinadi.

    HISOBOT §1: talaba "Arizangiz qabul qilindi (JOB)" deb ko'rardi.
    """
    for lang, want in (
        (UserLanguage.UZ, "Ish"),
        (UserLanguage.RU, "Работа"),
        (UserLanguage.EN, "Job"),
    ):
        out = outbox_service.render(
            "notify.request_submitted", lang, {"type": "@request.type.JOB"}
        )
        assert out is not None
        assert want in out, f"{lang}: {out}"
        assert "JOB" not in out, f"xom enum qoldi: {out}"


def test_payload_plain_text_is_untouched() -> None:
    """`@` siz qiymat TARJIMA QILINMAYDI — korxona nomi nom bo'lib qoladi."""
    out = outbox_service.render(
        "notify.employer_interest", UserLanguage.UZ, {"company": "Artel Electronics"}
    )
    assert out is not None and "Artel Electronics" in out


def test_missing_payload_key_fails_loudly() -> None:
    """Mavjud bo'lmagan `@kalit` — render MUVAFFAQIYATSIZ.

    Xom `request.type.YOQ` ni foydalanuvchiga ko'rsatgandan ko'ra xato
    deb qayd etish yaxshi: operator `ops/health` da ko'radi.
    """
    assert (
        outbox_service.render(
            "notify.request_submitted", UserLanguage.UZ, {"type": "@request.type.YOQ"}
        )
        is None
    )


def test_every_enum_payload_has_keys() -> None:
    """DRIFT QO'RIQCHISI: enum ko'taradigan har payload uchun kalit BOR.

    Yangi tur yoki bosqich qo'shilsa va locale kaliti yozilmasa — bu test
    yiqiladi. Aks holda xabar JIMGINA yetkazilmasdan qolardi (render
    `None` qaytaradi va qator xato bilan belgilanadi).
    """
    from app.models.enums import FollowUpStage

    for t_ in RequestType:
        assert (
            outbox_service.render(
                "notify.request_submitted",
                UserLanguage.UZ,
                {"type": f"@request.type.{t_.value}"},
            )
            is not None
        ), t_
    for st in FollowUpStage:
        assert (
            outbox_service.render(
                "notify.followup_overdue",
                UserLanguage.UZ,
                {"stage": f"@followup.stage.{st.value}", "reason": "—"},
            )
            is not None
        ), st


@pytest.mark.asyncio
async def test_request_notification_has_no_raw_enum() -> None:
    """Uchdan-uchiga: ariza yuborilganda navbatga tushgan xabar
    renderlanganda XOM ENUM chiqmaydi."""
    from app.schemas.request import RequestSubmitIn
    from app.services import request_service

    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            u = User(corporate_email=f"m24.{tag}@turin.uz", email_verified=True)
            db.add(u)
            await db.flush()
            st = await verified(db, await student_service.onboard(
                db, u,
                StudentOnboarding(
                    student_id_number=f"M24{tag}", first_name="A", last_name="B",
                    program_id=await program_id(db), current_gpa=3.0,
                    graduation_year=2027, employment_status=EmploymentStatus.SEEKING,
                ),
            ))
            await request_service.submit(
                db, st,
                RequestSubmitIn(type=RequestType.INTERNSHIP, interests="Dasturlash"),
                actor=u, source="web",
            )
            await db.commit()
            uid = u.id

        async with AsyncSessionLocal() as db:
            row = (
                await db.execute(
                    text(
                        "SELECT template_key, payload FROM notification_outbox"
                        " WHERE recipient_user_id = :u"
                        # Reestr xabari (0016) — boshqa oqim.
                        " AND template_key <> 'notify.registry_unverified'"
                    ),
                    {"u": str(uid)},
                )
            ).one()
        assert row[1]["type"] == "@request.type.INTERNSHIP"

        rendered = outbox_service.render(row[0], UserLanguage.UZ, row[1])
        assert rendered is not None
        assert "Amaliyot" in rendered
        assert "INTERNSHIP" not in rendered
    finally:
        await _purge(tag)


# ── §3. "Ariza berilgan" belgisi ──────────────────────────────────────────

@pytest.mark.asyncio
async def test_job_feed_marks_applied() -> None:
    """HISOBOT §3: lentada "ariza berilgan" belgisi SERVERDAN keladi.

    Busiz sahifa yangilangandan keyin tugma yana faol bo'lib, talaba
    bosib 409 olardi.

    Belgi TALABAGA BOG'LANGAN: boshqa talabada `false` (aks holda bu
    boshqa odamning arizasi haqida ma'lumot bo'lardi).
    """
    import httpx

    from app.core.security import create_access_token
    from app.models.job import Job
    from main import app

    tag = uuid.uuid4().hex[:8]
    async with AsyncSessionLocal() as db:
        u1 = User(corporate_email=f"m24.a.{tag}@turin.uz", email_verified=True)
        u2 = User(corporate_email=f"m24.b.{tag}@turin.uz", email_verified=True)
        db.add_all([u1, u2])
        await db.flush()
        for i, u in enumerate((u1, u2)):
            await verified(db, await student_service.onboard(
                db, u,
                StudentOnboarding(
                    student_id_number=f"M24{tag}{i}", first_name="A", last_name="B",
                    program_id=await program_id(db), current_gpa=3.0,
                    graduation_year=2027, employment_status=EmploymentStatus.SEEKING,
                ),
            ))
        job = Job(
            created_by=u1.id, company_name=f"M24 {tag}", title=f"Ish-{tag}",
            target_program_id=await program_id(db), description="tavsif",
        )
        db.add(job)
        await db.commit()
        t1 = create_access_token(str(u1.id), "STUDENT")
        t2 = create_access_token(str(u2.id), "STUDENT")
        jid = str(job.id)

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1"
        ) as c:
            h1 = {"Authorization": f"Bearer {t1}"}
            h2 = {"Authorization": f"Bearer {t2}"}

            feed = await c.get("/jobs?limit=200", headers=h1)
            assert feed.status_code == 200
            row = next(j for j in feed.json() if j["id"] == jid)
            assert row["applied"] is False

            assert (await c.post(f"/jobs/{jid}/apply", headers=h1)).status_code == 201

            feed2 = await c.get("/jobs?limit=200", headers=h1)
            row2 = next(j for j in feed2.json() if j["id"] == jid)
            assert row2["applied"] is True, "belgi yangilanmadi"

            # BOSHQA talabada belgi YO'Q.
            feed3 = await c.get("/jobs?limit=200", headers=h2)
            row3 = next(j for j in feed3.json() if j["id"] == jid)
            assert row3["applied"] is False, "boshqa talabaning arizasi ko'rindi"
    finally:
        await _purge(tag)


# ── §6. O'qish DB'ga yozmaydi ─────────────────────────────────────────────

@pytest.mark.asyncio
async def test_peek_draft_does_not_create() -> None:
    """HISOBOT §6: forma ochilishi DB'ga YOZMASLIGI kerak.

    Ilgari web `POST .../draft/{type}` chaqirardi va sahifani KO'RISHNING
    O'ZI qator yaratardi — har tur uchun bittadan. Talabaning ro'yxati u
    yaratmagan qoralamalar bilan to'lardi.

    Bot yo'li (`POST`) O'ZGARMAYDI: botda talaba anketani ATAYLAB
    boshlaydi.
    """
    import httpx

    from app.core.security import create_access_token
    from main import app

    tag = uuid.uuid4().hex[:8]
    async with AsyncSessionLocal() as db:
        u = User(corporate_email=f"m24.p.{tag}@turin.uz", email_verified=True)
        db.add(u)
        await db.flush()
        st = await verified(db, await student_service.onboard(
            db, u,
            StudentOnboarding(
                student_id_number=f"M24P{tag}", first_name="A", last_name="B",
                program_id=await program_id(db), current_gpa=3.0,
                graduation_year=2027, employment_status=EmploymentStatus.SEEKING,
            ),
        ))
        await db.commit()
        tok = create_access_token(str(u.id), "STUDENT")
        sid = st.id

    async def _count() -> int:
        async with AsyncSessionLocal() as db:
            return (
                await db.execute(
                    text(
                        "SELECT count(*) FROM employment_requests"
                        " WHERE student_id = :s"
                    ),
                    {"s": str(sid)},
                )
            ).scalar_one()

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1"
        ) as c:
            h = {"Authorization": f"Bearer {tok}"}

            # Uch tur bo'yicha O'QISH — hech narsa yaratilmasligi kerak.
            for rt in RequestType:
                r = await c.get(f"/requests/me/draft/{rt.value}", headers=h)
                assert r.status_code == 200, f"{rt}: {r.status_code} {r.text[:150]}"
                assert r.json() is None, f"{rt}: qoralama qaytdi"
            assert await _count() == 0, "o'qish qator yaratdi"

            # BOT yo'li yaratadi (bu o'zgarmagan xatti-harakat).
            b = await c.post("/requests/me/draft/JOB", headers=h)
            assert b.status_code == 200, b.text
            assert await _count() == 1

            # Botda boshlangan qoralama web'da KO'RINADI (reja §6 mezoni).
            g = await c.get("/requests/me/draft/JOB", headers=h)
            assert g.status_code == 200
            assert g.json() is not None
            assert g.json()["request_id"] == b.json()["request_id"]

            # Yuborish qoralamasiz ham ishlaydi (o'zi yaratadi).
            s2 = await c.post(
                "/requests/me",
                json={"type": "TRAINEESHIP", "interests": "Dasturlash"},
                headers=h,
            )
            assert s2.status_code == 201, s2.text
            assert s2.json()["status"] == "SUBMITTED"
    finally:
        await _purge(tag)


def test_draft_route_declared_before_detail_route() -> None:
    """Marshrut TARTIBI: `/me/draft/{type}` `/me/{request_id}` dan OLDIN.

    FastAPI e'lon tartibida solishtiradi. Teskari bo'lsa `/me/draft/JOB`
    detal marshrutiga tushib, "draft" UUID deb o'qilardi va 422 qaytardi.
    """
    from app.api.v1.endpoints import requests as mod

    paths = [r.path for r in mod.router.routes]
    assert paths.index("/me/draft/{req_type}") < paths.index("/me/{request_id}")
