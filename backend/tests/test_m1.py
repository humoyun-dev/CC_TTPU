"""M1 self-check — toza qismlar (DB'siz): embedding matni, object-name, safe_embed.

Konteynerda ishlaydi:  docker compose run --rm api pytest -q
(Uchidan-uchiga DB oqimi curl bilan alohida sinaladi.)
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://x:x@localhost/x")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-test-secret-test-secret-32")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test:token")
os.environ.setdefault("GEMINI_API_KEY", "test")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from app.models.enums import CEFRLevel  # noqa: E402
from app.services import document_service, job_service, student_service  # noqa: E402


class _FakeStudent:
    # `department` endi matn quruvchiga KIRMAYDI — yo'nalish nomi alohida
    # parametr sifatida uzatiladi (0006: katalogdan, enum kodidan emas).
    current_gpa = 3.7
    graduation_year = 2026
    language_level = CEFRLevel.B2
    bio = "CATIA bo'yicha 2 loyiha"

    class _S:
        def __init__(self, n):
            self.skill_name = n

    skills = [_S("CATIA"), _S("SolidWorks")]
    projects: list = []   # 3-bosqich: loyihasiz talabada matnga qism qo'shilmaydi


class _FakeJob:
    title = "Konstruktor muhandis"
    company_name = "UzAuto"
    required_skills = ["CATIA", "GD&T"]
    preferred_skills: list = []
    min_gpa = 3.0
    min_language_level = CEFRLevel.B2
    description = "Avtomobil shassisi loyihalash"


_PROGRAM_NAME = "Avtomobilsozlik injiniringi"


def test_profile_text_has_context_no_pii() -> None:
    txt = student_service._profile_text(_FakeStudent(), _PROGRAM_NAME)
    # Yo'nalish INSON TILIDAGI nom bilan kiradi — ilgari enum kodi
    # ("AUTOMOTIVE_ENGINEERING") yozilardi va u semantik qidiruv uchun yomonroq.
    assert _PROGRAM_NAME in txt
    assert "AUTOMOTIVE_ENGINEERING" not in txt
    assert "CATIA" in txt and "SolidWorks" in txt
    assert "B2" in txt and "3.7" in txt
    # PII bo'lmasligi kerak — bu funksiya ism/telefon maydonlarini o'qimaydi
    assert "phone" not in txt.lower()


def test_job_text_composition() -> None:
    """Embedding matni: MAZMUN bor, ATRIBUTSIYA yo'q (reja §9, qaror T).

    Bu test ilgari `"UzAuto" in txt` ni talab qilardi — ya'ni eski siyosatni
    qulflab qo'ygan edi. Endi teskarisi tekshiriladi: korxona nomi tashqi
    modelga ketmaydi (`mask_job_context`), lekin ko'nikmalar, yo'nalish va
    chegaralar joyida qoladi.
    """
    txt = job_service._job_text(_FakeJob(), _PROGRAM_NAME)
    assert "UzAuto" not in txt, "korxona nomi embedding matnida qoldi"
    assert "CATIA" in txt and "GD&T" in txt
    assert _PROGRAM_NAME in txt
    assert "B2" in txt and "3.0" in txt


def test_object_name_is_safe_and_scoped() -> None:
    name = document_service._object_name(
        "stu-123", document_service.DocType.RESUME_CV, "a" * 64, "Mening CV (final).pdf"
    )
    assert name.startswith("stu-123/RESUME_CV/")
    assert " " not in name and "(" not in name
    assert name.split("/")[-1].startswith("aaaaaaaaaaaaaaaa_")


@pytest.mark.asyncio
async def test_safe_embed_swallows_provider_error(monkeypatch) -> None:
    class _Boom:
        async def embed_text(self, _):
            raise RuntimeError("no API key")

    monkeypatch.setattr(student_service, "get_ai_provider", lambda: _Boom())
    assert await student_service._safe_embed("x") is None


@pytest.mark.asyncio
async def test_safe_embed_returns_vector(monkeypatch) -> None:
    class _Ok:
        async def embed_text(self, _):
            return [0.0] * 768

    monkeypatch.setattr(job_service, "get_ai_provider", lambda: _Ok())
    assert await job_service._safe_embed("x") == [0.0] * 768


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
