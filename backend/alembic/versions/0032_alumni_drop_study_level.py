"""bitiruvchi profilidan `study_level` olib tashlanadi — daraja `students.degree_level` da

Revision ID: 0032
Revises: 0031
Create Date: 2026-11-19

`degree_level` (0031) bitirganning OXIRGI ta'lim darajasi va ro'yxatda shu chiqadi (egasi,
2026-11-19). Xodim kiritadigan "o'qishni davom ettirishi" (MASTER/PHD) o'sha ma'noni takrorlardi.
Ma'lumot yo'qolmasin: darajasi hali bo'sh talabaga `study_level` ko'chiriladi.
"""
from __future__ import annotations

from alembic import op

revision = "0032"
down_revision = "0031"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    bind.exec_driver_sql(
        """UPDATE students s SET degree_level = a.study_level
           FROM alumni_profiles a
           WHERE a.student_id = s.id AND s.degree_level IS NULL
             AND a.study_level IN ('MASTER', 'PHD')"""
    )
    bind.exec_driver_sql("ALTER TABLE alumni_profiles DROP COLUMN study_level")


def downgrade() -> None:
    op.get_bind().exec_driver_sql(
        """ALTER TABLE alumni_profiles ADD COLUMN study_level VARCHAR(8) NOT NULL DEFAULT 'NONE'
           CHECK (study_level IN ('NONE', 'MASTER', 'PHD'))"""
    )
