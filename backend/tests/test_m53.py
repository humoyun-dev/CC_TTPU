"""Analitika auditi topilmalari (2026-10-05).

    docker compose exec -T api python -m pytest -q tests/test_m53.py

Har test bitta tasdiqlangan nuqsonni qulflaydi:
  - umumiy hisobotning "nomzodliklar" bo'limi davr HODISALARI, kogorta emas;
  - natijasi yozilmagan o'tgan suhbat 12 soatdan keyin ham ish joyida turadi;
  - korxona "qiziqish"i — faqat MUVAFFAQIYATLI va AYNAN shu nomzodlik
    ro'yxatidagi havoladan;
  - "roziliksiz ochilish" — ochilish PAYTIDA va SHU korxona uchun kuchdagi
    rozilik bo'yicha;
  - arxivlangan korxonaning qadami ish joyida chiqmaydi;
  - talabalar hisobotida yo'nalish nomi so'rov tilida;
  - javobsiz bekor qilingan nomzodlik "fikr yo'q" ga tushmaydi.

Har test o'z tarixiy oynasida yuradi (2002–2003): hisobotlar butun jadvalni
sanaydi va "bugun" atrofidagi boshqa ma'lumot sonlarga aralashmasligi kerak.
"""
from __future__ import annotations

import os
import sys
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://ttpu:ttpu_secret@db:5432/ttpu_placement")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-test-secret-test-secret-32")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test:token")
os.environ.setdefault("GEMINI_API_KEY", "test")
os.environ["ENVIRONMENT"] = "staging"

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402
import pytest  # noqa: E402
from sqlalchemy import text  # noqa: E402

from _helpers import program_id  # noqa: E402
from app.core.academic import TZ  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.core.security import create_access_token  # noqa: E402
from app.models.application import Application, Interview  # noqa: E402
from app.models.catalog import CatalogItem  # noqa: E402
from app.models.company import (  # noqa: E402
    Company,
    CompanyInteraction,
    EmployerAccessLink,
    EmployerAccessLog,
)
from app.models.document import StudentDocument  # noqa: E402
from app.models.enums import (  # noqa: E402
    AccessAction,
    CandidacyStatus,
    CatalogItemType,
    DocStatus,
    DocType,
    EmploymentStatus,
    InteractionKind,
    ListStatus,
    UserRole,
)
from app.models.event import StatusEvent  # noqa: E402
from app.models.job import Job  # noqa: E402
from app.models.placement import CandidateList, CandidateListMember, ConsentRecord  # noqa: E402
from app.models.user import User  # noqa: E402
from app.schemas.student import StudentOnboarding  # noqa: E402
from app.services import (  # noqa: E402
    hiring_service,
    pilot_service,
    report_service,
    student_service,
    workbench_service,
)


@pytest.fixture(autouse=True)
async def _dispose():
    yield
    from app.core import tokens
    from app.core.database import engine

    await engine.dispose()
    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None


def _client():
    from main import app

    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1")


def _at(y: int, m: int, d: int, h: int = 12) -> datetime:
    return datetime(y, m, d, h, tzinfo=TZ)


# ── Ma'lumot yasash ───────────────────────────────────────────────────────

async def _officer(db, tag: str) -> User:
    u = User(corporate_email=f"m53.o.{tag}@turin.uz", email_verified=True,
             role=UserRole.PLACEMENT_OFFICER, username=f"m53o{tag}")
    db.add(u)
    await db.flush()
    return u


async def _student(db, tag: str, n: str, pid=None):
    su = User(corporate_email=f"m53.s{n}.{tag}@turin.uz", email_verified=True)
    db.add(su)
    await db.flush()
    return await student_service.onboard(
        db, su,
        StudentOnboarding(
            student_id_number=f"M53{n}{tag}", first_name="Madina", last_name="Yusupova",
            program_id=pid or await program_id(db), current_gpa=3.4, graduation_year=2027,
            employment_status=EmploymentStatus.SEEKING,
        ),
    )


async def _company_list(db, tag: str, n: str, officer: User, *, archived: bool = False):
    """Korxona + vakansiya + taqdim etilgan ro'yxat + havola."""
    co = Company(name=f"M53 Korxona {n} {tag}", created_by=officer.id, owner_id=officer.id,
                 archived_at=datetime.now(UTC) if archived else None)
    db.add(co)
    await db.flush()
    job = Job(created_by=officer.id, company_id=co.id, company_name=co.name,
              title=f"M53 lavozim {n} {tag}", target_program_id=await program_id(db),
              description="t")
    db.add(job)
    await db.flush()
    cl = CandidateList(company_id=co.id, job_id=job.id, title=f"M53 ro'yxat {n} {tag}",
                       status=ListStatus.SHARED, shared_at=datetime.now(UTC),
                       owner_id=officer.id, created_by=officer.id)
    db.add(cl)
    await db.flush()
    link = EmployerAccessLink(candidate_list_id=cl.id, token_hash=uuid.uuid4().hex * 2,
                              token_prefix="m53", created_by=officer.id,
                              expires_at=datetime.now(UTC) + timedelta(days=7))
    db.add(link)
    await db.flush()
    return co, job, cl, link


