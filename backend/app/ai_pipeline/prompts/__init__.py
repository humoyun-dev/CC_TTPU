"""AI promptlari uchun umumiy yordamchilar."""
from __future__ import annotations

_LANG_NAME = {"uz": "o'zbek", "ru": "rus", "en": "ingliz"}


def lang_name(language: str | None) -> str:
    """Til kodi (UZ/uz/ru/EN...) -> promptda ishlatiladigan nom."""
    return _LANG_NAME.get((language or "uz").strip().lower(), _LANG_NAME["uz"])


def chat_system(system: str | None, language: str) -> str:
    """Chat tizim ko'rsatmasi + javob tili — Gemini va Claude uchun bir xil (qaror LI)."""
    return f"{(system + chr(10)) if system else ''}Javobni {lang_name(language)} tilida ber."


def resume_prompt(language: str) -> str:
    """CV o'qish ko'rsatmasi (fayl yoki matndan keyin) — ikkala provayder uchun bir xil."""
    return (
        "Ushbu CV'ni strukturaga ajrating va ATS mosligini 0-100 oralig'ida baholang. "
        f"summary maydonini {lang_name(language)} tilida yozing. "
        "Faqat berilgan JSON sxema bo'yicha javob bering."
    )
