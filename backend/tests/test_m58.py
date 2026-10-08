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


# ── 2. Xulosa xizmati ─────────────────────────────────────────────────────

class _Chat:
    """Soxta provayder: `chat` javobini qaytaradi va so'rovni yozib oladi."""

    def __init__(self, reply):
        self.reply, self.calls = reply, []

    async def chat(self, *, messages, system=None, language="uz", temperature=None):
        self.calls.append({"system": system or "", "messages": messages})
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def test_clean_summary_scrubs_caps_and_dedupes() -> None:
    from app.services.memory_service import FIELDS, ITEM_MAX, ITEMS_MAX, clean_summary

    out = clean_summary({
        "goals": ["Backend dasturchi bo'lish", "backend dasturchi bo'lish", "  "],
        "interests": [f"band {i}" for i in range(9)],
        "concerns": ["Telefonim +998 90 123 45 67, email ali@mail.uz ga yozing"],
        "advice_given": ["x" * 500],
        "unknown": ["tashlanadi"],
    })
    assert set(out) == set(FIELDS)
    assert out["goals"] == ["Backend dasturchi bo'lish"]
    assert len(out["interests"]) == ITEMS_MAX
    assert "+998" not in out["concerns"][0] and "@" not in out["concerns"][0]
    assert len(out["advice_given"][0]) == ITEM_MAX
    assert out["next_steps"] == []
    assert clean_summary("buzuq") == {f: [] for f in FIELDS}


def test_parse_summary_accepts_json_only() -> None:
    from app.services.memory_service import parse_summary

    good = parse_summary('Mana: {"goals": ["Data analyst"], "next_steps": ["CV yuklash"]} tamom')
    assert good["goals"] == ["Data analyst"] and good["next_steps"] == ["CV yuklash"]
    assert parse_summary("JSON yo'q, oddiy matn") is None
    assert parse_summary('{"boshqa": 1}') is None
    assert parse_summary("{buzuq json") is None


async def test_every_third_turn_enqueues_once(monkeypatch) -> None:
    from app.ai_pipeline.schemas import ChatMessage
    from app.services import memory_service

    queued: list[tuple[str, list]] = []
    monkeypatch.setattr(memory_service, "enqueue_update", lambda sid, turns: queued.append((sid, turns)))
    tag = uuid.uuid4().hex[:8]
    try:
        sid, _ = await _student(tag)
        turns = [ChatMessage(role="user" if i % 2 == 0 else "assistant", content=f"x{i}") for i in range(12)]
        for _ in range(3):
            async with AsyncSessionLocal() as db:
                await memory_service.note_turn(db, sid, turns)
                await db.commit()
        assert len(queued) == 1, "3-xabarda bir marta navbatga qo'yilishi kerak"
        assert queued[0][0] == str(sid) and len(queued[0][1]) == memory_service.SUMMARY_TURNS
        assert queued[0][1][-1] == {"role": "assistant", "content": "x11"}
        async with AsyncSessionLocal() as db:
            assert (await db.get(StudentMemory, sid)).pending_turns == 0
    finally:
        await _purge(tag)


async def test_broker_failure_does_not_break(monkeypatch) -> None:
    """`.delay` xatosi chat so'rovini yiqitmaydi."""
    from app.services import memory_service
    from app.workers import memory_tasks

    def boom(*a, **kw):
        raise ConnectionError("redis yo'q")

    monkeypatch.setattr(memory_tasks.update_memory, "delay", boom)
    memory_service.enqueue_update(str(uuid.uuid4()), [])   # xato ko'tarilmaydi


async def test_update_merges_and_keeps_old_on_failure(monkeypatch) -> None:
    from app.services import memory_service

    tag = uuid.uuid4().hex[:8]
    try:
        sid, _ = await _student(tag)
        async with AsyncSessionLocal() as db:
            db.add(StudentMemory(student_id=sid, summary={"goals": ["Eski maqsad"]}))
            await db.commit()
        turns = [{"role": "user", "content": "Men data analyst bo'lmoqchiman, tel 901234567"}]

        fake = _Chat('{"goals": ["Data analyst bo\'lish", "tel 901234567"], "advice_given": ["SQL o\'rganish"]}')
        monkeypatch.setattr(memory_service, "get_ai_provider", lambda: fake)
        assert await memory_service.update(sid, turns) == "ok"
        assert "Eski maqsad" in fake.calls[0]["messages"][0].content   # eski xulosa modelga berildi
        assert "<<<" in fake.calls[0]["messages"][0].content          # xabarlar ajratilgan
        async with AsyncSessionLocal() as db:
            m = await db.get(StudentMemory, sid)
            assert m.summary["advice_given"] == ["SQL o'rganish"] and m.summarized_at is not None
            assert all("901234567" not in g for g in m.summary["goals"]), "raqam tozalanmadi"
            saved = dict(m.summary)

        for bad in (_Chat("JSON emas"), _Chat(RuntimeError("429 RESOURCE_EXHAUSTED"))):
            monkeypatch.setattr(memory_service, "get_ai_provider", lambda b=bad: b)
            assert await memory_service.update(sid, turns) == "kept"
        async with AsyncSessionLocal() as db:
            assert (await db.get(StudentMemory, sid)).summary == saved, "eski xulosa buzildi"
    finally:
        await _purge(tag)


def test_memory_block_lists_only_filled_fields() -> None:
    from app.ai_pipeline.prompts.assistant import memory_block

    assert memory_block({}) == ""
    block = memory_block({"goals": ["Backend"], "interests": [], "next_steps": ["CV yuklash"]})
    assert "OLDINGI SUHBATLAR XULOSASI" in block and "Backend" in block and "CV yuklash" in block
    assert "Qiziqishlari" not in block
