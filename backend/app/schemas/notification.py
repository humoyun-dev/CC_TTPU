"""Ilova ichidagi bildirishnoma sxemalari."""
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import NotificationChannel, OutboxStatus


class NotificationOut(BaseModel):
    id: uuid.UUID
    created_at: datetime
    # RENDERLANGAN matn. `template_key` va `payload` CHIQARILMAYDI: payload
    # ichida ichki identifikatorlar bo'lishi mumkin va mijozga kerak emas.
    text: str
    channel: NotificationChannel
    # Yetkazish holati — foydalanuvchi uchun ma'noli: `SKIPPED` "Telegram
    # bog'lanmagan" degan ma'noni beradi va u botni bog'lashi kerakligini
    # tushunadi.
    delivery_status: OutboxStatus
    read: bool


class UnreadOut(BaseModel):
    unread: int


class MarkReadIn(BaseModel):
    # BO'SH = hammasi. `None` va `[]` bir xil ishlaydi — mijozda "hech
    # narsani belgilama" degan holat kerak emas (bunday so'rov yubormaydi).
    ids: list[uuid.UUID] | None = Field(default=None, max_length=200)


class MarkReadOut(BaseModel):
    marked: int
