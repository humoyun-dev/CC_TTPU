"""Qabul sinovida (pilot 1-bosqich) topilgan nuqsonlar.

    docker compose run --rm api pytest -q tests/test_m30.py

Reja 1-bosqichi zanjirni "talaba -> ariza -> SARALASH -> rozilik ->
korxona -> natija" deb belgilaydi. Saralash bosqichi `scripts/pilot.py`
ga qo'shilgach, uning talaba yo'li bilan KESISHGAN joyida nuqson chiqdi.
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
from sqlalchemy import select, text  # noqa: E402

from _helpers import program_id, verified  # noqa: E402
from app.core import tokens  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.models.application import Application  # noqa: E402
from app.models.company import Company  # noqa: E402
from app.models.enums import (  # noqa: E402
    CandidacyStatus,
    EmploymentStatus,
    JobStatus,
    UserRole,
    Visibility,
)
from app.models.event import StatusEvent  # noqa: E402
from app.models.job import Job  # noqa: E402
from app.models.user import User  # noqa: E402
from app.schemas.student import StudentOnboarding  # noqa: E402
from app.services import job_service, student_service  # noqa: E402


@pytest.fixture(autouse=True)
async def _dispose():
    yield
    from app.core.database import engine

    await engine.dispose()
    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None


async def _world(tag: str, status: CandidacyStatus | None):
    """Ommaviy vakansiya + talaba (+ ixtiyoriy mavjud nomzodlik)."""
    async with AsyncSessionLocal() as db:
        officer = User(
            corporate_email=f"m30.o.{tag}@turin.uz", email_verified=True,
            role=UserRole.PLACEMENT_OFFICER,
        )
        su = User(corporate_email=f"m30.s.{tag}@turin.uz", email_verified=True)
        db.add_all([officer, su])
        await db.flush()
        st = await verified(db, await student_service.onboard(
            db, su,
            StudentOnboarding(
                student_id_number=f"M30{tag}", first_name="A", last_name="B",
                program_id=await program_id(db), current_gpa=3.6,
                graduation_year=2027, employment_status=EmploymentStatus.SEEKING,
            ),
        ))
        co = Company(name=f"M30 korxona {tag}", created_by=officer.id)
        db.add(co)
        await db.flush()
        job = Job(
            created_by=officer.id, company_id=co.id, company_name=co.name,
            title=f"M30 vakansiya {tag}", description="tavsif",
            target_program_id=await program_id(db),
            visibility=Visibility.PUBLIC, status=JobStatus.ACTIVE,
        )
        db.add(job)
        await db.flush()
        if status is not None:
            db.add(
                Application(
                    job_id=job.id, student_id=st.id, candidacy_status=status,
                    # AI saralashi qo'ygan baho — u YO'QOLMASLIGI kerak.
                    match_score=91.5, ai_reasoning="Python bo'yicha kuchli",
                    ai_shortlisted_at=datetime.now(UTC),
                    invited_at=(
                        None if status is CandidacyStatus.INTERNAL
                        else datetime.now(UTC)
                    ),
                )
            )
        await db.commit()
        return {"user_id": su.id, "student_id": st.id, "job_id": job.id}


async def _purge(tag: str) -> None:
    async with AsyncSessionLocal() as db:
        for q in (
            "DELETE FROM status_events WHERE entity_id IN (SELECT id FROM"
            " applications WHERE job_id IN (SELECT id FROM jobs WHERE title LIKE :p))",
            "DELETE FROM applications WHERE job_id IN (SELECT id FROM jobs"
            " WHERE title LIKE :p)",
            "DELETE FROM jobs WHERE title LIKE :p",
            "DELETE FROM companies WHERE name LIKE :p",
            "DELETE FROM employment_surveys WHERE student_id IN (SELECT id FROM"
            " students WHERE user_id IN (SELECT id FROM users WHERE"
            " corporate_email LIKE :u))",
            "DELETE FROM students WHERE user_id IN (SELECT id FROM users WHERE"
            " corporate_email LIKE :u)",
            "DELETE FROM notification_outbox WHERE recipient_user_id IN (SELECT id FROM users WHERE corporate_email LIKE :u)",
            "DELETE FROM users WHERE corporate_email LIKE :u",
        ):
            await db.execute(text(q), {"p": f"%{tag}", "u": f"%{tag}@turin.uz"})
        await db.commit()


@pytest.mark.asyncio
async def test_student_can_apply_to_a_job_they_were_internally_shortlisted_for() -> None:
    """AI saralagan talaba O'ZI ham ariza topshira oladi.

    QABUL SINOVIDA TOPILGAN: `apply` har qanday mavjud qatorni "siz
    allaqachon ariza topshirgansiz" deb 409 qilardi — `INTERNAL` ni ham.
    Ikki jihatdan noto'g'ri:

      1. YOLG'ON: talaba hech narsa topshirmagan, `INTERNAL` — xodimning
         ichki tayyorgarligi;
      2. OSHKORA: `INTERNAL` ning maqsadi — talaba BILMASLIGI (reja §3,
         §8), xabar esa aynan shuni aytib qo'yardi.

    Mavjud qator SAQLANADI: unda AI bahosi bor va yangi qator uni
    yo'qotardi.
    """
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag, CandidacyStatus.INTERNAL)
        async with AsyncSessionLocal() as db:
            user = await db.get(User, w["user_id"])
            student = await student_service.get_by_user(db, w["user_id"])
            app_row = await job_service.apply(db, user, student, w["job_id"])
            await db.commit()

            assert app_row.candidacy_status is CandidacyStatus.INVITED
            assert app_row.invited_at is not None, "talaba xabardor deb belgilanmadi"
            assert app_row.match_score == 91.5, "AI bahosi yo'qoldi"
            assert app_row.ai_reasoning, "AI sababi yo'qoldi"

        async with AsyncSessionLocal() as db:
            rows = list(
                (
                    await db.execute(
                        select(Application).where(Application.job_id == w["job_id"])
                    )
                ).scalars()
            )
            assert len(rows) == 1, "dublikat nomzodlik yaratildi"

            events = list(
                (
                    await db.execute(
                        select(StatusEvent).where(StatusEvent.entity_id == rows[0].id)
                    )
                ).scalars()
            )
            # Voronka hisoboti bosqichlarni `status_events` dan sanaydi
            # (joriy holatdan emas) — hodisasiz bu talaba "taklif qilingan"
            # kogortasiga umuman tushmasdi.
            assert any(
                e.new_status == CandidacyStatus.INVITED.value for e in events
            ), "INVITED hodisasi yozilmadi — voronkada ko'rinmaydi"
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_student_who_already_knows_still_gets_409() -> None:
    """Talaba XABARDOR bo'lgan nomzodlikda takroriy ariza — 409.

    `INVITED` da talabaga taklif yuborilgan, ya'ni "allaqachon ariza
    topshirgansiz" xabari TO'G'RI va hech narsani oshkor qilmaydi.
    """
    from fastapi import HTTPException

    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag, CandidacyStatus.INVITED)
        async with AsyncSessionLocal() as db:
            user = await db.get(User, w["user_id"])
            student = await student_service.get_by_user(db, w["user_id"])
            with pytest.raises(HTTPException) as e:
                await job_service.apply(db, user, student, w["job_id"])
            assert e.value.status_code == 409
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_first_application_still_creates_a_row() -> None:
    """Nomzodligi yo'q talaba uchun oqim o'zgarmagan."""
    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag, None)
        async with AsyncSessionLocal() as db:
            user = await db.get(User, w["user_id"])
            student = await student_service.get_by_user(db, w["user_id"])
            app_row = await job_service.apply(db, user, student, w["job_id"])
            await db.commit()
            assert app_row.candidacy_status is CandidacyStatus.INVITED
            assert app_row.invited_at is not None
    finally:
        await _purge(tag)


# ── Pilot ko'rsatkichlari: har raqam manbaga bog'langanmi ───────────────

@pytest.mark.asyncio
async def test_pilot_report_counts_are_traceable() -> None:
    """Uch o'lchov ham aniq yozuvlardan hisoblanadi.

    Reja qabul mezoni: "hisobotdagi HAR RAQAM boshlang'ich yozuvlarga
    bog'langan; NOMA'LUM natijalar alohida". Shuning uchun test bilib
    turib IKKI xil vakansiya yaratadi — saralangani va saralanmagani — va
    ikkinchisi o'rtachaga KIRMASLIGINI tekshiradi.
    """
    from app.services import report_service

    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag, None)
        async with AsyncSessionLocal() as db:
            job = await db.get(Job, w["job_id"])
            officer_id = job.created_by

            # (a) SARALANGAN vakansiya — kechikish o'lchanadi.
            db.add(
                Application(
                    job_id=job.id, student_id=w["student_id"],
                    candidacy_status=CandidacyStatus.SHARED,
                    ai_shortlisted_at=job.created_at + timedelta(hours=2),
                    shared_at=datetime.now(UTC),
                )
            )
            # (b) SARALANMAGAN vakansiya — "noma'lum" bo'lib sanaladi.
            db.add(
                Job(
                    created_by=officer_id, company_id=job.company_id,
                    company_name=job.company_name,
                    title=f"M30 saralanmagan {tag}", description="tavsif",
                    target_program_id=job.target_program_id,
                    visibility=Visibility.PUBLIC, status=JobStatus.ACTIVE,
                )
            )
            await db.commit()

        async with AsyncSessionLocal() as db:
            cand = (
                await db.execute(
                    select(Application).where(Application.job_id == w["job_id"])
                )
            ).scalar_one()
            # Korxona fikri: SHARED dan KEYINGI bosqich hodisasi.
            db.add(
                StatusEvent(
                    entity_type="application", entity_id=cand.id,
                    old_status=CandidacyStatus.SHARED.value,
                    new_status=CandidacyStatus.INTERVIEW.value, source="web",
                )
            )
            # `_reached(SHARED)` ham hodisaga qaraydi.
            db.add(
                StatusEvent(
                    entity_type="application", entity_id=cand.id,
                    old_status=CandidacyStatus.CONSENTED.value,
                    new_status=CandidacyStatus.SHARED.value, source="web",
                )
            )
            await db.commit()

        async with AsyncSessionLocal() as db:
            rep = await report_service.pilot_report(db)

        s = rep["saralash_vaqti"]
        assert s["o_lchangan"] >= 1
        assert s["noma_lum"] >= 1, "saralanmagan vakansiya alohida sanalmadi"
        assert s["mediana_soat"] is not None

        f = rep["korxona_fikri"]
        assert f["taqdim_etilgan"] >= 1
        assert f["bosqich_o_zgargan"] >= 1, "SHARED dan keyingi bosqich sanalmadi"

        c = rep["rozilik_yaxlitligi"]
        assert c["roziliksiz_ochilish"] == 0
        assert "consent_records" in c["manba"]
    finally:
        await _purge(tag)


@pytest.mark.asyncio
async def test_pilot_report_flags_a_download_without_consent() -> None:
    """Rozilik qoplamagan yuklab olish HISOBOTDA KO'RINADI.

    Bu o'lchovning butun maqsadi — "0" raqami HAQIQATAN tekshirilgan
    bo'lsin. Agar u har doim 0 qaytarsa, u hech narsa o'lchamaydi.
    """
    from app.models.company import EmployerAccessLink
    from app.models.enums import AccessAction, ListStatus
    from app.models.placement import CandidateList
    from app.services import report_service

    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag, None)
        async with AsyncSessionLocal() as db:
            job = await db.get(Job, w["job_id"])
            clist = CandidateList(
                company_id=job.company_id, job_id=job.id,
                title=f"M30 ro'yxat {tag}", status=ListStatus.SHARED,
                shared_at=datetime.now(UTC),
                owner_id=job.created_by, created_by=job.created_by,
            )
            db.add(clist)
            await db.flush()
            link = EmployerAccessLink(
                candidate_list_id=clist.id, token_hash="0" * 64,
                token_prefix="m30test", created_by=job.created_by,
                expires_at=datetime.now(UTC) + timedelta(days=7),
            )
            db.add(link)
            await db.flush()
            # Muvaffaqiyatli yuklab olish, lekin hech qanday rozilik bu
            # hujjatni QOPLAMAYDI. Qator ISHLAB CHIQARISH yo'li (`record`)
            # bilan yoziladi: ilgari test `outcome=None` bilan qo'lda yaratardi,
            # `record()` esa "ok" yozadi — test o'tardi, KPI esa doim 0 edi.
            from app.services import employer_link_service

            employer_link_service.record(
                db, link, AccessAction.DOWNLOAD,
                target_type="document", target_id=str(uuid.uuid4()),
            )
            await db.commit()

        async with AsyncSessionLocal() as db:
            rep = await report_service.pilot_report(db)
        assert rep["rozilik_yaxlitligi"]["roziliksiz_ochilish"] >= 1, (
            "roziliksiz ochilish aniqlanmadi — o'lchov hech narsa o'lchamayapti"
        )
    finally:
        async with AsyncSessionLocal() as db:
            for q in (
                "DELETE FROM employer_access_logs WHERE access_link_id IN"
                " (SELECT id FROM employer_access_links WHERE candidate_list_id IN"
                "  (SELECT id FROM candidate_lists WHERE title LIKE :p))",
                "DELETE FROM employer_access_links WHERE candidate_list_id IN"
                " (SELECT id FROM candidate_lists WHERE title LIKE :p)",
                "DELETE FROM candidate_lists WHERE title LIKE :p",
            ):
                await db.execute(text(q), {"p": f"%{tag}"})
            await db.commit()
        await _purge(tag)


# ── Koordinator ish joyi (reja 2-bosqich prototipi) ─────────────────────

@pytest.mark.asyncio
async def test_workbench_shows_todays_work_with_next_step() -> None:
    """Ish joyi bugungi ishni KO'RSATADI va har elementda keyingi qadam bor.

    Reja qabul mezoni: "koordinator bugungi ishlarini BITTA ekrandan
    boshqaradi; har nomzod va vakansiyaning KEYINGI QADAMI aniq".
    """
    from app.models.enums import RequestType
    from app.services import request_service, workbench_service

    tag = uuid.uuid4().hex[:8]
    try:
        w = await _world(tag, None)
        async with AsyncSessionLocal() as db:
            officer = (
                await db.execute(
                    select(User).where(User.corporate_email == f"m30.o.{tag}@turin.uz")
                )
            ).scalar_one()
            student = await student_service.get_by_user(db, w["user_id"])
            user = await db.get(User, w["user_id"])
            req = await request_service.submit(
                db, student,
                __import__("app.schemas.request", fromlist=["RequestSubmitIn"]).RequestSubmitIn(
                    type=RequestType.JOB, interests="CAD"
                ),
                actor=user, source="web",
            )
            req.assigned_to = officer.id
            # Muddati O'TGAN: ish joyi buni alohida belgilashi kerak.
            req.due_at = datetime.now(UTC) - timedelta(days=1)
            await db.commit()
            officer_id = officer.id

        async with AsyncSessionLocal() as db:
            wb = await workbench_service.workbench(db, officer_id)

        mine = wb["arizalarim"]
        assert mine["jami"] >= 1, "biriktirilgan ariza ko'rinmadi"
        assert mine["kechikkan"] >= 1, "muddati o'tgani belgilanmadi"
        first = mine["elementlar"][0]
        assert first["qadam"], "keyingi qadam yo'q"
        assert first["kechikkan"] is True
        # Muddati o'tgan ish panelning umumiy sonida ham bor.
        assert wb["kechikkan"] >= 1

        # Barcha bloklar mavjud — nol bo'lsa ham KO'RSATILADI (blok
        # yashirilsa koordinator uni tekshirdimmi yo'qmi bilmay qolardi).
        for blok in (
            "arizalarim", "egasiz_navbat", "kuzatuv", "hujjatlar",
            "korxona_javobi_kutilmoqda",
        ):
            assert blok in wb, f"{blok} bloki yo'q"
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(
                text(
                    "DELETE FROM status_events WHERE entity_id IN (SELECT id FROM"
                    " employment_requests WHERE student_id IN (SELECT id FROM students"
                    " WHERE user_id IN (SELECT id FROM users WHERE corporate_email LIKE :u)))"
                ),
                {"u": f"%{tag}@turin.uz"},
            )
            await db.execute(
                text(
                    "DELETE FROM employment_requests WHERE student_id IN (SELECT id"
                    " FROM students WHERE user_id IN (SELECT id FROM users WHERE"
                    " corporate_email LIKE :u))"
                ),
                {"u": f"%{tag}@turin.uz"},
            )
            await db.execute(
                text(
                    "DELETE FROM notification_outbox WHERE recipient_user_id IN"
                    " (SELECT id FROM users WHERE corporate_email LIKE :u)"
                ),
                {"u": f"%{tag}@turin.uz"},
            )
            await db.commit()
        await _purge(tag)


# ── Maxfiylik: omborda YETIM fayl qolmasin ──────────────────────────────

@pytest.mark.asyncio
async def test_orphan_sweep_finds_files_without_a_row(monkeypatch, capsys) -> None:
    """Omborda bor, DB'da YO'Q fayllar topiladi va quruq ishda saqlanadi.

    TEKSHIRUVDA TOPILGAN: DB'da 2 ta hujjat qatori bor edi, omborda esa
    22 ta fayl. Qator o'chganda (retention, talaba o'chirilishi) fayl
    MinIO'da QOLIB KETADI — ya'ni "ma'lumotlaringiz o'chirildi" deb
    aytilgan talabaning CV'si omborda turaverardi.
    """
    from app.core import storage
    from scripts import prune

    removed: list[str] = []
    # DB'dagi haqiqiy yo'llarga BITTA soxta yetim qo'shamiz.
    async with AsyncSessionLocal() as db:
        known = [
            storage.object_key(p)
            for p in (
                await db.execute(
                    __import__("sqlalchemy").select(
                        __import__(
                            "app.models.document", fromlist=["StudentDocument"]
                        ).StudentDocument.file_path
                    )
                )
            ).scalars()
        ]
    monkeypatch.setattr(storage, "iter_object_keys", lambda: [*known, "yetim/fayl.pdf"])
    monkeypatch.setattr(storage, "remove_document", lambda k: removed.append(k))
    # Fayl yoshi: hammasi eski (CI'da MinIO yo'q — haqiqiy ro'yxat o'qilmaydi).
    monkeypatch.setattr(storage, "young_object_keys", lambda age: set())

    await prune._orphan_objects(apply=False)
    out = capsys.readouterr().out
    assert "yetim 1" in out, out
    assert "QURUQ ISH" in out
    assert removed == [], "quruq ishda fayl o'chirildi"

    await prune._orphan_objects(apply=True)
    assert removed == ["yetim/fayl.pdf"], removed


@pytest.mark.asyncio
async def test_orphan_sweep_warns_when_a_file_is_missing(monkeypatch, capsys) -> None:
    """DB'da qator bor, omborda FAYL YO'Q — OGOHLANTIRISH, o'chirish emas.

    Bu teskari yo'nalish va u BOSHQA muammo: zaxiradan faqat DB tiklangan
    bo'lishi mumkin. Bunday holatda hech narsa o'chirilmasligi kerak.
    """
    from app.core import storage
    from scripts import prune

    removed: list[str] = []
    monkeypatch.setattr(storage, "iter_object_keys", lambda: [])
    monkeypatch.setattr(storage, "remove_document", lambda k: removed.append(k))

    await prune._orphan_objects(apply=True)
    out = capsys.readouterr().out
    async with AsyncSessionLocal() as db:
        n = (
            await db.execute(text("SELECT count(*) FROM student_documents"))
        ).scalar_one()
    if n:
        assert "FAYL YO'Q" in out, out
    assert removed == [], "fayl yo'qligida o'chirishga urinildi"


def test_storage_probe_fails_fast_outside_development(monkeypatch) -> None:
    """Ombor o'qilmasa staging/prod'da TEZ YIQILADI, dev'da ogohlantiradi.

    Obyektlar KMS kaliti bilan shifrlanadi. Kalit o'zgarsa bucket joyida
    turadi va yozish ishlaydi, lekin ESKI hujjatlarning hech biri
    o'qilmaydi. Busiz bu faqat korxona havoladan hujjat ochmoqchi
    bo'lganda bilinardi — eng yomon payt, eng tashqi yuzada.
    """
    import pytest as _pytest

    from app.core import storage

    def boom(*a, **kw):
        raise RuntimeError("kms:InvalidCiphertextException")

    monkeypatch.setattr(storage._client, "bucket_exists", lambda b: True)
    monkeypatch.setattr(storage._client, "list_objects", boom)

    monkeypatch.setattr(storage.settings, "ENVIRONMENT", "staging")
    with _pytest.raises(RuntimeError, match="ombor O'QILMADI"):
        storage.ensure_bucket()

    # Dev'da MinIO'siz ham ko'tarilish kerak (mavjud xatti-harakat).
    monkeypatch.setattr(storage.settings, "ENVIRONMENT", "development")
    storage.ensure_bucket()


# ── 2-bosqich: ommaviy amallar va muddat eslatmasi ──────────────────────

async def _request_for(tag: str, officer_id=None, due=None):
    """Yuborilgan ariza (ixtiyoriy mas'ul va muddat bilan)."""
    from app.models.enums import RequestType
    from app.schemas.request import RequestSubmitIn
    from app.services import request_service

    async with AsyncSessionLocal() as db:
        student = await student_service.get_by_user(
            db,
            (
                await db.execute(
                    select(User.id).where(User.corporate_email == f"m30.s.{tag}@turin.uz")
                )
            ).scalar_one(),
        )
        user = await db.get(User, student.user_id)
        req = await request_service.submit(
            db, student,
            RequestSubmitIn(type=RequestType.JOB, interests="CAD"),
            actor=user, source="web",
        )
        if officer_id is not None:
            req.assigned_to = officer_id
        if due is not None:
            req.due_at = due
        await db.commit()
        return req.id


@pytest.mark.asyncio
async def test_bulk_reports_each_item_separately() -> None:
    """Bitta yaroqsiz element butun partiyani BEKOR QILMAYDI.

    "20 tadan 19 tasi bajarildi, mana bu biri nega bo'lmadi" — bu javob
    "xato" dan ancha foydali. Koordinatorning ishi partiyalar bilan
    keladi va bitta yopilgan ariza qolganlarini to'xtatmasligi kerak.
    """
    from app.services import workbench_service

    tag = uuid.uuid4().hex[:8]
    try:
        await _world(tag, None)
        officer = None
        async with AsyncSessionLocal() as db:
            officer = (
                await db.execute(
                    select(User).where(User.corporate_email == f"m30.o.{tag}@turin.uz")
                )
            ).scalar_one()
            officer_id = officer.id

        rid = await _request_for(tag)
        yoq = uuid.uuid4()

        async with AsyncSessionLocal() as db:
            officer = await db.get(User, officer_id)
            res = await workbench_service.bulk_requests(
                db, officer=officer, ids=[rid, yoq], action="claim"
            )
            await db.commit()

        assert res["bajarildi"] == [str(rid)]
        assert len(res["bajarilmadi"]) == 1
        assert res["bajarilmadi"][0]["sabab"] == "NOT_FOUND"

        async with AsyncSessionLocal() as db:
            from app.models.placement import EmploymentRequest

            req = await db.get(EmploymentRequest, rid)
            assert req.assigned_to == officer_id, "o'ziga olinmadi"
    finally:
        await _purge_requests_of(tag)
        await _purge(tag)


@pytest.mark.asyncio
async def test_changing_due_date_restores_the_reminder_right() -> None:
    """Muddat O'ZGARSA eslatma huquqi TIKLANADI.

    Busiz: muddati o'tib eslatma olgan ariza keyinga surilsa, YANGI
    muddat bo'yicha hech qachon eslatma kelmasdi — eski `reminded_at`
    joyida qolardi va qator worker so'rovidan butunlay tushib ketardi.
    """
    from app.models.placement import EmploymentRequest
    from app.services import workbench_service

    tag = uuid.uuid4().hex[:8]
    try:
        await _world(tag, None)
        async with AsyncSessionLocal() as db:
            officer = (
                await db.execute(
                    select(User).where(User.corporate_email == f"m30.o.{tag}@turin.uz")
                )
            ).scalar_one()
            officer_id = officer.id

        rid = await _request_for(tag, officer_id, datetime.now(UTC) - timedelta(days=2))
        async with AsyncSessionLocal() as db:
            req = await db.get(EmploymentRequest, rid)
            req.reminded_at = datetime.now(UTC)   # eslatma allaqachon ketgan
            await db.commit()

        async with AsyncSessionLocal() as db:
            officer = await db.get(User, officer_id)
            await workbench_service.bulk_requests(
                db, officer=officer, ids=[rid], action="due",
                due_at=datetime.now(UTC) + timedelta(days=3),
            )
            await db.commit()

        async with AsyncSessionLocal() as db:
            req = await db.get(EmploymentRequest, rid)
            assert req.reminded_at is None, "eslatma huquqi tiklanmadi"
    finally:
        await _purge_requests_of(tag)
        await _purge(tag)


@pytest.mark.asyncio
async def test_overdue_request_reminds_the_assignee_once() -> None:
    """Muddati o'tgan ariza mas'ul xodimga eslatma yuboradi — BIR MARTA.

    Muddat qo'yish mumkin edi, lekin muddat o'tganda HECH NARSA
    bo'lmasdi: kechikkan ariza faqat navbatda ko'rinardi. Takroriy
    eslatma ataylab yo'q — "har tikda yana bir xabar" holatida xodim
    ularni o'qishni to'xtatadi.
    """
    from app.workers import followup_tasks

    tag = uuid.uuid4().hex[:8]
    try:
        await _world(tag, None)
        async with AsyncSessionLocal() as db:
            officer = (
                await db.execute(
                    select(User).where(User.corporate_email == f"m30.o.{tag}@turin.uz")
                )
            ).scalar_one()
            officer_id = officer.id

        await _request_for(tag, officer_id, datetime.now(UTC) - timedelta(days=1))

        first = await followup_tasks._remind_overdue_requests(datetime.now(UTC))
        assert first["request_reminders"] >= 1, "eslatma yuborilmadi"

        second = await followup_tasks._remind_overdue_requests(datetime.now(UTC))
        assert second["request_reminders"] == 0, "eslatma TAKRORLANDI"

        async with AsyncSessionLocal() as db:
            n = (
                await db.execute(
                    text(
                        "SELECT count(*) FROM notification_outbox"
                        " WHERE recipient_user_id = :u"
                        "   AND template_key = 'notify.request_overdue'"
                    ),
                    {"u": str(officer_id)},
                )
            ).scalar_one()
            assert n == 1, f"navbatda {n} ta xabar"
    finally:
        await _purge_requests_of(tag)
        await _purge(tag)


async def _purge_requests_of(tag: str) -> None:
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
