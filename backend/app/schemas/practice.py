"""Majburiy amaliyot (qaror LO) — bot va admin DTO'lari."""
from __future__ import annotations

import uuid
from datetime import date, time

from pydantic import BaseModel, Field, model_validator


class LookupIn(BaseModel):
    stir: str = Field(max_length=20)


class ManualCompany(BaseModel):
    name: str = Field(min_length=1, max_length=500)
    address: str = Field(min_length=1, max_length=500)
    phone: str | None = Field(default=None, max_length=32)


class ApplyIn(BaseModel):
    stir: str = Field(max_length=20)
    location_consent: bool = False
    manual: ManualCompany | None = None   # faqat STIR topilmaganda


class SiteIn(BaseModel):
    latitude: float
    longitude: float


class PingIn(BaseModel):
    message_id: int
    ts: int                     # Telegram server vaqti (unix) — qurilma vaqti emas
    latitude: float
    longitude: float
    accuracy_m: float | None = None
    live_period: int | None = None
    is_forwarded: bool = False


class RequirementIn(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    course_year: int = Field(ge=1, le=5)
    program_id: uuid.UUID | None = None   # NULL = hamma yo'nalish
    required_hours: int = Field(ge=1, le=2000)
    # Norma necha kreditga teng (dekan varag'i: "2 / 10 kredit"). Talabaning krediti
    # soat progressidan HISOBLANADI, qo'lda yozilmaydi.
    credits: int = Field(default=10, ge=1, le=100)
    min_session_minutes: int = Field(default=60, ge=1, le=1440)
    max_daily_hours: int = Field(default=4, ge=1, le=24)
    window_start: time | None = None
    window_end: time | None = None
    starts_on: date
    ends_on: date
    is_active: bool = True

    @model_validator(mode="after")
    def _consistent(self) -> RequirementIn:
        # Matn — admin UI maydon nomi bo'yicha ko'rsatadi; DB CHECK ham bor.
        if self.ends_on < self.starts_on:
            raise ValueError("ends_on < starts_on")
        if (self.window_start is None) != (self.window_end is None):
            raise ValueError("window_start va window_end birga beriladi")
        if self.window_start and self.window_end and self.window_start >= self.window_end:
            raise ValueError("window_start >= window_end")
        if self.min_session_minutes > self.max_daily_hours * 60:
            raise ValueError("min_session_minutes > max_daily_hours")
        return self
