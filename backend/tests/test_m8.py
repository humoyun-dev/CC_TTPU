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


@pytest.fixture(autouse=True)
async def _reset_loop_bound_singletons():
    # pytest-asyncio har test uchun yangi loop -> global async engine/redis
    # klient pooli eski loopga bog'lanib qoladi. Har testdan keyin tozalanadi.
    yield
    from app.core import tokens
    from app.core.database import engine

    await engine.dispose()
    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None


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


# ── Parol autentifikatsiyasi: bir martalik tokenlar + lockout ─────────

@pytest.mark.asyncio
async def test_one_time_token_is_consumed_exactly_once() -> None:
    """Email tasdiqlash / Telegram bog'lash havolasi qayta ishlatilmasligi kerak."""
    import uuid

    from app.core import tokens

    subject = str(uuid.uuid4())
    token = await tokens.issue(tokens.PURPOSE_EMAIL_VERIFY, subject, ttl_seconds=60)
    assert await tokens.consume(tokens.PURPOSE_EMAIL_VERIFY, token) == subject
    # GETDEL atomar — ikkinchi marta yo'q
    assert await tokens.consume(tokens.PURPOSE_EMAIL_VERIFY, token) is None
    assert await tokens.consume(tokens.PURPOSE_EMAIL_VERIFY, "yo'q-token") is None
    assert await tokens.consume(tokens.PURPOSE_EMAIL_VERIFY, "") is None


@pytest.mark.asyncio
async def test_token_purposes_are_isolated() -> None:
    """Bog'lash tokeni pochta tasdiqlash sifatida O'TMASLIGI kerak."""
    import uuid

    from app.core import tokens

    subject = str(uuid.uuid4())
    token = await tokens.issue(tokens.PURPOSE_TELEGRAM_LINK, subject, ttl_seconds=60)
    assert await tokens.consume(tokens.PURPOSE_EMAIL_VERIFY, token) is None
    assert await tokens.consume(tokens.PURPOSE_TELEGRAM_LINK, token) == subject


@pytest.mark.asyncio
async def test_login_lockout_after_max_attempts() -> None:
    import uuid

    from app.core import tokens
    from app.core.config import settings

    ident = f"m8_{uuid.uuid4().hex[:8]}@turin.uz"
    r = tokens._client()
    try:
        assert await tokens.is_locked(ident) is False
        for _ in range(settings.LOGIN_MAX_ATTEMPTS - 1):
            await tokens.record_failure(ident)
        assert await tokens.is_locked(ident) is False
        await tokens.record_failure(ident)
        assert await tokens.is_locked(ident) is True
        # Muvaffaqiyatli kirish hisoblagichni tozalaydi
        await tokens.clear_failures(ident)
        assert await tokens.is_locked(ident) is False
    finally:
        await r.delete(f"login:fail:{ident}")


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
