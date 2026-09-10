"""Lokal AI provayderi — vLLM / Ollama (OpenAI-mos endpoint).

Maqsad: universitet qat'iy yopiq rejimni talab qilsa, `AI_PROVIDER=local` bilan
butun tizimni o'zgartirmasdan lokal modellarga o'tish.

Hozircha: `embed_text` va `chat` OpenAI-mos endpoint orqali ishlaydi;
multimodal `verify_document` / `parse_resume` / `score_candidate` — 4-fazada
(lokal Vision + OCR modellari bilan) to'ldiriladi.
"""
from __future__ import annotations

import httpx

from app.ai_pipeline.base import AIProvider
from app.ai_pipeline.prompts import lang_name
from app.ai_pipeline.schemas import (
    CandidateMatchResult,
    ChatMessage,
    DocumentVerificationResult,
    ResumeParseResult,
)
from app.core.config import settings
from app.models.enums import DocType

_NOT_READY = "Lokal provayderning multimodal qismi hali tayyor emas (4-faza). AI_PROVIDER=gemini ishlating."


def _l2_normalize(vec: list[float]) -> list[float]:
    import math

    norm = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [x / norm for x in vec]


class LocalProvider(AIProvider):
    name = "local"

    def __init__(self) -> None:
        self._base_url = settings.LOCAL_AI_BASE_URL.rstrip("/")
        self._model = settings.LOCAL_AI_MODEL
        self._embed_model = settings.LOCAL_EMBEDDING_MODEL

    async def verify_document(
        self, *, file_bytes: bytes, mime_type: str, doc_type: DocType, language: str = "uz"
    ) -> DocumentVerificationResult:
        raise NotImplementedError(_NOT_READY)

    async def parse_resume(
        self,
        *,
        file_bytes: bytes | None = None,
        text: str | None = None,
        mime_type: str | None = None,
        language: str = "uz",
    ) -> ResumeParseResult:
        raise NotImplementedError(_NOT_READY)

    async def embed_text(self, text: str) -> list[float]:
        async with httpx.AsyncClient(base_url=self._base_url, timeout=30) as client:
            r = await client.post("/embeddings", json={"model": self._embed_model, "input": text})
            r.raise_for_status()
            values = r.json()["data"][0]["embedding"]
        if len(values) > settings.EMBEDDING_DIM:
            values = values[: settings.EMBEDDING_DIM]
        return _l2_normalize(values)

    async def score_candidate(
        self, *, job_context: dict, candidate_context: dict, language: str = "uz"
    ) -> CandidateMatchResult:
        raise NotImplementedError(_NOT_READY)

    async def chat(
        self, *, messages: list[ChatMessage], system: str | None = None, language: str = "uz"
    ) -> str:
        sys_instr = f"{(system + chr(10)) if system else ''}Javobni {lang_name(language)} tilida ber."
        payload_msgs = [{"role": "system", "content": sys_instr}] + [
            {"role": m.role, "content": m.content} for m in messages
        ]
        async with httpx.AsyncClient(base_url=self._base_url, timeout=60) as client:
            r = await client.post(
                "/chat/completions", json={"model": self._model, "messages": payload_msgs}
            )
            r.raise_for_status()
            return r.json()["choices"][0]["message"]["content"]
