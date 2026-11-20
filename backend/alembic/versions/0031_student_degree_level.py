"""bitirgan talabaning ta'lim darajasi: bakalavr / magistr / PhD / DSc

Revision ID: 0031
Revises: 0030
Create Date: 2026-11-19

Bot anketasida "Bitirganman" desa o'quv yilidan keyin daraja so'raladi (egasi, 2026-11-19).
NULL = so'ralmagan (bitirmagan yoki eski javob). Faqat qo'shiladi.
"""
from __future__ import annotations

from alembic import op

revision = "0031"
down_revision = "0030"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.get_bind().exec_driver_sql(
        """ALTER TABLE students ADD COLUMN degree_level VARCHAR(8)
           CONSTRAINT ck_students_degree_level
           CHECK (degree_level IS NULL OR degree_level IN ('BACHELOR', 'MASTER', 'PHD', 'DSC'))"""
    )


def downgrade() -> None:
    op.get_bind().exec_driver_sql("ALTER TABLE students DROP COLUMN degree_level")
