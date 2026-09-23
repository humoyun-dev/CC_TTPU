"""Bosqich 4 — rozilik: korxonaga ma'lumot ulashishning YAGONA asosi (reja §8).

    docker compose run --rm api pytest -q tests/test_m14.py

Yopilayotgan bo'shliq: dosye PDF talabaning to'liq PII'sini hech qanday rozilik
tekshiruvisiz chiqarardi va `ai_shortlisted_at IS NOT NULL` sharti tufayli
INTERNAL nomzod (talabaga hech narsa aytilmagan) ham unga tushardi.
"""
from __future__ import annotations

import os
import sys
import uuid
from datetime import UTC, datetime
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
from app.models.application import Application  # noqa: E402
from app.models.company import Company  # noqa: E402
from app.models.enums import (  # noqa: E402
    CandidacyStatus,
    EmploymentStatus,
    UserRole,
    Visibility,
)
from app.models.job import Job  # noqa: E402
from app.models.student import StudentSkill  # noqa: E402
from app.models.user import User  # noqa: E402
from app.schemas.student import StudentOnboarding  # noqa: E402
from app.services import consent_service, dossier_service, student_service  # noqa: E402


@pytest.fixture(autouse=True)
async def _reset_loop_bound_singletons():
    yield
    from app.core.database import engine

    await engine.dispose()
    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None


class _World:
    pass


async def _build(db, *, two_jobs: bool = False, shared: bool = True) -> _World:
    """Korxona + 1-2 vakansiya + nomzodlik.

    `shared=True` (standart) — nomzodlik KORXONAGA TAQDIM ETILGAN holatda.
    Dosye endi faqat taqdim etilgan nomzodlarni oladi (Bosqich 5 tuzatishi):
    ilgari `ai_shortlisted_at` yetarli edi va AI saralagan, lekin talabaga
    hech narsa aytilmagan INTERNAL nomzod PDF'ga tushib ketardi.
    """
    w = _World()
    w.tag = uuid.uuid4().hex[:8]
    w.officer = User(
        corporate_email=f"m14.o.{w.tag}@turin.uz", email_verified=True,
        role=UserRole.PLACEMENT_OFFICER,
    )
    w.student_user = User(corporate_email=f"m14.s.{w.tag}@turin.uz", email_verified=True)
    db.add_all([w.officer, w.student_user])
    await db.flush()

    w.company = Company(name=f"Korxona {w.tag}", created_by=w.officer.id)
    db.add(w.company)
    await db.flush()

    w.student = await verified(db, await student_service.onboard(
        db, w.student_user,
        StudentOnboarding(
            student_id_number=f"M14{w.tag}", first_name="Ali", last_name="Valiyev",
            program_id=await program_id(db), current_gpa=3.7, graduation_year=2027,
            employment_status=EmploymentStatus.SEEKING,
        ),
    ))
    db.add(
        StudentSkill(
            student_id=w.student.id, skill_name="Python",
            proficiency_level="ADVANCED", is_verified=True,
        )
    )

    pid = await program_id(db)
    w.job = Job(
        created_by=w.officer.id, company_id=w.company.id, company_name=w.company.name,
        title=f"Muhandis {w.tag}", target_program_id=pid, description="tavsif",
        visibility=Visibility.PRIVATE,
    )
    db.add(w.job)
    await db.flush()
    db.add(
        Application(
            job_id=w.job.id, student_id=w.student.id,
            candidacy_status=(
                CandidacyStatus.SHARED if shared else CandidacyStatus.INTERNAL
            ),
            shared_at=datetime.now(UTC) if shared else None,
            ai_shortlisted_at=datetime.now(UTC), match_score=88.0,
            ai_reasoning="Python bo'yicha kuchli, ammo tajribasi kam",
        )
    )
    if two_jobs:
        w.other_job = Job(
            created_by=w.officer.id, company_id=w.company.id, company_name=w.company.name,
            title=f"Boshqa {w.tag}", target_program_id=pid, description="tavsif",
        )
        db.add(w.other_job)
        await db.flush()
        db.add(
            Application(
                job_id=w.other_job.id, student_id=w.student.id,
                candidacy_status=(
                    CandidacyStatus.SHARED if shared else CandidacyStatus.INTERNAL
                ),
                shared_at=datetime.now(UTC) if shared else None,
                ai_shortlisted_at=datetime.now(UTC),
            )
        )
    await db.commit()
    return w