async def _candidacy(db, job, cl, student, status: CandidacyStatus, events, **kw) -> Application:
    """Nomzodlik + ro'yxat a'zoligi + `status_events` (holat, vaqt) juftlari."""
    app = Application(job_id=job.id, student_id=student.id, candidacy_status=status, **kw)
    db.add(app)
    await db.flush()
    db.add(CandidateListMember(candidate_list_id=cl.id, student_id=student.id,
                               candidacy_id=app.id))
    prev = "INVITED"
    for st, at in events:
        db.add(StatusEvent(entity_type="application", entity_id=app.id, old_status=prev,
                           new_status=st, source="web", created_at=at))
        prev = st
    return app


async def _purge(tag: str) -> None:
    lists = "SELECT id FROM candidate_lists WHERE title LIKE :p"
    apps = "SELECT id FROM applications WHERE job_id IN (SELECT id FROM jobs WHERE title LIKE :p)"
    students = "SELECT id FROM students WHERE student_id_number LIKE :s"
    async with AsyncSessionLocal() as db:
        for stmt in (
            "DELETE FROM employer_access_logs WHERE access_link_id IN"
            f" (SELECT id FROM employer_access_links WHERE candidate_list_id IN ({lists}))",
            f"DELETE FROM employer_access_links WHERE candidate_list_id IN ({lists})",
            f"DELETE FROM candidate_list_members WHERE candidate_list_id IN ({lists})",
            "DELETE FROM candidate_lists WHERE title LIKE :p",
            f"DELETE FROM consent_records WHERE student_id IN ({students})",
            f"DELETE FROM student_documents WHERE student_id IN ({students})",
            f"DELETE FROM status_events WHERE entity_id IN ({apps})",
            f"DELETE FROM followup_tasks WHERE candidacy_id IN ({apps})",
            f"DELETE FROM applications WHERE id IN ({apps})",
            "DELETE FROM jobs WHERE title LIKE :p",
            f"DELETE FROM student_skills WHERE student_id IN ({students})",
            f"DELETE FROM employment_surveys WHERE student_id IN ({students})",
            "DELETE FROM students WHERE student_id_number LIKE :s",
            "DELETE FROM audit_log WHERE actor_email LIKE :u",
            "DELETE FROM notification_outbox WHERE recipient_user_id IN"
            " (SELECT id FROM users WHERE corporate_email LIKE :u)",
            "DELETE FROM users WHERE corporate_email LIKE :u",
            "DELETE FROM companies WHERE name LIKE :p",
            "DELETE FROM catalog_items WHERE code LIKE :c AND parent_id IS NOT NULL",
            "DELETE FROM catalog_items WHERE code LIKE :c",
        ):
            await db.execute(text(stmt), {
                "p": f"M53 %{tag}", "s": f"M53%{tag}", "u": f"m53.%.{tag}@turin.uz",
                "c": f"m53_%{tag}",
            })
        await db.commit()


# ── 1. Umumiy hisobot: nomzodliklar — davr hodisalari ──────────────────────

