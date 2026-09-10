"""Google Gemini provayderi (Google Gen AI SDK — `google-genai`).

Eslatma: SDK yuzasi (`client.aio.models.generate_content`, `embed_content`,
`response.parsed`) o'rnatilgan `google-genai` versiyasiga qarab tekshirilsin —
https://googleapis.github.io/python-genai/
"""
from __future__ import annotations

import json
import math
from datetime import date

from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from app.ai_pipeline.base import AIProvider
from app.ai_pipeline.prompts import lang_name
from app.ai_pipeline.prompts.shortlisting import SYSTEM as MATCH_SYSTEM
from app.ai_pipeline.prompts.shortlisting import match_user_prompt
from app.ai_pipeline.prompts.verification import verification_prompt
from app.ai_pipeline.schemas import (
    CandidateMatchResult,
    ChatMessage,
    DocumentVerificationResult,
    ResumeParseResult,
)
from app.core.config import settings
from app.models.enums import DocType


# ── Gemini tomonidan qaytariladigan strukturaviy sxemalar ──────────────────
class _GDoc(BaseModel):
    certificate_type: str
    extracted_name: str | None = None
    serial_number: str | None = None
    score_or_grade: str | None = None
    issue_date: date | None = None
    expiry_date: date | None = None
    is_visually_tampered: bool = False
    anomaly_reason: str | None = None
    confidence_score: float = Field(ge=0, le=100)


class _GResume(BaseModel):
    full_name: str | None = None
    emails: list[str] = Field(default_factory=list)
    phones: list[str] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    languages: list[str] = Field(default_factory=list)
    education: list[str] = Field(default_factory=list)
    projects: list[str] = Field(default_factory=list)
    ats_score: float | None = None
    summary: str | None = None


class _GMatch(BaseModel):
    semantic_score: float = Field(ge=0, le=100)
    reasoning: str
    matched_skills: list[str] = Field(default_factory=list)
    missing_skills: list[str] = Field(default_factory=list)


def _l2_normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [x / norm for x in vec]


class GeminiProvider(AIProvider):
    name = "gemini"

    def __init__(self) -> None:
        self._client = genai.Client(api_key=settings.GEMINI_API_KEY)
        self._model = settings.GEMINI_MODEL
        self._embed_model = settings.GEMINI_EMBEDDING_MODEL

    async def verify_document(
        self, *, file_bytes: bytes, mime_type: str, doc_type: DocType, language: str = "uz"
    ) -> DocumentVerificationResult:
        resp = await self._client.aio.models.generate_content(
            model=self._model,
            contents=[
                types.Part.from_bytes(data=file_bytes, mime_type=mime_type),
                verification_prompt(doc_type, language),
            ],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=_GDoc,
                temperature=0.1,
            ),
        )
        parsed: _GDoc = resp.parsed or _GDoc(**json.loads(resp.text))
        return DocumentVerificationResult(**parsed.model_dump(), raw=json.loads(resp.text))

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
        lang = lang_name(language)
        contents: list = []
        if file_bytes is not None:
            contents.append(types.Part.from_bytes(data=file_bytes, mime_type=mime_type or "application/pdf"))
        if text is not None:
            contents.append(text)
        contents.append(
            "Ushbu CV'ni strukturaga ajrating va ATS mosligini 0-100 oralig'ida baholang. "
            f"summary maydonini {lang} tilida yozing. "
            "Faqat berilgan JSON sxema bo'yicha javob bering."
        )
        resp = await self._client.aio.models.generate_content(
            model=self._model,
            contents=contents,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=_GResume,
                temperature=0.2,
            ),
        )
        parsed: _GResume = resp.parsed or _GResume(**json.loads(resp.text))
        return ResumeParseResult(**parsed.model_dump(), raw=json.loads(resp.text))

    async def embed_text(self, text: str) -> list[float]:
        resp = await self._client.aio.models.embed_content(
            model=self._embed_model,
            contents=text,
            config=types.EmbedContentConfig(output_dimensionality=settings.EMBEDDING_DIM),
        )
        values = list(resp.embeddings[0].values)
        # gemini-embedding-001: 3072'dan kichik o'lchamlar L2-normalizatsiya talab qiladi
        return _l2_normalize(values)

    async def score_candidate(
        self, *, job_context: dict, candidate_context: dict, language: str = "uz"
    ) -> CandidateMatchResult:
        resp = await self._client.aio.models.generate_content(
            model=self._model,
            contents=match_user_prompt(
                job_context=job_context, candidate_context=candidate_context, language=language
            ),
            config=types.GenerateContentConfig(
                system_instruction=MATCH_SYSTEM,
                response_mime_type="application/json",
                response_schema=_GMatch,
                temperature=0.2,
            ),
        )
        parsed: _GMatch = resp.parsed or _GMatch(**json.loads(resp.text))
        return CandidateMatchResult(**parsed.model_dump())

    async def chat(
        self, *, messages: list[ChatMessage], system: str | None = None, language: str = "uz"
    ) -> str:
        contents = [
            types.Content(role="user" if m.role == "user" else "model",
                          parts=[types.Part.from_text(text=m.content)])
            for m in messages
        ]
        sys_instr = f"{(system + chr(10)) if system else ''}Javobni {lang_name(language)} tilida ber."
        resp = await self._client.aio.models.generate_content(
            model=self._model,
            contents=contents,
            config=types.GenerateContentConfig(system_instruction=sys_instr),
        )
        return resp.text or ""