async def _purge(tag: str) -> None:
    """Tartib FK bo'yicha: bolalar avval.

    `candidate_list_members` -> `students` bog'lami `RESTRICT` (reja §5:
    auditni/tarixni kaskad bilan yo'qotma), shuning uchun a'zolar talabadan
    OLDIN o'chiriladi. Bu testning kamchiligi emas — dizayn shunday.
    """
    async with AsyncSessionLocal() as db:
        for stmt in (
            # Xabar navbati va holat hodisalari — foydalanuvchi/obyektga havola
            "DELETE FROM notification_outbox WHERE recipient_user_id IN"
            " (SELECT id FROM users WHERE corporate_email LIKE :u)",
            "DELETE FROM status_events WHERE entity_id IN"
            " (SELECT id FROM candidate_lists WHERE title LIKE :p)",
            "DELETE FROM status_events WHERE entity_id IN"
            " (SELECT id FROM applications WHERE job_id IN"
            "  (SELECT id FROM jobs WHERE title LIKE :p))",
            # Ro'yxat a'zoligi -> ro'yxat
            "DELETE FROM candidate_list_members WHERE student_id IN"
            " (SELECT id FROM students WHERE student_id_number LIKE :s)",
            "DELETE FROM candidate_lists WHERE title LIKE :p",
            "DELETE FROM consent_records WHERE student_id IN"
            " (SELECT id FROM students WHERE student_id_number LIKE :s)",
            # `followup_tasks` -> `applications` bog'lami RESTRICT (reja §5):
            # kuzatuv tarixi nomzodlik bilan birga o'chib ketmasligi kerak.
            # Shuning uchun a'zolar nomzodlikdan OLDIN o'chiriladi.
            "DELETE FROM followup_tasks WHERE candidacy_id IN"
            " (SELECT id FROM applications WHERE job_id IN"
            "  (SELECT id FROM jobs WHERE title LIKE :p))",
            "DELETE FROM applications WHERE job_id IN"
            " (SELECT id FROM jobs WHERE title LIKE :p)",
            "DELETE FROM jobs WHERE title LIKE :p",
            "DELETE FROM student_skills WHERE student_id IN"
            " (SELECT id FROM students WHERE student_id_number LIKE :s)",
            "DELETE FROM employment_surveys WHERE student_id IN"
            " (SELECT id FROM students WHERE student_id_number LIKE :s)",
            "DELETE FROM students WHERE student_id_number LIKE :s",
            "DELETE FROM audit_log WHERE actor_email LIKE :u",
            "DELETE FROM notification_outbox WHERE recipient_user_id IN (SELECT id FROM users WHERE corporate_email LIKE :u)",
            "DELETE FROM users WHERE corporate_email LIKE :u",
            "DELETE FROM companies WHERE name LIKE :c",
        ):
            await db.execute(
                text(stmt),
                {"p": f"%{tag}", "s": f"%{tag}", "u": f"%{tag}@turin.uz", "c": f"%{tag}"},
            )
        await db.commit()


def _officer_headers(officer: User) -> dict:
    from app.core.security import create_access_token

    return {"Authorization": f"Bearer {create_access_token(str(officer.id), officer.role.value)}"}


# ── Asosiy mezon: roziliksiz dosye chiqmaydi ───────────────────────────────

@pytest.mark.asyncio
async def test_dossier_refuses_internal_candidate() -> None:
    """BIRINCHI qo'riqchi: taqdim etilmagan nomzod PDF'ga TUSHMAYDI.

    Nomzod AI tomonidan saralangan (`ai_shortlisted_at` to'lgan) — ilgari
    aynan shu shart uni PDF'ga kiritardi, holati INTERNAL bo'lsa ham, ya'ni
    talabaga hech narsa aytilmagan bo'lsa ham.
    """
    import httpx

    from main import app

    async with AsyncSessionLocal() as db:
        w = await _build(db, shared=False)
        # Rozilik BOR — lekin nomzodlik taqdim etilmagan. Ikki shart mustaqil.
        await consent_service.grant(
            db, w.student.id, company_id=w.company.id, job_id=w.job.id, channel="web"
        )
        await db.commit()
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1"
        ) as c:
            r = await c.post(
                f"/export/jobs/{w.job.id}/dossier.pdf", headers=_officer_headers(w.officer)
            )
            assert r.status_code == 404, f"taqdim etilmagan nomzod chiqdi: {r.status_code}"
            assert "taqdim et" in r.json()["detail"].lower()
    finally:
        await _purge(w.tag)


