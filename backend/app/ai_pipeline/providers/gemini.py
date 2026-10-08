"""Google Gemini provayderi (Google Gen AI SDK — `google-genai`).

Model almashish (`_generate`, qaror LD): vazifa o'z ZANJIRIDAN boshlaydi va
404 (yopilgan model) / 429 RESOURCE_EXHAUSTED / 5xx / tarmoq uzilishida zanjirdagi
keyingi modelga o'tadi. 4xx (400 INVALID_ARGUMENT, 403) — modelni almashtirish
befoyda, to'g'ridan-to'g'ri raise qilinadi.
  - og'ir   (verify_document, score_candidate) -> GEMINI_MODELS
  - yengil  (parse_resume, review_cv, chat)    -> GEMINI_LIGHT_MODELS

429 / 404 olgan model bir muddat CHETLAB o'tiladi (`_cooldown`): kvotasi tugagan
modelga har chaqiruvda qayta urilish faqat kechikish va byudjet sanog'i.
"""
from __future__ import annotations

import json
import logging
import math
from datetime import date
from time import monotonic

import httpx
from google import genai
from google.genai import types
from google.genai.errors import APIError
from pydantic import BaseModel, Field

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

logger = logging.getLogger("ttpu.gemini")

# Keyingi modelga o'tishga arziydigan HTTP kodlari: yuklama / server / vaqtinchalik,
# 404 esa — model Google tomonidan yopilgan (qaror KP: bitta yopilgan model
# butun AI'ni to'xtatgan edi).
_RETRYABLE = {404, 429, 500, 502, 503, 504}

# Model -> qachongacha chetlab o'tiladi (monotonic soniya).
# ponytail: jarayon xotirasida — har uvicorn/worker jarayoni 429 ni o'zi bir
# marta ko'radi; jarayonlar ko'payib bu sezilsa Redis'ga ko'chiriladi.
_cooldown: dict[str, float] = {}


def _cooldown_seconds(exc: APIError) -> int:
    # Yopilgan model (404) qaytmaydi; kunlik kvota tugagan bo'lsa (quotaId
    # "...PerDay...") daqiqalik kutish befoyda — har daqiqa yana rad javobi.
    return 3600 if exc.code == 404 or "PerDay" in str(exc) else 60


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
    language_code: str | None = None
    cefr_level: str | None = None
    organization: str | None = None
    position: str | None = None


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


class _GCVIssue(BaseModel):
    section: str
    problem: str
    suggestion: str


class _GCVReview(BaseModel):
    summary: str
    issues: list[_GCVIssue] = Field(default_factory=list)
    skills_to_highlight: list[str] = Field(default_factory=list)
    skills_to_learn: list[str] = Field(default_factory=list)


def _l2_normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [x / norm for x in vec]


def _payload(resp: object) -> dict:
    """Strukturaviy javob dict'i (JSON-xavfsiz — date -> ISO). Model SAFETY/
    RECITATION/MAX_TOKENS bilan tugatسa `resp.parsed` va `resp.text` ikkаласi
    ham None bo'lади -> aniq xato."""
    parsed = getattr(resp, "parsed", None)
    if parsed is not None:
        return parsed.model_dump(mode="json")  # date/enum -> JSONB-ga yoziladigan
    text = getattr(resp, "text", None)
    if text:
        return json.loads(text)
    fr = getattr(resp, "candidates", None)
    raise RuntimeError(f"Gemini bo'sh javob qaytardi (finish_reason: {fr})")


