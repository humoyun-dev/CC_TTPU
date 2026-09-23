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

    return BudgetedProvider(GeminiProvider())
