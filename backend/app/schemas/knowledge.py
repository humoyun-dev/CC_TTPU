from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.assistant import ChatTurn

Audience = Literal["STUDENT", "STAFF"]


class KnowledgeDocumentOut(BaseModel):
    id: uuid.UUID
    title: str
    audience: str
    source: str
    status: str
    error: str | None
    chunk_count: int
    created_by_name: str | None
    created_at: datetime
    updated_at: datetime
    indexed_at: datetime | None


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    history: list[ChatTurn] = Field(default_factory=list, max_length=30)


class AskSourceOut(BaseModel):
    n: int
    title: str
    document_id: uuid.UUID
    text: str


class AskOut(BaseModel):
    reply: str
    sources: list[AskSourceOut]
