"""M8 (review fixes) self-check.

    docker compose run --rm api pytest -q tests/test_m8.py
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


# ── Faza 1: worker doimiy loop ─────────────────────────────────────────

def test_run_async_survives_repeated_calls() -> None:
    """asyncio.run() har chaqiruvда loopни yopardi -> 2-chaqiruвда async engine
    yopilgan loopga bog'lanib qolar edi. Doimiy loop bilan ketma-ket ishlaydi."""
    from sqlalchemy import text

    from app.core.database import AsyncSessionLocal, engine
    from app.workers.celery_app import run_async

    async def _one() -> int:
        async with AsyncSessionLocal() as db:
            return (await db.execute(text("SELECT 1"))).scalar_one()

    try:
        assert run_async(_one()) == 1
        assert run_async(_one()) == 1  # eski kodда bu yerда "Event loop is closed"
        assert run_async(_one()) == 1
    finally:
        run_async(engine.dispose())


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
