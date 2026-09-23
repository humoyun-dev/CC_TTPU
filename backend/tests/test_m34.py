"""Korxonalar bilan aloqa tarixi (reja 2-bosqich, migratsiya 0018).

    docker compose run --rm api pytest -q tests/test_m34.py

Qabul mezoni: "keyingi qadam aniq". Korxona bilan kelishilgan qadam
muddati kelganda mas'ul xodimning ish joyida chiqadi va bajarilgach
yo'qoladi.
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

from app.core import tokens  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.core.security import create_access_token  # noqa: E402
from app.models.company import Company, CompanyContact  # noqa: E402
from app.models.enums import UserRole  # noqa: E402
from app.models.user import User  # noqa: E402
from app.services import workbench_service  # noqa: E402

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
async def _dispose():
    yield
    from app.core.database import engine

    await engine.dispose()
    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None


def _headers(user: User) -> dict:
    return {"Authorization": f"Bearer {create_access_token(str(user.id), user.role.value)}"}


def _client() -> httpx.AsyncClient:
    from main import app

    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1")


async def _world(tag: str) -> dict:
    """Ikki xodim (biri mas'ul), rahbar, ikki korxona va begona kontakt."""
    async with AsyncSessionLocal() as db:
        owner = User(corporate_email=f"m34.o.{tag}@turin.uz", email_verified=True,
                     role=UserRole.PLACEMENT_OFFICER)
        other = User(corporate_email=f"m34.x.{tag}@turin.uz", email_verified=True,
                     role=UserRole.PLACEMENT_OFFICER)
        head = User(corporate_email=f"m34.h.{tag}@turin.uz", email_verified=True,
                    role=UserRole.DEPARTMENT_HEAD)
        db.add_all([owner, other, head])
        await db.flush()
        co = Company(name=f"M34 korxona {tag}", created_by=owner.id, owner_id=owner.id)
        foreign = Company(name=f"M34 begona {tag}", created_by=owner.id)
        db.add_all([co, foreign])
        await db.flush()
        contact = CompanyContact(company_id=co.id, full_name="HR Aliyev")
        foreign_contact = CompanyContact(company_id=foreign.id, full_name="Begona")
        db.add_all([contact, foreign_contact])
        await db.commit()
        return {
            "owner": owner, "other": other, "head": head, "company_id": co.id,
            "contact_id": contact.id, "foreign_contact_id": foreign_contact.id,
        }


async def _purge(tag: str) -> None:
    async with AsyncSessionLocal() as db:
        for stmt in (
            "DELETE FROM audit_log WHERE actor_id IN (SELECT id FROM users"
            " WHERE corporate_email LIKE :u)",
            "DELETE FROM companies WHERE name LIKE :c",
            "DELETE FROM users WHERE corporate_email LIKE :u",
        ):
            await db.execute(text(stmt), {"u": f"m34.%.{tag}@turin.uz", "c": f"M34 % {tag}"})
        await db.commit()


async def test_due_step_reaches_owner_workbench_and_leaves_when_done() -> None:
    """Muddati o'tgan qadam MAS'ULGA chiqadi, boshqa xodimga chiqmaydi,
    bajarilgach yo'qoladi. Tarix esa qoladi."""
    tag = uuid.uuid4().hex[:8]
    w = await _world(tag)
    try:
        async with _client() as c:
            # Qaydni BOSHQA xodim yozadi — qadam baribir korxona mas'uliga tushadi.
            r = await c.post(
                f"/companies/{w['company_id']}/interactions",
                json={
                    "kind": "CALL", "summary": "  Amaliyot o'rinlarini muhokama qildik ",
                    "contact_id": str(w["contact_id"]),
                    "next_step": "Vakansiya matnini yuborish",
                    "next_step_due": (date.today() - timedelta(days=2)).isoformat(),
                },
                headers=_headers(w["other"]),
            )
            assert r.status_code == 201, r.text
            item = r.json()
            assert item["summary"] == "Amaliyot o'rinlarini muhokama qildik"
            assert item["contact_name"] == "HR Aliyev"
            assert item["author"] == f"m34.x.{tag}@turin.uz"

            async with AsyncSessionLocal() as db:
                mine = await workbench_service.workbench(db, w["owner"].id)
                theirs = await workbench_service.workbench(db, w["other"].id)
            steps = mine["korxona_qadamlari"]
            assert [e["id"] for e in steps["elementlar"]] == [item["id"]]
            assert steps["kechikkan"] == 1
            assert steps["elementlar"][0]["keyingi_qadam"] == "Vakansiya matnini yuborish"
            assert theirs["korxona_qadamlari"]["jami"] == 0, "mas'ul bo'lmagan xodimga chiqdi"

            done = await c.post(
                f"/companies/{w['company_id']}/interactions/{item['id']}/done",
                headers=_headers(w["owner"]),
            )
            assert done.status_code == 200, done.text
            assert done.json()["next_step_done_at"] is not None

            async with AsyncSessionLocal() as db:
                after = await workbench_service.workbench(db, w["owner"].id)
            assert after["korxona_qadamlari"]["jami"] == 0

            history = await c.get(
                f"/companies/{w['company_id']}/interactions", headers=_headers(w["head"])
            )
            assert history.status_code == 200, history.text
            assert [h["id"] for h in history.json()] == [item["id"]]
    finally:
        await _purge(tag)


async def test_future_step_waits_and_newest_comes_first() -> None:
    """Muddati kelmagan qadam ish joyiga chiqmaydi; tarix eng yangisidan."""
    tag = uuid.uuid4().hex[:8]
    w = await _world(tag)
    try:
        async with _client() as c:
            old = await c.post(
                f"/companies/{w['company_id']}/interactions",
                json={"kind": "MEETING", "summary": "Birinchi uchrashuv",
                      "occurred_at": (datetime.now(UTC) - timedelta(days=30)).isoformat()},
                headers=_headers(w["owner"]),
            )
            new = await c.post(
                f"/companies/{w['company_id']}/interactions",
                json={"kind": "EMAIL", "summary": "Shartnoma loyihasi",
                      "next_step": "Javobni kutish",
                      "next_step_due": (date.today() + timedelta(days=5)).isoformat()},
                headers=_headers(w["owner"]),
            )
            assert old.status_code == new.status_code == 201
            history = (
                await c.get(f"/companies/{w['company_id']}/interactions",
                            headers=_headers(w["owner"]))
            ).json()
            assert [h["summary"] for h in history] == ["Shartnoma loyihasi", "Birinchi uchrashuv"]

        async with AsyncSessionLocal() as db:
            wb = await workbench_service.workbench(db, w["owner"].id)
        assert wb["korxona_qadamlari"]["jami"] == 0
    finally:
        await _purge(tag)


async def test_guards_foreign_contact_readonly_head_and_due_without_step() -> None:
    """Begona korxona kontakti (IDOR), rahbar yozolmaydi, qadamsiz muddat."""
    tag = uuid.uuid4().hex[:8]
    w = await _world(tag)
    url = f"/companies/{w['company_id']}/interactions"
    try:
        async with _client() as c:
            r = await c.post(
                url, json={"kind": "CALL", "summary": "x",
                           "contact_id": str(w["foreign_contact_id"])},
                headers=_headers(w["owner"]),
            )
            assert r.status_code == 404, "boshqa korxonaning kontakti qabul qilindi"

            r = await c.post(url, json={"kind": "CALL", "summary": "x"},
                             headers=_headers(w["head"]))
            assert r.status_code == 403, "rahbar (faqat o'qish) aloqa yozdi"

            r = await c.post(
                url, json={"kind": "CALL", "summary": "x",
                           "next_step_due": date.today().isoformat()},
                headers=_headers(w["owner"]),
            )
            assert r.status_code == 422, "keyingi qadamsiz muddat qabul qilindi"

            plain = await c.post(url, json={"kind": "VISIT", "summary": "Tashrif"},
                                 headers=_headers(w["owner"]))
            r = await c.post(f"{url}/{plain.json()['id']}/done", headers=_headers(w["owner"]))
            assert r.status_code == 409, "qadami yo'q qayd 'bajarildi' bo'ldi"
    finally:
        await _purge(tag)
