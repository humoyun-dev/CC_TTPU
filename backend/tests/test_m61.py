"""M61 — Claude (Anthropic) Gemini'ning zaxirasi (qaror LI).

    docker compose exec -T api python -m pytest -q tests/test_m61.py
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


@pytest.fixture(autouse=True)
async def _dispose():
    yield
    from app.core import tokens

    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None


# ── 1. Umumiy sxemalar va promptlar ───────────────────────────────────────

def test_shared_schemas_match_result_types() -> None:
    """Gemini va Claude BITTA sxemadan to'ldiradi — natija turlari bilan maydonlar bir xil."""
    from app.ai_pipeline import output_schemas as o
    from app.ai_pipeline import schemas as s
    from app.ai_pipeline.providers import gemini

    for out, res in ((o.DocumentOut, s.DocumentVerificationResult), (o.ResumeOut, s.ResumeParseResult),
                     (o.MatchOut, s.CandidateMatchResult), (o.CVReviewOut, s.CVReviewResult)):
        assert set(out.model_fields) == set(res.model_fields) - {"raw"}, out
    assert gemini._GDoc is o.DocumentOut, "eski nom saqlanadi (test_m7)"


def test_prompts_carry_language() -> None:
    from app.ai_pipeline.prompts import chat_system, resume_prompt

    assert chat_system("Siz maslahatchisiz.", "ru") == "Siz maslahatchisiz.\nJavobni rus tilida ber."
    assert chat_system(None, "en") == "Javobni ingliz tilida ber."
    assert "summary maydonini o'zbek tilida" in resume_prompt("uz")


# ── 2. Sozlamalar va sarf hisobi ──────────────────────────────────────────

def test_unknown_sonnet_task_is_rejected() -> None:
    """Imlo xatosi (`skoring`) jimgina e'tiborsiz qolsa, Haiku'ni chetlash umuman ishlamasdi."""
    from pydantic import ValidationError

    from app.core.config import Settings

    with pytest.raises(ValidationError):
        Settings(ANTHROPIC_SONNET_TASKS="score_candidate,skoring")
    s = Settings(ANTHROPIC_SONNET_TASKS=" score_candidate , chat")
    assert s.anthropic_sonnet_tasks == {"score_candidate", "chat"}
    assert Settings().anthropic_sonnet_tasks == frozenset()


def test_usd_estimate() -> None:
    from app.ai_pipeline.budget import usd

    assert usd("claude-haiku-5-5", 1_000_000, 1_000_000) == pytest.approx(0.60)
    assert usd("claude-sonnet-5-5", 1000, 1000) == pytest.approx(0.012)
    assert usd("gemini", 10**6, 10**6) == 0.0


async def test_take_slot_daily_limit() -> None:
    from app.ai_pipeline import budget
    from app.core import tokens

    name = f"m61-{uuid.uuid4().hex[:8]}"
    key = f"{budget._PREFIX}{budget._today()}:limit:{name}"
    try:
        assert [await budget.take_slot(name, 2) for _ in range(3)] == [True, True, False]
        assert await budget.take_slot(name, 0) is False, "0 — urinilmaydi"
    finally:
        await tokens.client().delete(key)


async def test_usage_shows_models_tokens_and_cost(monkeypatch) -> None:
    from app.ai_pipeline import budget
    from app.core import tokens
    from app.core.config import settings

    model = f"claude-m61-{uuid.uuid4().hex[:6]}"
    monkeypatch.setitem(budget._PRICES, model, (1.0, 2.0))
    monkeypatch.setattr(settings, "ANTHROPIC_CHEAP_MODEL", model)
    monkeypatch.setattr(settings, "ANTHROPIC_STRONG_MODEL", "")
    base = f"{budget._PREFIX}{budget._today()}"
    keys = [f"{base}:served:{model}", f"{base}:tokens:{model}:in", f"{base}:tokens:{model}:out"]
    try:
        await budget.record_served(model)
        await budget.record_tokens(model, 1000, 500)
        use = await budget.usage()
        assert use["modellar"][model] == 1
        assert use["claude_tokens"][model] == {"in": 1000, "out": 500}
        assert use["claude_usd"] == pytest.approx(0.002)
    finally:
        await tokens.client().delete(*keys)


async def test_redis_down_does_not_break_ai(monkeypatch) -> None:
    """Sarf sanog'i — ko'rinish uchun; u yiqilsa AI javobi yiqilmasin. Sonnet joyi esa YOPIQ."""
    from app.ai_pipeline import budget
    from app.core import tokens

    def boom():
        raise ConnectionError("redis yo'q")

    monkeypatch.setattr(tokens, "client", boom)
    await budget.record_served("gemini")
    await budget.record_tokens("claude-haiku-5-5", 10, 5)
    assert await budget.take_slot("claude-sonnet-5-5", 50) is False
