from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.assessment import ExplanationOut


class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class ChatIn(BaseModel):
    messages: list[ChatTurn] = Field(min_length=1, max_length=30)
    mode: Literal["career", "interview"] = "career"
    # Sinov suhbati TANLANGAN vakansiya uchun (5-bosqich) — savollar uning
    # talablaridan tuziladi. Bo'sh bo'lsa umumiy muhandislik suhbati.
    job_id: uuid.UUID | None = None


class SourceOut(BaseModel):
    n: int
    title: str


class ChatOut(BaseModel):
    reply: str
    # Javobda `[n]` bilan iqtibos keltirilgan bilim bazasi manbalari (qaror LE).
    sources: list[SourceOut] = []


class SkillGapIn(BaseModel):
    job_id: uuid.UUID


class SkillGapOut(BaseModel):
    missing_skills: list[str]
    roadmap: str


# ── Karyera yordami (5-bosqich) ────────────────────────────────────────────

class StepOut(BaseModel):
    key: str
    title: str
    reason: str          # NEGA — talaba tavsiyaning sababini tushunsin
    action: str          # web yo'li yoki "office"


class NextStepsOut(BaseModel):
    completeness: int
    steps: list[StepOut]


class TaskOut(BaseModel):
    kind: str
    title: str
    reason: str
    skill: str | None = None
    level: str | None = None


class JobIn(BaseModel):
    job_id: uuid.UUID


class PrepareOut(BaseModel):
    job_id: uuid.UUID
    job_title: str
    explanation: ExplanationOut
    tasks: list[TaskOut]
    tips: str | None = None       # AI ishlamasa None — qolgani baribir foydali


class CVReviewIn(BaseModel):
    job_id: uuid.UUID | None = None


class CVIssueOut(BaseModel):
    section: str
    problem: str
    suggestion: str


class CVQualityOut(BaseModel):
    summary: str
    issues: list[CVIssueOut] = []
    skills_to_highlight: list[str] = []
    skills_to_learn: list[str] = []


class CVReviewOut(BaseModel):
    """Uch ALOHIDA baho: nima o'qildi / sifat / vakansiyaga moslik."""

    document: dict | None = None
    extraction: dict | None = None
    quality: CVQualityOut | None = None
    fit: ExplanationOut | None = None
    tasks: list[TaskOut] = []
    steps: list[StepOut] = []
