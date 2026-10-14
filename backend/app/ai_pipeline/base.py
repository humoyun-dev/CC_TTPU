"""AIProvider — barcha AI chaqiruvlari uchun abstrakt interfeys (Adapter Pattern).

Standart implementatsiya: Google Gemini (providers/gemini.py).
Kelajakda universitet qat'iy yopiq rejimni talab qilsa, `AI_PROVIDER=local`
sozlamasi orqali vLLM/Ollama (providers/local.py) ga o'tiladi — biznes mantiq
va servis qatlami o'zgarmaydi.
"""
from __future__ import annotations

from abc import ABC, abstractmethod

from app.ai_pipeline.schemas import (
    CandidateMatchResult,
    ChatMessage,
    CVReviewResult,
    DocumentVerificationResult,
    ResumeParseResult,
)
from app.models.enums import DocType


class FatalAIError(RuntimeError):
    """So'rovning O'ZI noto'g'ri (400/413, kalit 401/403, o'qilmaydigan fayl turi) — boshqa
    modelga o'tish befoyda, faqat pul ketadi. Zaxira zanjiri buni darhol qaytaradi (qaror LI)."""


class ProviderSkipped(Exception):
    """Provayder bu so'rovni ATAYLAB bajarmaydi (kunlik chegara yoki vazifa istisnosi).
    Zaxira zanjiri keyingisiga o'tadi, OLDINGI xato saqlanadi (qaror LI)."""


class AIProvider(ABC):
    """Barcha metodlar asinxron. Embeddinglar HAR DOIM settings.EMBEDDING_DIM
    o'lchamda va L2-normalizatsiya qilingan holda qaytariladi."""

    name: str = "abstract"

    @abstractmethod
    async def verify_document(
        self, *, file_bytes: bytes, mime_type: str, doc_type: DocType, language: str = "uz"
    ) -> DocumentVerificationResult:
        """Sertifikat/hujjat tasvirini multimodal tahlil qilib, strukturaviy
        natija va ishonch balli qaytaradi. PII: chaqiruvchi kutilgan ismni
        UZATMAYDI — ism mosligi backend'da solishtiriladi.
        `language` — `anomaly_reason` matni tili (uz/ru/en)."""

    @abstractmethod
    async def parse_resume(
        self,
        *,
        file_bytes: bytes | None = None,
        text: str | None = None,
        mime_type: str | None = None,
        language: str = "uz",
    ) -> ResumeParseResult:
        """CV'ni bloklarga ajratadi va ko'nikmalarni chiqaradi.
        `language` — `summary` matni tili."""

    @abstractmethod
    async def embed_text(self, text: str) -> list[float]:
        """Matnni EMBEDDING_DIM o'lchamli, L2-normalizatsiya qilingan vektorga."""

    @abstractmethod
    async def score_candidate(
        self, *, job_context: dict, candidate_context: dict, language: str = "uz"
    ) -> CandidateMatchResult:
        """Anonim nomzod profili va vakansiya talablarini semantik solishtiradi.
        `candidate_context` ichida F.I.Sh./telefon/passport BO'LMASLIGI kerak.
        `language` — `reasoning` matni tili."""

    @abstractmethod
    async def review_cv(
        self, *, cv_context: dict, job_context: dict | None = None, language: str = "uz"
    ) -> CVReviewResult:
        """CV sifati bo'yicha tuzilgan tavsiya (5-bosqich). `cv_context` — CV'dan
        AJRATILGAN ma'lumot (ism, aloqa YO'Q); `job_context` — maqsad vakansiya
        (korxona nomi niqoblangan) yoki None. AI CV matnini YOZMAYDI."""

    @abstractmethod
    async def chat(
        self,
        *,
        messages: list[ChatMessage],
        system: str | None = None,
        language: str = "uz",
        temperature: float | None = None,
    ) -> str:
        """24/7 karyera maslahatchisi / mock interview uchun matnli javob.
        `language` — javob tili (system promptga qo'shiladi).
        `temperature` — None bo'lsa provayder sozlamadagi chat haroratini oladi."""
