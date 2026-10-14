"""Zaxira zanjiri — provayderlarni navbatma-navbat sinaydi (qaror LI).

Tartib: Gemini (o'z model zanjiri bilan, qaror LD) -> Claude Haiku -> Claude Sonnet. Gemini'ning
HAR QANDAY xatosi zaxiraga o'tkazadi; zaxiradagi `FatalAIError` (so'rovning o'zi noto'g'ri) zanjirni
to'xtatadi — keyingi model ham rad etadi, faqat pul ketadi. `ProviderSkipped` (kunlik chegara,
vazifa istisnosi) — jim o'tkaziladi, OLDINGI xato saqlanadi: chaqiruvchi haqiqiy sababni ko'radi.

Embedding faqat asosiy provayderda: boshqa model — boshqa vektor fazosi, aralashtirib bo'lmaydi.
"""
from __future__ import annotations

import logging

from app.ai_pipeline import budget
from app.ai_pipeline.base import AIProvider, FatalAIError, ProviderSkipped

logger = logging.getLogger("ttpu.ai.fallback")


class FallbackProvider(AIProvider):
    def __init__(self, primary: AIProvider, backups: list[AIProvider]) -> None:
        self._primary = primary
        self._backups = backups
        self.name = "fallback:" + ",".join(p.name for p in (primary, *backups))

    async def _run(self, method: str, **kw):
        last: Exception | None = None
        for p in (self._primary, *self._backups):
            try:
                result = await getattr(p, method)(**kw)
            except ProviderSkipped as exc:
                logger.info("AI %s: %s o'tkazib yuborildi (%s)", method, p.name, exc)
                continue
            except FatalAIError:
                raise
            except Exception as exc:  # noqa: BLE001 — keyingi provayder yordam berishi mumkin
                logger.warning("AI %s: %s ishlamadi (%s: %s) -> keyingisi",
                               method, p.name, type(exc).__name__, exc)
                last = exc
                continue
            await budget.record_served(getattr(p, "model", None) or p.name)
            return result
        if last is None:  # mantiqan: asosiy provayder har doim sinaladi
            raise RuntimeError(f"AI {method}: hech bir provayder bajarmadi")
        raise last

    async def verify_document(self, **kw):
        return await self._run("verify_document", **kw)

    async def parse_resume(self, **kw):
        return await self._run("parse_resume", **kw)

    async def embed_text(self, text: str):
        return await self._primary.embed_text(text)

    async def score_candidate(self, **kw):
        return await self._run("score_candidate", **kw)

    async def review_cv(self, **kw):
        return await self._run("review_cv", **kw)

    async def chat(self, **kw):
        return await self._run("chat", **kw)
