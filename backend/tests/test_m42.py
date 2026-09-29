"""Ish joyi sonlari ro'yxat bilan ZID bo'lmasin (critique P0, 2026-09-29).

    docker compose exec -T api python -m pytest -q tests/test_m42.py

Topilgan nuqson: bir necha blokda `jami = len(rows)` edi — ro'yxat `_LIMIT`
bilan kesilgani uchun son ham 10 da to'xtardi. "Egasiz navbat" va "Hujjat
tekshiruvi" esa faqat SON qaytarardi: ish joyida to'q sariq "23" turardi,
ostida esa "navbatda ish yo'q". Koordinator bir vaqtda "ish bor" va "ish
yo'q" degan ikki xabar olardi.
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
from sqlalchemy import text  # noqa: E402

from _helpers import program_id, verified  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.models.document import StudentDocument  # noqa: E402
from app.models.enums import (  # noqa: E402
    DocStatus,
    DocType,
    EmploymentStatus,
    RequestStatus,
    RequestType,
    UserRole,
)
from app.models.placement import EmploymentRequest  # noqa: E402
from app.models.user import User  # noqa: E402
from app.schemas.student import StudentOnboarding  # noqa: E402
from app.services import student_service, workbench_service  # noqa: E402


@pytest.mark.asyncio
async def test_workbench_counts_are_full_and_count_only_queues_have_rows(monkeypatch) -> None:
    # Ro'yxat 1 ta elementga kesiladi — son esa kesilmasligi kerak.
    monkeypatch.setattr(workbench_service, "_LIMIT", 1)
    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            officer = User(
                corporate_email=f"m42.o.{tag}@turin.uz", email_verified=True,
                role=UserRole.PLACEMENT_OFFICER,
            )
            su = User(corporate_email=f"m42.s.{tag}@turin.uz", email_verified=True)
            db.add_all([officer, su])
            await db.flush()
            st = await verified(db, await student_service.onboard(
                db, su,
                StudentOnboarding(
                    student_id_number=f"M42{tag}", first_name="Aziza", last_name="Karimova",
                    program_id=await program_id(db), current_gpa=3.4,
                    graduation_year=2027, employment_status=EmploymentStatus.SEEKING,
                ),
            ))
            now = datetime.now(UTC)
            # Bitta talabada har TUR bo'yicha bitta ochiq ariza bo'la oladi.
            reqs = [
                EmploymentRequest(
                    student_id=st.id, type=rt, status=RequestStatus.SUBMITTED,
                    submitted_at=now,
                )
                for rt in (RequestType.JOB, RequestType.INTERNSHIP)
            ]
            db.add_all(reqs)
            for i in range(2):
                db.add(StudentDocument(
                    student_id=st.id, doc_type=DocType.RESUME_CV,
                    file_path=f"m42/{tag}/{i}.pdf", file_hash=f"{tag}{i}".ljust(64, "0"),
                    status=DocStatus.NEEDS_REVIEW,
                ))
            await db.commit()
            officer_id, req_ids = officer.id, [r.id for r in reqs]

        async with AsyncSessionLocal() as db:
            wb = await workbench_service.workbench(db, officer_id)
        for blok in ("egasiz_navbat", "hujjatlar"):
            # Boshqa testlar qoldig'i bo'lishi mumkin — shuning uchun >=.
            assert wb[blok]["jami"] >= 2, f"{blok}: son ro'yxat bilan kesildi"
            assert len(wb[blok]["elementlar"]) == 1, f"{blok}: elementlar qaytmadi"
            item = wb[blok]["elementlar"][0]
            # `talaba_id` — ish joyi qatori shu talabaning sahifasiga olib boradi.
            assert item["talaba"] and item["talaba_id"] and item["qadam"]

        # Ikkala ariza menga, muddati O'TGAN — son va kechikkan TO'LIQ.
        async with AsyncSessionLocal() as db:
            for rid in req_ids:
                r = await db.get(EmploymentRequest, rid)
                r.assigned_to = officer_id
                r.due_at = now - timedelta(days=1)
            await db.commit()
        async with AsyncSessionLocal() as db:
            wb = await workbench_service.workbench(db, officer_id)
        mine = wb["arizalarim"]
        assert mine["jami"] == 2
        assert mine["kechikkan"] == 2, "kechikkanlar faqat ko'rsatilgan qatordan sanaldi"
        assert len(mine["elementlar"]) == 1
        assert wb["kechikkan"] == 2, "umumiy kechikkan son faqat MENIKI bo'lishi kerak"
    finally:
        of_students = (
            "student_id IN (SELECT id FROM students WHERE user_id IN"
            " (SELECT id FROM users WHERE corporate_email LIKE :u))"
        )
        async with AsyncSessionLocal() as db:
            for q in (
                f"DELETE FROM employment_requests WHERE {of_students}",
                f"DELETE FROM student_documents WHERE {of_students}",
                f"DELETE FROM employment_surveys WHERE {of_students}",
                "DELETE FROM students WHERE user_id IN (SELECT id FROM users"
                " WHERE corporate_email LIKE :u)",
                "DELETE FROM notification_outbox WHERE recipient_user_id IN"
                " (SELECT id FROM users WHERE corporate_email LIKE :u)",
                "DELETE FROM users WHERE corporate_email LIKE :u",
            ):
                await db.execute(text(q), {"u": f"%{tag}@turin.uz"})
            await db.commit()
