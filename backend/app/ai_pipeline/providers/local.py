"""Lokal AI provayderi — vLLM / Ollama (OpenAI-mos endpoint).

Maqsad: universitet qat'iy yopiq rejimni talab qilsa, `AI_PROVIDER=local` bilan
butun tizimni o'zgartirmasdan lokal modellarga o'tish. Barcha metodlar OpenAI-mos
`/chat/completions` (+ `/embeddings`) orqali ishlaydi; multimodal metodlar
`image_url` data-URI va `response_format=json_object` dan foydalanadi.

Eslatma: lokal Vision modeli (masalan Qwen2-VL) va JSON rejimi zarur; jonli
muhitда `LOCAL_AI_*` sozlamalari bilan tekshiriladi.
"""
from __future__ import annotations

import base64
import json

import httpx

from app.ai_pipeline.base import AIProvider
from app.ai_pipeline.prompts import lang_name
from app.ai_pipeline.prompts.assistant import CV_REVIEW_SYSTEM, cv_review_prompt
from app.ai_pipeline.prompts.shortlisting import SYSTEM as MATCH_SYSTEM
from app.ai_pipeline.prompts.shortlisting import match_user_prompt
from app.ai_pipeline.prompts.verification import verification_prompt
from app.ai_pipeline.schemas import (
    CandidateMatchResult,
    ChatMessage,
    CVReviewResult,
    DocumentVerificationResult,
    ResumeParseResult,
)
from app.core.config import settings
from app.models.enums import DocType

_DOC_JSON = (
    'Faqat JSON qaytaring: {"certificate_type": str, "extracted_name": str|null, '
    '"serial_number": str|null, "score_or_grade": str|null, "issue_date": '
    '"YYYY-MM-DD"|null, "expiry_date": "YYYY-MM-DD"|null, "is_visually_tampered": '
    'bool, "anomaly_reason": str|null, "confidence_score": 0..100, '
    '"language_code": str|null, "cefr_level": "A1".."C2"|null, '
    '"organization": str|null, "position": str|null}'
)
_RESUME_JSON = (
    'Faqat JSON qaytaring: {"full_name": str|null, "emails": [str], "phones": [str], '
    '"skills": [str], "languages": [str], "education": [str], "projects": [str], '
    '"ats_score": 0..100|null, "summary": str|null}'
)


def _l2_normalize(vec: list[float]) -> list[float]:
    import math

    norm = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [x / norm for x in vec]


def _data_uri(file_bytes: bytes, mime_type: str) -> str:
    return f"data:{mime_type or 'application/octet-stream'};base64,{base64.b64encode(file_bytes).decode()}"


class LocalProvider(AIProvider):
    name = "local"

    def __init__(self) -> None:
        self._base_url = settings.LOCAL_AI_BASE_URL.rstrip("/")
        self._model = settings.LOCAL_AI_MODEL
        self._embed_model = settings.LOCAL_EMBEDDING_MODEL

    async def _chat_json(
        self, messages: list[dict], *, timeout: float = 90, temperature: float = 0.1
    ) -> dict:
        async with httpx.AsyncClient(base_url=self._base_url, timeout=timeout) as client:
            r = await client.post(
                "/chat/completions",
                json={
                    "model": self._model,
                    "messages": messages,
                    "temperature": temperature,
                    "response_format": {"type": "json_object"},
                },
            )
            r.raise_for_status()
            content = r.json()["choices"][0]["message"]["content"]
        return json.loads(content)

    async def verify_document(
        self, *, file_bytes: bytes, mime_type: str, doc_type: DocType, language: str = "uz"
    ) -> DocumentVerificationResult:
        data = await self._chat_json(
            [
                {"role": "system", "content": verification_prompt(doc_type, language)},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": _DOC_JSON},
                        {"type": "image_url", "image_url": {"url": _data_uri(file_bytes, mime_type)}},
                    ],
                },
            ],
            temperature=settings.AI_VERIFY_TEMPERATURE,
        )
        data.setdefault("confidence_score", 0.0)
        return DocumentVerificationResult(**data, raw=data)

    async def parse_resume(
        self,
        *,
        file_bytes: bytes | None = None,
        text: str | None = None,
        mime_type: str | None = None,
        language: str = "uz",
    ) -> ResumeParseResult:
        if file_bytes is None and text is None:
            raise ValueError("parse_resume: file_bytes yoki text kerak")
        parts: list[dict] = [
            {"type": "text", "text": f"CV'ni strukturaga ajrating. summary'ni {lang_name(language)} "
             f"tilida yozing. {_RESUME_JSON}"}
        ]
        if file_bytes is not None:
            parts.append(
                {"type": "image_url", "image_url": {"url": _data_uri(file_bytes, mime_type or "application/pdf")}}
            )
        if text is not None:
            parts.append({"type": "text", "text": text})
        data = await self._chat_json(
            [{"role": "user", "content": parts}], temperature=settings.AI_PARSE_TEMPERATURE
        )
        return ResumeParseResult(**data, raw=data)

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
        data = await self._chat_json(
            [
                {"role": "system", "content": MATCH_SYSTEM},
                {
                    "role": "user",
                    "content": match_user_prompt(
                        job_context=job_context,
                        candidate_context=candidate_context,
                        language=language,
                    )
                    + '\nFaqat JSON: {"semantic_score": 0..100, "reasoning": str, '
                    '"matched_skills": [str], "missing_skills": [str]}',
                },
            ],
            temperature=settings.AI_SHORTLIST_TEMPERATURE,
        )
        return CandidateMatchResult(**data)

    async def review_cv(
        self, *, cv_context: dict, job_context: dict | None = None, language: str = "uz"
    ) -> CVReviewResult:
        data = await self._chat_json(
            [
                {"role": "system", "content": CV_REVIEW_SYSTEM},
                {
                    "role": "user",
                    "content": cv_review_prompt(
                        cv_context=cv_context, job_context=job_context, language=language
                    )
                    + '\nFaqat JSON: {"summary": str, "issues": [{"section": str, '
                    '"problem": str, "suggestion": str}], "skills_to_highlight": [str], '
                    '"skills_to_learn": [str]}',
                },
            ],
            temperature=settings.AI_SKILLGAP_TEMPERATURE,
        )
        return CVReviewResult(**data)

    async def chat(
        self,
        *,
        messages: list[ChatMessage],
        system: str | None = None,
        language: str = "uz",
        temperature: float | None = None,
    ) -> str:
        sys_instr = f"{(system + chr(10)) if system else ''}Javobni {lang_name(language)} tilida ber."
        payload_msgs = [{"role": "system", "content": sys_instr}] + [
            {"role": m.role, "content": m.content} for m in messages
        ]
        async with httpx.AsyncClient(base_url=self._base_url, timeout=60) as client:
            r = await client.post(
                "/chat/completions",
                json={
                    "model": self._model,
                    "messages": payload_msgs,
                    "temperature": settings.AI_CHAT_TEMPERATURE if temperature is None else temperature,
                },
            )
            r.raise_for_status()
            return r.json()["choices"][0]["message"]["content"]
