"""student_documents.content_type — yuklashда aniqlangan MIME (worker kalitdan
taxmin qilmasligi uchun)

Revision ID: 0003
Revises: 0002
Create Date: 2026-09-10
"""
from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.get_bind().exec_driver_sql(
        "ALTER TABLE student_documents ADD COLUMN content_type VARCHAR(100)"
    )


def downgrade() -> None:
    op.get_bind().exec_driver_sql(
        "ALTER TABLE student_documents DROP COLUMN IF EXISTS content_type"
    )
