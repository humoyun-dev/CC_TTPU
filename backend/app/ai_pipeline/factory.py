"""AI provayder fabrikasi — `settings.AI_PROVIDER` bo'yicha bittasini tanlaydi."""
from __future__ import annotations

from functools import lru_cache

from app.ai_pipeline.base import AIProvider
from app.core.config import settings


@lru_cache
def get_ai_provider() -> AIProvider:
    """Provayder + BYUDJET qatlami.

    O'rash SHU YERDA: bu yagona joy — barcha chaqiruvchilar provayderni
    aynan shundan oladi. Har chaqiruv joyida sanashga urinish esa
    birortasini jimgina o'tkazib yuborardi.
    """
    from app.ai_pipeline.budget import BudgetedProvider

    if settings.AI_PROVIDER == "local":
        from app.ai_pipeline.providers.local import LocalProvider

        return BudgetedProvider(LocalProvider())

    from app.ai_pipeline.providers.gemini import GeminiProvider

    if not settings.ANTHROPIC_API_KEY:
        return BudgetedProvider(GeminiProvider())

    # Qaror LI: Gemini asosiy, Claude zaxira — avval arzon Haiku, oxirgi chora Sonnet.
    from app.ai_pipeline.fallback import FallbackProvider
    from app.ai_pipeline.providers.anthropic import AnthropicProvider

    strong = settings.ANTHROPIC_STRONG_MODEL
    backups = [AnthropicProvider(
        settings.ANTHROPIC_CHEAP_MODEL,
        # Sonnet bo'lmasa Haiku hech narsani chetlamaydi — aks holda vazifa zaxirasiz qolardi.
        skip_tasks=settings.anthropic_sonnet_tasks if strong else frozenset(),
    )]
    if strong:
        backups.append(AnthropicProvider(strong, daily_limit=settings.ANTHROPIC_SONNET_DAILY_LIMIT))
    return BudgetedProvider(FallbackProvider(GeminiProvider(), backups))
