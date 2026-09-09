"""PII Masking Layer — talabaning shaxsiy identifikatorlarini tashqi modelga
chiqarmaslik uchun.

Ikki yo'nalish:
  1. mask_student_profile / build_anon_token — semantik saralash (score_candidate)
     uchun anonim profil quradi: F.I.Sh., telefon, passport, student_id
     UZATILMAYDI, faqat anonim token + muhandislik konteksti.
  2. scrub_text — CV matni Gemini'ga yuborilishidan oldin email/telefon/passport
     kabi naqshlarni redaktsiya qiladi.

Sertifikat tasviri modelga o'z holicha yuboriladi (unda yozilgan ismni O'QISH
kerak), lekin tizim modelga "bu talabaning ismi X" deb AYTMAYDI — ism mosligi
`app/services` qatlamida bazadagi haqiqiy qiymat bilan solishtiriladi.
"""
from __future__ import annotations

import hashlib
import re
import uuid

from app.core.config import settings

_EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")
_PHONE_RE = re.compile(r"(\+?998[\s\-]?\d{2}[\s\-]?\d{3}[\s\-]?\d{2}[\s\-]?\d{2})|(\+?\d[\d\s\-()]{8,}\d)")
_PASSPORT_RE = re.compile(r"\b[A-Z]{2}[\s\-]?\d{7}\b")
_LONG_DIGITS_RE = re.compile(r"\b\d{9,}\b")

_TOKEN_SALT = "ttpu-anon-v1::"


def build_anon_token(student_id: uuid.UUID | str) -> str:
    """Talaba uchun barqaror (deterministik) anonim token.

    Masalan: ``TTPU_CANDIDATE_#A1B2C3D4E5``
    """
    digest = hashlib.sha256(f"{_TOKEN_SALT}{student_id}".encode()).hexdigest()[:10].upper()
    return f"TTPU_CANDIDATE_#{digest}"


def scrub_text(text: str) -> str:
    """Erkin matndan aniq PII naqshlarini olib tashlaydi."""
    text = _EMAIL_RE.sub("[EMAIL_REDACTED]", text)
    text = _PHONE_RE.sub("[PHONE_REDACTED]", text)
    text = _PASSPORT_RE.sub("[PASSPORT_REDACTED]", text)
    text = _LONG_DIGITS_RE.sub("[ID_REDACTED]", text)
    return text


def mask_student_profile(student: dict, *, anon_token: str) -> dict:
    """Bazadagi talaba yozuvidan Gemini'ga xavfsiz uzatiladigan anonim profil.

    `student` — kalitlari: department, current_gpa, graduation_year, bio,
    skills (list[str]).
    """
    return {
        "candidate_token": anon_token,
        "department": student["department"],
        "current_gpa": float(student["current_gpa"]),
        "graduation_year": student["graduation_year"],
        "verified_skills": list(student.get("skills", [])),
        "projects_summary": scrub_text(student.get("bio") or ""),
    }
