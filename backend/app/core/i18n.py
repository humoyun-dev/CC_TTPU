"""Uch tilli (uz/ru/en) statik matnlar — foydalanuvchiga ko'rinadigan xabarlar.

AI generatsiya qiladigan matn (rad sababi, chat javobi, skill-gap) bu yerga
KIRMAYDI — u AIProvider metodlariga `language` sifatida uzatiladi va model o'zi
kerakli tilda javob beradi.

Kalit topilmasa: default til (UZ) katalogiga, u ham bo'lmasa kalitning o'ziga
qaytadi (jim tushmaydi — kod review'da ko'rinadi).
"""
from __future__ import annotations

import json
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path

from app.models.enums import UserLanguage

_LOCALES_DIR = Path(__file__).resolve().parent.parent / "locales"
_DEFAULT = UserLanguage.UZ

# Joriy HTTP so'rovining tili (`Accept-Language`, main.py middleware'i o'rnatadi).
# `t()` til BERILMAGANDA shunga tushadi. Ilgari tilsiz chaqiruv har doim
# o'zbekcha edi: rus tilidagi xodim login xatosini o'zbekcha ko'rardi, garchi
# UI `Accept-Language: ru` yuborsa ham. So'rovdan tashqarida (Celery, bot) —
# `None`, ya'ni oldingidek standart til.
_request_lang: ContextVar[UserLanguage | None] = ContextVar("request_lang", default=None)


def set_request_language(header: str | None):
    """So'rov tilini o'rnatadi; `reset_request_language` uchun token qaytaradi."""
    return _request_lang.set(normalize_lang(header) if header else None)


def reset_request_language(token) -> None:
    _request_lang.reset(token)


def request_language_or(fallback: str | UserLanguage | None) -> UserLanguage:
    """Foydalanuvchining O'ZIGA qaytadigan javob tili.

    Web so'rovida — UI tili (`Accept-Language`); bot so'rovida sarlavha yo'q —
    profil tili. Ilgari "keyingi qadamlar" har doim profil tilida edi: rus
    tilidagi sahifada o'zbekcha maslahatlar chiqardi (E2E sinovi, 2026-09-30).
    BOSHQA odamga yoziladigan matnda (bildirishnoma) ishlatilmaydi.
    """
    return _request_lang.get() or normalize_lang(fallback)


@lru_cache(maxsize=len(UserLanguage))
def _catalog(lang_value: str) -> dict[str, str]:
    path = _LOCALES_DIR / f"{lang_value.lower()}.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def namespaces() -> frozenset[str]:
    """Kalitlarning birinchi bo'lagi (`notify`, `doctype`, ...) — UZ katalogidan."""
    return frozenset(k.split(".", 1)[0] for k in _catalog("UZ"))


def normalize_lang(value: str | UserLanguage | None) -> UserLanguage:
    """Profil qiymati yoki `Accept-Language` sarlavhasidan UserLanguage aniqlaydi."""
    if isinstance(value, UserLanguage):
        return value
    if not value:
        return _DEFAULT
    # `Accept-Language: fr, ru;q=0.9` — birinchisi qo'llab-quvvatlanmasa
    # keyingisi (q bo'yicha) olinadi; ilgari faqat birinchisiga qaralardi.
    ranked = []
    for i, part in enumerate(value.split(",")):
        tag, _, params = part.strip().partition(";")
        q = 1.0
        name, _, raw_q = params.replace(" ", "").lower().partition("=")
        if name == "q":
            try:
                q = float(raw_q)
            except ValueError:
                q = 0.0
        if q <= 0:
            continue  # q=0 — "bu til qabul qilinmaydi" (RFC 9110)
        ranked.append((-q, i, tag.split("-")[0].strip().upper()))
    for _, _, code in sorted(ranked):
        try:
            return UserLanguage(code)
        except ValueError:
            continue
    return _DEFAULT


def t(key: str, lang: str | UserLanguage | None = None, /, **kwargs: object) -> str:
    lang_e = normalize_lang(lang if lang is not None else _request_lang.get())
    text = (
        _catalog(lang_e.value).get(key)
        or _catalog(_DEFAULT.value).get(key)
        or key
    )
    return text.format(**kwargs) if kwargs else text
