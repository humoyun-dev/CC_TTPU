"""M58 — talaba xotirasi (qaror LF).

    docker compose exec -T api python -m pytest -q tests/test_m58.py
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

from _helpers import program_id  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.models.enums import EmploymentStatus  # noqa: E402
from app.models.memory import StudentMemory  # noqa: E402
from app.models.student import Student  # noqa: E402
from app.models.user import User  # noqa: E402
from app.schemas.student import StudentOnboarding  # noqa: E402
from app.services import student_service  # noqa: E402


@pytest.fixture(autouse=True)
async def _dispose():
    yield
    from app.core import tokens
    from app.core.database import engine

    await engine.dispose()
    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None


async def _purge(tag: str) -> None:
    async with AsyncSessionLocal() as db:
        for q in (
            "DELETE FROM employment_surveys WHERE student_id IN (SELECT id FROM students WHERE"
            " user_id IN (SELECT id FROM users WHERE corporate_email LIKE :u))",
            "DELETE FROM students WHERE user_id IN (SELECT id FROM users WHERE corporate_email LIKE :u)",
            "DELETE FROM notification_outbox WHERE recipient_user_id IN"
            " (SELECT id FROM users WHERE corporate_email LIKE :u)",
            "DELETE FROM users WHERE corporate_email LIKE :u",
        ):
            await db.execute(text(q), {"u": f"%m58.{tag}%"})
        await db.commit()


async def _student(tag: str) -> tuple[uuid.UUID, uuid.UUID]:
    """(student_id, user_id)."""
    async with AsyncSessionLocal() as db:
        u = User(corporate_email=f"m58.{tag}@turin.uz", email_verified=True)
        db.add(u)
        await db.flush()
        st = await student_service.onboard(
            db, u,
            StudentOnboarding(
                student_id_number=f"M58{tag}", first_name="Dilnoza", last_name="Karimova",
                program_id=await program_id(db), current_gpa=3.4,
                graduation_year=2027, employment_status=EmploymentStatus.SEEKING,
            ),
        )
        await db.commit()
        return st.id, u.id


async def test_memory_row_defaults_and_cascades() -> None:
    tag = uuid.uuid4().hex[:8]
    try:
        sid, _ = await _student(tag)
        async with AsyncSessionLocal() as db:
            db.add(StudentMemory(student_id=sid))
            await db.commit()
        async with AsyncSessionLocal() as db:
            m = await db.get(StudentMemory, sid)
            assert (m.summary, m.pending_turns, m.summarized_at) == ({}, 0, None)
            # SQL bilan: ORM `Student` ni o'chirsa `surveys` ni NULL qilishga uringan bo'lardi;
            # bu yerda tekshiriladigan narsa — DB darajasidagi ON DELETE CASCADE.
            await db.execute(text("DELETE FROM employment_surveys WHERE student_id = :s"), {"s": sid})
            await db.execute(text("DELETE FROM students WHERE id = :s"), {"s": sid})
            await db.commit()
            left = (await db.execute(text(
                "SELECT count(*) FROM student_memories WHERE student_id = :s"), {"s": sid})).scalar_one()
        assert left == 0, "talaba o'chganda xotira qoldi"
    finally:
        await _purge(tag)
