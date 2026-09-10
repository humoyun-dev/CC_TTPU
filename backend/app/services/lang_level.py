"""Til sertifikati balini yagona CEFR shkalasiga o'tkazish (best-effort).

Verifikatsiya konveyeri LANGUAGE_CERTIFICATE tasdiqlanganda `students.language_level`
ni shu orqali to'ldiradi — saralash formulasidagi w4 (til) shu shkalada hisoblanadi.
Aniq bo'lmasa None qaytadi (majburlab taxmin qilinmaydi).

Manba: Cambridge/IELTS/ETS ommaviy moslik jadvallari (taxminiy chegaralar).
"""
from __future__ import annotations

import re

from app.models.enums import CEFRLevel

_DIRECT = {lvl.value: lvl for lvl in CEFRLevel}
# "Overall Band 6.5", "Total Score 95", "Umumiy: 7.0" — kalit so'zdan keyingi raqam
_KEYED = re.compile(r"(?:overall|band|score|total|umumiy|итог\w*)\D{0,12}(\d{1,3}(?:[.,]\d+)?)", re.I)


def _band(value: str) -> float | None:
    """Ball raqamini ajratadi. Sana bo'laklaridan ('2024-06-01') qochish uchun
    avval kalit so'z (overall/band/score) bo'yicha, keyin 1-3 xonali raqam."""
    m = _KEYED.search(value)
    if m:
        return float(m.group(1).replace(",", "."))
    m = re.search(r"\b\d{1,3}(?:[.,]\d+)?\b", value)  # \d{1,3}: 2024 kabilar tashlanadi
    return float(m.group().replace(",", ".")) if m else None


def _ielts_to_cefr(band: float) -> CEFRLevel | None:
    if not 0.0 <= band <= 9.0:  # IELTS shkalasidan tashqarida -> ishonchsiz
        return None
    if band >= 8.5:
        return CEFRLevel.C2
    if band >= 7.0:
        return CEFRLevel.C1
    if band >= 5.5:
        return CEFRLevel.B2
    if band >= 4.0:
        return CEFRLevel.B1
    if band >= 3.0:
        return CEFRLevel.A2
    return CEFRLevel.A1


def _toefl_ibt_to_cefr(score: float) -> CEFRLevel | None:
    if not 0.0 <= score <= 120.0:  # TOEFL iBT 0-120
        return None
    if score >= 114:
        return CEFRLevel.C2
    if score >= 95:
        return CEFRLevel.C1
    if score >= 72:
        return CEFRLevel.B2
    if score >= 42:
        return CEFRLevel.B1
    if score >= 24:
        return CEFRLevel.A2
    return CEFRLevel.A1


def _duolingo_to_cefr(score: float) -> CEFRLevel | None:
    if not 10.0 <= score <= 160.0:  # Duolingo English Test 10-160
        return None
    if score >= 145:
        return CEFRLevel.C2
    if score >= 120:
        return CEFRLevel.C1
    if score >= 95:
        return CEFRLevel.B2
    if score >= 65:
        return CEFRLevel.B1
    if score >= 35:
        return CEFRLevel.A2
    return CEFRLevel.A1


def parse_cefr(certificate_type: str | None, score_or_grade: str | None) -> CEFRLevel | None:
    """certificate_type + ball/darajadan CEFRLevel. Aniqlab bo'lmasa None."""
    raw = (score_or_grade or "").strip().upper()
    if raw in _DIRECT:  # sertifikatning o'zi CEFR ("B2")
        return _DIRECT[raw]
    m = re.search(r"\b([ABC][12])\b", raw)
    if m:
        return _DIRECT[m.group(1)]

    ctype = (certificate_type or "").strip().lower()
    band = _band(raw)
    if band is None:
        return None
    if "ielts" in ctype:
        return _ielts_to_cefr(band)
    if "toefl" in ctype:
        return _toefl_ibt_to_cefr(band)
    if "duolingo" in ctype or "det" == ctype:
        return _duolingo_to_cefr(band)
    return None
