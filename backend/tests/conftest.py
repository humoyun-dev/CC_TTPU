"""Testlar TASHQI SERVISGA CHIQMAYDI (reja §14).

Reja §14 oxirgi bandi: "Lokal yoki staging smoke-testda haqiqiy tashqi
xabar yubormasdan to'liq oqim."

MUAMMO: `.env` da haqiqiy `GEMINI_API_KEY` bor edi va `_safe_embed` har
profil/vakansiya saqlashda HAQIQIY chaqiruv qilardi. Oqibatlari:

  - testlar sekin (har chaqiruv tarmoq round-trip);
  - kvota tugaydi (`429 RESOURCE_EXHAUSTED` — bu sessiyada ko'rindi);
  - natija NOANIQ: bugun o'tgan test ertaga kvota tugagach boshqacha
    yo'ldan ketadi (embedding `None` qoladi va saralash boshqa filtrga
    tushadi);
  - pul ketadi.

`_safe_embed` xatoni yutadi, ya'ni testlar YIQILMASDI — nosozlik JIM edi.

YECHIM: `get_ai_provider` BARCHA chaqiruv joylarida soxta provayderga
almashtiriladi. Provayder qiymatini emas, NOMNI almashtirish kerak: modullar
`from ... import get_ai_provider` qilib nomni O'ZIGA ko'chirib olgan, ya'ni
faqat fabrikani patch qilish ishlamaydi.

Ayrim testlar o'z soxta provayderini qo'yadi (`monkeypatch.setattr(module,
"get_ai_provider", ...)`) — ular shu fixture'ning ustiga yozadi va bu
to'g'ri ishlaydi, chunki fixture avval qo'llanadi.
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
# 0025: mavjud testlar parol bilan kirish va to'g'ridan-to'g'ri yopish/taqdim
# etishni sinaydi. 2FA va rahbar tasdig'i O'Z testlarida yoqiladi
# (`monkeypatch.setattr(settings, ...)`), prod standarti esa yoqilgan.
os.environ.setdefault("STAFF_2FA_REQUIRED", "false")
os.environ.setdefault("APPROVALS_REQUIRED", "")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

# `get_ai_provider` nomini O'ZIGA ko'chirib olgan modullar. Ro'yxat
# `test_no_unpatched_ai_call_sites` testi bilan tekshiriladi — yangi modul
# qo'shilib bu yerga yozilmasa, test YIQILADI.
AI_CALL_SITES = (
    "app.services.student_service",
    "app.services.job_service",
    "app.services.assistant_service",
    "app.services.career_service",
    "app.services.coverage_service",
    "app.services.knowledge_service",
    "app.services.knowledge_search",
    "app.services.memory_service",
    "app.workers.verification_tasks",
    "app.workers.shortlisting_tasks",
)

_DIM = 768


class FakeProvider:
    """Deterministik, tarmoqsiz provayder.

    Har metod real provayder shakliga mos javob qaytaradi, lekin qiymatlari
    o'zgarmas — test natijasi tashqi xizmatga BOG'LIQ EMAS.
    """

    name = "fake"

    async def embed_text(self, text: str) -> list[float]:
        from app.core.config import settings

        # Matnga bog'liq, lekin deterministik: bir xil matn -> bir xil vektor.
        seed = (sum(map(ord, text)) % 97) / 97 or 0.01
        return [seed] * settings.EMBEDDING_DIM

    async def score_candidate(self, *, job_context, candidate_context, language="uz"):
        from app.ai_pipeline.schemas import CandidateMatchResult

        return CandidateMatchResult(semantic_score=70.0, reasoning="soxta baho")

    async def chat(self, *, messages, system=None, language="uz", temperature=None) -> str:
        return "soxta javob"

    async def parse_resume(self, **kw):
        from app.ai_pipeline.schemas import ResumeParseResult

        return ResumeParseResult(ats_score=80.0, skills=[], summary="soxta")

    async def review_cv(self, **kw):
        from app.ai_pipeline.schemas import CVReviewResult

        return CVReviewResult(summary="soxta tavsiya")

    async def verify_document(self, **kw):
        from app.ai_pipeline.schemas import DocumentVerificationResult

        return DocumentVerificationResult(
            certificate_type="Other", confidence_score=50.0
        )


@pytest.fixture(autouse=True)
def _no_external_ai(monkeypatch):
    """HAR testda AI chaqiruvlari soxta provayderga yo'naltiriladi."""
    import importlib

    provider = FakeProvider()
    monkeypatch.setattr(
        "app.ai_pipeline.factory.get_ai_provider", lambda: provider, raising=True
    )
    for mod_name in AI_CALL_SITES:
        mod = importlib.import_module(mod_name)
        monkeypatch.setattr(mod, "get_ai_provider", lambda: provider, raising=True)
    return provider
