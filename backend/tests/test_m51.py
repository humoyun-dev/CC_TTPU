"""Konveyer Vakansiyalar ro'yxatiga qo'shildi (2026-10-05).

    docker compose exec -T api python -m pytest -q tests/test_m51.py

Alohida "Vakansiya konveyeri" sahifasi har vakansiyani yetti ustunli karta
qilib chizardi — ko'pi nol, ish talab qilgani ajralmasdi. Endi bosqich
sonlari vakansiya qatorining o'zida (`stage_counts`), alohida endpoint yo'q.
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
from datetime import UTC, datetime, timedelta  # noqa: E402

from sqlalchemy import select  # noqa: E402

from app.core.database import AsyncSessionLocal  # noqa: E402
from app.models.application import Application, EmployerFeedback, Interview  # noqa: E402
from tests import test_m16 as m16  # noqa: E402


@pytest.fixture(autouse=True)
async def _dispose():
    yield
    from app.core import tokens
    from app.core.database import engine

    await engine.dispose()
    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None


@pytest.mark.asyncio
async def test_job_list_carries_stage_counts_and_pipeline_is_gone() -> None:
    tag = uuid.uuid4().hex[:8]
    try:
        w = await m16._world(tag)
        async with m16._client() as c:
            r = await c.get("/admin/jobs", headers=w.headers, params={"company_id": str(w.company_id)})
            assert r.status_code == 200, r.text
            row = next(j for j in r.json() if j["id"] == str(w.job_id))
            # Faqat SHU vakansiyaning nomzodliklari; nol bosqichlar yuborilmaydi.
            assert row["stage_counts"] == {"SHARED": 1}, row

            gone = await c.get("/admin/pipeline", headers=w.headers)
            assert gone.status_code == 404, gone.text
    finally:
        await m16._purge(tag)


@pytest.mark.asyncio
async def test_job_attention_matches_badge() -> None:
    """Yon ustundagi "Vakansiyalar" soni sahifada ko'rinadigan ishning AYNAN
    yig'indisi: ilgari belgi "mening" korxona fikri + suhbatlarimni sanardi,
    sahifa esa boshqa bosqichlarni belgilardi — "4" deydi, ish ko'rinmaydi."""
    tag = uuid.uuid4().hex[:8]
    try:
        w = await m16._world(tag)
        async with m16._client() as c:
            before = (await c.get("/admin/jobs/attention", headers=w.headers)).json()
            async with AsyncSessionLocal() as db:
                app_id = (await db.execute(
                    select(Application.id).where(Application.job_id == w.job_id)
                )).scalar_one()
                db.add(EmployerFeedback(application_id=app_id, decision="INTERESTED"))
                db.add(Interview(
                    application_id=app_id, format="ONLINE",
                    scheduled_at=datetime.now(UTC) - timedelta(days=2),
                ))
                await db.commit()
            after = (await c.get("/admin/jobs/attention", headers=w.headers)).json()
            rows = (await c.get("/admin/jobs", headers=w.headers,
                                params={"company_id": str(w.company_id)})).json()
        row = next(j for j in rows if j["id"] == str(w.job_id))
        assert row["feedback_new"] == 1 and row["interviews_overdue"] == 1, row
        # Ko'rilmagan fikr + natijasi yozilmagan o'tgan suhbat = +2; kechikkan +1.
        assert after["jami"] - before["jami"] == 2, (before, after)
        assert after["kechikkan"] - before["kechikkan"] == 1, (before, after)
    finally:
        async with AsyncSessionLocal() as db:
            from sqlalchemy import text

            for t in ("employer_feedback", "interviews"):
                await db.execute(text(
                    f"DELETE FROM {t} WHERE application_id IN"
                    " (SELECT id FROM applications WHERE job_id IN (SELECT id FROM jobs WHERE title LIKE :p))"
                ), {"p": f"%{tag}%"})
            await db.commit()
        await m16._purge(tag)


@pytest.mark.asyncio
async def test_list_member_shows_awaiting_employer_like_badge() -> None:
    """"Nomzod ro'yxatlari" soni (7+ kun korxona javobsiz) ro'yxat sahifasida
    o'sha a'zoda belgi bilan ko'rinadi — ilgari son bor edi, belgi yo'q."""
    tag = uuid.uuid4().hex[:8]
    try:
        w = await m16._world(tag)
        async with AsyncSessionLocal() as db:
            cand = (await db.execute(
                select(Application).where(Application.job_id == w.job_id)
            )).scalar_one()
            cand.shared_at = datetime.now(UTC) - timedelta(days=10)
            await db.commit()
        async with m16._client() as c:
            r = await c.get("/lists", headers=w.headers, params={"company_id": str(w.company_id)})
        assert r.status_code == 200, r.text
        member = next(m for lst in r.json() for m in lst["members"] if m["candidacy_id"] == str(cand.id))
        assert member["awaiting_employer"] is True, member
    finally:
        await m16._purge(tag)
