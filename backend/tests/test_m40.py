"""Bandlik analitikasi va pilot bahosi (reja 6-bosqich, migratsiya 0021).

    docker compose run --rm api pytest -q tests/test_m40.py

Qabul mezoni: "hisobotdagi har raqam boshlang'ich yozuvlarga bog'langan;
noma'lum natijalar alohida; pilot boshlanishi bilan taqqoslash mavjud".

Hisobotlar GLOBAL agregat — testlar mutlaq sonni emas, o'z ma'lumotidan
oldin va keyingi FARQNI tekshiradi (bazadagi boshqa yozuvlarga bog'liq emas).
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

from sqlalchemy import select, text  # noqa: E402

from app.core.database import AsyncSessionLocal  # noqa: E402
from app.core.security import create_access_token  # noqa: E402
from app.models.application import (  # noqa: E402
    Application,
    AssessmentOverride,
    EmployerFeedback,
    Interview,
)
from app.models.catalog import CatalogItem  # noqa: E402
from app.models.enums import CatalogItemType, UserRole  # noqa: E402
from app.models.event import StatusEvent  # noqa: E402
from app.models.user import User  # noqa: E402
from app.services import pilot_service, report_service, workbench_service  # noqa: E402
from tests.test_m16 import _client, _dispose, _purge, _world  # noqa: E402, F401


def _metrics(median, feedback, unconsented, shared=10, interview=5, offered=2):
    return {
        "saralash_vaqti": {"mediana_soat": median},
        "korxona_fikri": {"foiz": feedback},
        "rozilik_yaxlitligi": {"roziliksiz_ochilish": unconsented},
        "voronka": {"stages": [
            {"stage": "SHARED", "count": shared}, {"stage": "INTERVIEW", "count": interview},
            {"stage": "OFFERED", "count": offered},
        ]},
    }


def test_targets_are_evaluated_and_missing_data_stays_unknown() -> None:
    res = {r["key"]: r for r in pilot_service.evaluate(
        _metrics(10.0, 50.0, 0), _metrics(6.0, 85.0, 0))}
    assert res["saralash_vaqti"]["delta_pct"] == -40.0
    assert res["saralash_vaqti"]["status"] == "MET"
    assert res["korxona_fikri"]["status"] == "MET"
    assert res["roziliksiz_ochilish"]["status"] == "MET"
    assert res["kritik_xatolar"]["status"] == "MANUAL"      # tizim buni o'lchamaydi
    assert res["suhbatga_otish"]["current"] == 50.0 and res["suhbatga_otish"]["status"] == "MEASURED"

    worse = {r["key"]: r for r in pilot_service.evaluate(
        _metrics(10.0, 50.0, 0), _metrics(9.0, 60.0, 1))}
    assert worse["saralash_vaqti"]["status"] == "NOT_MET"   # -10% yetmaydi
    assert worse["korxona_fikri"]["status"] == "NOT_MET"
    assert worse["roziliksiz_ochilish"]["status"] == "NOT_MET"

    # Boshlang'ich yoki joriy qiymat yo'q — "yetdi/yetmadi" deb TAXMIN QILINMAYDI.
    unknown = {r["key"]: r for r in pilot_service.evaluate(
        _metrics(None, None, 0), _metrics(5.0, None, 0))}
    assert unknown["saralash_vaqti"]["status"] == "UNKNOWN"
    assert unknown["korxona_fikri"]["status"] == "UNKNOWN"


async def test_employer_feedback_counts_and_unanswered_are_linked_to_records() -> None:
    tag = uuid.uuid4().hex[:8]
    w = await _world(tag)
    try:
        async with AsyncSessionLocal() as db:
            app = (await db.execute(
                select(Application).where(Application.job_id == w.job_id))).scalar_one()
            # SHARED hodisasi — voronka va fikr o'lchovi shunga tayanadi.
            db.add(StatusEvent(entity_type="application", entity_id=app.id,
                               old_status="CONSENTED", new_status="SHARED", source="web"))
            await db.commit()
        async with AsyncSessionLocal() as db:
            before = (await report_service.pilot_report(db))["korxona_fikri"]
        async with _client() as c:
            rec = (await c.get("/admin/reports/pilot/records?metric=fikr_yo_q",
                               headers=w.headers)).json()
            assert str(app.id) in {r["id"] for r in rec["rows"]}, "fikrsiz nomzod yozuvga bog'lanmadi"
            assert "Sevinch" not in str(rec), "drill-down'da PII chiqdi"

        async with AsyncSessionLocal() as db:
            db.add(EmployerFeedback(application_id=app.id, decision="INTERVIEW"))
            await db.commit()
        async with AsyncSessionLocal() as db:
            after = (await report_service.pilot_report(db))["korxona_fikri"]
            wb2 = await workbench_service.workbench(db, w.officer_id)
        assert after["havola_fikri"] == before["havola_fikri"] + 1
        assert after["fikr_bor"] == before["fikr_bor"] + 1
        assert after["fikr_yo_q"] == before["fikr_yo_q"] - 1
        # Ish joyi bilan BIR XIL ta'rif: fikr kelgan nomzod "javob kutilmoqda" da emas.
        ids = lambda wbx: {e["id"] for e in wbx["korxona_javobi_kutilmoqda"]["elementlar"]}  # noqa: E731
        assert str(app.id) not in ids(wb2)
    finally:
        await _purge(tag)


async def test_shortlisting_stats_verdicts_reasons_and_interviews() -> None:
    tag = uuid.uuid4().hex[:8]
    w = await _world(tag)
    try:
        async with AsyncSessionLocal() as db:
            before = await report_service.shortlisting_report(db)
            app = (await db.execute(
                select(Application).where(Application.job_id == w.job_id))).scalar_one()
            app.ai_shortlisted_at = datetime.now(UTC)
            app.outcome_reason_code = "SKILLS_GAP"
            app.outcome_recorded_at = datetime.now(UTC)
            db.add_all([
                # Alohida so'rovlar kabi — vaqt aniq (bitta tranzaksiyada `now()` bir xil).
                AssessmentOverride(application_id=app.id, key="verdict", status="NEEDS_INFO",
                                   note="avval", created_by=w.officer_id,
                                   created_at=datetime.now(UTC) - timedelta(minutes=5)),
                AssessmentOverride(application_id=app.id, key="verdict", status="SUITABLE",
                                   note="keyin", created_by=w.officer_id,
                                   created_at=datetime.now(UTC)),
                Interview(application_id=app.id, scheduled_at=datetime.now(UTC), format="ONLINE",
                          status="NO_SHOW"),
                EmployerFeedback(application_id=app.id, decision="REJECTED",
                                 reason_code="EXPERIENCE"),
            ])
            await db.commit()
        async with AsyncSessionLocal() as db:
            after = await report_service.shortlisting_report(db)
        assert after["saralangan"] == before["saralangan"] + 1
        # Faqat OXIRGI xulosa sanaladi.
        assert after["xodim_xulosasi"]["SUITABLE"] == before["xodim_xulosasi"]["SUITABLE"] + 1
        assert after["xodim_xulosasi"]["NEEDS_INFO"] == before["xodim_xulosasi"]["NEEDS_INFO"]
        count = lambda rep, key, code: next(  # noqa: E731
            (r["count"] for r in rep[key] if r["reason"] == code), 0)
        assert count(after, "rad_sabablari", "SKILLS_GAP") == count(before, "rad_sabablari", "SKILLS_GAP") + 1
        assert (count(after, "korxona_rad_sabablari", "EXPERIENCE")
                == count(before, "korxona_rad_sabablari", "EXPERIENCE") + 1)
        assert after["suhbatlar"]["NO_SHOW"] == before["suhbatlar"]["NO_SHOW"] + 1

        async with _client() as c:
            r = await c.get("/admin/reports/shortlisting.csv", headers=w.headers)
            assert r.status_code == 200 and r.content.startswith(b"\xef\xbb\xbf")
    finally:
        await _purge(tag)


async def test_snapshot_compare_and_permissions() -> None:
    tag = uuid.uuid4().hex[:8]
    await _world(tag)   # taqqoslanadigan ma'lumot (taqdim etilgan nomzod)
    try:
        async with AsyncSessionLocal() as db:
            head = User(corporate_email=f"m16.h.{tag}@turin.uz", email_verified=True,
                        role=UserRole.DEPARTMENT_HEAD)
            student = User(corporate_email=f"m16.x.{tag}@turin.uz", email_verified=True)
            db.add_all([head, student])
            await db.commit()
        hh = {"Authorization": f"Bearer {create_access_token(str(head.id), head.role.value)}"}
        sh = {"Authorization": f"Bearer {create_access_token(str(student.id), 'STUDENT')}"}
        async with _client() as c:
            r = await c.post("/admin/reports/pilot/snapshots", headers=hh,
                             json={"label": f"Pilot boshlanishi {tag}", "note": "boshlang'ich"})
            assert r.status_code == 201, r.text
            snap = r.json()
            assert snap["metrics"]["saralash_vaqti"]["manba"]     # har raqam manbasi bilan
            listed = (await c.get("/admin/reports/pilot/snapshots", headers=hh)).json()
            assert snap["id"] in {s["id"] for s in listed}

            cmp_ = await c.get(f"/admin/reports/pilot/compare?snapshot_id={snap['id']}", headers=hh)
            assert cmp_.status_code == 200, cmp_.text
            keys = {m["key"] for m in cmp_.json()["maqsadlar"]}
            assert {"saralash_vaqti", "korxona_fikri", "roziliksiz_ochilish",
                    "kritik_xatolar"} <= keys

            assert (await c.get("/admin/reports/pilot/records?metric=boshqa",
                                headers=hh)).status_code == 422
            assert (await c.get("/admin/reports/pilot/snapshots",
                                headers=sh)).status_code == 403, "talaba hisobotni ko'rdi"
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(text("DELETE FROM report_snapshots WHERE label LIKE :l"),
                             {"l": f"% {tag}"})
            await db.execute(text("DELETE FROM audit_log WHERE actor_email LIKE :u"),
                             {"u": f"m16.%.{tag}@turin.uz"})
            await db.commit()
        await _purge(tag)


async def test_faculty_groups_programmes_by_parent_catalog_item() -> None:
    """Fakultet — yo'nalishning ota yozuvi; ota yo'q yo'nalish o'zi guruh."""
    tag = uuid.uuid4().hex[:8]
    w = await _world(tag)
    try:
        async with AsyncSessionLocal() as db:
            faculty = CatalogItem(type=CatalogItemType.PROGRAM, code=f"FAC_{tag.upper()}",
                                  name_uz=f"M40 fakultet {tag}")
            db.add(faculty)
            await db.flush()
            programme = CatalogItem(type=CatalogItemType.PROGRAM, code=f"PRG_{tag.upper()}",
                                    name_uz=f"M40 yo'nalish {tag}", parent_id=faculty.id)
            db.add(programme)
            await db.flush()
            await db.execute(text("UPDATE students SET program_id = :p WHERE id = :s"),
                             {"p": str(programme.id), "s": str(w.student_id)})
            await db.commit()
        async with _client() as c:
            rep = (await c.get("/admin/reports/students?group_by=faculty",
                               headers=w.headers)).json()
        assert rep["group_by"] == "faculty"
        row = next(r for r in rep["rows"] if r["label"] == f"M40 fakultet {tag}")
        assert row["students"] == 1
    finally:
        async with AsyncSessionLocal() as db:
            await _purge(tag)
            await db.execute(text("DELETE FROM catalog_items WHERE code IN (:a, :b)"),
                             {"a": f"PRG_{tag.upper()}", "b": f"FAC_{tag.upper()}"})
            await db.commit()
