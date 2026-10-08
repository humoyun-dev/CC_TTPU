"""M59 — xodim talabani tahrirlaydi (qaror LG).

    docker compose exec -T api python -m pytest -q tests/test_m59.py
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
from sqlalchemy.orm import selectinload  # noqa: E402

from app.core.database import AsyncSessionLocal  # noqa: E402
from app.models.enums import OutboxStatus, UserLanguage, UserRole  # noqa: E402
from app.models.event import NotificationOutbox  # noqa: E402
from app.models.student import Student  # noqa: E402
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


def _m16():
    from tests import test_m16

    return test_m16


async def _cleanup(tag: str, student_id) -> None:
    """m16 tozalovchisidan OLDIN: bizning outbox, jurnal, reestr va xodim qatorlari."""
    async with AsyncSessionLocal() as db:
        for q, p in (
            ("DELETE FROM notification_outbox WHERE template_key = 'notify.profile_edited'"
             " AND recipient_user_id IN (SELECT user_id FROM students WHERE id = :s)", {"s": student_id}),
            ("DELETE FROM employment_surveys WHERE student_id = :s AND recorded_by IS NOT NULL",
             {"s": student_id}),
            ("DELETE FROM student_registry WHERE source_file = :f", {"f": f"m59-{tag}"}),
            ("DELETE FROM audit_log WHERE actor_email LIKE :u", {"u": f"m59.{tag}%"}),
            ("DELETE FROM users WHERE corporate_email LIKE :u", {"u": f"m59.{tag}%"}),
        ):
            await db.execute(text(q), p)
        await db.commit()


async def _student(student_id) -> Student:
    async with AsyncSessionLocal() as db:
        return (await db.execute(select(Student).options(selectinload(Student.user))
                                 .where(Student.id == student_id))).scalar_one()


async def _digests(user_id) -> list[NotificationOutbox]:
    async with AsyncSessionLocal() as db:
        return list((await db.execute(
            select(NotificationOutbox).where(NotificationOutbox.recipient_user_id == user_id,
                                             NotificationOutbox.template_key == "notify.profile_edited")
            .order_by(NotificationOutbox.created_at))).scalars())


# ── 1. Xabar ──────────────────────────────────────────────────────────────

def test_render_joins_translated_list() -> None:
    from app.services.outbox_service import render

    uz = render("notify.profile_edited", UserLanguage.UZ, {"fields": ["@field.program_id", "@field.phone_number"]})
    assert "yo'nalish, telefon" in uz
    assert "направление" in render("notify.profile_edited", UserLanguage.RU, {"fields": ["@field.program_id"]})
    assert render("notify.profile_edited", UserLanguage.UZ, {"fields": ["@field.yoq_maydon"]}) is None


async def test_edits_fold_into_one_delayed_message() -> None:
    from app.services import student_edit_service

    tag = uuid.uuid4().hex[:8]
    w = None
    try:
        w = await _m16()._world(tag)
        st = await _student(w.student_id)
        for fields in (["phone_number"], ["program_id", "phone_number"]):
            async with AsyncSessionLocal() as db:
                st = (await db.execute(select(Student).options(selectinload(Student.user))
                                       .where(Student.id == w.student_id))).scalar_one()
                await student_edit_service.notify_profile_edited(db, st, fields)
                await db.commit()
        (row,) = await _digests(st.user_id)
        assert row.payload["fields"] == ["@field.phone_number", "@field.program_id"]
        assert row.status == OutboxStatus.PENDING
        assert row.next_attempt_at > datetime.now(UTC) + timedelta(minutes=9), "darhol yuborilmasin"

        async with AsyncSessionLocal() as db:   # yuborildi -> keyingi tahrir YANGI xabar
            await db.execute(text("UPDATE notification_outbox SET status = 'SENT' WHERE id = :i"), {"i": row.id})
            await db.commit()
        async with AsyncSessionLocal() as db:
            st = (await db.execute(select(Student).options(selectinload(Student.user))
                                   .where(Student.id == w.student_id))).scalar_one()
            await student_edit_service.notify_profile_edited(db, st, ["bio"])
            await db.commit()
        rows = await _digests(st.user_id)
        assert len(rows) == 2 and rows[-1].payload["fields"] == ["@field.bio"]
    finally:
        if w is not None:
            await _cleanup(tag, w.student_id)
        await _m16()._purge(tag)
