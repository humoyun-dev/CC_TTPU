"""Uch tilli (uz/ru/en) statik matnlar — foydalanuvchiga ko'rinadigan xabarlar.

AI generatsiya qiladigan matn (rad sababi, chat javobi, skill-gap) bu yerga
KIRMAYDI — u AIProvider metodlariga `language` sifatida uzatiladi va model o'zi
kerakli tilda javob beradi.

Kalit topilmasa: default til (UZ) katalogiga, u ham bo'lmasa kalitning o'ziga
qaytadi (jim tushmaydi — kod review'da ko'rinadi).
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from app.models.enums import UserLanguage

_LOCALES_DIR = Path(__file__).resolve().parent.parent / "locales"
_DEFAULT = UserLanguage.UZ


@lru_cache(maxsize=len(UserLanguage))
def _catalog(lang_value: str) -> dict[str, str]:
    path = _LOCALES_DIR / f"{lang_value.lower()}.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def normalize_lang(value: str | UserLanguage | None) -> UserLanguage:
    """Profil qiymati yoki `Accept-Language` sarlavhasidan UserLanguage aniqlaydi."""
    if isinstance(value, UserLanguage):
        return value
    if not value:
        return _DEFAULT
    head = value.split(",")[0].strip().split("-")[0].split(";")[0].upper()
    try:
        return UserLanguage(head)
    except ValueError:
        return _DEFAULT


def t(key: str, lang: str | UserLanguage | None = None, /, **kwargs: object) -> str:
    lang_e = normalize_lang(lang)
    text = (
        _catalog(lang_e.value).get(key)
        or _catalog(_DEFAULT.value).get(key)
        or key
    )
    return text.format(**kwargs) if kwargs else text
