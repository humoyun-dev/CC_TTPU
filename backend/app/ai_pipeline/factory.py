"""AI provayder fabrikasi — `settings.AI_PROVIDER` bo'yicha bittasini tanlaydi."""
from __future__ import annotations

from functools import lru_cache

from app.ai_pipeline.base import AIProvider
from app.core.config import settings


@lru_cache
def get_ai_provider() -> AIProvider:
    if settings.AI_PROVIDER == "local":
        from app.ai_pipeline.providers.local import LocalProvider

        return LocalProvider()

    from app.ai_pipeline.providers.gemini import GeminiProvider

    return GeminiProvider()