class GeminiProvider(AIProvider):
    name = "gemini"

    def __init__(self) -> None:
        self._client = genai.Client(api_key=settings.GEMINI_API_KEY)
        self._embed_model = settings.GEMINI_EMBEDDING_MODEL

    async def _generate(self, *, contents, config, heavy: bool = False):
        """generate_content — zanjir bo'ylab: 404/429/5xx/tarmoq xatosida keyingi model."""
        chain = settings.gemini_models if heavy else settings.gemini_light_models
        now = monotonic()
        # Hammasi chetlatilgan bo'lsa ham to'liq zanjir sinaladi — urinmasdan
        # rad etish hozirgidan yomonroq bo'lardi.
        models = [m for m in chain if _cooldown.get(m, 0) <= now] or chain
        last: Exception | None = None
        for i, model in enumerate(models):
            try:
                return await self._client.aio.models.generate_content(
                    model=model, contents=contents, config=config
                )
            except APIError as exc:
                code = getattr(exc, "code", None)
                if code in (404, 429):
                    _cooldown[model] = monotonic() + _cooldown_seconds(exc)
                if i + 1 < len(models) and code in _RETRYABLE:
                    logger.warning("Gemini %s (%s) -> %s", model, code, models[i + 1])
                    last = exc
                    continue
                raise
            except (httpx.TransportError, httpx.TimeoutException) as exc:  # tarmoq
                if i + 1 < len(models):
                    logger.warning("Gemini %s tarmoq xatosi -> %s: %s", model, models[i + 1], exc)
                    last = exc
                    continue
                raise  # oxirgi model — tarmoq xatosini uzatamiz (avval `raise None` bo'lardi)
        assert last is not None  # noqa: S101 — mantiqan bu yerga yetib kelmaydi
        raise last

    async def verify_document(
        self, *, file_bytes: bytes, mime_type: str, doc_type: DocType, language: str = "uz"
    ) -> DocumentVerificationResult:
        resp = await self._generate(
            contents=[
                types.Part.from_bytes(data=file_bytes, mime_type=mime_type),
                verification_prompt(doc_type, language),
            ],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=_GDoc,
                temperature=settings.AI_VERIFY_TEMPERATURE,
            ),
            heavy=True,
        )
        data = _payload(resp)
        return DocumentVerificationResult(**_GDoc(**data).model_dump(), raw=data)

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
        resp = await self._generate(
            contents=contents,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=_GResume,
                temperature=settings.AI_PARSE_TEMPERATURE,
            ),
        )
        data = _payload(resp)
        return ResumeParseResult(**_GResume(**data).model_dump(), raw=data)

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
        resp = await self._generate(
            contents=match_user_prompt(
                job_context=job_context, candidate_context=candidate_context, language=language
            ),
            config=types.GenerateContentConfig(
                system_instruction=MATCH_SYSTEM,
                response_mime_type="application/json",
                response_schema=_GMatch,
                temperature=settings.AI_SHORTLIST_TEMPERATURE,
            ),
            heavy=True,
        )
        return CandidateMatchResult(**_GMatch(**_payload(resp)).model_dump())

    async def review_cv(
        self, *, cv_context: dict, job_context: dict | None = None, language: str = "uz"
    ) -> CVReviewResult:
        resp = await self._generate(
            contents=cv_review_prompt(
                cv_context=cv_context, job_context=job_context, language=language
            ),
            config=types.GenerateContentConfig(
                system_instruction=CV_REVIEW_SYSTEM,
                response_mime_type="application/json",
                response_schema=_GCVReview,
                temperature=settings.AI_SKILLGAP_TEMPERATURE,
            ),
        )
        return CVReviewResult(**_GCVReview(**_payload(resp)).model_dump())

    async def chat(
        self,
        *,
        messages: list[ChatMessage],
        system: str | None = None,
        language: str = "uz",
        temperature: float | None = None,
    ) -> str:
        contents = [
            types.Content(role="user" if m.role == "user" else "model",
                          parts=[types.Part.from_text(text=m.content)])
            for m in messages
        ]
        sys_instr = f"{(system + chr(10)) if system else ''}Javobni {lang_name(language)} tilida ber."
        resp = await self._generate(
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=sys_instr,
                temperature=settings.AI_CHAT_TEMPERATURE if temperature is None else temperature,
            ),
        )
        if not resp.text:
            fr = getattr(resp, "candidates", None)
            raise RuntimeError(f"Gemini bo'sh javob qaytardi (finish_reason: {fr})")
        return resp.text
