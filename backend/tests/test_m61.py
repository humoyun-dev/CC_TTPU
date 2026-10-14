"""M61 — Claude (Anthropic) Gemini'ning zaxirasi (qaror LI).

    docker compose exec -T api python -m pytest -q tests/test_m61.py
"""
from __future__ import annotations

import os
import sys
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
