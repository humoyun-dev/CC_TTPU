"""AI saralash (semantik moslik) uchun promptlar."""
from __future__ import annotations

import json

from app.ai_pipeline.prompts import lang_name

SYSTEM = """Siz TTPU Karyera markazi uchun texnik rekruter yordamchisisiz. \
Sizga ANONIM nomzod profili (candidate_token bilan) va vakansiya talablari beriladi. \
Nomzodning muhandislik ko'nikmalari, loyihalari va akademik ko'rsatkichlari vakansiyaga \
qanchalik mos kelishini 0-100 oralig'ida baholang va qisqa, aniq izoh bering. \
Faqat berilgan JSON sxema bo'yicha javob qaytaring. Shaxsiy ma'lumot so'ramang."""


def match_user_prompt(*, job_context: dict, candidate_context: dict, language: str = "uz") -> str:
    lang = lang_name(language)
    return (
        "VAKANSIYA:\n"
        + json.dumps(job_context, ensure_ascii=False, indent=2)
        + "\n\nNOMZOD (anonim):\n"
        + json.dumps(candidate_context, ensure_ascii=False, indent=2)
        + f"\n\nreasoning maydonini {lang} tilida yozing."
    )
