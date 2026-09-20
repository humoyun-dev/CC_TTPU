"""Kesib o'tuvchi infratuzilma — holat o'zgarishlari jurnali va xabar outbox'i.

`StatusEvent` va `AuditLog` farqi:
- `AuditLog` — KIM nima amal qildi (`auth.login`, `document.verify`).
- `StatusEvent` — obyektning holati NIMADAN NIMAGA o'tdi, nega va qaysi manbadan.

Ikkalasida ham `actor_id`/`target_id` da FK YO'Q. Bu ataylab: obyekt o'chirilsa
yoki arxivlansa ham tarix qolishi kerak (reja §5 — auditni kaskad bilan yo'qotma).
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, SmallInteger, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAtMixin, TimestampMixin, UUIDMixin, pg_enum
from app.models.enums import NotificationChannel, OutboxStatus, UserLanguage


class StatusEvent(UUIDMixin, CreatedAtMixin, Base):
    """Har bir holat o'zgarishi: actor, vaqt, old/new, sabab, manba (reja §5).

    `old_status`/`new_status` — matn, enum emas: bitta jadval bir nechta obyekt
    turiga xizmat qiladi (ariza, nomzodlik, ro'yxat, vakansiya).
    """

    __tablename__ = "status_events"

    entity_type: Mapped[str] = mapped_column(String(50), nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)

    old_status: Mapped[str | None] = mapped_column(String(50))
    new_status: Mapped[str] = mapped_column(String(50), nullable=False)
    # Bosqich o'tkazib yuborilsa yoki terminal holatga o'tilsa MAJBURIY —
    # buni servis qatlami tekshiradi (reja §8).
    reason: Mapped[str | None] = mapped_column(Text)
    # `web` | `bot` | `system` | `ai` | `employer_link`
    source: Mapped[str] = mapped_column(String(20), nullable=False)

    actor_id: Mapped[uuid.UUID | None] = mapped_column(PGUUID(as_uuid=True))
    actor_email: Mapped[str | None] = mapped_column(String(255))
    meta: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")

    __table_args__ = (
        Index("idx_status_events_entity", "entity_type", "entity_id", "created_at"),
        Index("idx_status_events_new_status", "entity_type", "new_status"),
    )


class NotificationOutbox(UUIDMixin, TimestampMixin, Base):
    """Ishonchli xabar yetkazish (reja §9).

    Qator DB tranzaksiyasi BILAN BIRGA yoziladi; worker COMMITDAN KEYIN yetkazadi.
    Rollback bo'lsa qator ham yo'qoladi — ya'ni xabar ketmaydi.

    DIQQAT: tashqi servisga yuborishda exactly-once KAFOLATLANMAYDI. Timeout
    noaniq bo'lsa (yuborildi-yubormadi bilinmaydi) qator `PENDING` qoladi va qayta
    urinishga tushadi — ya'ni takroriy yetkazish MUMKIN. `dedup_key` ichki
    takroriy hodisani to'xtatadi, provider tomonini emas.
    """

    __tablename__ = "notification_outbox"

    channel: Mapped[NotificationChannel] = mapped_column(
        pg_enum(NotificationChannel, "notification_channel_enum"), nullable=False
    )
    recipient_user_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    # Tarjima kaliti — matn emas. Til bo'yicha renderlash yuborish paytida.
    template_key: Mapped[str] = mapped_column(String(100), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default="{}"
    )
    language: Mapped[UserLanguage] = mapped_column(
        pg_enum(UserLanguage, "user_language"),
        nullable=False,
        server_default=UserLanguage.UZ.value,
    )

    # Inline tugmalar (reja §11 kuzatuv savoli uchun):
    # `[{"text_key": "...", "callback_data": "..."}]`.
    #
    # Matn KALITI saqlanadi, matnning o'zi emas — yetkazish paytida
    # foydalanuvchi tilida renderlanadi (`payload` bilan bir xil mantiq).
    # FAQAT Telegram uchun: pochtada tugma yo'q va bu yetkazishni buzmaydi
    # (talaba javobni web'da beradi).
    buttons: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, server_default="[]"
    )

    # Bitta mantiqiy hodisa uchun bitta xabar. Takroriy amal yangi ichki hodisa
    # YARATMAYDI (reja §9 qabul mezoni).
    dedup_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)

    status: Mapped[OutboxStatus] = mapped_column(
        pg_enum(OutboxStatus, "outbox_status_enum"),
        nullable=False,
        server_default=OutboxStatus.PENDING.value,
    )
    attempts: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    # Provider bergan ID. "Yuborildi" — bu. "O'qildi" va "javob berdi" BOSHQA
    # narsalar; Telegram'da read receipt yo'q, shuning uchun o'qilgan deb
    # yozilmaydi (reja §9).
    provider_message_id: Mapped[str | None] = mapped_column(String(128))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Foydalanuvchi ILOVADA o'qidimi (0011). Yetkazishdan MUSTAQIL: Telegramga
    # yuborilgan xabar ham ilovada o'qilmagan bo'lishi mumkin, va aksincha.
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        # Worker navbati: qismli indeks (`WHERE status = 'PENDING'`) migratsiyada.
        Index("idx_outbox_recipient", "recipient_user_id"),
        Index("idx_outbox_status_channel", "status", "channel"),
    )