@pytest.mark.asyncio
async def test_summary_candidacies_are_period_events_not_invited_cohort() -> None:
    """Aprelda taklif qilingan, mayda suhbat/taklif/ish boshlagan nomzodlik
    MAY hisobotida sanaladi. Ilgari bu qatorlar may KOGORTASIDAN olinardi va
    "Ish boshlagan" 0 chiqardi (sentabr 2026 dagi haqiqiy holat)."""
    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            off = await _officer(db, tag)
            co, job, cl, _link = await _company_list(db, tag, "A", off)
            s1, s2 = await _student(db, tag, "a"), await _student(db, tag, "b")
            await _candidacy(
                db, job, cl, s1, CandidacyStatus.STARTED,
                [("CONSENTED", _at(2003, 4, 2)), ("SHARED", _at(2003, 4, 20)),
                 ("INTERVIEW", _at(2003, 5, 3)), ("OFFERED", _at(2003, 5, 6)),
                 ("STARTED", _at(2003, 5, 10))],
                invited_at=_at(2003, 4, 1), shared_at=_at(2003, 4, 20),
                started_on=date(2003, 5, 10), started_company_id=co.id,
                started_position="Muhandis", outcome_source="STAFF",
                outcome_recorded_by=off.id, outcome_recorded_at=_at(2003, 5, 10),
            )
            # Mayda taklif qilingan, boshqa hech narsa yo'q.
            await _candidacy(db, job, cl, s2, CandidacyStatus.INVITED, [],
                             invited_at=_at(2003, 5, 15))
            await db.commit()
        async with AsyncSessionLocal() as db:
            rep = await report_service.summary_report(
                db, date_from=date(2003, 5, 1), date_to=date(2003, 5, 31))
        v = {r["key"]: r["value"] for r in rep["rows"]}
        assert v["candidacies.invited"] == 1, v
        assert v["candidacies.shared"] == 0, v          # aprelda taqdim etilgan
        assert v["candidacies.interview"] == 1, v
        assert v["candidacies.offered"] == 1, v
        assert v["candidacies.started"] == 1, v
        assert "status_events" in str(rep["date_field"])
    finally:
        await _purge(tag)


# ── 3. O'tgan suhbat natijasiz qolsa — 12 soatdan keyin ham ish ───────────

@pytest.mark.asyncio
async def test_unrecorded_past_interview_stays_overdue_after_twelve_hours() -> None:
    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            off = await _officer(db, tag)
            _co, job, cl, _link = await _company_list(db, tag, "A", off)
            st = await _student(db, tag, "a")
            app = await _candidacy(db, job, cl, st, CandidacyStatus.INTERVIEW, [],
                                   shared_at=datetime.now(UTC) - timedelta(days=5))
            db.add(Interview(application_id=app.id, format="ONLINE",
                             scheduled_at=datetime.now(UTC) - timedelta(days=2)))
            await db.commit()
        async with AsyncSessionLocal() as db:
            iv = await hiring_service.workbench_interviews(db, off.id, datetime.now(UTC), 10)
        assert iv["jami"] == 1 and iv["kechikkan"] == 1, iv
        assert iv["elementlar"][0]["qadam"] == "RECORD_INTERVIEW"
    finally:
        await _purge(tag)


# ── 4 + 8. Korxona javobi: qiziqish doirasi va javobsiz bekor qilish ──────

async def _feedback_world(tag: str) -> dict:
    """Bir talaba IKKI korxonaga taqdim etilgan (A va B), 2002-yil yanvarda.

    - B havolasida MUVAFFAQIYATLI qiziqish — faqat B nomzodligining javobi;
    - A havolasida RAD ETILGAN qiziqish urinishi — javob emas;
    - C: taqdim etilgan, keyin korxona javobidan oldin BEKOR QILINGAN.
    """
    async with AsyncSessionLocal() as db:
        off = await _officer(db, tag)
        st = await _student(db, tag, "a")
        _a, job_a, cl_a, link_a = await _company_list(db, tag, "A", off)
        _b, job_b, cl_b, link_b = await _company_list(db, tag, "B", off)
        _c, job_c, cl_c, _link_c = await _company_list(db, tag, "C", off)
        shared = [("SHARED", _at(2002, 1, 10))]
        a = await _candidacy(db, job_a, cl_a, st, CandidacyStatus.SHARED, shared,
                             shared_at=_at(2002, 1, 10))
        b = await _candidacy(db, job_b, cl_b, st, CandidacyStatus.SHARED, shared,
                             shared_at=_at(2002, 1, 10))
        c = await _candidacy(db, job_c, cl_c, st, CandidacyStatus.CANCELLED,
                             [*shared, ("CANCELLED", _at(2002, 1, 12))],
                             shared_at=_at(2002, 1, 10))
        db.add_all([
            EmployerAccessLog(access_link_id=link_b.id, action=AccessAction.INTEREST,
                              target_type="student", target_id=str(st.id), outcome="ok"),
            EmployerAccessLog(access_link_id=link_a.id, action=AccessAction.INTEREST,
                              target_type="student", target_id=str(st.id),
                              outcome="no_active_consent"),
        ])
        await db.commit()
        return {"officer": off.id, "a": str(a.id), "b": str(b.id), "c": str(c.id)}


