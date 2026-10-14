"""Claude (Anthropic) provayderi — Gemini'ning zaxirasi (qaror LI).

Bitta model bilan ishlaydi; zanjirni (`FallbackProvider`) fabrika quradi: Gemini -> Haiku -> Sonnet.
Eng arzon sozlama: moslashuvchan o'ylash, kuch `low`. Harorat YUBORILMAYDI — Haiku 5.5 / Sonnet 5.5
standartdan boshqa qiymatni 400 bilan rad etadi. Promptlar va javob sxemalari Gemini bilan umumiy.

Tuzilgan javob `messages.create` + `output_config.format` bilan olinadi va QO'LDA tekshiriladi
(`messages.parse` emas): `parse` sxemaga mos kelmagan matnda `usage` hisoblanishidan OLDIN
`ValidationError` ko'taradi — pul ketadi, lekin sarfda ko'rinmasdi (review, qaror LI).

Xatolar: so'rovning o'zi noto'g'ri (400/413, kalit 401/403, o'qilmaydigan fayl) — `FatalAIError`,
zanjir to'xtaydi (boshqa model ham rad etadi, faqat pul ketadi). Rad etish, uzilgan yoki sxemaga
mos kelmagan javob, 404/429/5xx, tarmoq — oddiy xato: zanjir keyingi modelga o'tadi.
"""
from __future__ import annotations

import base64

import anthropic
from pydantic import TypeAdapter, ValidationError

from app.ai_pipeline import budget
from app.ai_pipeline.base import AIProvider, FatalAIError, ProviderSkipped
from app.ai_pipeline.output_schemas import CVReviewOut, DocumentOut, MatchOut, ResumeOut
from app.ai_pipeline.prompts import chat_system, resume_prompt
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

_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}
_FATAL_STATUS = {400, 401, 403, 413}
# Moslashuvchan o'ylash tokenlari ham shu chegara ICHIDA: 4096 da uzun CV tahlili uzilib,
# Sonnet'ga (20x narx) o'tardi. Faqat ishlatilgani to'lanadi; timeout 60 s aniq berilgan.
_MAX_TOKENS = 16000
_EFFORT = "low"


def _file_block(data: bytes, mime: str) -> dict:
    b64 = base64.standard_b64encode(data).decode()
    if mime == "application/pdf":
        return {"type": "document", "source": {"type": "base64", "media_type": mime, "data": b64}}
    if mime in _IMAGE_TYPES:
        return {"type": "image", "source": {"type": "base64", "media_type": mime, "data": b64}}
    raise FatalAIError(f"Claude bu fayl turini o'qimaydi: {mime}")


def _turns(messages: list[ChatMessage]) -> list[dict]:
    """Claude navbati: birinchisi user, rollar almashadi. Server oynasi (`turns[-window:]`)
    yordamchi xabari bilan boshlanishi mumkin — u tashlanadi; ketma-ket bir xil rollar birlashadi."""
    out: list[dict] = []
    for m in messages:
        role = "assistant" if m.role in ("assistant", "model") else "user"
        if not out and role == "assistant":
            continue
        if out and out[-1]["role"] == role:
            out[-1]["content"] += "\n\n" + m.content
        else:
            out.append({"role": role, "content": m.content})
    if not out:
        raise FatalAIError("chat: foydalanuvchi xabari yo'q")
    return out


