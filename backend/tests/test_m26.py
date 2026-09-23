"""Ikkinchi brauzer sinovida topilgan nuqsonlar.

    docker compose run --rm api pytest -q tests/test_m26.py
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
from app.models.enums import EmploymentStatus, UserRole  # noqa: E402
from app.models.user import User  # noqa: E402
from app.schemas.student import StudentOnboarding  # noqa: E402
from app.services import student_service  # noqa: E402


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
            "DELETE FROM employer_access_logs WHERE access_link_id IN (SELECT id FROM"
            " employer_access_links WHERE candidate_list_id IN (SELECT id FROM"
            " candidate_lists WHERE title LIKE :p))",
            "DELETE FROM employer_access_links WHERE candidate_list_id IN"
            " (SELECT id FROM candidate_lists WHERE title LIKE :p)",
            "DELETE FROM candidate_list_members WHERE candidate_list_id IN"
            " (SELECT id FROM candidate_lists WHERE title LIKE :p)",
            "DELETE FROM candidate_lists WHERE title LIKE :p",
            "DELETE FROM companies WHERE name LIKE :p",
            "DELETE FROM audit_log WHERE actor_id IN (SELECT id FROM users"
            " WHERE corporate_email LIKE :u)",
            "DELETE FROM employment_surveys WHERE student_id IN (SELECT id FROM"
            " students WHERE user_id IN (SELECT id FROM users WHERE"
            " corporate_email LIKE :u))",
            "DELETE FROM student_skills WHERE student_id IN (SELECT id FROM"
            " students WHERE user_id IN (SELECT id FROM users WHERE"
            " corporate_email LIKE :u))",
            "DELETE FROM students WHERE user_id IN (SELECT id FROM users WHERE"
            " corporate_email LIKE :u)",
            "DELETE FROM notification_outbox WHERE recipient_user_id IN (SELECT id FROM users WHERE corporate_email LIKE :u)",
            "DELETE FROM users WHERE corporate_email LIKE :u",
        ):
            await db.execute(text(q), {"p": f"M26 {tag}%", "u": f"%{tag}@turin.uz"})
        await db.commit()


async def _revoked_link(tag: str) -> str:
    """Bekor qilingan havola tokenini qaytaradi."""
    from app.models.company import Company
    from app.models.placement import CandidateList
    from app.services import employer_link_service

    async with AsyncSessionLocal() as db:
        officer = User(
            corporate_email=f"m26.o.{tag}@turin.uz", email_verified=True,
            role=UserRole.PLACEMENT_OFFICER,
        )
        db.add(officer)
        company = Company(name=f"M26 {tag}")
        db.add(company)
        await db.flush()
        clist = CandidateList(
            company_id=company.id, title=f"M26 {tag} ro'yxat",
            owner_id=officer.id, created_by=officer.id,
        )
        db.add(clist)
        await db.flush()
        # `issue` FAQAT taqdim etilgan ro'yxat uchun ishlaydi — holatni
        # to'g'ridan-to'g'ri qo'yamiz (bu testning mavzusi emas).
        from datetime import UTC, datetime

        from app.models.enums import ListStatus

        clist.status = ListStatus.SHARED
        clist.shared_at = datetime.now(UTC)
        await db.flush()
        link, raw = await employer_link_service.issue(db, officer, clist)
        await employer_link_service.revoke(db, officer, link)
        await db.commit()
        return raw


@pytest.mark.asyncio
async def test_employer_errors_render_html_for_browsers() -> None:
    """BRAUZERDA topilgan: bekor qilingan havola xom JSON ko'rsatardi.

    Korxona xodimi brauzerda havolani ochadi va `{"detail":"..."}` degan
    blobni ko'rardi. Bu mahsulotning ENG TASHQI yuzasi.

    Muvaffaqiyatli javob `Accept: text/html` bo'lsa sahifa chizardi, xato
    esa JSON qaytarardi — ya'ni nomuvofiqlik faqat XATO yo'lida edi.
    """
    import httpx

    from main import app

    tag = uuid.uuid4().hex[:8]
    raw = await _revoked_link(tag)
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1"
        ) as c:
            # 1. BRAUZER -> HTML
            r = await c.get(
                f"/employer/{raw}",
                headers={"Accept": "text/html", "Accept-Language": "en"},
            )
            assert r.status_code == 410
            assert r.headers["content-type"].startswith("text/html")
            assert "revoked" in r.text.lower()
            assert "@employer" not in r.text, "xom kalit sizib chiqdi"
            assert "no-store" in r.headers.get("cache-control", "")

            # 2. API MIJOZI -> JSON, lekin matn TARJIMA qilingan
            j = await c.get(f"/employer/{raw}")
            assert j.status_code == 410
            assert j.headers["content-type"].startswith("application/json")
            assert not j.json()["detail"].startswith("@"), j.json()

            # 3. TIL `Accept-Language` bo'yicha
            ru = await c.get(
                f"/employer/{raw}",
                headers={"Accept": "text/html", "Accept-Language": "ru"},
            )
            assert "отозвана" in ru.text, ru.text[:300]
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_non_employer_paths_still_return_json() -> None:
    """HTML handleri FAQAT korxona yo'liga tegishli.

    Aks holda talaba/xodim ilovasi (ular `Accept` da `text/html` ham
    yuboradi) xato javobini JSON sifatida o'qiy olmasdi va UI har xatoda
    "Xatolik yuz berdi" deb umumiy matn ko'rsatardi.
    """
    import httpx

    from app.core.security import create_access_token
    from main import app

    tag = uuid.uuid4().hex[:8]
    async with AsyncSessionLocal() as db:
        u = User(corporate_email=f"m26.s.{tag}@turin.uz", email_verified=True)
        db.add(u)
        await db.flush()
        await verified(db, await student_service.onboard(
            db, u,
            StudentOnboarding(
                student_id_number=f"M26{tag}", first_name="A", last_name="B",
                program_id=await program_id(db), current_gpa=3.0,
                graduation_year=2027, employment_status=EmploymentStatus.SEEKING,
            ),
        ))
        await db.commit()
        tok = create_access_token(str(u.id), "STUDENT")

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1"
        ) as c:
            r = await c.get(
                f"/jobs/{uuid.uuid4()}",
                headers={
                    "Accept": "text/html,application/json",
                    "Authorization": f"Bearer {tok}",
                },
            )
            assert r.status_code == 404
            assert r.headers["content-type"].startswith("application/json"), (
                "korxona bo'lmagan yo'l HTML qaytardi"
            )
            assert r.json()["detail"]
    finally:
        await _purge(tag)


def test_employer_messages_are_not_hardcoded() -> None:
    """Korxonaga ko'rinadigan matnlar KALIT bo'lishi kerak.

    Brauzer sinovida sahifa ARALASH TILDA chiqqan edi (o'zbekcha matn +
    ruscha sahifa). Xato matnlari ham shu muammoga tushgan edi.
    """
    import inspect

    from app.api.v1.endpoints import employer
    from app.services import employer_link_service

    # Korxona KO'RADIGAN uchta xato — hammasi kalit.
    src = inspect.getsource(employer_link_service.resolve)
    for key in ("@employer.link_revoked", "@employer.link_expired",
                "@employer.link_not_found"):
        assert key in src, key
    assert employer._NOT_FOUND.startswith("@")


@pytest.mark.asyncio
async def test_pool_decision_notifies_student() -> None:
    """Navbatga olingan talaba XABAR OLISHI kerak.

    BRAUZERDA TOPILGAN: yuborilganda ketgan xabar "Ko'rib chiqilgach
    xabar beramiz" deb VA'DA qiladi, lekin `staff_review` faqat
    `NEEDS_INFO` va `CLOSED` uchun xabar yuborardi. Ya'ni navbatga
    olingan (`ELIGIBLE_POOL`) talaba hech narsa olmasdi va xodim yozgan
    `staff_reply` o'qilmasdan turardi.

    `IN_REVIEW` ATAYLAB xabar yubormaydi — oraliq holat, talabadan
    harakat talab qilmaydi.
    """
    from app.models.enums import RequestStatus, RequestType
    from app.schemas.request import RequestStaffReplyIn, RequestSubmitIn
    from app.services import request_service

    tag = uuid.uuid4().hex[:8]
    async with AsyncSessionLocal() as db:
        officer = User(
            corporate_email=f"m26.r.{tag}@turin.uz", email_verified=True,
            role=UserRole.PLACEMENT_OFFICER,
        )
        u = User(corporate_email=f"m26.st.{tag}@turin.uz", email_verified=True)
        db.add_all([officer, u])
        await db.flush()
        st = await verified(db, await student_service.onboard(
            db, u,
            StudentOnboarding(
                student_id_number=f"M26R{tag}", first_name="A", last_name="B",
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
        uid, rid = u.id, req.id

    async def _templates() -> list[str]:
        async with AsyncSessionLocal() as db:
            return [
                r[0]
                for r in (
                    await db.execute(
                        text(
                            "SELECT template_key FROM notification_outbox"
                            " WHERE recipient_user_id = :u"
                            # Reestr xabari (0016) — boshqa oqim.
                            " AND template_key <> 'notify.registry_unverified'"
                            " ORDER BY created_at"
                        ),
                        {"u": str(uid)},
                    )
                ).all()
            ]

    try:
        assert await _templates() == ["notify.request_submitted"]

        # IN_REVIEW — xabar YO'Q (oraliq holat).
        async with AsyncSessionLocal() as db:
            r = await request_service.get_or_404(db, rid)
            await request_service.staff_review(
                db, r, RequestStaffReplyIn(status=RequestStatus.IN_REVIEW),
                actor=await db.get(User, uid),
            )
            await db.commit()
        assert await _templates() == ["notify.request_submitted"], "IN_REVIEW xabar yubordi"

        # ELIGIBLE_POOL — xabar BO'LISHI kerak.
        async with AsyncSessionLocal() as db:
            r = await request_service.get_or_404(db, rid)
            await request_service.staff_review(
                db, r,
                RequestStaffReplyIn(
                    status=RequestStatus.ELIGIBLE_POOL,
                    staff_reply="Navbatga olindi",
                ),
                actor=await db.get(User, uid),
            )
            await db.commit()
        keys = await _templates()
        assert "notify.request_eligible" in keys, f"navbatga olish xabari yo'q: {keys}"

        # Matn RENDERLANADI va xom enum CHIQMAYDI.
        from app.models.enums import UserLanguage
        from app.services import outbox_service

        async with AsyncSessionLocal() as db:
            row = (
                await db.execute(
                    text(
                        "SELECT template_key, payload FROM notification_outbox"
                        " WHERE recipient_user_id = :u AND template_key ="
                        " 'notify.request_eligible'"
                    ),
                    {"u": str(uid)},
                )
            ).one()
        rendered = outbox_service.render(row[0], UserLanguage.UZ, row[1])
        assert rendered and "Amaliyot" in rendered and "INTERNSHIP" not in rendered
    finally:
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
            ):
                await db.execute(text(q), {"u": f"%{tag}@turin.uz"})
            await db.commit()
        await _purge(tag)


def test_onboarding_required_fields_are_known() -> None:
    """Onboarding sxemasining MAJBURIY maydonlari ro'yxati QOTIRILGAN.

    BRAUZERDA TOPILGAN: forma `employment_status` ni yubormasdi (u
    `EmploymentSurvey` javobi — qaror K), ya'ni HAR BIR yangi talaba
    onboardingni TUGATA OLMASDI: server 422, UI esa `[object Object]`.

    Bu test sxemaga YANGI majburiy maydon qo'shilishini USHLAYDI. Forma
    tomonini `scripts/check-guards.mjs` tekshiradi (backend konteyneri
    frontend manbasini ko'rmaydi) — ya'ni ikki tomon ham qulflangan.
    """
    from app.schemas.student import StudentOnboarding

    required = {
        name
        for name, field in StudentOnboarding.model_fields.items()
        if field.is_required()
    }
    assert required == {
        "student_id_number",
        "first_name",
        "last_name",
        "program_id",
        "current_gpa",
        "graduation_year",
        "employment_status",
    }, (
        f"majburiy maydonlar o'zgardi: {sorted(required)} — "
        "`Onboarding.tsx` formasini va `check-guards.mjs` ni yangilang"
    )