@pytest.mark.asyncio
async def test_interest_counts_only_successful_click_on_this_candidacys_list() -> None:
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _feedback_world(tag)
        window = {"date_from": date(2002, 1, 1), "date_to": date(2002, 1, 31)}
        async with AsyncSessionLocal() as db:
            fb = (await report_service.pilot_report(db, **window))["korxona_fikri"]
            rec = await pilot_service.records(db, "fikr_yo_q", **window)
            wb = await workbench_service.workbench(db, w["officer"])
        assert fb["qiziqish_bosilgan"] == 1, fb      # faqat B
        assert fb["fikr_bor"] == 1, fb
        assert fb["fikr_yo_q"] == 1, fb               # A — B'ning bosishi A'ga javob emas
        ids = {r["id"] for r in rec["rows"]}
        assert w["a"] in ids and w["b"] not in ids, rec
        awaiting = {e["id"] for e in wb["korxona_javobi_kutilmoqda"]["elementlar"]}
        assert w["a"] in awaiting and w["b"] not in awaiting
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_cancelled_before_response_is_not_counted_as_no_feedback() -> None:
    """Ish joyi bekor qilingan nomzodlikni "javob kutilmoqda" da ko'rsatmaydi;
    pilot ham uni "fikr yo'q" ga qo'shmaydi — alohida sanaydi."""
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _feedback_world(tag)
        window = {"date_from": date(2002, 1, 1), "date_to": date(2002, 1, 31)}
        async with AsyncSessionLocal() as db:
            fb = (await report_service.pilot_report(db, **window))["korxona_fikri"]
            rec = await pilot_service.records(db, "fikr_yo_q", **window)
            wb = await workbench_service.workbench(db, w["officer"])
        assert fb["taqdim_etilgan"] == 3, fb
        assert fb["bekor_qilingan"] == 1, fb
        assert fb["fikr_yo_q"] == 1, fb
        # Foiz — javob kutilgan nomzodliklar ichida: 1 / (3 - 1).
        assert fb["foiz"] == 50.0, fb
        assert w["c"] not in {r["id"] for r in rec["rows"]}
        assert w["c"] not in {e["id"] for e in wb["korxona_javobi_kutilmoqda"]["elementlar"]}
    finally:
        await _purge(tag)


# ── 5. Roziliksiz ochilish — ochilish PAYTIDAGI va SHU korxona roziligi ───

@pytest.mark.asyncio
async def test_download_needs_consent_in_force_at_that_time_for_that_company() -> None:
    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            off = await _officer(db, tag)
            st = await _student(db, tag, "a")
            co_a, _ja, _cla, link_a = await _company_list(db, tag, "A", off)
            _cb, _jb, _clb, link_b = await _company_list(db, tag, "B", off)
            doc = StudentDocument(student_id=st.id, doc_type=DocType.RESUME_CV,
                                  file_path=f"stu/{tag}/cv.pdf", file_hash="0" * 64,
                                  content_type="application/pdf",
                                  status=DocStatus.AI_VERIFIED, verified_by=off.id)
            db.add(doc)
            await db.flush()
            # A korxona doirasidagi rozilik: 3-fevraldan 10-fevralgacha kuchda.
            db.add(ConsentRecord(student_id=st.id, company_id=co_a.id, text_version="v1",
                                 allowed_document_ids=[str(doc.id)],
                                 granted_at=_at(2002, 2, 3), revoked_at=_at(2002, 2, 10)))
            logs = {
                "ok": (link_a, _at(2002, 2, 5)),            # kuchda, A uchun
                "revoked": (link_a, _at(2002, 2, 15)),      # bekor qilingandan KEYIN
                "early": (link_a, _at(2002, 2, 2)),         # berilishidan OLDIN
                "other_co": (link_b, _at(2002, 2, 5)),      # B korxona — rozilik yo'q
            }
            ids = {}
            for k, (link, at) in logs.items():
                log = EmployerAccessLog(access_link_id=link.id, action=AccessAction.DOWNLOAD,
                                        target_type="document", target_id=str(doc.id),
                                        outcome="ok", created_at=at)
                db.add(log)
                await db.flush()
                ids[k] = str(log.id)
            await db.commit()
        window = {"date_from": date(2002, 2, 1), "date_to": date(2002, 2, 28)}
        async with AsyncSessionLocal() as db:
            ci = (await report_service.pilot_report(db, **window))["rozilik_yaxlitligi"]
            rec = await pilot_service.records(db, "roziliksiz_ochilish", **window)
        assert ci["muvaffaqiyatli_ochilish"] == 4, ci
        assert ci["roziliksiz_ochilish"] == 3, ci
        assert {r["id"] for r in rec["rows"]} == {ids["revoked"], ids["early"], ids["other_co"]}
    finally:
        await _purge(tag)


# ── 6. Arxivlangan korxonaning qadami ish joyida chiqmaydi ────────────────

