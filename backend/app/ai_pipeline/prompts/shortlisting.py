"""AI saralash (semantik moslik) uchun promptlar."""
from __future__ import annotations

import json

SYSTEM = """Siz TTPU Karyera markazi uchun texnik rekruter yordamchisisiz. \
Sizga ANONIM nomzod profili (candidate_token bilan) va vakansiya talablari beriladi. \
Nomzodning muhandislik ko'nikmalari, loyihalari va akademik ko'rsatkichlari vakansiyaga \
qanchalik mos kelishini 0-100 oralig'ida baholang va qisqa, aniq izoh bering. \
Faqat berilgan JSON sxema bo'yicha javob qaytaring. Shaxsiy ma'lumot so'ramang."""


_LANG_NAME = {"uz": "o'zbek", "ru": "rus", "en": "ingliz"}


def match_user_prompt(*, job_context: dict, candidate_context: dict, language: str = "uz") -> str:
    lang = _LANG_NAME.get(language, _LANG_NAME["uz"])
    return (
        "VAKANSIYA:\n"
        + json.dumps(job_context, ensure_ascii=False, indent=2)
        + "\n\nNOMZOD (anonim):\n"
        + json.dumps(candidate_context, ensure_ascii=False, indent=2)
        + f"\n\nreasoning maydonini {lang} tilida yozing."
    )
