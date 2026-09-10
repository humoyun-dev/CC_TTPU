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
    from app.core import otp
    from app.core.database import engine

    await engine.dispose()
    if otp._client_singleton is not None:
        await otp._client_singleton.aclose()
        otp._client_singleton = None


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


# ── Faza 6: OTP lockout + cooldown ────────────────────────────────────

@pytest.mark.asyncio
async def test_otp_cooldown_and_lockout() -> None:
    import uuid

    from app.core import otp
    from app.core.config import settings

    ident = f"m8_{uuid.uuid4().hex[:8]}@turin.uz"
    r = otp._client()
    try:
        code = await otp.issue(ident)
        assert code is not None
        assert await otp.issue(ident) is None  # cooldown -> 2-so'rov None

        # noto'g'ri kodni MAX marta -> kod bekor bo'ladi
        for _ in range(settings.OTP_MAX_ATTEMPTS):
            assert await otp.verify(ident, "000000") is False
        assert await otp.verify(ident, code) is False  # to'g'ri kod ham endi ishlamaydi (bekor)
    finally:
        await r.delete(f"otp:code:{ident}", f"otp:cd:{ident}", f"otp:fail:{ident}")


@pytest.mark.asyncio
async def test_otp_verify_success_clears_state() -> None:
    import uuid

    from app.core import otp

    ident = f"m8ok_{uuid.uuid4().hex[:8]}@turin.uz"
    r = otp._client()
    try:
        code = await otp.issue(ident)
        assert await otp.verify(ident, "999999") is False
        assert await otp.verify(ident, code) is True
        assert await otp.verify(ident, code) is False  # bir marталик
        assert await r.get(f"otp:fail:{ident}") is None
    finally:
        await r.delete(f"otp:code:{ident}", f"otp:cd:{ident}", f"otp:fail:{ident}")


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