class AnthropicProvider(AIProvider):
    def __init__(
        self,
        model: str,
        *,
        daily_limit: int | None = None,
        skip_tasks: frozenset[str] = frozenset(),
        client=None,
    ) -> None:
        self.model = model
        self.name = f"anthropic:{model}"
        self._limit = daily_limit
        self._skip = skip_tasks
        self._client = client or anthropic.AsyncAnthropic(
            api_key=settings.ANTHROPIC_API_KEY, timeout=60.0, max_retries=1
        )

    async def _call(self, task: str, *, messages: list, system: str | None = None, output=None):
        """`output` berilsa — tekshirilgan sxema obyekti, aks holda xom javob (chat)."""
        if task in self._skip:
            raise ProviderSkipped(f"{self.model}: {task} bu modelda emas (ANTHROPIC_SONNET_TASKS)")
        if self._limit is not None and not await budget.take_slot(self.model, self._limit):
            raise ProviderSkipped(f"{self.model}: kunlik chegara ({self._limit})")
        config: dict = {"effort": _EFFORT}
        if output is not None:
            # `messages.parse` bilan bir xil sxema (SDK'ning o'z o'zgartirishi).
            config["format"] = {
                "type": "json_schema",
                "schema": anthropic.transform_schema(TypeAdapter(output).json_schema()),
            }
        kw: dict = {
            "model": self.model, "max_tokens": _MAX_TOKENS, "messages": messages,
            "thinking": {"type": "adaptive"}, "output_config": config,
        }
        if system:
            kw["system"] = system
        try:
            resp = await self._client.messages.create(**kw)
        except anthropic.APIStatusError as exc:
            if exc.status_code in _FATAL_STATUS:
                raise FatalAIError(f"Claude {self.model}: {exc.status_code} {exc}") from exc
            raise
        # Hisob TEKSHIRUVDAN OLDIN: uzilgan yoki sxemaga mos kelmagan javob uchun ham pul ketdi.
        await budget.record_tokens(self.model, resp.usage.input_tokens, resp.usage.output_tokens)
        if resp.stop_reason in ("refusal", "max_tokens"):
            raise RuntimeError(f"Claude {self.model} javobi to'liq emas: {resp.stop_reason}")
        if output is None:
            return resp
        text = next((b.text for b in resp.content if getattr(b, "type", None) == "text"), "")
        if not text:
            raise RuntimeError(f"Claude {self.model} bo'sh javob qaytardi")
        try:
            return output.model_validate_json(text)
        except ValidationError as exc:
            raise RuntimeError(f"Claude {self.model} sxemaga mos javob bermadi") from exc

    async def verify_document(
        self, *, file_bytes: bytes, mime_type: str, doc_type: DocType, language: str = "uz"
    ) -> DocumentVerificationResult:
        content = [_file_block(file_bytes, mime_type),
                   {"type": "text", "text": verification_prompt(doc_type, language)}]
        out = await self._call(
            "verify_document", messages=[{"role": "user", "content": content}], output=DocumentOut)
        return DocumentVerificationResult(**out.model_dump(), raw=out.model_dump(mode="json"))

    async def parse_resume(
        self,
        *,
        file_bytes: bytes | None = None,
        text: str | None = None,
        mime_type: str | None = None,
        language: str = "uz",
    ) -> ResumeParseResult:
        if file_bytes is None and text is None:
            raise FatalAIError("parse_resume: file_bytes yoki text kerak")
        content: list = []
        if file_bytes is not None:
            content.append(_file_block(file_bytes, mime_type or "application/pdf"))
        if text is not None:
            content.append({"type": "text", "text": text})
        content.append({"type": "text", "text": resume_prompt(language)})
        out = await self._call(
            "parse_resume", messages=[{"role": "user", "content": content}], output=ResumeOut)
        return ResumeParseResult(**out.model_dump(), raw=out.model_dump(mode="json"))

    async def embed_text(self, text: str) -> list[float]:
        raise NotImplementedError("Anthropic'da embedding yo'q — embedding faqat Gemini'da (qaror LI)")

    async def score_candidate(
        self, *, job_context: dict, candidate_context: dict, language: str = "uz"
    ) -> CandidateMatchResult:
        prompt = match_user_prompt(job_context=job_context, candidate_context=candidate_context,
                                   language=language)
        out = await self._call(
            "score_candidate", messages=[{"role": "user", "content": prompt}],
            system=MATCH_SYSTEM, output=MatchOut)
        return CandidateMatchResult(**out.model_dump())

    async def review_cv(
        self, *, cv_context: dict, job_context: dict | None = None, language: str = "uz"
    ) -> CVReviewResult:
        prompt = cv_review_prompt(cv_context=cv_context, job_context=job_context, language=language)
        out = await self._call(
            "review_cv", messages=[{"role": "user", "content": prompt}],
            system=CV_REVIEW_SYSTEM, output=CVReviewOut)
        return CVReviewResult(**out.model_dump())

    async def chat(
        self,
        *,
        messages: list[ChatMessage],
        system: str | None = None,
        language: str = "uz",
        temperature: float | None = None,   # Claude'ga yuborilmaydi (yuqoridagi izoh)
    ) -> str:
        resp = await self._call("chat", messages=_turns(messages), system=chat_system(system, language))
        text = "".join(b.text for b in resp.content if getattr(b, "type", None) == "text").strip()
        if not text:
            raise RuntimeError(f"Claude {self.model} bo'sh javob qaytardi")
        return text
