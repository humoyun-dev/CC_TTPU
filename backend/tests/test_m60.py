"""M60 — xodim reestrni shablon bilan yuklaydi (qaror LH).

    docker compose exec -T api python -m pytest -q tests/test_m60.py
"""
from __future__ import annotations

import io
import os
import sys
import uuid
from datetime import date, datetime
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://ttpu:ttpu_secret@db:5432/ttpu_placement")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-test-secret-test-secret-32")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test:token")
os.environ.setdefault("GEMINI_API_KEY", "test")
os.environ["ENVIRONMENT"] = "staging"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.core.database import AsyncSessionLocal  # noqa: E402


@pytest.fixture(autouse=True)
async def _dispose():
    yield
    from app.core import tokens
    from app.core.database import engine

    await engine.dispose()
    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None


# ── 1. Moslash qoidasi ────────────────────────────────────────────────────

def test_match_rules() -> None:
    from app.models.registry import StudentRegistryEntry as E
    from app.services.registry_service import match

    e = E(student_id_number="U13045", full_name="ALIYEVA SEVINCH AKMAL QIZI", birth_date=date(2004, 5, 17))
    kw = {"first_name": "Sevinch", "last_name": "Aliyeva", "birth_date": date(2004, 5, 17)}
    assert match([e], **kw).reason == "ok"
    assert match([], **kw).reason == "not_found"
    assert match([e, e], **kw).reason == "ambiguous"
    assert match([e], **(kw | {"first_name": "Dilnoza"})).reason == "name_mismatch"
    assert match([e], **(kw | {"birth_date": None})).reason == "birth_date_mismatch"
    nodate = E(student_id_number="U13045", full_name="Aliyeva Sevinch", birth_date=None)
    assert match([nodate], **(kw | {"birth_date": None})).reason == "ok"
