"""Tashkilot hisobotlari (0025): umumiy hisobot va faoliyat jurnali.

    docker compose exec -T api python -m pytest -q tests/test_m49.py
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

import httpx  # noqa: E402
import pytest  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.core.database import AsyncSessionLocal  # noqa: E402
from app.core.security import create_access_token  # noqa: E402
from app.models.approval import Approval  # noqa: E402
from app.models.enums import ApprovalKind, ApprovalStatus, UserRole  # noqa: E402
from app.models.user import User  # noqa: E402


@pytest.fixture(autouse=True)
async def _dispose():
    yield
    from app.core import tokens
    from app.core.database import engine

    await engine.dispose()
    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None


def _client() -> httpx.AsyncClient:
    from main import app

    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1")


@pytest.mark.asyncio
async def test_summary_report_counts_approvals_and_reads_in_request_language() -> None:
    """Umumiy hisobot: rahbar tasdig'i qatorlari haqiqiy jadvaldan; yorliqlar
    so'rov tilida (kalit emas); CSV xuddi shu sonlarni beradi."""
    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            officer = User(
                corporate_email=f"m49.o.{tag}@turin.uz", email_verified=True,
                role=UserRole.PLACEMENT_OFFICER, username=f"m49o{tag}",
            )
            head = User(
                corporate_email=f"m49.h.{tag}@turin.uz", email_verified=True,
                role=UserRole.DEPARTMENT_HEAD, username=f"m49h{tag}",
            )
            db.add_all([officer, head])
            await db.flush()
            now = datetime.now(UTC)
            db.add_all([
                Approval(
                    kind=ApprovalKind.REQUEST_CLOSURE.value, target_type="employment_request",
                    target_id=uuid.uuid4(), requested_by=officer.id,
                    payload={"closure_reason": "Talaba ishga joylashdi"},
                ),
                Approval(
                    kind=ApprovalKind.LIST_SHARE.value, target_type="candidate_list",
                    target_id=uuid.uuid4(), requested_by=officer.id,
                    status=ApprovalStatus.APPROVED.value, decided_by=head.id,
                    # `now + 3 soat` edi: Toshkentda 21:00 dan keyin ertangi kunga o'tib,
                    # "bugun" hisobotidan tushib qolardi (test kechqurun yiqilardi).
                    decided_at=now,
                ),
            ])
            await db.commit()
            headers = {"Authorization": "Bearer " + create_access_token(str(head.id), head.role.value)}

        # Hisobot kuni — Toshkent kuni (qaror IN), UTC emas.
        from app.core.academic import TZ

        today = datetime.now(TZ).date().isoformat()
        async with _client() as c:
            uz = (await c.get("/admin/reports/summary", headers=headers,
                              params={"date_from": today, "date_to": today})).json()
            ru = (await c.get("/admin/reports/summary", headers={**headers, "Accept-Language": "ru"},
                              params={"date_from": today, "date_to": today})).json()
            csv = await c.get("/admin/reports/summary.csv", headers=headers,
                              params={"date_from": today, "date_to": today})

        rows = {r["key"]: r for r in uz["rows"]}
        assert rows["approvals.requested"]["value"] >= 2
        assert rows["approvals.approved"]["value"] >= 1
        assert rows["approvals.pending_now"]["value"] >= 1
        # Yorliq tarjima — kalit ko'rinmaydi; rus tilida boshqa matn.
        assert not rows["approvals.requested"]["label"].startswith("summary.")
        ru_rows = {r["key"]: r for r in ru["rows"]}
        assert ru_rows["approvals.requested"]["label"] != rows["approvals.requested"]["label"]
        assert csv.status_code == 200
        assert rows["approvals.requested"]["label"] in csv.content.decode("utf-8-sig")
    finally:
        async with AsyncSessionLocal() as db:
            u = f"%.{tag}@turin.uz"
            await db.execute(text(
                "DELETE FROM approvals WHERE requested_by IN (SELECT id FROM users WHERE corporate_email LIKE :u)"
            ), {"u": u})
            await db.execute(text(
                "DELETE FROM audit_log WHERE actor_id IN (SELECT id FROM users WHERE corporate_email LIKE :u)"
            ), {"u": u})
            await db.execute(text("DELETE FROM users WHERE corporate_email LIKE :u"), {"u": u})
            await db.commit()


@pytest.mark.asyncio
async def test_activity_log_filters_by_category_actor_and_day() -> None:
    """Faoliyat jurnali: toifa (prefiks), xodim va Toshkent kuni bo'yicha
    filtr; amal nomi so'rov tilida, xodim ismi pochtasiz ham ko'rinadi."""
    from app.core import audit
    from app.core.academic import TZ

    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            head = User(
                corporate_email=f"m49.a.{tag}@turin.uz", email_verified=True,
                role=UserRole.DEPARTMENT_HEAD, username=f"m49a{tag}",
            )
            actor = User(
                username=f"m49x{tag}", full_name="Nodira Karimova",
                email_verified=True, role=UserRole.PLACEMENT_OFFICER,
            )
            db.add_all([head, actor])
            await db.flush()
            audit.record(db, action="staff.update", actor=actor, target_type="user", target_id=head.id)
            audit.record(db, action="request.claim", actor=actor, target_type="employment_request")
            await db.commit()
            headers = {"Authorization": "Bearer " + create_access_token(str(head.id), head.role.value)}
            actor_id = str(actor.id)

        today = datetime.now(TZ).date().isoformat()
        async with _client() as c:
            r = await c.get("/admin/audit", headers=headers, params={
                "prefix": "staff.,approval.", "actor_id": actor_id,
                "date_from": today, "date_to": today,
            })
            old = await c.get("/admin/audit", headers=headers, params={
                "actor_id": actor_id, "date_to": "2020-01-01",
            })
        assert r.status_code == 200, r.text
        rows = r.json()
        assert [x["action"] for x in rows] == ["staff.update"], rows
        assert rows[0]["actor_name"] == "Nodira Karimova"
        assert rows[0]["action_label"] and rows[0]["action_label"] != "staff.update"
        assert old.json() == []
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(text(
                "DELETE FROM audit_log WHERE actor_id IN (SELECT id FROM users WHERE username LIKE :u)"
            ), {"u": f"m49_{tag}"})
            await db.execute(text("DELETE FROM users WHERE username LIKE :u"), {"u": f"m49_{tag}"})
            await db.commit()
