"""Bitiruvchi (alumni) profili — xodim yuritadigan ma'lumot (migratsiya 0030, 0032)."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

DegreeLevel = Literal["BACHELOR", "MASTER", "PHD", "DSC"]


class AlumniProfileIn(BaseModel):
    workplace: str = Field(default="", max_length=255)
    position: str = Field(default="", max_length=255)
    contact: str = Field(default="", max_length=255)
    # Qayerda o'qigan (universitet) — daraja bilan birga ro'yxatda.
    study_place: str = Field(default="", max_length=255)
    access_granted: bool = False
    comment: str = Field(default="", max_length=4000)
    # Oxirgi ta'lim darajasi: odatda botdan keladi (`students.degree_level`); xodim tuzatishi mumkin.
    # `None` — o'zgartirilmaydi.
    degree_level: DegreeLevel | None = None

    # Chetdagi bo'shliqlar qiymat emas: "  " ni "to'ldirilgan" deb sanamaymiz.
    @field_validator("workplace", "position", "contact", "study_place", "comment")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip()


class AlumniProfileOut(AlumniProfileIn):
    updated_at: datetime | None = None
