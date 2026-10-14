"""Modelga beriladigan JAVOB SXEMALARI — Gemini va Claude uchun umumiy (qaror LI).

`schemas.py` dagi natija turlari chaqiruvchilar uchun (`raw` bilan); bular esa modelning
o'zi to'ldiradigan shakl. Ikkala provayder bitta sxemadan foydalanadi — zaxiraga o'tilganda
javob shakli o'zgarmaydi.
"""
from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field


class DocumentOut(BaseModel):
    certificate_type: str
    extracted_name: str | None = None
    serial_number: str | None = None
    score_or_grade: str | None = None
    issue_date: date | None = None
    expiry_date: date | None = None
    is_visually_tampered: bool = False
    anomaly_reason: str | None = None
    confidence_score: float = Field(ge=0, le=100)
    language_code: str | None = None
    cefr_level: str | None = None
    organization: str | None = None
    position: str | None = None


class ResumeOut(BaseModel):
    full_name: str | None = None
    emails: list[str] = Field(default_factory=list)
    phones: list[str] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    languages: list[str] = Field(default_factory=list)
    education: list[str] = Field(default_factory=list)
    projects: list[str] = Field(default_factory=list)
    ats_score: float | None = None
    summary: str | None = None


class MatchOut(BaseModel):
    semantic_score: float = Field(ge=0, le=100)
    reasoning: str
    matched_skills: list[str] = Field(default_factory=list)
    missing_skills: list[str] = Field(default_factory=list)


class CVIssueOut(BaseModel):
    section: str
    problem: str
    suggestion: str


class CVReviewOut(BaseModel):
    summary: str
    issues: list[CVIssueOut] = Field(default_factory=list)
    skills_to_highlight: list[str] = Field(default_factory=list)
    skills_to_learn: list[str] = Field(default_factory=list)
