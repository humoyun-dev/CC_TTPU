"""Tashqi kod tekshiruvida topilgan nuqsonlar (main @ 8eb9aa1).

    docker compose run --rm api pytest -q tests/test_m27.py

Nginx konfiguratsiyasi `scripts/check-nginx-logs.mjs` da tekshiriladi
(konteyner repo ildizini ko'rmaydi).

Rozilik doirasi (#1) `tests/test_m14.py` da sinaladi — u yerda korxona,
vakansiya va dosye uchun tayyor yordamchilar bor.
"""
from __future__ import annotations

import logging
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

# ── Topilma #2: korxona tokeni loglarga tushmasligi kerak ─────────────────

def _uvicorn_record(path: str) -> logging.LogRecord:
    """Uvicorn access logi yozadigan yozuvning AYNAN shakli.

    Uvicorn xabarni formatlashdan oldin yozadi: `record.args` beshlik
    (mijoz, metod, yo'l, HTTP versiyasi, status). Filtr shu uchinchi
    elementni tahrirlaydi — test ham xuddi shu shaklni beradi.
    """
    return logging.LogRecord(
        name="uvicorn.access", level=logging.INFO, pathname=__file__, lineno=1,
        msg='%s - "%s %s HTTP/%s" %d',
        args=("127.0.0.1:1", "GET", path, "1.1", 200),
        exc_info=None,
    )


@pytest.mark.parametrize(
    ("path", "expect"),
    [
        ("/api/v1/employer/SEKRET123", "/api/v1/employer/***"),
        (
            "/api/v1/employer/SEKRET123/candidates/abc/documents/def",
            "/api/v1/employer/***/candidates/abc/documents/def",
        ),
        ("/api/v1/employer/SEKRET123?lang=uz", "/api/v1/employer/***?lang=uz"),
    ],
)
def test_uvicorn_access_log_masks_employer_token(path: str, expect: str) -> None:
    """Token `***` ga almashadi, yo'lning qolgani saqlanadi.

    TASHQI TEKSHIRUVDA TOPILGAN: token PAROLSIZ kirish kaliti va u to'liq
    holda access logga yozilardi. Log fayli devops, jurnal yig'gich va
    zaxira nusxalar orqali kengroq o'qiladi — ya'ni havola "abadiy" oshkor
    bo'lib qolardi.
    """
    from main import _MaskEmployerToken

    rec = _uvicorn_record(path)
    assert _MaskEmployerToken().filter(rec) is True
    assert rec.args[2] == expect
    assert "SEKRET123" not in (rec.getMessage())


def test_uvicorn_filter_leaves_other_paths_alone() -> None:
    """Boshqa yo'llar TEGILMAYDI — diagnostika qobiliyati yo'qolmasin."""
    from main import _MaskEmployerToken

    rec = _uvicorn_record("/api/v1/jobs?q=python")
    _MaskEmployerToken().filter(rec)
    assert rec.args[2] == "/api/v1/jobs?q=python"


def test_filter_is_attached_to_uvicorn_access_logger() -> None:
    """Filtr LOGGERGA ULANGAN bo'lishi kerak — aks holda kod o'lik.

    `main` importi paytida ulanadi; bu test o'sha ulanishni qulflaydi.
    """
    import main
    from main import _MaskEmployerToken

    assert main is not None
    attached = logging.getLogger("uvicorn.access").filters
    assert any(isinstance(f, _MaskEmployerToken) for f in attached), (
        "uvicorn.access loggeriga maskalash filtri ulanmagan"
    )
