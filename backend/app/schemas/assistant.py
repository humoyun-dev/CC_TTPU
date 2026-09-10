from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field


class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class ChatIn(BaseModel):
    messages: list[ChatTurn] = Field(min_length=1, max_length=30)
    mode: Literal["career", "interview"] = "career"


class ChatOut(BaseModel):
    reply: str


class SkillGapIn(BaseModel):
    job_id: uuid.UUID


class SkillGapOut(BaseModel):
    missing_skills: list[str]
    roadmap: str
