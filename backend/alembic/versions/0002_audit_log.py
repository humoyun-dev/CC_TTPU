"""audit_log — kim, qachon, nima qildi (Super Admin ko'radi, o'zgartira olmaydi)

Revision ID: 0002
Revises: 0001
Create Date: 2026-09-10

asyncpg bitta prepared statement'da bir nechta buyruqni bajara olmaydi — shu sabab
gaplar ro'yxat sifatida, bittalab yuboriladi.
"""
from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE = [
    """
    CREATE TABLE audit_log (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        actor_id UUID REFERENCES users(id) ON DELETE SET NULL,
        actor_email VARCHAR(255),
        action VARCHAR(80) NOT NULL,
        target_type VARCHAR(50),
        target_id VARCHAR(64),
        meta JSONB NOT NULL DEFAULT '{}'::jsonb,
        ip VARCHAR(64),
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX idx_audit_created ON audit_log (created_at DESC)",
    "CREATE INDEX idx_audit_actor ON audit_log (actor_id)",
    "CREATE INDEX idx_audit_action ON audit_log (action, created_at DESC)",
]

DOWNGRADE = ["DROP TABLE IF EXISTS audit_log CASCADE"]


def upgrade() -> None:
    bind = op.get_bind()
    for stmt in UPGRADE:
        bind.exec_driver_sql(stmt)


def downgrade() -> None:
    bind = op.get_bind()
    for stmt in DOWNGRADE:
        bind.exec_driver_sql(stmt)
