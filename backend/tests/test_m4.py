"""M4 self-check — assistant promptlari (toza), chat/skill-gap (DB + soxta AI),
bot dispatcher wiring.

    docker compose run --rm api pytest -q tests/test_m4.py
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
from fastapi import HTTPException  # noqa: E402

from app.ai_pipeline.prompts.assistant import skill_gap_prompt  # noqa: E402
from app.models.enums import UserLanguage  # noqa: E402
from app.models.user import User  # noqa: E402
from app.schemas.assistant import ChatTurn  # noqa: E402
from app.services import assistant_service as svc  # noqa: E402
from _helpers import program_id  # noqa: E402

# ── Toza ───────────────────────────────────────────────────────────────


def test_skill_gap_prompt_has_context() -> None:
    p = skill_gap_prompt(
        program="Kompyuter injiniringi", verified_skills=["Python"],
        job_title="Backend dev", company="IT-Park",
        required_skills=["Python", "FastAPI", "Docker"], job_description="mikroservis",
    )
    # Yo'nalish inson tilidagi nom bilan kiradi — enum kodi emas (0006).
    assert "Kompyuter injiniringi" in p and "Backend dev" in p
    assert "COMPUTER_ENGINEERING" not in p
    assert "FastAPI" in p and "Docker" in p and "Python" in p


def test_mode_system_prompts() -> None:
    assert "yordamchi" in svc._SYSTEM["career"].lower()
    assert "intervyu" in svc._SYSTEM["interview"].lower()


# ── chat (soxta provayder) ────────────────────────────────────────────


@pytest.mark.asyncio
async def test_chat_returns_reply(monkeypatch) -> None:
    class _Ok:
        async def chat(self, *, messages, system=None, language="uz", temperature=None):
            assert language.lower() == "en"  # user tilida so'raladi (provayder normallashtiradi)
            return "Here is my advice."

    monkeypatch.setattr(svc, "get_ai_provider", lambda: _Ok())
    user = User(corporate_email="x@turin.uz", language=UserLanguage.EN)
    # Qaror LE: (javob, manbalar). `db` berilmasa bilim bazasi qidirilmaydi.
    out, sources = await svc.chat(user, [ChatTurn(role="user", content="help")], "career")
    assert out == "Here is my advice." and sources == []


@pytest.mark.asyncio
async def test_chat_ai_down_503(monkeypatch) -> None:
    class _Down:
        async def chat(self, **k):
            raise RuntimeError("no key")

    monkeypatch.setattr(svc, "get_ai_provider", lambda: _Down())
    user = User(corporate_email="x@turin.uz", language=UserLanguage.UZ)
    with pytest.raises(HTTPException) as ei:
        await svc.chat(user, [ChatTurn(role="user", content="salom")], "career")
    assert ei.value.status_code == 503


# ── skill_gap (DB + soxta provayder) ─────────────────────────────────


async def _seed():
    from app.core.database import AsyncSessionLocal
    from app.models.job import Job
    from app.models.student import Student, StudentSkill

    sfx = uuid.uuid4().hex[:8]
    async with AsyncSessionLocal() as db:
        u = User(corporate_email=f"m4_{sfx}@turin.uz", role="PLACEMENT_OFFICER", is_active=True)
        db.add(u)
        await db.flush()
        job = Job(
            created_by=u.id, company_name="IT-Park", title="Backend dev",
            target_program_id=await program_id(db), min_gpa=3.0,
            required_skills=["Python", "FastAPI", "Docker"], description="mikroservis",
        )
        db.add(job)
        su = User(corporate_email=f"m4s_{sfx}@turin.uz", is_active=True)
        db.add(su)
        await db.flush()
        s = Student(
            user_id=su.id, student_id_number=f"M4{sfx.upper()}", first_name="A", last_name="B",
            program_id=await program_id(db), current_gpa=3.5, graduation_year=2026,
        )
        s.skills.append(StudentSkill(skill_name="Python", proficiency_level="—", is_verified=True))
        s.skills.append(StudentSkill(skill_name="FastAPI", proficiency_level="—", is_verified=False))
        db.add(s)
        await db.flush()
        await db.commit()
        return su.id, job.id, [u.id, su.id]


async def _cleanup(user_ids, job_id):
    from sqlalchemy import delete

    from app.core.database import AsyncSessionLocal
    from app.models.job import Job

    async with AsyncSessionLocal() as db:
        await db.execute(delete(Job).where(Job.id == job_id))
        await db.execute(delete(User).where(User.id.in_(user_ids)))
        await db.commit()


@pytest.fixture(autouse=True)
async def _dispose_engine():
    yield
    from app.core.database import engine

    await engine.dispose()


@pytest.mark.asyncio
async def test_skill_gap_missing_is_deterministic(monkeypatch) -> None:
    from app.core.database import AsyncSessionLocal

    su_id, job_id, user_ids = await _seed()
    try:
        class _Ok:
            async def chat(self, *, messages, system=None, language="uz", temperature=None):
                return "roadmap matni"

        monkeypatch.setattr(svc, "get_ai_provider", lambda: _Ok())
        async with AsyncSessionLocal() as db:
            user = await db.get(User, su_id)
            res = await svc.skill_gap(db, user, job_id)
        # ro'yxatда: Python (tasdiq.), FastAPI (tasdiqlanmagan) -> yetishmaydigan: faqat Docker
        assert res.missing_skills == ["Docker"]
        assert res.roadmap == "roadmap matni"
    finally:
        await _cleanup(user_ids, job_id)


# ── Bot ───────────────────────────────────────────────────────────────


def test_bot_dispatcher_wires_routers() -> None:
    from _helpers import dispatcher

    names = {r.name for r in dispatcher().sub_routers}
    assert {"auth", "actions"} <= names


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))


def test_skill_gap_prompt_without_program_does_not_say_none() -> None:
    """Yo'nalish bo'lmasa modelga "None" so'zi ketmasligi kerak.

    Ilgari f-string `None` ni matn sifatida yozardi va model buni talabaning
    yo'nalishi deb o'qirdi — istisno chiqmagani uchun bu jimgina xato edi.
    """
    p = skill_gap_prompt(
        program=None, verified_skills=[], job_title="T", company="C",
        required_skills=[], job_description="d",
    )
    assert "None" not in p
    assert "ko'rsatilmagan" in p