@pytest.mark.asyncio
async def test_dossier_refuses_without_consent() -> None:
    """IKKINCHI qo'riqchi: rozilik taqdim etishdan KEYIN bekor qilingan bo'lsa.

    Reja §8: "korxonaga yuborish amali rozilikni serverda tekshiradi".
    Nomzodlik `SHARED` — ya'ni taqdim etilgan paytda rozilik BOR edi; keyin
    talaba uni bekor qilgan. Dosye har safar QAYTA tekshiradi.
    """
    import httpx

    from main import app

    async with AsyncSessionLocal() as db:
        w = await _build(db)
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1"
        ) as c:
            r = await c.post(
                f"/export/jobs/{w.job.id}/dossier.pdf", headers=_officer_headers(w.officer)
            )
            assert r.status_code == 409, f"roziliksiz dosye chiqdi: {r.status_code}"
            assert "rozilik" in r.json()["detail"].lower()
    finally:
        await _purge(w.tag)


@pytest.mark.asyncio
async def test_dossier_includes_only_consented() -> None:
    """Rozilik berilgach nomzod kiradi va sarlavhada chiqarilganlar soni bo'ladi."""
    import httpx

    from main import app

    async with AsyncSessionLocal() as db:
        w = await _build(db)
        await consent_service.grant(
            db, w.student.id, company_id=w.company.id, job_id=w.job.id, channel="web"
        )
        await db.commit()
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1"
        ) as c:
            r = await c.post(
                f"/export/jobs/{w.job.id}/dossier.pdf", headers=_officer_headers(w.officer)
            )
            assert r.status_code == 200, r.text
            assert r.headers["content-type"] == "application/pdf"
            assert r.content[:4] == b"%PDF"
            assert r.headers["X-TTPU-Excluded-No-Consent"] == "0"
    finally:
        await _purge(w.tag)


@pytest.mark.asyncio
async def test_revoked_consent_stops_dossier() -> None:
    """Bekor qilingan rozilik keyingi kirishni TO'XTATADI (reja §8)."""
    import httpx

    from main import app

    async with AsyncSessionLocal() as db:
        w = await _build(db)
        consent = await consent_service.grant(
            db, w.student.id, company_id=w.company.id, job_id=w.job.id, channel="bot"
        )
        await consent_service.revoke(db, consent)
        await db.commit()
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1"
        ) as c:
            r = await c.post(
                f"/export/jobs/{w.job.id}/dossier.pdf", headers=_officer_headers(w.officer)
            )
            assert r.status_code == 409, "bekor qilingan rozilik bilan dosye chiqdi"
    finally:
        await _purge(w.tag)


# ── Doira qoidasi (qaror U) ────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_job_scoped_consent_does_not_cover_another_job() -> None:
    """Bitta vakansiyaga berilgan rozilik BOSHQA vakansiyani qoplamaydi.

    Aks holda talaba ko'rgan bitta lavozimga rozi bo'lib, o'sha korxonaning
    o'zi ko'rmagan boshqa lavozimlariga ham "rozi" bo'lib qolardi.
    """
    import httpx

    from main import app

    async with AsyncSessionLocal() as db:
        w = await _build(db, two_jobs=True)
        await consent_service.grant(
            db, w.student.id, company_id=w.company.id, job_id=w.job.id, channel="web"
        )
        await db.commit()
        first_id, other_id = w.job.id, w.other_job.id
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1"
        ) as c:
            h = _officer_headers(w.officer)
            ok = await c.post(f"/export/jobs/{first_id}/dossier.pdf", headers=h)
            no = await c.post(f"/export/jobs/{other_id}/dossier.pdf", headers=h)
            assert ok.status_code == 200
            assert no.status_code == 409, "vakansiya doirasi boshqa vakansiyaga o'tdi"
    finally:
        await _purge(w.tag)


@pytest.mark.asyncio
async def test_company_scoped_consent_covers_every_job() -> None:
    """Korxona doirasidagi rozilik (`job_id IS NULL`) barcha vakansiyani qoplaydi."""
    import httpx

    from main import app

    async with AsyncSessionLocal() as db:
        w = await _build(db, two_jobs=True)
        await consent_service.grant(
            db, w.student.id, company_id=w.company.id, channel="web"
        )
        await db.commit()
        first_id, other_id = w.job.id, w.other_job.id
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1"
        ) as c:
            h = _officer_headers(w.officer)
            assert (await c.post(f"/export/jobs/{first_id}/dossier.pdf", headers=h)).status_code == 200
            assert (await c.post(f"/export/jobs/{other_id}/dossier.pdf", headers=h)).status_code == 200
    finally:
        await _purge(w.tag)


