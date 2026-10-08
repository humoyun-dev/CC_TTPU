"""talaba xotirasi — student_memories (qaror LF)

Revision ID: 0028
Revises: 0027
Create Date: 2026-10-08

Karyera yordamchisi talabani eslaydi: suhbatning IXCHAM tuzilgan xulosasi
(maqsadlar, qiziqishlar, xavotirlar, berilgan maslahatlar, keyingi qadamlar).
To'liq suhbat SAQLANMAYDI: `pending_messages` — faqat xulosaga HALI kirmagan
xabarlar (≤16, tozalangan, muvaffaqiyatli yangilanishdan keyin bo'shatiladi).
Suhbat oxiridagi 1–2 xabar shu bilan keyingi xulosaga kiradi. `pending_turns` —
buferdagi talaba xabarlari; 3 ga yetganda fon vazifasi xulosani yangilaydi.
"""
from __future__ import annotations

from alembic import op

revision = "0028"
down_revision = "0027"
branch_labels = None
depends_on = None


UPGRADE = [
    """CREATE TABLE student_memories (
        student_id UUID PRIMARY KEY REFERENCES students(id) ON DELETE CASCADE,
        summary JSONB NOT NULL DEFAULT '{}'::jsonb,
        pending_turns INTEGER NOT NULL DEFAULT 0 CHECK (pending_turns >= 0),
        pending_messages JSONB NOT NULL DEFAULT '[]'::jsonb,
        summarized_at TIMESTAMPTZ,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )""",
]

DOWNGRADE = ["DROP TABLE IF EXISTS student_memories"]


def upgrade() -> None:
    bind = op.get_bind()
    for stmt in UPGRADE:
        bind.exec_driver_sql(stmt)


def downgrade() -> None:
    bind = op.get_bind()
    for stmt in DOWNGRADE:
        bind.exec_driver_sql(stmt)
