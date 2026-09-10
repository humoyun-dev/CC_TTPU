"""AI promptlari uchun umumiy yordamchilar."""
from __future__ import annotations

_LANG_NAME = {"uz": "o'zbek", "ru": "rus", "en": "ingliz"}


def lang_name(language: str | None) -> str:
    """Til kodi (UZ/uz/ru/EN...) -> promptda ishlatiladigan nom."""
    return _LANG_NAME.get((language or "uz").strip().lower(), _LANG_NAME["uz"])