@pytest.mark.asyncio
async def test_grant_is_idempotent() -> None:
    """Ikki marta rozilik berish IKKI qator yaratmasligi kerak.

    Aks holda "bekor qilish" bittasini bekor qilib, ikkinchisi kuchda qolardi —
    tugma jimgina ishlamas edi.
    """
    async with AsyncSessionLocal() as db:
        w = await _build(db)
    try:
        async with AsyncSessionLocal() as db:
            a = await consent_service.grant(
                db, w.student.id, company_id=w.company.id, job_id=w.job.id, channel="web"
            )
            b = await consent_service.grant(
                db, w.student.id, company_id=w.company.id, job_id=w.job.id, channel="bot"
            )
            await db.commit()
            assert a.id == b.id, "ikkinchi rozilik yangi qator yaratdi"

            # Bekor qilingach — yangi rozilik YANGI qator bo'ladi
            await consent_service.revoke(db, b)
            await db.commit()
            cc = await consent_service.grant(
                db, w.student.id, company_id=w.company.id, job_id=w.job.id, channel="web"
            )
            await db.commit()
            assert cc.id != b.id, "bekor qilingandan keyin eski qator qaytdi"
    finally:
        await _purge(w.tag)


@pytest.mark.asyncio
async def test_grant_without_scope_is_rejected() -> None:
    """Doirasiz ("hammaga roziman") rozilik YO'Q."""
    async with AsyncSessionLocal() as db:
        w = await _build(db)
    try:
        async with AsyncSessionLocal() as db:
            with pytest.raises(ValueError, match="doirasi"):
                await consent_service.grant(db, w.student.id, channel="web")
    finally:
        await _purge(w.tag)


# ── Maydon cheklovi (qaror V) ──────────────────────────────────────────────

def test_filter_for_employer_drops_internal_ai_fields() -> None:
    """AI bahosi standart rozilik to'plamida YO'Q."""
    from app.models.placement import ConsentRecord

    consent = ConsentRecord(
        student_id=uuid.uuid4(), text_version="v1", granted_at=datetime.now(UTC),
        allowed_fields=list(consent_service.DEFAULT_ALLOWED_FIELDS),
    )
    out = consent_service.filter_for_employer(
        {
            "name": "Ali Valiyev",
            "current_gpa": 3.7,
            "match_score": 88.0,
            "ai_reasoning": "tajribasi kam",
        },
        consent,
    )
    assert out == {"name": "Ali Valiyev", "current_gpa": 3.7}
    assert "match_score" not in out and "ai_reasoning" not in out


def test_filter_respects_narrow_consent() -> None:
    """Talaba faqat ayrim maydonga rozi bo'lsa, qolgani CHIQMAYDI."""
    from app.models.placement import ConsentRecord

    consent = ConsentRecord(
        student_id=uuid.uuid4(), text_version="v1", granted_at=datetime.now(UTC),
        allowed_fields=["program", "verified_skills"],
    )
    out = consent_service.filter_for_employer(
        {"name": "Ali", "program": "Kompyuter injiniringi", "verified_skills": ["Python"]},
        consent,
    )
    assert out == {"program": "Kompyuter injiniringi", "verified_skills": ["Python"]}


def test_pdf_builds_with_partial_fields() -> None:
    """PDF quruvchisi YO'Q kalitlar bilan YIQILMASLIGI kerak.

    Ilgari u `c['name']`, `c['program']`, `c['current_gpa']` deb o'qirdi —
    rozilik maydonni chiqarsa `KeyError` bilan 500 berardi.
    """
    job = {
        "id": str(uuid.uuid4()), "title": "Muhandis", "company_name": "Korxona",
        "target_program": "Kompyuter injiniringi", "min_gpa": 3.0,
        "min_language_level": "B2",
    }
    # Eng tor holat: faqat yo'nalish
    pdf = dossier_service.build_pdf(job=job, candidates=[{"program": "Kompyuter injiniringi"}])
    assert pdf[:4] == b"%PDF"
    # Butunlay bo'sh nomzod bloki ham yiqitmaydi
    pdf = dossier_service.build_pdf(job=job, candidates=[{}])
    assert pdf[:4] == b"%PDF"
    # To'liq to'plam
    pdf = dossier_service.build_pdf(
        job=job,
        candidates=[{
            "name": "Ali Valiyev", "student_id_number": "M14", "program": "KI",
            "current_gpa": 3.7, "graduation_year": 2027, "language_level": "B2",
            "verified_skills": ["Python"],
        }],
    )
    assert pdf[:4] == b"%PDF"


# ── Uchidan-uchiga oqim (reja §8 qabul mezoni) ─────────────────────────────

