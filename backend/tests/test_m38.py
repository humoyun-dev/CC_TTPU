"""Korxona bilan ishga olish jarayoni (reja 4-bosqich, migratsiya 0020).

    docker compose run --rm api pytest -q tests/test_m38.py

Qabul mezoni: "korxona fikri koordinatorga qaytadi; nomzodning suhbatdan
yakuniy natijagacha tarixi saqlanadi".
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

from app.core.database import AsyncSessionLocal  # noqa: E402
from app.core.security import create_access_token  # noqa: E402
from app.models.application import Application, Interview  # noqa: E402
from app.models.enums import CandidacyStatus  # noqa: E402
from app.models.student import Student  # noqa: E402
from app.services import hiring_service, workbench_service  # noqa: E402
from tests.test_m16 import _client, _dispose, _issue, _purge, _world  # noqa: E402, F401

pytestmark = pytest.mark.asyncio


async def _outbox(template: str) -> int:
    async with AsyncSessionLocal() as db:
        return (await db.execute(
            text("SELECT count(*) FROM notification_outbox WHERE template_key = :k"
                 " AND created_at > now() - interval '5 minutes'"), {"k": template},
        )).scalar_one()


async def _candidacy(job_id) -> Application:
    async with AsyncSessionLocal() as db:
        return (await db.execute(
            select(Application).where(Application.job_id == job_id))).scalar_one()


async def test_employer_feedback_returns_to_coordinator_without_changing_status() -> None:
    tag = uuid.uuid4().hex[:8]
    w = await _world(tag)
    try:
        async with _client() as c:
            token = await _issue(c, w)
            url = f"/employer/{token}/candidates/{w.student_id}/feedback"

            r = await c.post(url, json={"decision": "REJECTED"})
            assert r.status_code == 422, "sababsiz rad etish qabul qilindi"
            r = await c.post(url, json={"decision": "REJECTED", "reason_code": "SKILLS_GAP",
                                        "comment": "Python tajribasi kam"})
            assert r.status_code == 200, r.text
            r = await c.post(url, json={"decision": "INTERVIEW",
                                        "proposed_times": "Du 10:00 yoki Se 14:00"})
            assert r.status_code == 200, r.text
            r = await c.post(f"/employer/{token}/candidates/{uuid.uuid4()}/feedback",
                             json={"decision": "INTERESTED"})
            assert r.status_code == 404, "a'zo bo'lmagan nomzodga fikr yozildi"

            # Holat O'ZGARMAYDI — bosqichni faqat xodim qayd etadi.
            assert (await _candidacy(w.job_id)).candidacy_status is CandidacyStatus.SHARED

            # Korxona o'z oxirgi fikrini ko'radi.
            view = (await c.get(f"/employer/{token}")).json()
            assert view["candidates"][0]["feedback"]["decision"] == "INTERVIEW"

            # Koordinatorga qaytdi: ish joyi + xabar.
            async with AsyncSessionLocal() as db:
                wb = await workbench_service.workbench(db, w.officer_id)
            fb = wb["korxona_fikri"]
            assert fb["jami"] == 2
            assert {e["qaror"] for e in fb["elementlar"]} == {"REJECTED", "INTERVIEW"}
            assert await _outbox("notify.employer_feedback") >= 2

            for e in fb["elementlar"]:
                r = await c.post(f"/admin/employer-feedback/{e['id']}/handle", headers=w.headers)
                assert r.status_code == 200, r.text
            async with AsyncSessionLocal() as db:
                wb = await workbench_service.workbench(db, w.officer_id)
            assert wb["korxona_fikri"]["jami"] == 0

            rows = (await c.get(f"/admin/jobs/{w.job_id}/candidates", headers=w.headers)).json()
            assert [f["decision"] for f in rows[0]["employer_feedback"]] == ["INTERVIEW", "REJECTED"]
    finally:
        await _purge(tag)


async def test_interview_scheduling_reminder_and_done_moves_candidacy() -> None:
    tag = uuid.uuid4().hex[:8]
    w = await _world(tag)
    try:
        cand = await _candidacy(w.job_id)
        async with AsyncSessionLocal() as db:   # talaba "arizalarim"da ko'rsin
            app = await db.get(Application, cand.id)
            app.invited_at = datetime.now(UTC)
            await db.commit()
        tomorrow = (datetime.now(UTC) + timedelta(days=1)).date()
        async with _client() as c:
            token = await _issue(c, w)
            r = await c.post(f"/admin/candidacies/{cand.id}/interviews", headers=w.headers, json={
                "scheduled_at": f"{tomorrow}T10:00:00", "format": "ONSITE",
                "location": "Chilonzor, 2-bino"})
            assert r.status_code == 201, r.text
            iv = r.json()
            # Zonasiz vaqt — Toshkent vaqti: 10:00 (+05:00) = 05:00 UTC.
            assert datetime.fromisoformat(iv["scheduled_at"]).astimezone(UTC).hour == 5
            assert await _outbox("notify.interview_scheduled") >= 1

            view = (await c.get(f"/employer/{token}")).json()
            assert view["candidates"][0]["interview"]["location"] == "Chilonzor, 2-bino"

            async with AsyncSessionLocal() as db:
                st = await db.get(Student, w.student_id)
                user_id = st.user_id
            s_tok = create_access_token(str(user_id), "STUDENT")
            mine = (await c.get("/applications/me",
                                headers={"Authorization": f"Bearer {s_tok}"})).json()
            assert mine[0]["next_interview"]["format"] == "ONSITE"

            # Eslatma — 24 soat ichida BIR MARTA; vaqt ko'chsa yana.
            at = datetime.fromisoformat(iv["scheduled_at"])
            async with AsyncSessionLocal() as db:
                assert await hiring_service.remind_upcoming(db, at - timedelta(hours=3)) == 1
                await db.commit()
            async with AsyncSessionLocal() as db:
                assert await hiring_service.remind_upcoming(db, at - timedelta(hours=2)) == 0
                await db.commit()
            assert await _outbox("notify.interview_reminder") >= 1
            assert await _outbox("notify.interview_reminder_staff") >= 1

            later = (at + timedelta(hours=2)).isoformat()
            r = await c.patch(f"/admin/interviews/{iv['id']}", headers=w.headers,
                              json={"scheduled_at": later})
            assert r.status_code == 200, r.text
            async with AsyncSessionLocal() as db:
                assert (await db.get(Interview, uuid.UUID(iv["id"]))).reminded_at is None

            # Hali kelmagan suhbat "bo'ldi" bo'la olmaydi (E2E, 2026-09-30).
            r = await c.patch(f"/admin/interviews/{iv['id']}", headers=w.headers,
                              json={"status": "DONE", "result_note": "Yaxshi taassurot"})
            assert r.status_code == 422, "kelajakdagi suhbat 'bo'ldi' deb qabul qilindi"
            assert (await _candidacy(w.job_id)).candidacy_status is not CandidacyStatus.INTERVIEW
            # Erta o'tgan suhbat: haqiqiy vaqtga ko'chirish va natija — BITTA so'rovda.
            held = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
            r = await c.patch(f"/admin/interviews/{iv['id']}", headers=w.headers,
                              json={"scheduled_at": held, "status": "DONE",
                                    "result_note": "Yaxshi taassurot"})
            assert r.status_code == 200, r.text
            # "Bo'ldi" -> nomzodlik SHARED dan INTERVIEW ga.
            assert (await _candidacy(w.job_id)).candidacy_status is CandidacyStatus.INTERVIEW
            r = await c.patch(f"/admin/interviews/{iv['id']}", headers=w.headers,
                              json={"status": "CANCELLED"})
            assert r.status_code == 409, "yakunlangan suhbat o'zgartirildi"

            hist = (await c.get(f"/admin/candidacies/{cand.id}/history", headers=w.headers)).json()
            kinds = [h["kind"] for h in hist]
            assert "interview" in kinds and "status" in kinds
    finally:
        await _purge(tag)


async def test_rejection_needs_reason_code_and_offer_details_only_for_offer() -> None:
    tag = uuid.uuid4().hex[:8]
    w = await _world(tag)
    try:
        cand = await _candidacy(w.job_id)
        url = f"/admin/candidacies/{cand.id}/outcome"
        async with _client() as c:
            r = await c.post(url, headers=w.headers,
                             json={"new_status": "REJECTED", "reason": "korxona rad etdi"})
            assert r.status_code == 422, "sabab kodisiz rad etish qabul qilindi"
            r = await c.post(url, headers=w.headers, json={
                "new_status": "INTERVIEW", "offer_details": {"salary": "5 mln"}})
            assert r.status_code == 422, "taklif tafsiloti OFFERED'dan boshqa holatda"
            r = await c.post(url, headers=w.headers, json={
                "new_status": "OFFERED", "reason": "korxona suhbatsiz taklif qildi",
                "offer_details": {"position": "Kichik muhandis", "salary": "5 000 000 so'm",
                                  "start_date": "2026-10-15"}})
            assert r.status_code == 200, r.text
            r = await c.post(url, headers=w.headers, json={
                "new_status": "WITHDRAWN", "reason": "boshqa ish topdi",
                "reason_code": "OTHER_OFFER"})
            assert r.status_code == 200, r.text
            # Yakunlangan nomzodlik ro'yxatda ko'rinmaydi — bazadan o'qiymiz.
            final = await _candidacy(w.job_id)
            assert final.outcome_reason_code == "OTHER_OFFER"
            assert final.offer_details["position"] == "Kichik muhandis"   # taklif tarixi qoladi
    finally:
        await _purge(tag)
