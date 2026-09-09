"""AI qatlami natija modellari — provayderdan qat'i nazar bir xil shakl (DTO)."""
from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field


class DocumentVerificationResult(BaseModel):
    """Sertifikat / hujjat multimodal tekshiruvi natijasi."""

    certificate_type: str = Field(description="Masalan: IELTS, TOEFL, AutoCAD, SolidWorks, CATIA, Other")
    extracted_name: str | None = Field(default=None, description="Hujjatda yozilgan F.I.Sh.")
    serial_number: str | None = Field(default=None, description="TRF / seriya / sertifikat raqami")
    score_or_grade: str | None = Field(default=None, description="Overall ball yoki daraja")
    issue_date: date | None = None
    expiry_date: date | None = None
    is_visually_tampered: bool = False
    anomaly_reason: str | None = None
    confidence_score: float = Field(ge=0, le=100)
    raw: dict = Field(default_factory=dict, description="Modelning to'liq xom javobi (audit uchun)")


class ResumeParseResult(BaseModel):
    """CV / rezyume NLP parsing natijasi."""

    full_name: str | None = None
    emails: list[str] = Field(default_factory=list)
    phones: list[str] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    languages: list[str] = Field(default_factory=list)
    education: list[str] = Field(default_factory=list)
    projects: list[str] = Field(default_factory=list)
    ats_score: float | None = Field(default=None, ge=0, le=100)
    summary: str | None = None
    raw: dict = Field(default_factory=dict)


class CandidateMatchResult(BaseModel):
    """Bitta nomzod <-> bitta vakansiya semantik moslik bahosi."""

    semantic_score: float = Field(ge=0, le=100)
    reasoning: str
    matched_skills: list[str] = Field(default_factory=list)
    missing_skills: list[str] = Field(default_factory=list)


class ChatMessage(BaseModel):
    role: str  # "user" | "assistant" | "system"
    content: str