async def _outbox_rows(student_user_id) -> list[tuple[str, str]]:
    """Talabaga navbatga qo'yilgan xabarlar: [(template_key, dedup_key)]."""
    async with AsyncSessionLocal() as db:
        rows = (
            await db.execute(
                text(
                    "SELECT template_key, dedup_key FROM notification_outbox"
                    " WHERE recipient_user_id = :u"
                    # Reestr xabari (0016) shu oqimga tegishli emas.
                    " AND template_key <> 'notify.registry_unverified'"
                    " ORDER BY created_at"
                ),
                {"u": str(student_user_id)},
            )
        ).all()
    return [(r[0], r[1]) for r in rows]


@pytest.mark.asyncio
async def test_full_flow_internal_is_silent_then_consent_then_share() -> None:
    """INTERNAL -> INVITED -> CONSENTED -> SHARED, va har qadamning shovqini.

    Reja §8 qabul mezoni: "INTERNAL hech qanday 'yuborildi' xabarini
    chiqarmaydi; korxonaga yuborish amali rozilikni serverda tekshiradi".
    """
    import httpx

    from app.core.security import create_access_token
    from main import app

    async with AsyncSessionLocal() as db:
        w = await _build(db, shared=False)
        s_tok = create_access_token(str(w.student_user.id), w.student_user.role.value)
        student_user_id = w.student_user.id
    oh = _officer_headers(w.officer)
    sh = {"Authorization": f"Bearer {s_tok}"}
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1"
        ) as c:
            # 1. Ro'yxat tuzildi
            r = await c.post(
                "/lists",
                headers=oh,
                json={
                    "company_id": str(w.company.id),
                    "job_id": str(w.job.id),
                    "title": f"Ro'yxat {w.tag}",
                },
            )
            assert r.status_code == 201, r.text
            list_id = r.json()["id"]
            assert r.json()["status"] == "DRAFT"

            # 2. A'zo qo'shildi — TALABAGA HECH NARSA KETMAYDI
            r = await c.post(
                f"/lists/{list_id}/members", headers=oh,
                json={"student_id": str(w.student.id)},
            )
            assert r.status_code == 201, r.text
            assert len(r.json()["members"]) == 1
            assert r.json()["members"][0]["has_active_consent"] is False
            assert await _outbox_rows(student_user_id) == [], (
                "ichki tayyorlashda talabaga xabar ketdi (reja §3 buzildi)"
            )

            # 3. ROZILIKSIZ taqdim etish RAD ETILADI
            r = await c.post(f"/lists/{list_id}/share", headers=oh)
            assert r.status_code == 409, "roziliksiz taqdim etildi"
            assert "rozilik" in r.json()["detail"].lower()

            # 4. Rozilik so'raldi -> INVITED + BIRINCHI xabar
            r = await c.post(f"/lists/{list_id}/request-consent", headers=oh)
            assert r.status_code == 200, r.text
            assert r.json() == {"invited": 1, "skipped": 0}
            keys = [k for k, _ in await _outbox_rows(student_user_id)]
            assert keys == ["notify.consent_requested"], keys

            detail = (await c.get(f"/lists/{list_id}", headers=oh)).json()
            assert detail["status"] == "READY"
            assert detail["members"][0]["candidacy_status"] == "INVITED"
            candidacy_id = detail["members"][0]["candidacy_id"]

            # 5. Takroriy so'rov YANGI hodisa yaratmaydi
            r = await c.post(f"/lists/{list_id}/request-consent", headers=oh)
            assert r.json() == {"invited": 0, "skipped": 1}, r.json()

            # 6. Talaba RAD ETSA -> DECLINED va taqdim etilmaydi
            #    (avval rad etib, keyin yangi oqimda rozilik beramiz)
            r = await c.post(
                f"/consents/candidacies/{candidacy_id}/respond",
                headers=sh, json={"accept": False},
            )
            assert r.status_code == 200, r.text
            assert r.json()["candidacy_status"] == "DECLINED"
            r = await c.post(f"/lists/{list_id}/share", headers=oh)
            assert r.status_code == 409, "rad etilgan nomzod taqdim etildi"

            # 7. Rad etilgandan keyin QAYTA javob berib bo'lmaydi
            r = await c.post(
                f"/consents/candidacies/{candidacy_id}/respond",
                headers=sh, json={"accept": True},
            )
            assert r.status_code == 409, "terminal holatdan qaytib javob berildi"
    finally:
        await _purge(w.tag)


