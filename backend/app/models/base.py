"""Deklarativ Base va umumiy mixinlar."""
from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, func, text
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


def pg_enum(py_enum: type[enum.Enum], name: str) -> Enum:
    """Migratsiyada allaqachon yaratilgan PG ENUM turiga ulanadi.

    `create_type=False` — sxemani migratsiyalar boshqaradi, ORM emas.
    `values_callable` — DB'ga a'zo NOMI emas, QIYMATI yoziladi.
    """
    return Enum(
        py_enum, name=name, create_type=False,
        values_callable=lambda e: [m.value for m in e],
    )


class UUIDMixin:
    id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )


class CreatedAtMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class TimestampMixin(CreatedAtMixin):
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