@pytest.mark.asyncio
async def test_archived_company_step_is_not_on_workbench() -> None:
    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            off = await _officer(db, tag)
            live, *_ = await _company_list(db, tag, "A", off)
            gone, *_ = await _company_list(db, tag, "B", off, archived=True)
            yesterday = datetime.now(TZ).date() - timedelta(days=1)
            for co in (live, gone):
                db.add(CompanyInteraction(company_id=co.id, kind=InteractionKind.CALL,
                                          occurred_at=datetime.now(UTC), summary="qo'ng'iroq",
                                          next_step="shartnoma", next_step_due=yesterday,
                                          created_by=off.id))
            await db.commit()
        async with AsyncSessionLocal() as db:
            steps = (await workbench_service.workbench(db, off.id))["korxona_qadamlari"]
        assert steps["jami"] == 1 and steps["kechikkan"] == 1, steps
        assert [e["korxona_id"] for e in steps["elementlar"]] == [str(live.id)]
    finally:
        await _purge(tag)


# ── 7. Talabalar hisoboti: yo'nalish/fakultet nomi so'rov tilida ──────────

@pytest.mark.asyncio
async def test_students_report_labels_programme_in_request_language() -> None:
    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            off = await _officer(db, tag)
            fac = CatalogItem(type=CatalogItemType.PROGRAM, code=f"m53_f_{tag}",
                              name_uz=f"M53 Fakultet {tag}", name_ru=f"M53 Факультет {tag}",
                              name_en=f"M53 Faculty {tag}")
            db.add(fac)
            await db.flush()
            prog = CatalogItem(type=CatalogItemType.PROGRAM, code=f"m53_p_{tag}",
                               parent_id=fac.id, name_uz=f"M53 Dastur {tag}",
                               name_ru=f"M53 Программа {tag}", name_en=f"M53 Programme {tag}")
            db.add(prog)
            await db.flush()
            await _student(db, tag, "a", pid=prog.id)
            await db.commit()
            headers = {"Authorization": f"Bearer {create_access_token(str(off.id), off.role.value)}"}

        async def labels(group_by: str, lang: str) -> dict:
            async with _client() as c:
                r = await c.get("/admin/reports/students", params={"group_by": group_by},
                                headers={**headers, "Accept-Language": lang})
                assert r.status_code == 200, r.text
                return {row["label"]: row for row in r.json()["rows"]}

        assert (await labels("program", "en"))[f"M53 Programme {tag}"]["students"] == 1
        assert f"M53 Dastur {tag}" in await labels("program", "uz")
        assert (await labels("faculty", "ru"))[f"M53 Факультет {tag}"]["students"] == 1
        async with _client() as c:
            csv = await c.get("/admin/reports/students.csv", params={"group_by": "program"},
                              headers={**headers, "Accept-Language": "en"})
        assert csv.status_code == 200 and f"M53 Programme {tag}" in csv.content.decode("utf-8-sig")
    finally:
        await _purge(tag)


# ── 9. Hisobot izohlari so'rov tilida, katta harf bilan "baqirmaydi" ─────

@pytest.mark.asyncio
async def test_report_explanations_follow_request_language_without_shouting() -> None:
    """`date_field`, `denominator`, `caveat`, `stage_source`, `source_split` —
    ekranda (Hisobotlar sahifasi, ish joyi InfoTip'lari) so'zma-so'z
    ko'rsatiladi. Ilgari ular o'zbekcha dasturchi matni edi ("TAKLIF
    QILINGAN", "TEKSHIRILMAGAN") va rus/ingliz tilidagi xodimga ham shunday
    chiqardi."""
    import re

    from app.core.i18n import reset_request_language, set_request_language

    shout = re.compile(r"\b(?:[A-Z]{3,}|[А-ЯЁ]{2,})\b")
    window = {"date_from": date(2099, 1, 1), "date_to": date(2099, 1, 2)}
    out: dict = {}
    async with AsyncSessionLocal() as db:
        for lang in ("uz", "ru", "en"):
            token = set_request_language(lang)
            try:
                out[lang] = {
                    "requests": await report_service.requests_report(db, **window),
                    "funnel": await report_service.funnel_report(db, **window),
                    "students": await report_service.students_report(db),
                    "unique": await report_service.unique_counts(db, **window),
                    "summary": await report_service.summary_report(db, **window),
                }
            finally:
                reset_request_language(token)
    fields = ("date_field", "denominator", "caveat", "stage_source", "source_split")
    for name, uz in out["uz"].items():
        for f in fields:
            if uz.get(f) is None:
                continue
            texts = {lang: str(out[lang][name][f]) for lang in ("uz", "ru", "en")}
            assert len(set(texts.values())) == 3, (name, f, texts)
            for lang, s in texts.items():
                assert not shout.findall(s), (name, f, lang, s)