@pytest.mark.asyncio
async def test_consent_then_share_marks_shared_and_notifies() -> None:
    """Rozilik berilgach taqdim etish ishlaydi va xabar AYNAN SHU PAYT ketadi."""
    import httpx

    from app.core.security import create_access_token
    from main import app

    async with AsyncSessionLocal() as db:
        w = await _build(db, shared=False)
        s_tok = create_access_token(str(w.student_user.id), w.student_user.role.value)
        student_user_id = w.student_user.id
    oh = _officer_headers(w.officer)
    sh = {"Authorization": f"Bearer {s_tok}"}
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1"
        ) as c:
            r = await c.post(
                "/lists", headers=oh,
                json={
                    "company_id": str(w.company.id), "job_id": str(w.job.id),
                    "title": f"Ro'yxat {w.tag}",
                },
            )
            list_id = r.json()["id"]
            await c.post(
                f"/lists/{list_id}/members", headers=oh,
                json={"student_id": str(w.student.id)},
            )
            await c.post(f"/lists/{list_id}/request-consent", headers=oh)
            detail = (await c.get(f"/lists/{list_id}", headers=oh)).json()
            candidacy_id = detail["members"][0]["candidacy_id"]

            # Talaba ROZILIK BERDI
            r = await c.post(
                f"/consents/candidacies/{candidacy_id}/respond",
                headers=sh, json={"accept": True},
            )
            assert r.status_code == 200, r.text
            assert r.json()["candidacy_status"] == "CONSENTED"

            # Rozilik yozuvi talabaga ko'rinadi
            mine = (await c.get("/consents", headers=sh)).json()
            assert len(mine) == 1
            assert mine[0]["job_id"] == str(w.job.id)
            assert mine[0]["revoked_at"] is None
            # Standart maydon to'plami — AI bahosi YO'Q
            assert "match_score" not in mine[0]["allowed_fields"]
            assert "ai_reasoning" not in mine[0]["allowed_fields"]

            detail = (await c.get(f"/lists/{list_id}", headers=oh)).json()
            assert detail["members"][0]["has_active_consent"] is True

            # "Yuborildi" xabari HALI YO'Q — taqdim etilmagan
            keys = [k for k, _ in await _outbox_rows(student_user_id)]
            assert "notify.shared_with_employer" not in keys, (
                "taqdim etilmasdan 'yuborildi' xabari ketdi (reja §3)"
            )

            # TAQDIM ETISH
            r = await c.post(f"/lists/{list_id}/share", headers=oh)
            assert r.status_code == 200, r.text
            assert r.json() == {"shared": 1, "blocked": []}

            keys = [k for k, _ in await _outbox_rows(student_user_id)]
            assert keys == ["notify.consent_requested", "notify.shared_with_employer"], keys

            detail = (await c.get(f"/lists/{list_id}", headers=oh)).json()
            assert detail["status"] == "SHARED"
            assert detail["shared_at"] is not None
            assert detail["members"][0]["candidacy_status"] == "SHARED"

            # Dosye ham endi chiqadi
            r = await c.post(f"/export/jobs/{w.job.id}/dossier.pdf", headers=oh)
            assert r.status_code == 200
            assert r.headers["X-TTPU-Excluded-No-Consent"] == "0"

            # Talaba rozilikni BEKOR QILSA keyingi dosye TO'XTAYDI
            consent_id = mine[0]["id"]
            r = await c.post(f"/consents/{consent_id}/revoke", headers=sh)
            assert r.status_code == 200
            assert r.json()["revoked_at"] is not None
            r = await c.post(f"/export/jobs/{w.job.id}/dossier.pdf", headers=oh)
            assert r.status_code == 409, "bekor qilingandan keyin dosye chiqdi"
    finally:
        await _purge(w.tag)


@pytest.mark.asyncio
async def test_membership_alone_grants_nothing() -> None:
    """Reja §8: "ro'yxat a'zoligi o'z-o'zidan hujjat ulashish huquqini bermasin".

    A'zo qo'shilgan, rozilik so'ralgan, lekin talaba JAVOB BERMAGAN holat —
    taqdim etish ham, dosye ham ishlamasligi kerak.
    """
    import httpx

    from main import app

    async with AsyncSessionLocal() as db:
        w = await _build(db, shared=False)
    oh = _officer_headers(w.officer)
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1"
        ) as c:
            r = await c.post(
                "/lists", headers=oh,
                json={
                    "company_id": str(w.company.id), "job_id": str(w.job.id),
                    "title": f"Ro'yxat {w.tag}",
                },
            )
            list_id = r.json()["id"]
            await c.post(
                f"/lists/{list_id}/members", headers=oh,
                json={"student_id": str(w.student.id)},
            )
            await c.post(f"/lists/{list_id}/request-consent", headers=oh)

            # Taqdim etish rozilik yo'qligi uchun rad etiladi (409)
            assert (await c.post(f"/lists/{list_id}/share", headers=oh)).status_code == 409
            # Dosye esa BIRINCHI qo'riqchida to'xtaydi: nomzodlik hali taqdim
            # etilmagan (404). Ikki qo'riqchi mustaqil va ikkisi ham PII ni
            # to'sadi — qaysi biri ishlagani xabardan ko'rinadi.
            r = await c.post(f"/export/jobs/{w.job.id}/dossier.pdf", headers=oh)
            assert r.status_code == 404, r.text
            assert "taqdim et" in r.json()["detail"].lower()
    finally:
        await _purge(w.tag)


