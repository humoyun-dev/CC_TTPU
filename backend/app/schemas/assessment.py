"""Izohli saralash sxemalari (reja 3-bosqich)."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, model_validator

from app.services.match_explain import STATUSES, VERDICT_KEY, VERDICTS


class EvidenceOut(BaseModel):
    # certificate | project | record | self | cv | staff
    type: str
    id: str | None = None
    label: str | None = None
    url: str | None = None
    # Sertifikatning to'rt holati: read / suspicious / staff_reviewed / source_verified.
    checks: dict[str, bool] | None = None


class OverrideOut(BaseModel):
    status: str
    note: str
    author: str | None = None
    at: str | None = None


class MatchItemOut(BaseModel):
    key: str                    # rule:gpa | rule:language | rule:program | skill:<nom>
    kind: str                   # RULE | REQUIRED | PREFERRED
    label: str
    status: str                 # amaldagi (tuzatish bo'lsa — xodimniki)
    system_status: str          # qoida/dalil bo'yicha
    required: Any = None
    actual: Any = None
    evidence: list[EvidenceOut] = []
    override: OverrideOut | None = None


class ExplanationOut(BaseModel):
    rules: list[MatchItemOut] = []
    skills: list[MatchItemOut] = []
    # Yetishmayotgan ma'lumot — "mos emas" EMAS, xodim talabadan so'raydi.
    missing: list[str] = []
    # Xodimning umumiy xulosasi. AI bunday xulosa QO'YMAYDI.
    verdict: OverrideOut | None = None


class AssessmentIn(BaseModel):
    """Xodim tuzatishi: talab holati yoki umumiy xulosa. Sabab MAJBURIY."""

    key: str = Field(min_length=1, max_length=120)
    status: str
    note: str = Field(min_length=3, max_length=2000)

    @model_validator(mode="after")
    def _status_fits_key(self) -> AssessmentIn:
        allowed = VERDICTS if self.key == VERDICT_KEY else STATUSES
        if self.key != VERDICT_KEY and not self.key.startswith(("rule:", "skill:")):
            raise ValueError("key: rule:<nom>, skill:<nom> yoki verdict")
        if self.status not in allowed:
            raise ValueError(f"status: {', '.join(sorted(allowed))}")
        return self


class DecisionEventOut(BaseModel):
    at: datetime
    kind: str                   # status | assessment
    key: str | None = None
    old_status: str | None = None
    status: str
    note: str | None = None
    author: str | None = None
    source: str | None = None
