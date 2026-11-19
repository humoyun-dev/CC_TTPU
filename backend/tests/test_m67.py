"""M67 — yon ustun bo'limlari: bandlik / alumni / amaliyot (ro'yxat ko'rinishlari).

    docker compose exec -T api python -m pytest -q tests/test_m67.py

Bo'lim — ro'yxatning FILTRLANGAN ko'rinishi, yangi ma'lumot emas:
  - Bandlik > Talabalar: bitirmaganlar (`graduated=false`); Alumni: bitirganlar (`graduated=true`);
  - Bandlik > Arizalar: JOB + TRAINEESHIP; Amaliyot > Arizalar: INTERNSHIP (`types=`).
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
sys.path.insert(0, str(Path(__file__).resolve().parent))

from sqlalchemy import select  # noqa: E402

from app.core import academic  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.models.enums import RequestStatus, RequestType, UserRole  # noqa: E402
from app.models.placement import EmploymentRequest  # noqa: E402
from app.models.student import Student  # noqa: E402
from test_m41 import _ids, _profile, _purge  # noqa: E402
from test_m63 import _cleanup, _client, _dispose, _staff  # noqa: E402,F401


async def _student(sid: str) -> Student:
    async with AsyncSessionLocal() as db:
        return (await db.execute(select(Student).where(Student.student_id_number == sid))).scalar_one()


async def test_graduated_filter_splits_students_between_employment_and_alumni() -> None:
    tag = uuid.uuid4().hex[:8]
    (tg_a, sid_a), (tg_b, sid_b) = _ids(), _ids()
    try:
        officer = await _staff(UserRole.PLACEMENT_OFFICER, tag)
        async with _client() as c:
            await _profile(c, tg_a, sid_a, course="2")
            await _profile(c, tg_b, sid_b, course="4")
            # Ro'yxatdan o'tishda kurs 1-4; bitirgan (5) — keyingi o'quv yilida bo'ladi, shuning uchun
            # cohort'ni to'g'ridan-to'g'ri o'zgartiramiz (kurs cohort'dan HISOBLANADI).
            async with AsyncSessionLocal() as db:
                (await db.get(Student, (await _student(sid_b)).id)).cohort_year = academic.cohort_from_course(5)
                await db.commit()
            ids = lambda r: {x["student_id_number"] for x in r.json()}  # noqa: E731
            active = await c.get("/admin/students", headers=officer, params={"graduated": "false", "limit": 200})
            alumni = await c.get("/admin/students", headers=officer, params={"graduated": "true", "limit": 200})
            everyone = await c.get("/admin/students", headers=officer, params={"limit": 200})
        assert active.status_code == alumni.status_code == 200, (active.text, alumni.text)
        assert sid_a in ids(active) and sid_b not in ids(active), "bandlik: bitirmaganlar, bitirgan YO'Q"
        assert sid_b in ids(alumni) and sid_a not in ids(alumni), "alumni: faqat bitirganlar"
        assert {sid_a, sid_b} <= ids(everyone), "filtrsiz — ikkalasi ham"
    finally:
        await _purge(tg_a)
        await _purge(tg_b)
        await _cleanup(tag)


async def test_requests_types_filter_splits_employment_and_practice() -> None:
    tag, (tg, sid) = uuid.uuid4().hex[:8], _ids()
    try:
        officer = await _staff(UserRole.PLACEMENT_OFFICER, tag)
        async with _client() as c:
            await _profile(c, tg, sid, course="2")
            st = await _student(sid)
            async with AsyncSessionLocal() as db:
                db.add_all([
                    EmploymentRequest(student_id=st.id, type=t, status=RequestStatus.SUBMITTED,
                                      submitted_at=datetime.now(UTC))
                    for t in (RequestType.JOB, RequestType.TRAINEESHIP, RequestType.INTERNSHIP)
                ])
                await db.commit()
            kinds = lambda r: sorted(x["type"] for x in r.json())  # noqa: E731
            employment = await c.get("/admin/requests", headers=officer,
                                     params={"q": sid, "types": ["JOB", "TRAINEESHIP"]})
            practice = await c.get("/admin/requests", headers=officer, params={"q": sid, "types": ["INTERNSHIP"]})
            both = await c.get("/admin/requests", headers=officer, params={"q": sid})
            # `type` (bitta tur) bilan birga ishlaydi: kesishma.
            crossed = await c.get("/admin/requests", headers=officer,
                                  params={"q": sid, "types": ["JOB", "TRAINEESHIP"], "type": "INTERNSHIP"})
            xlsx = await c.get("/admin/requests/export.xlsx", headers=officer,
                               params={"q": sid, "types": ["INTERNSHIP"]})
        assert kinds(employment) == ["JOB", "TRAINEESHIP"], "bandlik arizalari: amaliyotsiz"
        assert kinds(practice) == ["INTERNSHIP"], "amaliyot arizalari: faqat INTERNSHIP"
        assert kinds(both) == ["INTERNSHIP", "JOB", "TRAINEESHIP"], "filtrsiz — uchala tur"
        assert crossed.json() == [], "bo'lim va tur filtri kesishadi"
        assert xlsx.status_code == 200, xlsx.text
    finally:
        await _purge(tg)
        await _cleanup(tag)