@pytest.mark.asyncio
async def test_two_lists_same_job_share_one_candidacy() -> None:
    """Bir talaba + bir vakansiya = BIR nomzodlik (reja §8 qabul mezoni)."""
    import httpx

    from main import app

    async with AsyncSessionLocal() as db:
        w = await _build(db, shared=False)
    oh = _officer_headers(w.officer)
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1"
        ) as c:
            ids = []
            for n in (1, 2):
                r = await c.post(
                    "/lists", headers=oh,
                    json={
                        "company_id": str(w.company.id), "job_id": str(w.job.id),
                        "title": f"Ro'yxat {n} {w.tag}",
                    },
                )
                list_id = r.json()["id"]
                r = await c.post(
                    f"/lists/{list_id}/members", headers=oh,
                    json={"student_id": str(w.student.id)},
                )
                assert r.status_code == 201, r.text
                ids.append(r.json()["members"][0]["candidacy_id"])
            assert ids[0] == ids[1], "ikkinchi ro'yxat yangi nomzodlik yaratdi"

            async with AsyncSessionLocal() as db:
                n = (
                    await db.execute(
                        text(
                            "SELECT count(*) FROM applications WHERE job_id = :j"
                            " AND student_id = :s"
                        ),
                        {"j": str(w.job.id), "s": str(w.student.id)},
                    )
                ).scalar_one()
            assert n == 1, f"nomzodlik soni {n}"
    finally:
        await _purge(w.tag)


@pytest.mark.asyncio
async def test_removal_requires_reason_and_keeps_history() -> None:
    """Olib tashlash DELETE emas va SABAB majburiy."""
    import httpx

    from main import app

    async with AsyncSessionLocal() as db:
        w = await _build(db, shared=False)
    oh = _officer_headers(w.officer)
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1"
        ) as c:
            r = await c.post(
                "/lists", headers=oh,
                json={
                    "company_id": str(w.company.id), "job_id": str(w.job.id),
                    "title": f"Ro'yxat {w.tag}",
                },
            )
            list_id = r.json()["id"]
            r = await c.post(
                f"/lists/{list_id}/members", headers=oh,
                json={"student_id": str(w.student.id)},
            )
            member_id = r.json()["members"][0]["id"]

            # Sababsiz -> 422
            r = await c.post(
                f"/lists/{list_id}/members/{member_id}/remove", headers=oh,
                json={"reason": ""},
            )
            assert r.status_code == 422, "sababsiz olib tashlandi"

            r = await c.post(
                f"/lists/{list_id}/members/{member_id}/remove", headers=oh,
                json={"reason": "GPA talabga mos emas"},
            )
            assert r.status_code == 200, r.text
            member = r.json()["members"][0]
            # Qator YO'Q BO'LMAYDI — tarix saqlanadi
            assert member["removed_at"] is not None
            assert member["removal_reason"] == "GPA talabga mos emas"

            # Olib tashlangan a'zo bilan taqdim etish mumkin emas (ro'yxat bo'sh)
            assert (await c.post(f"/lists/{list_id}/share", headers=oh)).status_code == 409
    finally:
        await _purge(w.tag)


@pytest.mark.asyncio
async def test_consent_request_needs_job() -> None:
    """Vakansiyasiz ro'yxatda rozilik so'rash BLOKLANADI.

    Aks holda talabaga javob bera olmaydigan xabar ketardi: nomzodlik yo'q,
    ya'ni "roziman" tugmasi paydo bo'lmaydi.
    """
    import httpx

    from main import app

    async with AsyncSessionLocal() as db:
        w = await _build(db, shared=False)
    oh = _officer_headers(w.officer)
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1"
        ) as c:
            r = await c.post(
                "/lists", headers=oh,
                json={"company_id": str(w.company.id), "title": f"Bo'sh {w.tag}"},
            )
            assert r.status_code == 201
            list_id = r.json()["id"]
            await c.post(
                f"/lists/{list_id}/members", headers=oh,
                json={"student_id": str(w.student.id)},
            )
            r = await c.post(f"/lists/{list_id}/request-consent", headers=oh)
            assert r.status_code == 409
            assert "vakansiya" in r.json()["detail"].lower()
    finally:
        await _purge(w.tag)


