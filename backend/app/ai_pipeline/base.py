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
    DocumentVerificationResult,
    ResumeParseResult,
)
from app.models.enums import DocType


class AIProvider(ABC):
    """Barcha metodlar asinxron. Embeddinglar HAR DOIM settings.EMBEDDING_DIM
    o'lchamda va L2-normalizatsiya qilingan holda qaytariladi."""

    name: str = "abstract"

    @abstractmethod
    async def verify_document(
        self, *, file_bytes: bytes, mime_type: str, doc_type: DocType
    ) -> DocumentVerificationResult:
        """Sertifikat/hujjat tasvirini multimodal tahlil qilib, strukturaviy
        natija va ishonch balli qaytaradi. PII: chaqiruvchi kutilgan ismni
        UZATMAYDI — ism mosligi backend'da solishtiriladi."""

    @abstractmethod
    async def parse_resume(
        self, *, file_bytes: bytes | None = None, text: str | None = None, mime_type: str | None = None
    ) -> ResumeParseResult:
        """CV'ni bloklarga ajratadi va ko'nikmalarni chiqaradi."""

    @abstractmethod
    async def embed_text(self, text: str) -> list[float]:
        """Matnni EMBEDDING_DIM o'lchamli, L2-normalizatsiya qilingan vektorga."""

    @abstractmethod
    async def score_candidate(
        self, *, job_context: dict, candidate_context: dict
    ) -> CandidateMatchResult:
        """Anonim nomzod profili va vakansiya talablarini semantik solishtiradi.
        `candidate_context` ichida F.I.Sh./telefon/passport BO'LMASLIGI kerak."""

    @abstractmethod
    async def chat(self, *, messages: list[ChatMessage], system: str | None = None) -> str:
        """24/7 karyera maslahatchisi / mock interview uchun matnli javob."""