# ── Tekshiruv topilmasi #1: vakansiya BOSHQA korxonaga o'tkazilsa ─────────

@pytest.mark.asyncio
async def test_consent_does_not_follow_job_to_another_company() -> None:
    """Vakansiya boshqa korxonaga o'tkazilsa, ESKI rozilik KUCHGA KIRMAYDI.

    TASHQI TEKSHIRUVDA TOPILGAN TESHIK: doira sharti faqat `job_id` ni
    solishtirardi. Talaba A korxonaga rozilik beradi; xodim vakansiyaning
    `company_id` maydonini B ga o'zgartiradi; dosye B korxonaga chiqib
    ketardi — talaba B ga hech qachon rozilik bermagan bo'lsa ham.

    Bu yerda o'zgartirish TO'G'RIDAN-TO'G'RI SQL bilan qilinadi: xizmat
    qatlami endi buni rad etadi (pastdagi test), lekin eski ma'lumotlar
    bazasida bunday qator ALLAQACHON bo'lishi mumkin. Tekshirilayotgan
    narsa — o'qish paytidagi himoya.
    """
    import httpx

    from main import app

    async with AsyncSessionLocal() as db:
        w = await _build(db)
        other = Company(name=f"Boshqa korxona {w.tag}", created_by=w.officer.id)
        db.add(other)
        await db.flush()
        await consent_service.grant(
            db, w.student.id, company_id=w.company.id, job_id=w.job.id, channel="web"
        )
        await db.commit()
        job_id, other_id = w.job.id, other.id
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1"
        ) as c:
            h = _officer_headers(w.officer)
            before = await c.post(f"/export/jobs/{job_id}/dossier.pdf", headers=h)
            assert before.status_code == 200, "rozilik o'z korxonasida ishlamadi"

            async with AsyncSessionLocal() as db:
                await db.execute(
                    text("UPDATE jobs SET company_id = :n WHERE id = :j"),
                    {"n": other_id, "j": job_id},
                )
                await db.commit()

            after = await c.post(f"/export/jobs/{job_id}/dossier.pdf", headers=h)
            assert after.status_code == 409, (
                "korxona almashgandan keyin ham eski rozilik kuchda qoldi — "
                "talaba rozi bo'lmagan tashkilotga ma'lumot chiqdi"
            )
    finally:
        await _purge(w.tag)


@pytest.mark.asyncio
async def test_job_company_change_is_refused_while_consent_active() -> None:
    """Kuchdagi rozilik bo'lsa, vakansiyaning korxonasi almashtirilmaydi.

    Ikkinchi himoya qatlami: o'qishdagi tekshiruv ma'lumotni CHIQARMAYDI,
    ammo xodim buni "roziliklar sababsiz yo'qoldi" deb ko'rardi. Shuning
    uchun yozishda ANIQ xato beriladi.
    """
    from fastapi import HTTPException

    from app.schemas.job import JobUpdate
    from app.services import job_service

    async with AsyncSessionLocal() as db:
        w = await _build(db)
        other = Company(name=f"Boshqa korxona {w.tag}", created_by=w.officer.id)
        db.add(other)
        await db.flush()
        consent = await consent_service.grant(
            db, w.student.id, company_id=w.company.id, job_id=w.job.id, channel="web"
        )
        await db.commit()
        job_id, other_id, consent_id = w.job.id, other.id, consent.id
    try:
        async with AsyncSessionLocal() as db:
            with pytest.raises(HTTPException) as e:
                await job_service.update(
                    db, w.officer, job_id, JobUpdate(company_id=other_id)
                )
            assert e.value.status_code == 409
            assert "rozilik" in str(e.value.detail)

        # Rozilik bekor qilingach — almashtirishga RUXSAT (blok abadiy emas).
        async with AsyncSessionLocal() as db:
            await db.execute(
                text("UPDATE consent_records SET revoked_at = now() WHERE id = :i"),
                {"i": consent_id},
            )
            await db.commit()
        async with AsyncSessionLocal() as db:
            job = await job_service.update(
                db, w.officer, job_id, JobUpdate(company_id=other_id)
            )
            assert job.company_id == other_id
            await db.commit()
    finally:
        await _purge(w.tag)
